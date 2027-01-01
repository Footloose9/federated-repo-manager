"""Git spill guard — remove orphaned git temp packs left by interrupted mirror fetches.

Deterministic, no inference. Safe by construction:
  * only files named ``tmp_pack*`` / ``tmp_idx*`` directly inside ``objects/pack``
    of a bare mirror (never a real pack, never anything else);
  * only when no ``git`` process is running (if that cannot be checked, skip);
  * only when the file has been idle for ``min_age_s`` seconds (default 1800), so
    an in-flight fetch is never touched;
  * the ReadOnly attribute is cleared before unlink;
  * every deletion is appended to ``engine_state/git_spill_guard.jsonl``.

Sweeps the mirror root recorded in ``engine_state/github_mirrors.json`` plus any
known mirror roots that exist on disk.

    python -B Scripts/arm/git_spill_guard.py [--min-age 1800] [--dry]
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "engine_state"
LOG = STATE / "git_spill_guard.jsonl"
KNOWN_ROOTS = [
    Path("F:/GitHub_Estate"),
    Path("R:/GitHub_Estate"),
    Path("R:/GitHub_Estate_full"),
    Path("R:/GitHub_Estate_main"),
    Path("R:/GitHub_Estate_partial"),
]


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def roots() -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    cand = list(KNOWN_ROOTS)
    try:
        m = json.loads((STATE / "github_mirrors.json").read_text(encoding="utf-8"))
        mr = (m or {}).get("mirror_root")
        if mr:
            cand.insert(0, Path(mr))
    except Exception:
        pass
    for p in cand:
        try:
            key = str(p.resolve()).lower()
        except Exception:
            key = str(p).lower()
        if key in seen or not p.is_dir():
            continue
        seen.add(key)
        out.append(p)
    return out


def git_running() -> bool:
    """True if a git process is alive, or if liveness cannot be established."""
    try:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq git.exe", "/NH"],
                                 capture_output=True, text=True, timeout=30)
            return "git.exe" in (out.stdout or "").lower()
        r = subprocess.run(["pgrep", "-x", "git"], capture_output=True, text=True, timeout=30)
        return r.returncode == 0
    except Exception:
        return True


def sweep(min_age_s: int = 1800, dry: bool = False) -> dict:
    if git_running():
        return {"ok": True, "skipped": "git_running", "deleted": 0, "freed_bytes": 0, "files": []}
    now = time.time()
    deleted = []
    freed = 0
    for root in roots():
        for dp, dn, fn in os.walk(root, onerror=lambda e: None):
            if os.path.basename(dp).lower() != "pack":
                continue
            if os.path.basename(os.path.dirname(dp)).lower() != "objects":
                continue
            for f in fn:
                if not f.startswith(("tmp_pack", "tmp_idx")):
                    continue
                p = os.path.join(dp, f)
                try:
                    st = os.stat(p)
                    if now - st.st_mtime < min_age_s:
                        continue
                    size = st.st_size
                    if dry:
                        deleted.append({"path": p, "bytes": size})
                        freed += size
                        continue
                    os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
                    os.remove(p)
                    deleted.append({"path": p, "bytes": size})
                    freed += size
                except OSError as exc:
                    deleted.append({"path": p, "error": str(exc)[:160]})
    row = {"ts": _stamp(), "deleted": sum(1 for d in deleted if "bytes" in d and "error" not in d),
           "freed_bytes": freed, "dry": dry, "files": deleted}
    if deleted or not dry:
        try:
            with LOG.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
        except OSError:
            pass
    return {"ok": True, "deleted": row["deleted"], "freed_bytes": freed,
            "files": deleted, "dry": dry}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-age", type=int, default=1800)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    res = sweep(a.min_age, a.dry)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
