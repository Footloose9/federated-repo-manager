"""R325 chunk_worker — queue of top-level folders; N parallel workers claim the next item
atomically and process it. Three modes:
  --mode docs   (default) doc dedupe via estate_library.organise -> EstateLibrary/_chunks.jsonl
  --mode media  media dedupe only (sha256, keep first, delete byte-identical extras, logged in
                EstateLibrary/_media_dedup.csv) -> EstateLibrary/_media_chunks.jsonl
  --mode both   docs + media in one pass

Files under EstateLibrary/:
  _queue.txt            one item path per line (built from F:/ R:/ C:/Users/iamhu top-level dirs;
                        caches/model stores/big media archives parked at the end)
  _locks/<hash>.lock    atomic claim (O_CREAT|O_EXCL); stale lock (dead pid) is reclaimed
  _chunks.jsonl         {item, copied, dupes, media_deleted, freed_bytes, skipped, ...}
  _media_chunks.jsonl   {item, media_deleted, freed_bytes, skipped, ...}
  _media_dedup.csv      sha256, deleted_path, kept_path, bytes, ts
  _media_kept.jsonl     {sha, path, size}  (registry of surviving media across items/runs)

CLI:
  python -B Scripts/arm/chunk_worker.py --build-queue
  python -B Scripts/arm/chunk_worker.py --item <path> [--mode docs|media|both]
  python -B Scripts/arm/chunk_worker.py --workers 3 [--mode docs]
"""
import argparse, csv, hashlib, json, os, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import estate_library as el

ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
LIB = ROOT / "EstateLibrary"

MED = {"jpg","jpeg","png","gif","webp","bmp","tif","tiff","heic","heif","avif","raw","cr2","nef","arw",
       "svg","mp4","mov","avi","mkv","wmv","m4v","mpg","mpeg","3gp","webm","flv","mts","m2ts","vob"}
MSKIP = set(el.SKIP) | {"$recycle.bin", "system volume information", "estatelibrary",
                        "estatelibrary_f", "estatelibrary_r", "estatelibrary_c"}

# top-level folders that are OS/app managed, key custody, or the live project itself
SYS_SKIP = {"$recycle.bin", "system volume information", "appdata", "application data", "cookies",
            "local settings", "my documents", "nethood", "printhood", "recent", "sendto", "start menu",
            "templates", "anaconda3", "android", "node_modules", "intelgraphicsprofiles",
            "laptop-recovery-keys", "root_genesis_private_founder_key_custody_stage_a"}

# parked: caches, model stores, big media archives — processed last (videos/media last)
PARK = {"caches", "localmodels", "ollama", "pny_media_archive_r073", "videos", "pictures", "music",
        "downloads"}


def build_queue():
    first, parked = [], []
    for root in (Path("F:/"), Path("R:/"), Path("C:/Users/iamhu")):
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for p in entries:
            try:
                if not p.is_dir() or p.is_symlink():
                    continue
            except OSError:
                continue
            nm = p.name.lower()
            if root == Path("C:/Users/iamhu"):
                if p.name.startswith("."):
                    continue
                if nm in {"fabricaultima", "fabrica_ultima"}:
                    continue
            if nm in SYS_SKIP:
                continue
            (parked if nm in PARK else first).append(str(p).replace("\\", "/"))
    items = first + parked
    q = LIB / "_queue.txt"
    q.write_text("\n".join(items) + "\n", encoding="utf-8")
    print(f"queue: {len(items)} items ({len(first)} core + {len(parked)} parked last) -> {q}")
    return items


# ---------------- locks ----------------
def _pid_alive(pid):
    try:
        if os.name == "nt":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
            if not h:
                return False
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259  # STILL_ACTIVE
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _lock_path(item, prefix=""):
    d = LIB / "_locks"
    d.mkdir(parents=True, exist_ok=True)
    return d / (prefix + hashlib.sha1(item.encode("utf-8")).hexdigest()[:16] + ".lock")


def claim(item, prefix=""):
    lp = _lock_path(item, prefix)
    for attempt in (0, 1):
        try:
            fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, json.dumps({"pid": os.getpid(), "item": item, "ts": time.time()}).encode())
            os.close(fd)
            return True
        except FileExistsError:
            if attempt == 0:
                try:
                    info = json.loads(lp.read_text(encoding="utf-8"))
                    if not _pid_alive(info.get("pid", -1)):
                        lp.unlink(missing_ok=True)
                        continue
                except Exception:
                    pass
            return False
    return False


# ---------------- media dedupe ----------------
class Registry:
    def __init__(self):
        self.lock = threading.Lock()
        self.sha = {}
        self.log_lock = threading.Lock()
        kept_p = LIB / "_media_kept.jsonl"
        dedup_p = LIB / "_media_dedup.csv"
        if kept_p.is_file():
            with kept_p.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                        self.sha[r["sha"]] = r["path"]
                    except Exception:
                        continue
        if dedup_p.is_file():
            with dedup_p.open(encoding="utf-8", errors="replace", newline="") as fh:
                for r in csv.reader(fh):
                    if len(r) >= 3 and r[0] != "sha256":
                        self.sha.setdefault(r[0], r[2])
        self.kept_fh = kept_p.open("a", encoding="utf-8")
        new = not dedup_p.exists() or dedup_p.stat().st_size == 0
        self.dedup_fh = dedup_p.open("a", encoding="utf-8", newline="")
        self.cw = csv.writer(self.dedup_fh)
        if new:
            self.cw.writerow(["sha256", "deleted_path", "kept_path", "bytes", "ts"])
            self.dedup_fh.flush()

    def observe(self, p, h, sz):
        """Return kept_path if this is a duplicate to delete, else None (and register)."""
        with self.lock:
            kept = self.sha.get(h)
            if kept is None:
                self.sha[h] = p
                self.kept_fh.write(json.dumps({"sha": h, "path": p, "size": sz}) + "\n")
                self.kept_fh.flush()
                return None
            if kept != p and not os.path.exists(kept):
                self.sha[h] = p
                self.kept_fh.write(json.dumps({"sha": h, "path": p, "size": sz}) + "\n")
                self.kept_fh.flush()
                return None
            return kept

    def log_delete(self, h, deleted, kept, sz):
        with self.log_lock:
            self.cw.writerow([h, deleted, kept, sz, int(time.time())])
            self.dedup_fh.flush()


def media_pass(item, reg, res):
    for dp, dn, fn in os.walk(item, onerror=lambda e: None):
        dn[:] = [d for d in dn if d.lower() not in MSKIP]
        for f in fn:
            ext = f.rsplit(".", 1)[-1].lower() if "." in f else ""
            if ext not in MED:
                continue
            p = os.path.join(dp, f)
            try:
                sz = os.stat(p).st_size
                if sz == 0:
                    res["skipped"] += 1
                    continue
                h = el.sha_of(p)
            except (OSError, PermissionError):
                res["skipped"] += 1
                continue
            kept = reg.observe(p, h, sz)
            if kept is None or kept == p:
                continue
            try:
                os.remove(p)
            except (OSError, PermissionError):
                res["skipped"] += 1
                continue
            reg.log_delete(h, p, kept, sz)
            res["media_deleted"] += 1
            res["freed_bytes"] += sz


# ---------------- worker ----------------
class State:
    def __init__(self, workers, mode="docs"):
        self.workers = workers
        self.mode = mode
        self.idx = 0
        self.lock = threading.Lock()
        self.doc_lock = threading.Lock()
        self.out_lock = threading.Lock()
        self.prefix = "m_" if mode == "media" else ""
        self.out_file = LIB / ("_media_chunks.jsonl" if mode == "media" else "_chunks.jsonl")
        self.queue = [l.strip() for l in (LIB / "_queue.txt").read_text(encoding="utf-8").splitlines()
                      if l.strip()] if (LIB / "_queue.txt").is_file() else []
        done = set()
        if mode != "media":
            ch = LIB / "_chunks.jsonl"
            if ch.is_file():
                for line in ch.read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        done.add(json.loads(line)["item"])
                    except Exception:
                        pass
        self.done = done
        self.libl = el.Library(str(LIB)) if mode in ("docs", "both") else None

    def next_item(self):
        while True:
            with self.lock:
                if self.idx >= len(self.queue):
                    return None
                it = self.queue[self.idx]
                self.idx += 1
            if it in self.done:
                continue
            if claim(it, self.prefix):
                return it

    def record(self, res):
        with self.out_lock:
            with self.out_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(res) + "\n")
                fh.flush()


def process_item(item, state, reg, mode="docs"):
    t0 = time.time()
    res = {"item": item, "copied": 0, "dupes": 0, "media_deleted": 0, "freed_bytes": 0,
           "skipped": 0, "bin_ext": 0, "sec": 0, "ts": int(t0)}
    if not os.path.isdir(item):
        res["skipped"] = 1
        res["error"] = "not_a_dir"
    else:
        if mode in ("docs", "both"):
            try:
                d = state.libl.process_root(item)
                res["copied"] = d.get("copied", 0)
                res["dupes"] = d.get("deleted_dupes", 0)
                res["freed_bytes"] += d.get("freed_bytes", 0)
                res["skipped"] += d.get("skipped_unreadable", 0)
                res["bin_ext"] = d.get("skipped_bin_ext", 0)
            except Exception as exc:  # never fatal
                res["error"] = type(exc).__name__ + ":" + str(exc)[:200]
        if mode in ("media", "both"):
            media_pass(item, reg, res)
    res["sec"] = round(time.time() - t0, 1)
    state.record(res)
    print(json.dumps(res), flush=True)
    return res


def run(workers=3, only=None, mode="docs"):
    LIB.mkdir(parents=True, exist_ok=True)
    reg = Registry() if mode in ("media", "both") else None
    st = State(workers, mode)
    if only:
        claim(only, st.prefix)
        out = process_item(only, st, reg, mode)
        if st.libl: st.libl.close()
        return out
    errs = []
    def loop():
        while True:
            item = st.next_item()
            if item is None:
                return
            try:
                process_item(item, st, reg, mode)
            except Exception as exc:
                errs.append((item, repr(exc)))
                st.record({"item": item, "copied": 0, "dupes": 0, "media_deleted": 0,
                           "freed_bytes": 0, "skipped": 1, "error": repr(exc)[:200]})
    threads = [threading.Thread(target=loop, daemon=True) for _ in range(max(1, workers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if st.libl: st.libl.close()
    print("DONE", json.dumps({"errors": errs}), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-queue", action="store_true")
    ap.add_argument("--item")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--mode", choices=["docs", "media", "both"], default="docs")
    a = ap.parse_args()
    if a.build_queue:
        build_queue()
    elif a.item:
        run(only=a.item, mode=a.mode)
    else:
        run(workers=a.workers, mode=a.mode)
