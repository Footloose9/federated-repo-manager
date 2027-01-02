"""R328 breathe — the estate breath cycle, formalized on the two original breath pieces:
Pneuma (Core.recomposition.breath -> Faculties.pneuma_continuity.observe) and
Anima (Faculties.anima session checkpoint).

Each breath:
  1. Pneuma inhale : Observation of the estate's material state vs the previous breath.
                     UNCHANGED -> the breath rests (no new evaluation needed).
  2. in  (expand)  : assimilate the next slice of the deduped EstateLibrary (batch3)
  3. out (contract): recomposition decision loop over pending pieces
  4. keep (track)  : consume the live capability surface
  5. Anima exhale  : publish one CONTINUED event and persist the session checkpoint
                     (engine_state/anima_breath_store) + state in engine_state/breathe_state.json

One JSON row per breath in engine_state/breathe.jsonl. Reuses the existing runners only.
"""
from __future__ import annotations

import argparse, json, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
STATE = ROOT / "engine_state"
LOG = STATE / "breathe.jsonl"


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _batch_manifest():
    p = STATE / "estate_assimilation_manifest_batch3_estate_library.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _ingest(files: int, seconds: float, log):
    restart = bool(_batch_manifest().get("completed"))
    cmd = [sys.executable, "-B", "-u", "-m", "Scripts.run_estate_batch",
           "--batch", "batch3_estate_library", "--max-files", "2000", "--max-bytes", "150000000",
           "--save-every", "4000", "--max-total-files", str(files), "--max-seconds", str(seconds)]
    if restart:
        cmd.append("--restart")  # completed sweep: re-enumerate so newly filed docs are seen (hash-deduped)
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=seconds + 300)
    tail = [l for l in proc.stdout.splitlines() if l.startswith("[DONE]") or l.startswith("[batch3")]
    for l in tail[-2:]:
        log(l)
    m = _batch_manifest()
    return {"registered": int(m.get("registered_total") or 0), "completed": bool(m.get("completed")),
            "rc": proc.returncode}


def _decide(max_seconds: float, log):
    from Core.recomposition import loop
    from Core.archaeology.ledger import Ledger
    led = Ledger()
    t0 = time.time()
    processed = 0
    tally = {}
    while time.time() - t0 < max_seconds:
        pend = loop.pending_pieces(led)
        if not pend:
            break
        r = loop.run(led, max_pieces=min(2000, len(pend)))
        processed += r["processed"]
        for k, v in (r.get("tally") or {}).items():
            tally[k] = tally.get(k, 0) + v
        log(f"[decide] +{r['processed']} pending_after={r['pending_after']} tally={r.get('tally')}")
        if r["processed"] == 0:
            break
    return {"decided": processed, "tally": tally, "pending_after": len(loop.pending_pieces(led))}


def _consume(log):
    from Core.stream_run import run_stream
    proc = run_stream([sys.executable, "-B", "-m", "Core.recomposition", "consume", "--action", "run"],
                      cwd=str(ROOT), text=True, idle_timeout=900.0)
    processed = 0
    try:
        data = json.loads(proc.stdout[proc.stdout.index("{"):]) if "{" in proc.stdout else {}
        processed = int(data.get("processed") or 0)
    except Exception:
        pass
    log(f"[consume] processed={processed} rc={proc.returncode}")
    return {"consumed": processed}


def main(argv=None) -> int:
    from Core.recomposition.breath import BreathSession

    ap = argparse.ArgumentParser(prog="breathe")
    ap.add_argument("--cycles", type=int, default=0)       # 0 = until nothing left
    ap.add_argument("--total-seconds", type=float, default=3600.0)
    ap.add_argument("--ingest-files", type=int, default=2500)
    ap.add_argument("--ingest-seconds", type=float, default=300.0)
    ap.add_argument("--decide-seconds", type=float, default=300.0)
    ap.add_argument("--rest-seconds", type=float, default=120.0,
                    help="how long an UNCHANGED breath rests before observing again")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    def log(msg):
        if not a.quiet:
            print(msg, flush=True)

    sess = BreathSession()
    log(f"[breath] session restored_events={sess.restored_events} session_cycle={sess.cycle}")
    started = time.time()
    cycle = 0
    while True:
        cycle += 1
        t0 = time.time()
        cont, current = sess.observe()
        pending_state = int(sess.state.get("pending_after") or 0)
        batch_completed = bool(_batch_manifest().get("completed"))
        needed = bool(cont.evaluation_needed) or pending_state > 0 or not batch_completed
        log(f"[breath {cycle}] change={cont.change.value} evaluation_needed={cont.evaluation_needed} "
            f"pending_state={pending_state} batch_completed={batch_completed} -> work={needed}")
        if needed:
            ing = _ingest(a.ingest_files, a.ingest_seconds, log)
            dec = _decide(a.decide_seconds, log)
            con = _consume(log)
        else:
            ing = {"registered": 0, "completed": batch_completed, "rc": 0}
            dec = {"decided": 0, "tally": {}, "pending_after": pending_state}
            con = {"consumed": 0}
        ck = sess.commit(cont, current, extra={"pending_after": dec["pending_after"]})
        row = {"cycle": cycle, "ts": _stamp(), "wall_s": round(time.time() - t0, 1),
               "pneuma": {"change": cont.change.value, "evaluation_needed": cont.evaluation_needed,
                          "fingerprint": cont.current_fingerprint},
               "work": needed, "ingest": ing, "decide": dec, "consume": con, "anima": ck}
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        log(json.dumps(row))
        if not needed:
            log(f"[breath {cycle}] material unchanged and decision queue empty; resting {a.rest_seconds:.0f}s")
            if a.cycles and cycle >= a.cycles:
                break
            if time.time() - started >= a.total_seconds:
                break
            time.sleep(a.rest_seconds)
            continue
        done = ing["completed"] and dec["pending_after"] == 0 and dec["decided"] == 0 and ing["registered"] == 0
        if done and pending_state == 0:
            # one more breath will confirm UNCHANGED (Pneuma) before resting
            pass
        if a.cycles and cycle >= a.cycles:
            break
        if time.time() - started >= a.total_seconds:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
