"""R327 breathe — dynamic expand/contract cycle over the estate (incremental, piece by piece).

One breath = four bounded steps, repeated until nothing is left (or the time budget runs out):
  in   (expand)  : assimilate the next slice of the deduped EstateLibrary (batch3) into the
                   assimilation store (resumable cursor, content-hash deduped)
  out  (contract): run the recomposition decision loop over the pending pieces (classify into
                   runtime / archived / retired)
  keep (track)   : consume the live capability surface (Core + Faculties modules, consumption.jsonl)
  rest           : one JSON line per breath appended to engine_state/breathe.jsonl

No new store, no new authority: reuses Scripts.run_estate_batch, Core.recomposition.loop and
`consume` as they are. Single writer per cycle so the ledger/store never race.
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


def _pending():
    from Core.recomposition import loop
    from Core.archaeology.ledger import Ledger
    return loop.pending_pieces(Ledger())


def _batch_manifest():
    p = STATE / "estate_assimilation_manifest_batch3_estate_library.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _ingest(files: int, seconds: float, log):
    cmd = [sys.executable, "-B", "-u", "-m", "Scripts.run_estate_batch",
           "--batch", "batch3_estate_library", "--max-files", "2000", "--max-bytes", "150000000",
           "--save-every", "4000", "--max-total-files", str(files), "--max-seconds", str(seconds)]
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
    proc = subprocess.run([sys.executable, "-B", "-m", "Core.recomposition", "consume", "--action", "run"],
                          cwd=str(ROOT), capture_output=True, text=True, timeout=900)
    processed = 0
    try:
        data = json.loads(proc.stdout[proc.stdout.index("{"):]) if "{" in proc.stdout else {}
        processed = int(data.get("processed") or 0)
    except Exception:
        pass
    log(f"[consume] processed={processed} rc={proc.returncode}")
    return {"consumed": processed}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="breathe")
    ap.add_argument("--cycles", type=int, default=0)       # 0 = until done
    ap.add_argument("--total-seconds", type=float, default=3600.0)
    ap.add_argument("--ingest-files", type=int, default=2500)
    ap.add_argument("--ingest-seconds", type=float, default=300.0)
    ap.add_argument("--decide-seconds", type=float, default=300.0)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    def log(msg):
        if not a.quiet:
            print(msg, flush=True)

    started = time.time()
    cycle = 0
    while True:
        cycle += 1
        t0 = time.time()
        log(f"[breath {cycle}] start {_stamp()}")
        ing = _ingest(a.ingest_files, a.ingest_seconds, log)
        dec = _decide(a.decide_seconds, log)
        con = _consume(log)
        row = {"cycle": cycle, "ts": _stamp(), "wall_s": round(time.time() - t0, 1),
               "ingest": ing, "decide": dec, "consume": con}
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        log(json.dumps(row))
        done = ing["completed"] and dec["pending_after"] == 0 and dec["decided"] == 0
        if done:
            log(f"[breath {cycle}] estate assimilated and decided; resting")
            break
        if a.cycles and cycle >= a.cycles:
            break
        if time.time() - started >= a.total_seconds:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
