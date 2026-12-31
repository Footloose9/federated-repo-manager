"""R324 — Estate Library: the simple filing system. No hashing, no index, no store.

One rule: copy every document into ONE readable tree named by WHEN (date) and WHAT (the document's
own title/first line), never by the old folder chain.

  EstateLibrary/<YYYY>/<YYYY-MM>/<title-slug>[-N].<ext>
  EstateLibrary/_mapping.csv   old path -> new path (provenance only)

Deterministic: date = filename YYYYMMDD / YYYY-MM-DD if present, else the file's mtime; title = first
markdown heading or first real line, else the filename stem; slug = lowercase ascii words.  Same input
-> same tree.  Old roots are never modified (copy only).
CLI: python -B Scripts/arm/estate_library.py --root <dir> [--root ...] [--dry]
"""
import argparse, csv, datetime, os, re, shutil, unicodedata
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
LIB = ROOT / "EstateLibrary"
SKIP = {".git", "node_modules", "__pycache__", ".pytest_cache", "engine_state", "EstateLibrary"}
BIN = {".png",".jpg",".jpeg",".gif",".webp",".ico",".mp4",".mov",".mp3",".wav",".zip",".tar",".gz",".7z",".rar",".pdf",".exe",".dll",".so",".bin",".onnx",".pt",".pth",".whl",".iso",".img",".db",".sqlite",".pyd",".pyc",".pdb",".lib",".a",".o"}
TEXT = {".md", ".txt", ".json", ".jsonl", ".py", ".ps1", ".cmd", ".sh", ".yml", ".yaml", ".csv", ".html", ".toml", ".ini"}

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

def organise(roots, dry=False, lib=LIB):
    lib.mkdir(parents=True, exist_ok=True); mp = lib / "_mapping.csv"
    new_map = not mp.exists(); n = 0; rows = []; skipped = []
    with mp.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        if new_map: w.writerow(["old_path", "new_path"])
        for root in roots:
            rp = Path(root).resolve()
            if not rp.is_dir(): continue
            for dp, dn, fn in os.walk(rp, onerror=lambda e: None):
                dn[:] = [d for d in dn if d not in SKIP]
                for f in fn:
                    p = Path(dp) / f
                    if p.suffix.lower() in BIN: continue
                    try:
                        d = date_of(p); folder = lib / f"{d.year:04d}" / f"{d.year:04d}-{d.month:02d}"
                        base = slug(title_of(p)); ext = p.suffix.lower()
                        dst = folder / (base + ext); i2 = 2
                        while dst.exists():
                            try: same = (dst.stat().st_size == p.stat().st_size and dst.read_bytes()[:64] == p.read_bytes()[:64])
                            except OSError: same = False
                            if same: break
                            dst = folder / f"{base}-{i2}{ext}"; i2 += 1
                        if dry: rows.append((str(p), str(dst))); n += 1; continue
                        folder.mkdir(parents=True, exist_ok=True)
                        if not dst.exists(): shutil.copy2(p, dst)
                    except (PermissionError, OSError, FileNotFoundError):
                        skipped.append(str(p)); continue
                    w.writerow([str(p), str(dst)]); n += 1
    return {"copied": n, "skipped_unreadable": len(skipped), "library": str(lib), "years": sorted(d.name for d in lib.iterdir() if d.is_dir())[:10] if lib.is_dir() else []}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--root", action="append", required=True); ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(); import json; print(json.dumps(organise(a.root, dry=a.dry)))
