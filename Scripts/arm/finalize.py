"""R331 finalize — post-dedupe closure chain, deterministic, no inference.

Runs once (marker engine_state/.finalized_r325) when the dedupe queue is empty:
  1. merge EstateLibrary_F/_R/_C partials into EstateLibrary by sha (merge_partials.py)
  2. Pi 5 mirror sync + sha256 manifest verify (pi_mirror.sh via WSL)
  3. recomposition suite + steward (closure gate) + regenerate Knowledge/NOW.md

Every step appends a JSON line to engine_state/finalize.jsonl; a failing step is logged and
the chain continues (nothing is hidden). --force reruns.
"""
from __future__ import annotations

import json, os, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "engine_state"
LOG = STATE / "finalize.jsonl"
MARKER = STATE / ".finalized_r325"
PY = sys.executable


def _stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log(step, rc, sec, tail=""):
    row = {"ts": _stamp(), "step": step, "rc": rc, "sec": round(sec, 1), "tail": tail[-600:]}
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    print(json.dumps(row), flush=True)


def _run(step, cmd, idle_timeout=5400):
    # progress-aware: each step may run as long as it keeps emitting output
    from Core.stream_run import run_stream
    t0 = time.time()
    try:
        p = run_stream(cmd, cwd=str(ROOT), text=True, idle_timeout=idle_timeout)
        out = (p.stdout or "") + (p.stderr or "")
        _log(step, p.returncode, time.time() - t0, out.strip())
        return p.returncode, out
    except Exception as exc:
        _log(step, -1, time.time() - t0, repr(exc))
        return -1, str(exc)


def main(argv=None) -> int:
    force = "--force" in (argv or sys.argv[1:])
    if MARKER.exists() and not force:
        print("already finalized", flush=True)
        return 0
    steps = [
        ("merge_partials", [PY, "-B", "Scripts/arm/merge_partials.py"], 3600),
        ("pi_mirror_sync", ["wsl", "bash", "/mnt/c/Users/iamhu/FabricaUltima/Scripts/arm/pi_mirror.sh"], 3600),
        ("pi_mirror_verify", ["wsl", "bash", "/mnt/c/Users/iamhu/FabricaUltima/Scripts/arm/pi_mirror.sh", "--verify"], 3600),
        ("suite", [PY, "-B", "-m", "Core.recomposition", "suite", "--action", "run"], 3600),
        ("steward", [PY, "-B", "-m", "Core.recomposition", "steward", "--action", "run"], 1800),
        ("now", [PY, "-B", "-m", "Core.continuation"], 600),
    ]
    results = {}
    for step, cmd, tmo in steps:
        rc, _ = _run(step, cmd, tmo)
        results[step] = rc
    MARKER.write_text(json.dumps({"ts": _stamp(), "results": results}), encoding="utf-8")
    print(json.dumps({"finalized": True, "results": results}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
