"""R323 — Estate denaming: content-addressed store + content-derived index.

Old folder names (.openclaw-pb-brain-*, r221_fixture_*, C:\...\Codex, CLAWMAS_2026...) are NOT a
navigation system.  Every file under the given roots is copied (never moved) into ONE store keyed by
its sha256, deduplicated by content, and indexed by its own content (title, preview, keywords, kind).
The old path is kept only as provenance in `paths`.  Search is by content, not by folder.

Store:  engine_state/estate_store/objects/<sha[:2]>/<sha>
Index:  engine_state/estate_index.jsonl  {sha256,size,kind,title,preview,paths[],first_seen}
CLI: index --root <dir> [--root ...]   |   search --query <text>   |   stats
"""
import argparse, hashlib, json, os, re, shutil, sys, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
STORE = ROOT / "engine_state" / "estate_store" / "objects"
INDEX = ROOT / "engine_state" / "estate_index.jsonl"
SKIP = {".git", "node_modules", "__pycache__", ".pytest_cache", "engine_state", ".mypy_cache", ".venv", "venv"}
TEXT_EXT = {".md", ".txt", ".json", ".jsonl", ".py", ".ps1", ".cmd", ".sh", ".yml", ".yaml", ".csv", ".html", ".toml", ".ini"}
MAX_BYTES = 2 * 1024 * 1024
BINARY_SKIP = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".mp4", ".mov", ".mp3", ".wav", ".zip", ".tar", ".gz", ".7z", ".rar", ".pdf", ".db", ".sqlite", ".sqlite3", ".exe", ".dll", ".so", ".dylib", ".bin", ".onnx", ".pt", ".pth", ".safetensors", ".whl", ".tgz", ".iso", ".img"}

def sha256_file(p, chunk=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b: break
            h.update(b)
    return h.hexdigest()

def _load_index():
    rows = {}
    if INDEX.is_file():
        for l in INDEX.read_text(encoding="utf-8", errors="replace").splitlines():
            if not l.strip(): continue
            try:
                r = json.loads(l); rows[r["sha256"]] = r
            except Exception: continue
    return rows

def _save_index(rows):
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    tmp = INDEX.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows.values(): f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(tmp, INDEX)

def _title_preview(p):
    if p.suffix.lower() not in TEXT_EXT: return ("", "", "binary")
    try: t = p.read_text(encoding="utf-8", errors="replace")[:8000]
    except Exception: return ("", "", "unreadable")
    title = ""
    for line in t.splitlines():
        s = line.strip()
        if s.startswith("#"): title = s.lstrip("#").strip()[:160]; break
        if s and not title: title = s[:160]
    preview = re.sub(r"\s+", " ", t)[:400]
    return (title, preview, "text")

def index_roots(roots, rows=None, max_bytes=MAX_BYTES, checkpoint_every=200):
    rows = rows if rows is not None else _load_index()
    st = {"walked": 0, "new_objects": 0, "dupes": 0, "skipped_big": 0, "skipped_binary": 0, "bytes_new": 0, "roots": []}
    since_ck = 0
    for root in roots:
        rp = Path(root).resolve()
        if not rp.is_dir(): continue
        st["roots"].append(str(rp))
        for dp, dn, fn in os.walk(rp):
            dn[:] = [d for d in dn if d not in SKIP]
            for f in fn:
                p = Path(dp) / f
                try: sz = p.stat().st_size
                except OSError: continue
                if p.suffix.lower() in BINARY_SKIP: st["skipped_binary"] += 1; continue
                if sz > max_bytes: st["skipped_big"] += 1; continue
                try: h = sha256_file(p)
                except OSError: continue
                st["walked"] += 1
                key = str(p)
                if h in rows:
                    st["dupes"] += 1
                    if key not in rows[h]["paths"]: rows[h]["paths"].append(key)
                    continue
                dst = STORE / h[:2] / h
                if not dst.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(p, dst)
                title, preview, kind = _title_preview(p)
                rows[h] = {"sha256": h, "size": sz, "kind": kind, "title": title, "preview": preview, "paths": [key],
                           "first_seen": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                st["new_objects"] += 1; st["bytes_new"] += sz; since_ck += 1
                if since_ck >= checkpoint_every:
                    _save_index(rows); since_ck = 0
    _save_index(rows)
    st["index_rows"] = len(rows)
    return st

def search(query, limit=20):
    q = [x.lower() for x in str(query).split() if x.strip()]
    rows = _load_index(); hits = []
    for r in rows.values():
        blob = (r.get("title","") + " " + r.get("preview","") + " " + " ".join(r.get("paths", []))).lower()
        score = sum(1 for w in q if w in blob)
        if q and score == len(q): hits.append((score, r))
    hits.sort(key=lambda x: (-x[0], x[1]["title"].lower()))
    return [{"sha256": r["sha256"][:16], "title": r["title"][:90] or "(untitled)", "kind": r["kind"], "size": r["size"], "path": r["paths"][0] if r["paths"] else ""} for _, r in hits[:limit]]

def stats():
    rows = _load_index(); dup = sum(max(0, len(r.get("paths", [])) - 1) for r in rows.values())
    return {"objects": len(rows), "duplicate_copies_merged": dup, "paths_total": sum(len(r.get("paths", [])) for r in rows.values()),
            "bytes_dedup": sum(r.get("size", 0) for r in rows.values()), "store": str(STORE)}

def _acquire_lock():
    lk = INDEX.with_suffix(".lock")
    try:
        fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, str(os.getpid()).encode()); os.close(fd); return lk
    except FileExistsError:
        return None

def main(argv=None):
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("index"); a.add_argument("--root", action="append", required=True); a.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    b = sub.add_parser("search"); b.add_argument("--query", required=True); b.add_argument("--limit", type=int, default=20)
    sub.add_parser("stats")
    n = ap.parse_args(argv)
    if n.cmd == "index":
        lk = _acquire_lock()
        if lk is None: print(json.dumps({"busy": True, "reason": "index_lock_held"})); return 3
        try: print(json.dumps(index_roots(n.root, max_bytes=n.max_bytes), ensure_ascii=False)); return 0
        finally:
            try: lk.unlink()
            except OSError: pass
    if n.cmd == "search": print(json.dumps(search(n.query, n.limit), ensure_ascii=False)); return 0
    print(json.dumps(stats(), ensure_ascii=False)); return 0

if __name__ == "__main__":
    raise SystemExit(main())
