"""Recorded test-suite runs, so the fast benchmark can tell a fresh green run from a stale note.

The god-mode benchmark is read-only and fast; it must never launch the suite itself.
This module runs the suite (``run``) and writes a small stamp file; ``status`` reads
the stamp and checks that no source/test file has changed since the run finished.

No authority effect: runs tests only, writes one JSON stamp under engine_state/.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from Core.stream_run import child_cpu_seconds

REPO = Path(__file__).resolve().parents[2]
STAMP_NAME = "test_run.json"
LOCK_NAME = "suite_run.lock"
WATCHED = ("Core", "Faculties", "Tests")


def _stamp_path(repo=None):
    base = Path(repo) if repo else REPO
    return base / "engine_state" / STAMP_NAME


def _lock_path(repo=None):
    base = Path(repo) if repo else REPO
    return base / "engine_state" / LOCK_NAME


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil  # noqa: PLC0415
        return psutil.pid_exists(pid)
    except ImportError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        # Windows raises OSError for a live pid: assume alive rather than stealing the lock.
        return True
    return True


def running(repo=None):
    """Pid of the suite run that currently holds the single-flight lock, else None.

    Two stewards (or a steward and a scheduled task) both see a stale stamp and both
    launch `pytest Tests`; the concurrent runs then take far longer than one and keep the
    stamp stale. The lock file holds the runner's pid; a dead holder is cleared.
    """
    lp = _lock_path(repo)
    try:
        pid = int(lp.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return None
    if pid and _pid_alive(pid):
        return pid
    try:
        lp.unlink()
    except OSError:
        pass
    return None


_HEARTBEATS: dict = {}


def _take_lease(lp: Path) -> bool:
    """Lease the suite scope in the coordination ledger (S1).  True = leased or ledger
    unavailable (degrade to pid gate); False = live lease holder exists."""
    try:
        from Core.coordination import driver_leases
        res = driver_leases.acquire(lp.parent, scope_id=lp.name, holder_role="suite_run",
                                    ttl_s=1800.0)
    except Exception:
        return True
    if res.get("status") in ("CONFLICT", "READ_RECONCILE_ONLY"):
        return False
    if res.get("status") == "ACTIVE" and res.get("lease_id"):
        try:
            _HEARTBEATS[str(lp)] = driver_leases.start_heartbeat(
                lp.parent, res["lease_id"], f"pid:{os.getpid()}", ttl_s=1800.0)
        except Exception:
            pass
    return True


def _acquire_lock(repo, wait_s: float = 0.0) -> bool:
    lp = _lock_path(repo)
    deadline = time.time() + max(0.0, wait_s)
    while True:
        try:
            fd = os.open(lp, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}\n".encode())
            os.close(fd)
            if _take_lease(lp):
                return True
            try:
                lp.unlink()  # lease holder owns the scope: give the pid file back
            except OSError:
                pass
            if time.time() >= deadline:
                return False
            time.sleep(0.5)
        except FileExistsError:
            if running(repo) is None:
                continue
            if time.time() >= deadline:
                return False
            time.sleep(0.5)


def _release_lock(repo) -> None:
    lp = _lock_path(repo)
    hb = _HEARTBEATS.pop(str(lp), None)
    if hb is not None:
        try:
            hb.stop()
        except Exception:
            pass
    try:
        from Core.coordination import driver_leases
        driver_leases.release_by_scope(lp.parent, scope_id=lp.name, holder_role="suite_run")
    except Exception:
        pass
    try:
        if lp.is_file() and lp.read_text(encoding="utf-8").strip() == str(os.getpid()):
            lp.unlink()
    except OSError:
        pass


def _newest_source_mtime(repo: Path) -> float:
    newest = 0.0
    for top in WATCHED:
        d = repo / top
        if not d.is_dir():
            continue
        for p in d.rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            try:
                m = p.stat().st_mtime
            except OSError:
                continue
            if m > newest:
                newest = m
    return newest


def run(repo=None, pattern: str = "test_*.py", idle_timeout: int = 1200, wait_s: float = 0.0) -> dict:
    """Run the suite under a single-flight lock; a busy lock skips instead of racing.

    ``timeout`` is now an IDLE timeout (seconds with no output from pytest), not a
    total wall-clock cap: a large suite under load may take as long as it needs while
    tests keep completing, and only a stalled runner (no byte for ``timeout`` s) is
    killed and recorded as a failed run.
    """
    repo = Path(repo) if repo else REPO
    if not _acquire_lock(repo, wait_s=wait_s):
        try:
            prev = json.loads(_stamp_path(repo).read_text(encoding="utf-8"))
        except Exception:
            prev = {}
        return {"kind": "test_run", "skipped": True, "stage": "lock_busy", "ok": True,
                "tests": prev.get("tests"), "ts": prev.get("ts"),
                "note": "another suite run is in progress; deferred to it"}
    try:
        return _run_body(repo, pattern=pattern, idle_timeout=idle_timeout)
    finally:
        _release_lock(repo)


def _invoke_pytest(command, repo: Path, env: dict, idle_timeout: float = 1200.0):
    """Run pytest streaming; kill only when no output arrives for ``idle_timeout`` s.

    Returns (returncode, combined_output). A stall returns returncode -9999 and the
    output so far plus a marker line (recorded as a failed run, never hidden).
    """
    proc = subprocess.Popen(
        command, cwd=str(repo), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    chunks: list = []
    last = [time.monotonic()]
    # live progress file: the last line names the test currently running, so a
    # hang can be attributed after the fact even though the suite is a child.
    try:
        prog = (REPO / "engine_state" / "suite_progress.log").open("w", encoding="utf-8", errors="replace")
    except OSError:
        prog = None

    def _drain():
        try:
            while True:
                b = proc.stdout.read1(1 << 20)
                if not b:
                    break
                chunks.append(b)
                last[0] = time.monotonic()
                if prog is not None:
                    try:
                        prog.write(b.decode("utf-8", "replace"))
                        prog.flush()
                    except OSError:
                        pass
        except Exception:
            pass
        finally:
            try:
                proc.stdout.close()
            except Exception:
                pass

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    stalled = False
    last_cpu = [None]
    while proc.poll() is None:
        # a quiet pytest that is computing (CPU advancing) is working, not stalled
        cpu = child_cpu_seconds(proc.pid)
        if cpu is not None and (last_cpu[0] is None or cpu > last_cpu[0] + 0.01):
            last_cpu[0] = cpu
            last[0] = time.monotonic()
        if time.monotonic() - last[0] > idle_timeout:
            stalled = True
            proc.kill()
            proc.wait()
            break
        time.sleep(0.5)
    t.join(timeout=60)
    if prog is not None:
        try:
            prog.close()
        except OSError:
            pass
    rc = proc.wait()
    out = b"".join(chunks).decode("utf-8", "replace")
    if stalled:
        out += f"\n[suite] stalled: no pytest output for {idle_timeout:.0f}s; runner killed\n"
        rc = -9999
    return rc, out


def _run_body(repo=None, pattern: str = "test_*.py", idle_timeout: int = 1200) -> dict:
    repo = Path(repo) if repo else REPO
    started = time.time()
    # Several tests print unicode glyphs (e.g. the check mark in
    # test_mathematics) to stdout. A suite launched from a cp1252 console or
    # scheduled task has no UTF-8 mode and fails with UnicodeEncodeError
    # before any verdict; the outcome must not depend on who launched it.
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    command = [sys.executable, "-B", "-m", "pytest", "Tests", "-v"]
    if pattern != "test_*.py":
        command.extend(["-o", f"python_files={pattern}"])
    rc, out = _invoke_pytest(command, repo, env, idle_timeout=idle_timeout)
    finished = time.time()
    # keep the complete pytest output so every failing test is diagnosable after a
    # long run; the stamp only carries a short tail.
    try:
        (repo / "engine_state" / "suite_last_full.log").write_text(out, encoding="utf-8", errors="replace")
    except OSError:
        pass
    tail = out[-4000:]
    matches = re.findall(r"(?<!\w)(\d+)\s+(passed|failed|errors?|skipped|xfailed|xpassed)\b", tail, re.IGNORECASE)
    tests = sum(int(count) for count, _status in matches)
    lines = [x.strip() for x in tail.strip().splitlines() if x.strip()]
    ok = rc == 0 and tests > 0
    stamp = {"kind": "test_run", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(finished)),
             "epoch": round(finished, 3), "started_epoch": round(started, 3),
             "returncode": rc, "tests": tests, "ok": bool(ok),
             "pattern": pattern, "tail": tail[-600:], "authority_effect": "NONE"}
    sp = _stamp_path(repo)
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(stamp, indent=1, sort_keys=True), encoding="utf-8")
    return stamp


def status(repo=None) -> dict:
    repo = Path(repo) if repo else REPO
    sp = _stamp_path(repo)
    if not sp.is_file():
        return {"present": False, "fresh": False, "ok": False, "status": "UNKNOWN",
                "note": "no recorded run; run `python -B -m Core.recomposition suite --action run`"}
    try:
        st = json.loads(sp.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"present": True, "fresh": False, "ok": False, "status": "UNKNOWN", "note": str(exc)[:160]}
    newest = _newest_source_mtime(repo)
    # A run covers the source as of its start: discovery happened then. A file
    # created or edited while the run was in flight was never exercised by it,
    # so the stamp is fresh only when the newest source predates started_epoch
    # (older stamps without the field fall back to their finish epoch).
    covered_from = float(st.get("started_epoch") or st.get("epoch") or 0)
    fresh = covered_from >= newest
    ok = bool(st.get("ok"))
    verdict = "PASS" if (ok and fresh) else ("FAIL" if (not ok and fresh) else "UNKNOWN")
    return {"present": True, "fresh": fresh, "ok": ok, "tests": st.get("tests"),
            "returncode": st.get("returncode"), "ts": st.get("ts"),
            "covered_from_epoch": round(covered_from, 3),
            "newest_source_epoch": round(newest, 3), "status": verdict,
            "note": "stale: source changed after the recorded run" if not fresh else ""}
