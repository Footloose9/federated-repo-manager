"""R325 v3 — Estate Library with de-duplication. ONE canonical copy per unique content; duplicates
(same sha256) are DELETED at the source (owner-authorized) and logged, freeing space.

  EstateLibrary/<YYYY>/<YYYY-MM>/<title-slug>.<ext>   one file per unique content (copied once)
  EstateLibrary/_content.csv      sha256, canonical_path, size, title
  EstateLibrary/_provenance.csv   sha256, old_path, old_name    (one row per old location)
  EstateLibrary/_deleted.csv      sha256, deleted_path, kept_path, bytes, ts  (every duplicate deletion)
  EstateLibrary/_skipped.csv      old_path, error             (unreadable/locked files, never fatal)

Rules: copy never move; unique originals are never deleted; duplicate (byte-identical) copies are
deleted and logged; same name different content -> "-2", "-3"; docs/text only (no binaries/large
data dumps); every per-file action guarded. Deterministic.
CLI: python -B Scripts/arm/estate_library.py --root <dir> [--root ...] [--lib <dir>]
"""
import argparse, csv, datetime, hashlib, json, os, re, shutil, time, unicodedata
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

def organise(roots, lib=LIB):
    lib = Path(lib); lib.mkdir(parents=True, exist_ok=True)
    cp, pv, sk = lib / "_content.csv", lib / "_provenance.csv", lib / "_skipped.csv"
    content = {}
    crows = _rows(cp)
    for r in crows[1:] if crows else []:
        if len(r) >= 4: content[r[0]] = {"path": r[1], "size": int(r[2] or 0), "title": r[3]}
    if not cp.is_file():
        _seed(lib, content)
    dl = lib / "_deleted.csv"
    st = {"copied": 0, "deleted_dupes": 0, "freed_bytes": 0, "skipped_unreadable": 0, "skipped_bin_ext": 0}
    cnew = not cp.exists() or cp.stat().st_size == 0; pnew = not pv.exists() or pv.stat().st_size == 0
    with cp.open("a", encoding="utf-8", newline="") as cf, pv.open("a", encoding="utf-8", newline="") as pf, sk.open("a", encoding="utf-8", newline="") as sf, dl.open("a", encoding="utf-8", newline="") as df:
        cw, pw, sw, dw = csv.writer(cf), csv.writer(pf), csv.writer(sf), csv.writer(df)
        if cnew: cw.writerow(["sha256", "canonical_path", "size", "title"])
        if pnew: pw.writerow(["sha256", "old_path", "old_name"])
        if sk.stat().st_size == 0: sw.writerow(["old_path", "error"])
        if dl.stat().st_size == 0: dw.writerow(["sha256", "deleted_path", "kept_path", "bytes", "ts"])
        if not cp.is_file() or cnew:
            for h, v in content.items(): cw.writerow([h, v["path"], v["size"], v["title"]])
        for root in roots:
            rp = Path(root).resolve()
            if not rp.is_dir(): continue
            for dp, dn, fn in os.walk(rp, onerror=lambda e: None):
                dn[:] = [d for d in dn if d not in SKIP]
                for f in fn:
                    p = Path(dp) / f
                    ext = p.suffix.lower()
                    try:
                        sz0 = p.stat().st_size
                    except (PermissionError, OSError, FileNotFoundError) as exc:
                        st["skipped_unreadable"] += 1; sw.writerow([str(p), type(exc).__name__ + ":" + str(getattr(exc, "winerror", "") or "")]); continue
                    if ext in BIN or sz0 > MAX_DOC or (ext not in TEXT and not (ext == "" and f.lower() in NOEXT_OK)):
                        st["skipped_bin_ext"] += 1; continue
                    try:
                        h = sha_of(p); sz = sz0
                    except (PermissionError, OSError, FileNotFoundError) as exc:
                        st["skipped_unreadable"] += 1; sw.writerow([str(p), type(exc).__name__ + ":" + str(getattr(exc, "winerror", "") or "")]); continue
                    if h in content:
                        kept = content[h]["path"]
                        pw.writerow([h, str(p), p.name])
                        try:
                            if os.path.abspath(kept) != os.path.abspath(str(p)) and os.path.exists(kept):
                                # duplicate of the kept copy: delete it (owner-authorized), keep the log row
                                p.unlink()
                                st["deleted_dupes"] += 1; st["freed_bytes"] += sz
                                dw.writerow([h, str(p), kept, sz, int(time.time())])
                        except (PermissionError, OSError) as exc:
                            st["skipped_unreadable"] += 1; sw.writerow([str(p), "del:" + type(exc).__name__])
                        continue
                    try:
                        d = date_of(p); folder = lib / f"{d.year:04d}" / f"{d.year:04d}-{d.month:02d}"
                        base = slug(title_of(p)); ext = p.suffix.lower(); dst = folder / (base + ext); i = 2
                        while dst.exists():
                            try: same = (dst.stat().st_size == sz and sha_of(dst) == h)
                            except OSError: same = False
                            if same: break
                            dst = folder / f"{base}-{i}{ext}"; i += 1
                        folder.mkdir(parents=True, exist_ok=True)
                        if not dst.exists(): shutil.copy2(p, dst)
                    except (PermissionError, OSError, FileNotFoundError) as exc:
                        st["skipped_unreadable"] += 1; sw.writerow([str(p), type(exc).__name__]); continue
                    content[h] = {"path": str(dst), "size": sz, "title": title_of(p)}
                    cw.writerow([h, str(dst), sz, content[h]["title"]]); pw.writerow([h, str(p), p.name]); st["copied"] += 1
    st.update({"content_rows": len(content), "library": str(lib)})
    return st

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--root", action="append", required=True); ap.add_argument("--lib", default=str(LIB))
    a = ap.parse_args(); print(json.dumps(organise(a.root, lib=a.lib)))
