"""R325 merge_partials — fold EstateLibrary_F/_R/_C (killed-run partials) into EstateLibrary by sha256.
  - sha already in main library: partial copy is a duplicate -> provenance row appended (no re-copy),
    partial duplicate file removed, deletion logged in EstateLibrary/_merge_log.csv
  - sha not in main: the partial's canonical file is MOVED into the main library's YYYY/YYYY-MM
    folder (collision -> -2, -3 ...), added to _content.csv; provenance rows copied over
  - all provenance rows from a partial are appended to main _provenance.csv (deduped by sha+old_path)
Run only when no chunk_worker is active.
"""
import csv, json, os, shutil, sys, time
from pathlib import Path

ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
LIB = ROOT / "EstateLibrary"
PARTS = [ROOT / "EstateLibrary_F", ROOT / "EstateLibrary_R", ROOT / "EstateLibrary_C"]


def rows(p):
    if not p.is_file():
        return []
    with p.open(encoding="utf-8", errors="replace", newline="") as fh:
        return list(csv.reader(fh))


def main():
    cp, pv = LIB / "_content.csv", LIB / "_provenance.csv"
    content = {}
    for r in rows(cp)[1:]:
        if len(r) >= 4:
            content[r[0]] = r[1]
    prov_seen = set()
    for r in rows(pv)[1:]:
        if len(r) >= 2:
            prov_seen.add((r[0], r[1]))
    stats = {}
    with cp.open("a", encoding="utf-8", newline="") as cf, pv.open("a", encoding="utf-8", newline="") as pf:
        cw, pw = csv.writer(cf), csv.writer(pf)
        ml = LIB / "_merge_log.csv"
        newml = not ml.exists() or ml.stat().st_size == 0
        with ml.open("a", encoding="utf-8", newline="") as mf:
            mw = csv.writer(mf)
            if newml:
                mw.writerow(["action", "sha256", "path", "detail", "bytes", "ts"])
            for P in PARTS:
                if not P.is_dir():
                    continue
                st = {"part": P.name, "moved": 0, "dupes_removed": 0, "prov_added": 0,
                      "freed_bytes": 0, "skipped": 0}
                pc = rows(P / "_content.csv")[1:]
                for r in pc:
                    if len(r) < 4:
                        continue
                    sha, path, size, title = r[0], r[1], int(r[2] or 0), r[3]
                    p = Path(path)
                    try:
                        exists = p.is_file()
                        sz = p.stat().st_size if exists else 0
                    except OSError:
                        exists, sz = False, 0
                    if sha in content:
                        # duplicate of main canonical: provenance only, remove partial copy if still there
                        if exists:
                            try:
                                p.unlink()
                                st["dupes_removed"] += 1
                                st["freed_bytes"] += sz
                                mw.writerow(["dupe_removed", sha, str(p), content[sha], sz, int(time.time())])
                            except OSError:
                                st["skipped"] += 1
                        continue
                    if not exists:
                        st["skipped"] += 1
                        continue
                    # unique: move partial canonical file into main library tree
                    rel = p.relative_to(P) if str(p).startswith(str(P)) else None
                    dst = LIB / rel if rel else None
                    if dst is None:
                        st["skipped"] += 1
                        continue
                    i = 2
                    base_dst = dst
                    while dst.exists():
                        dst = base_dst.with_name(f"{base_dst.stem}-{i}{base_dst.suffix}")
                        i += 1
                    try:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(p), str(dst))
                    except OSError:
                        st["skipped"] += 1
                        continue
                    content[sha] = str(dst)
                    cw.writerow([sha, str(dst), sz or size, title])
                    st["moved"] += 1
                    mw.writerow(["moved", sha, str(dst), str(p), sz, int(time.time())])
                # provenance rows
                for r in rows(P / "_provenance.csv")[1:]:
                    if len(r) < 3:
                        continue
                    key = (r[0], r[1])
                    if key in prov_seen or r[0] not in content:
                        continue
                    prov_seen.add(key)
                    pw.writerow([r[0], r[1], r[2]])
                    st["prov_added"] += 1
                cf.flush(); pf.flush(); mf.flush()
                stats[P.name] = st
                print(json.dumps(st), flush=True)
    print(json.dumps({"merged": stats, "main_content_rows": len(content)}), flush=True)


if __name__ == "__main__":
    main()
