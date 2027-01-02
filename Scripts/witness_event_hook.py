"""Event-driven tripod witness hook (R309): refresh the mutual-witness attestation when the estate
changes, not on a clock.

Watches the estate's event-bearing files with watchdog (OS filesystem events): Knowledge/NOW.md,
engine_state/cloak_ledger.jsonl, decoy_maze/visitors.json, decoy_maze/intel_alerts.jsonl,
one_root.json, test_run.json.  On a change -> debounce 20 s -> run the 4-vertex refresher
(engine_state/attestation_refresher.py) -> append a row to engine_state/witness_events.jsonl.
No timer fires a refresh by itself; a quiet estate causes zero refreshes.
Usage: python -B Scripts/witness_event_hook.py   (long-lived; stop with Ctrl+C)
"""
import json, os, subprocess, sys, threading, time
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

ROOT = Path(__file__).resolve().parents[1]
ES = ROOT / "engine_state"
REFRESHER = ES / "attestation_refresher.py"
LOG = ES / "witness_events.jsonl"
WATCH_FILES = {
    str((ROOT / "Knowledge" / "NOW.md").resolve()),
    str((ES / "cloak_ledger.jsonl").resolve()),
    str((ES / "decoy_maze" / "visitors.json").resolve()),
    str((ES / "decoy_maze" / "intel_alerts.jsonl").resolve()),
    str((ES / "one_root.json").resolve()),
    str((ES / "test_run.json").resolve()),
}
lock = threading.Lock(); dirty = {}; timer = {"t": None}

def _log(trigger, ok, detail=""):
    row = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "WITNESS_EVENT_HOOK_R001",
           "trigger": trigger, "ok": bool(ok), "detail": str(detail)[:200]}
    with lock:
        with LOG.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    print("witness event:", trigger, ok, flush=True)

def _fire():
    with lock:
        trig = sorted(dirty); dirty.clear()
    try:
        from Core.stream_run import run_stream
        r = run_stream([sys.executable, "-B", str(REFRESHER)], cwd=str(ROOT), text=True, idle_timeout=420.0)
        _log(",".join(t[:2] for t in trig) or "debounce", r.returncode == 0, (r.stdout or r.stderr or "")[-180:])
    except Exception as exc:
        _log(",".join(t[:2] for t in trig) or "debounce", False, type(exc).__name__ + ": " + str(exc)[:120])

def _bump(path):
    with lock:
        dirty[os.path.basename(path)] = dirty.get(os.path.basename(path), 0) + 1
        if timer["t"] is not None:
            timer["t"].cancel()
        timer["t"] = threading.Timer(20.0, _fire); timer["t"].daemon = True; timer["t"].start()

class H(FileSystemEventHandler):
    def on_any_event(self, event):
        if getattr(event, "is_directory", False): return
        p = str(Path(event.src_path).resolve())
        if p in WATCH_FILES: _bump(p)

def _beat():
    while True:
        try:
            (ES / "witness_hook.alive").write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), encoding="utf-8")
        except OSError:
            pass
        time.sleep(20)

def main():
    threading.Thread(target=_beat, daemon=True).start()
    obs = Observer()
    # watch each file's parent; filter in handler
    for d in sorted({str(Path(p).parent) for p in WATCH_FILES}):
        if os.path.isdir(d): obs.schedule(H(), d, recursive=False)
    obs.start(); print("witness event hook running; watching", len(WATCH_FILES), "files", flush=True)
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt:
        obs.stop()
    obs.join()

if __name__ == "__main__":
    main()
