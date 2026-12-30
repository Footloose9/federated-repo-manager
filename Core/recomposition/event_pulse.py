"""FuEventPulse - drive the deterministic protocol cycle on estate changes.

The engine self-drive (Core.self_drive --watch) already reacts to estate
changes with its own assimilation cycles. This daemon covers the layer that
is otherwise on a fixed floor: the deterministic protocol verification and
repair (pending ledger pieces, steward, anchor, trace-gap).

Design constraints inherited from the protocol:
  * the suite is never started here - an unattended 4-minute run can be
    invalidated by concurrent edits and is the owner's deliberate gate;
  * the 30-minute cycle_check tick remains the heartbeat floor for missed
    events and quiet states, and both share one writer lock;
  * a clean cycle prints nothing and writes only the protocol's own outputs,
    so the log stays quiet and the ledger is not churned.

Polling (default 10 s) rather than an OS watcher thread: the verification
layer must not depend on a watcher thread staying alive, and a 10 s reaction
is well inside the protocol's need to know about a change. Stdout is silent
unless --verbose is given or a cycle produced output.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_DEFAULT = Path(__file__).resolve().parents[2]
LOG_DEFAULT = Path(r"C:/Users/iamhu/AppData/Local/FabricaUltima/event_pulse.jsonl")
PID_DEFAULT = Path(r"C:/Users/iamhu/AppData/Local/FabricaUltima/event_pulse.pid")
CYCLE_CHECK = "Core/recomposition/cycle_check.py"

# Source roots only. engine_state/, the ledger and the anchors are outputs;
# watching them would make the cycle react to its own writes.
ROOTS_DEFAULT = ["Core", "Faculties", "Tests", "Knowledge", "Scripts"]

IGNORED_PARTS = {"__pycache__", ".git", "engine_state", "_retired_mirrors"}
IGNORED_SUFFIXES = {".pyc", ".log", ".jsonl", ".tmp", ".swp"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_root(root: str | Path) -> Path:
    resolved = Path(root).resolve()
    expected = REPO_DEFAULT.resolve()
    if resolved != expected:
        raise ValueError(f"--root must resolve to the installed repository: {expected}")
    return resolved


def _ignored(path: Path) -> bool:
    if any(p in IGNORED_PARTS for p in path.parts):
        return True
    return path.suffix.lower() in IGNORED_SUFFIXES


def _snapshot(root: Path) -> dict:
    """relpath -> (mtime_ns, size) for every watched source file."""
    snap: dict[str, tuple[int, int]] = {}
    for rel in ROOTS_DEFAULT:
        base = root / rel
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in IGNORED_PARTS]
            for name in filenames:
                p = Path(dirpath) / name
                if _ignored(p):
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                snap[str(p.relative_to(root))] = (st.st_mtime_ns, st.st_size)
    return snap


class _Singleton:
    """Single-instance guard; a stale pid file is taken over."""

    def __init__(self, path: Path):
        self.path = path
        self.fh = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(5):
            try:
                self.fh = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fh, f"{os.getpid()}\n".encode())
                return True
            except FileExistsError:
                try:
                    pid = int(self.path.read_text(encoding="utf-8").strip() or 0)
                except ValueError:
                    pid = 0
                if _pid_alive(pid):
                    return False
                try:
                    self.path.unlink()
                except OSError:
                    pass
        return False

    def release(self) -> None:
        if self.fh is not None:
            try:
                os.close(self.fh)
            except OSError:
                pass
            self.fh = None
        try:
            self.path.unlink()
        except OSError:
            pass


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil  # noqa: PLC0415
    except ImportError:
        # Windows raises OSError WinError 87 for a live pid, so os.kill(pid, 0)
        # cannot separate "gone" from "unsupported": assume the holder is alive
        # rather than deleting a guard that may still be live.
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        return True
    return psutil.pid_exists(pid)


def _append_log(path: Path, entry: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    except OSError:
        pass


CYCLE_LOG_DEFAULT = Path(r"C:/Users/iamhu/AppData/Local/FabricaUltima/cycle_check.jsonl")


def _run_cycle(root: Path) -> tuple[bool, str]:
    """Run the protocol cycle; return (ok, note). A lock skip is not clean."""
    proc = subprocess.run(
        [sys.executable, "-B", str(root / CYCLE_CHECK), "--root", str(root)],
        cwd=str(root), capture_output=True, text=True, timeout=600,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    try:
        last = json.loads(CYCLE_LOG_DEFAULT.read_text(encoding="utf-8").splitlines()[-1])
        if last.get("lock_busy"):
            return False, "lock busy: another cycle holds the writer"
    except (OSError, ValueError, IndexError):
        pass
    return proc.returncode == 0, out.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(REPO_DEFAULT))
    ap.add_argument("--log", default=str(LOG_DEFAULT))
    ap.add_argument("--pid-file", default=str(PID_DEFAULT))
    ap.add_argument("--poll", type=float, default=10.0,
                    help="seconds between snapshots")
    ap.add_argument("--debounce", type=float, default=20.0,
                    help="quiet seconds before a pulse runs")
    ap.add_argument("--min-interval", type=float, default=60.0,
                    help="minimum seconds between pulses")
    ap.add_argument("--heartbeat", type=float, default=3600.0,
                    help="seconds between heartbeat cycles with no change")
    ap.add_argument("--once", action="store_true", help="run one cycle and exit")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    try:
        root = _resolve_root(args.root)
    except ValueError as exc:
        ap.error(str(exc))
    log_path = Path(args.log)
    singleton = _Singleton(Path(args.pid_file))
    if not singleton.acquire():
        print("event_pulse: another instance is running; exiting", file=sys.stderr)
        return 0

    stop = False

    def _stop(*_args) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    last_run = 0.0
    last_pulse = 0.0
    last_event = 0.0
    pending: list[str] = []
    snapshot = _snapshot(root)
    if args.verbose:
        print(f"[event_pulse] polling {ROOTS_DEFAULT} under {root} "
              f"({len(snapshot)} files, every {args.poll:g}s)", flush=True)

    def _cycle(trigger: str, paths: list[str]) -> None:
        nonlocal last_run, last_pulse
        t0 = time.monotonic()
        ok, out = _run_cycle(root)
        last_run = time.monotonic()
        if trigger == "pulse":
            last_pulse = last_run
        _append_log(log_path, {
            "ts": _now(), "trigger": trigger, "ok": ok,
            "paths": len(paths), "sample": paths[:5],
            "seconds": round(last_run - t0, 2), "output": out[:4000],
        })
        if args.verbose or out:
            print(f"[{_now()}] {trigger} ok={ok} paths={len(paths)} "
                  f"seconds={last_run - t0:.1f} :: {out[:300]}", flush=True)

    if args.once:
        _cycle("once", [])
        singleton.release()
        return 0

    while not stop:
        now = time.monotonic()
        current = _snapshot(root)
        changed = [p for p, v in current.items() if snapshot.get(p) != v]
        if changed:
            pending = changed
            last_event = now
        snapshot = current
        due = bool(pending) and (now - last_event) >= args.debounce \
            and (now - last_pulse) >= args.min_interval
        if due:
            paths, pending = pending, []
            _cycle("pulse", paths)
        elif (now - last_run) >= args.heartbeat:
            _cycle("heartbeat", [])
        else:
            time.sleep(args.poll)

    singleton.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())