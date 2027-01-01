"""R329 organism — deterministic autonomous breathing organism (no inference, no Hermes).

One supervisor process, started by Windows Task Scheduler (`FabricaUltima-Organism`):
  * keeps the estate dedupe worker(s) alive while the queue has unfinished items (docs + media)
  * runs one breath cycle at a time via Scripts/arm/breathe.py --cycles 1
    (Pneuma observe -> ingest/deduce/consume -> Anima checkpoint, resting when unchanged)
  * appends a heartbeat JSON line to engine_state/organism.jsonl

Single instance via engine_state/.organism.lock (pid liveness checked).
"""
from __future__ import annotations

import json, os, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
STATE = ROOT / "engine_state"
LIB = ROOT / "EstateLibrary"
LOCK = STATE / ".organism.lock"
LOG = STATE / "organism.jsonl"


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pid_alive(pid: int) -> bool:
    try:
        if os.name == "nt":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
            if not h:
                return False
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _queue():
    try:
        return [l.strip() for l in (LIB / "_queue.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return []


def _done(path: Path):
    out = set()
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                try:
                    out.add(json.loads(line)["item"])
                except Exception:
                    pass
    except OSError:
        pass
    return out


def _remaining(queue, done):
    return [q for q in queue if q not in done]


def _spawn(cmd, log_path):
    fh = open(log_path, "a", encoding="utf-8")
    return subprocess.Popen(cmd, cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT,
                            creationflags=(0x08000000 if os.name == "nt" else 0))


def main() -> int:
    STATE.mkdir(parents=True, exist_ok=True)
    # guard: the live library must be the junction to R:\EstateLibrary; never write a local copy
    try:
        ok = os.path.isjunction(LIB) and str(LIB.resolve()).lower().startswith(r"r:\estatelibrary")
    except Exception:
        ok = False
    if not ok:
        print(f"REFUSING: {LIB} is not the junction to R:\\EstateLibrary", flush=True)
        return 1
    if LOCK.exists():
        try:
            other = int(LOCK.read_text().strip())
            if other != os.getpid() and _pid_alive(other):
                print(f"organism already running pid={other}", flush=True)
                return 0
        except Exception:
            pass
    LOCK.write_text(str(os.getpid()))
    docs_proc = None
    media_proc = None
    breaths = 0
    try:
        while True:
            queue = _queue()
            docs_rem = _remaining(queue, _done(LIB / "_chunks.jsonl"))
            media_rem = _remaining(queue, _done(LIB / "_media_chunks.jsonl"))
            if docs_rem and (docs_proc is None or docs_proc.poll() is not None):
                docs_proc = _spawn([sys.executable, "-B", "-u", "Scripts/arm/chunk_worker.py",
                                    "--workers", "6", "--mode", "docs"], LIB / "_chunks.log")
            if media_rem and (media_proc is None or media_proc.poll() is not None):
                media_proc = _spawn([sys.executable, "-B", "-u", "Scripts/arm/chunk_worker.py",
                                     "--workers", "3", "--mode", "media"], LIB / "_media.log")
            rc = -1
            try:
                proc = subprocess.run([sys.executable, "-B", "Scripts/arm/breathe.py",
                                       "--cycles", "1", "--total-seconds", "1800", "--quiet",
                                       "--ingest-files", "6000", "--ingest-seconds", "600",
                                       "--decide-seconds", "600"],
                                      cwd=str(ROOT), capture_output=True, text=True, timeout=2400)
                rc = proc.returncode
            except Exception as exc:
                rc = -2
            breaths += 1
            spill_freed = 0
            try:
                import git_spill_guard
                spill_freed = int(git_spill_guard.sweep(min_age_s=1800).get("freed_bytes", 0))
            except Exception:
                spill_freed = 0
            row = {"ts": _stamp(), "pid": os.getpid(), "breath": breaths, "breath_rc": rc,
                   "docs_remaining": len(docs_rem), "media_remaining": len(media_rem),
                   "spill_freed_bytes": spill_freed,
                   "docs_worker": (docs_proc.poll() if docs_proc else None),
                   "media_worker": (media_proc.poll() if media_proc else None)}
            with LOG.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            # closure once the queue is drained (dedupe complete): merge partials, Pi mirror, suite, NOW
            fin_marker = STATE / ".finalized_r325"
            if not docs_rem and not media_rem and not fin_marker.exists():
                try:
                    subprocess.run([sys.executable, "-B", "Scripts/arm/finalize.py"],
                                   cwd=str(ROOT), capture_output=True, text=True, timeout=9000)
                except Exception:
                    pass
            time.sleep(2)
    except KeyboardInterrupt:
        return 0
    finally:
        try:
            if LOCK.exists() and LOCK.read_text().strip() == str(os.getpid()):
                LOCK.unlink()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
