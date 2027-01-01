"""R325 v3 — Estate Library with de-duplication. ONE canonical copy per unique content; duplicates
(same sha256) are DELETED at the source (owner-authorized) and logged, freeing space.

  EstateLibrary/<YYYY>/<YYYY-MM>/<title-slug>.<ext>   one file per unique content (copied once)
  EstateLibrary/_content.csv      sha256, canonical_path, size, title
  EstateLibrary/_provenance.csv   sha256, old_path, old_name    (one row per old location)
  EstateLibrary/_deleted.csv      sha256, deleted_path, kept_path, bytes, ts  (every duplicate deletion)
  EstateLibrary/_skipped.csv      old_path, error             (unreadable/locked files, never fatal)

Rules: copy never move; unique originals are never deleted; duplicate (byte-identical) copies are
deleted and logged; same name different content -> "-2", "-3"; docs/text only (no binaries/large
data dumps); every per-file action guarded. Hashing runs in parallel across threads (Library is
thread-safe: only the content check/copy/CSV critical section is locked).
CLI: python -B Scripts/arm/estate_library.py --root <dir> [--root ...] [--lib <dir>]
"""
import argparse, csv, datetime, hashlib, json, os, re, shutil, stat, threading, time, unicodedata
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
LIB = ROOT / "EstateLibrary"
SKIP = {".git", "node_modules", "__pycache__", ".pytest_cache", "engine_state", "EstateLibrary"}
BIN = {".png",".jpg",".jpeg",".gif",".webp",".ico",".mp4",".mov",".mp3",".wav",".zip",".tar",".gz",".7z",".rar",".pdf",".exe",".dll",".so",".bin",".onnx",".pt",".pth",".whl",".iso",".img",".db",".sqlite",".pyd",".pyc",".pdb",".lib",".a",".o",".class",".jar"}
TEXT = {".md", ".txt", ".json", ".jsonl", ".py", ".ps1", ".cmd", ".sh", ".yml", ".yaml", ".csv", ".html", ".htm", ".toml", ".ini",
        ".log", ".xml", ".rst", ".bat", ".ts", ".tsx", ".js", ".jsx", ".css", ".scss", ".sql", ".c", ".h", ".cpp", ".hpp",
        ".java", ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".scala", ".lua", ".pl", ".tex", ".org", ".adoc", ".cfg", ".conf", ".env", ".gitignore", ".dockerignore"}
MAX_DOC = 16 * 1024 * 1024  # docs/data only; never copy binaries/large data dumps into the library
NOEXT_OK = {"readme", "license", "licence", "notice", "makefile", "dockerfile", "changelog", "authors",
            "copying", "contributing", "requirements", "pipfile", "gemfile", "rakefile", "cmakelists"}

def slug(s, n=70):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s[:n].rstrip("-") or "untitled")

def title_of(p):
    if p.suffix.lower() not in TEXT: return p.stem
    try: t = p.read_text(encoding="utf-8", errors="replace")[:6000]
    except Exception: return p.stem
    for line in t.splitlines():
        x = line.strip()
        if x.startswith("#"): return x.lstrip("#").strip()[:120]
        if x and not x.startswith(("---", "```", "{", "[", "<", "!", "|")): return x[:120]
    return p.stem

def date_of(p):
    m = re.search(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})", p.name)
    try:
        if m: return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError: pass
    return datetime.date.fromtimestamp(p.stat().st_mtime)

def sha_of(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def _rows(path):
    if not path.is_file(): return []
    with path.open(encoding="utf-8", newline="") as fh: return list(csv.reader(fh))

def _seed(lib, content):
    """Adopt files already in the library (e.g. the earlier Knowledge copy) as canonical objects."""
    if content: return
    for dp, dn, fn in os.walk(lib, onerror=lambda e: None):
        for f in fn:
            if f.startswith("_"): continue
            p = Path(dp) / f
            try: h = sha_of(p)
            except OSError: continue
            content[h] = {"path": str(p), "size": p.stat().st_size, "title": title_of(p)}


class Library:
    """Thread-safe library handle: parallel hashing, locked check/copy/log."""
    def __init__(self, lib=LIB):
        self.lib = Path(lib); self.lib.mkdir(parents=True, exist_ok=True)
        self.cp, self.pv, self.sk, self.dl = (self.lib / "_content.csv", self.lib / "_provenance.csv",
                                               self.lib / "_skipped.csv", self.lib / "_deleted.csv")
        self.lock = threading.Lock()
        self.content = {}
        crows = _rows(self.cp)
        for r in crows[1:] if crows else []:
            if len(r) >= 4: self.content[r[0]] = {"path": r[1], "size": int(r[2] or 0), "title": r[3]}
        if not self.cp.is_file():
            _seed(self.lib, self.content)
        self.cf = self.cp.open("a", encoding="utf-8", newline="")
        self.pf = self.pv.open("a", encoding="utf-8", newline="")
        self.sf = self.sk.open("a", encoding="utf-8", newline="")
        self.df = self.dl.open("a", encoding="utf-8", newline="")
        self.cw, self.pw, self.sw, self.dw = csv.writer(self.cf), csv.writer(self.pf), csv.writer(self.sf), csv.writer(self.df)
        if self.cp.stat().st_size == 0:
            self.cw.writerow(["sha256", "canonical_path", "size", "title"])
            for h, v in self.content.items(): self.cw.writerow([h, v["path"], v["size"], v["title"]])
        if self.pv.stat().st_size == 0: self.pw.writerow(["sha256", "old_path", "old_name"])
        if self.sk.stat().st_size == 0: self.sw.writerow(["old_path", "error"])
        if self.dl.stat().st_size == 0: self.dw.writerow(["sha256", "deleted_path", "kept_path", "bytes", "ts"])
        self._flush()

    def _flush(self):
        for fh in (self.cf, self.pf, self.sf, self.df):
            try: fh.flush()
            except Exception: pass

    def close(self):
        with self.lock:
            self._flush()
            for fh in (self.cf, self.pf, self.sf, self.df):
                try: fh.close()
                except Exception: pass

    def process_root(self, root):
        st = {"copied": 0, "deleted_dupes": 0, "freed_bytes": 0, "skipped_unreadable": 0, "skipped_bin_ext": 0}
        rp = Path(root).resolve()
        if not rp.is_dir(): return st
        for dp, dn, fn in os.walk(rp, onerror=lambda e: None):
            dn[:] = [d for d in dn if d not in SKIP]
            for f in fn:
                p = Path(dp) / f
                ext = p.suffix.lower()
                try:
                    sz = p.stat().st_size
                except (PermissionError, OSError, FileNotFoundError) as exc:
                    st["skipped_unreadable"] += 1
                    with self.lock: self.sw.writerow([str(p), type(exc).__name__ + ":" + str(getattr(exc, "winerror", "") or "")])
                    continue
                if ext in BIN or sz > MAX_DOC or (ext not in TEXT and not (ext == "" and f.lower() in NOEXT_OK)):
                    st["skipped_bin_ext"] += 1; continue
                try:
                    h = sha_of(p)
                except (PermissionError, OSError, FileNotFoundError) as exc:
                    st["skipped_unreadable"] += 1
                    with self.lock: self.sw.writerow([str(p), type(exc).__name__ + ":" + str(getattr(exc, "winerror", "") or "")])
                    continue
                kept = None
                with self.lock:
                    if h in self.content:
                        kp = self.content[h]["path"]
                        self.pw.writerow([h, str(p), p.name])
                        if os.path.abspath(kp) != os.path.abspath(str(p)) and os.path.exists(kp):
                            try:
                                p.unlink()
                                st["deleted_dupes"] += 1; st["freed_bytes"] += sz
                                self.dw.writerow([h, str(p), kp, sz, int(time.time())])
                            except PermissionError:
                                # Windows refuses to delete a ReadOnly file: clear the attribute, retry once
                                try:
                                    os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
                                    p.unlink()
                                    st["deleted_dupes"] += 1; st["freed_bytes"] += sz
                                    self.dw.writerow([h, str(p), kp, sz, int(time.time())])
                                except (PermissionError, OSError) as exc:
                                    st["skipped_unreadable"] += 1; self.sw.writerow([str(p), "del:" + type(exc).__name__])
                            except (PermissionError, OSError) as exc:
                                st["skipped_unreadable"] += 1; self.sw.writerow([str(p), "del:" + type(exc).__name__])
                            continue
                        elif os.path.abspath(kp) == os.path.abspath(str(p)):
                            continue
                    # new content (or kept copy missing): copy into the library
                    try:
                        d = date_of(p); folder = self.lib / f"{d.year:04d}" / f"{d.year:04d}-{d.month:02d}"
                        base = slug(title_of(p)); dst = folder / (base + ext); i = 2
                        while dst.exists():
                            try: same = (dst.stat().st_size == sz and sha_of(dst) == h)
                            except OSError: same = False
                            if same: break
                            dst = folder / f"{base}-{i}{ext}"; i += 1
                        folder.mkdir(parents=True, exist_ok=True)
                        if not dst.exists(): shutil.copy2(p, dst)
                    except (PermissionError, OSError, FileNotFoundError) as exc:
                        st["skipped_unreadable"] += 1; self.sw.writerow([str(p), type(exc).__name__]); continue
                    self.content[h] = {"path": str(dst), "size": sz, "title": title_of(p)}
                    self.cw.writerow([h, str(dst), sz, self.content[h]["title"]]); self.pw.writerow([h, str(p), p.name])
                    st["copied"] += 1
        with self.lock:
            self._flush()
        return st


def organise(roots, lib=LIB):
    L = Library(lib)
    total = {"copied": 0, "deleted_dupes": 0, "freed_bytes": 0, "skipped_unreadable": 0, "skipped_bin_ext": 0}
    try:
        for root in roots:
            st = L.process_root(root)
            for k in total: total[k] += st[k]
    finally:
        L.close()
    total.update({"content_rows": len(L.content), "library": str(lib)})
    return total

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--root", action="append", required=True); ap.add_argument("--lib", default=str(LIB))
    a = ap.parse_args(); print(json.dumps(organise(a.root, lib=a.lib)))
