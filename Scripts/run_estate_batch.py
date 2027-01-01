"""Run one approved R282 estate batch against the live engine state.

    python -B -m Scripts.run_estate_batch --batch batch1_root_brain

Progress and the full manifest are written under engine_state/ (gitignored
runtime state). The runner builds the real engine, so the assimilated records
land in the live assimilation store; re-running is idempotent and resumes
from the persisted cursor.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.recomposition.estate_assimilation import BATCHES, run_batch  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(REPO_ROOT, "engine_state")


def _log_factory(path):
    handle = open(path, "a", encoding="utf-8") if path else None

    def log(message):
        print(message, flush=True)
        if handle is not None:
            handle.write(message + "\n")
            handle.flush()

    return log, handle


def _read_progress(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_progress(path: str, batch: str, cursor: str, registered: int) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"batch": batch, "cursor": cursor, "registered_total": registered,
                   "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
                  fh, indent=2, sort_keys=True)
    os.replace(tmp, path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="run_estate_batch")
    parser.add_argument("--batch", required=True, choices=sorted(BATCHES))
    parser.add_argument("--progress", default=None)
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--save-every", type=int, default=10000)
    parser.add_argument("--max-files", type=int, default=None)
    parser.add_argument("--max-bytes", type=int, default=None)
    parser.add_argument("--decide-per-slice", type=int, default=0)
    parser.add_argument("--max-total-files", type=int, default=0)
    parser.add_argument("--max-seconds", type=float, default=0.0)
    parser.add_argument("--restart", action="store_true",
                        help="ignore the saved cursor and enumerate the batch from the start "
                             "(idempotent: content hashes already in the store are skipped)")
    parser.add_argument("--max-decisions", type=int, default=0)
    args = parser.parse_args(argv)

    import Core.autonomous_integration as ai

    progress = args.progress or os.path.join(
        STATE_DIR, f"estate_assimilation_progress_{args.batch}.json")
    manifest_path = args.manifest or os.path.join(
        STATE_DIR, f"estate_assimilation_manifest_{args.batch}.json")
    log, handle = _log_factory(os.path.join(STATE_DIR, f"estate_assimilation_{args.batch}.log"))
    try:
        batch = BATCHES[args.batch]
        if args.max_files is not None or args.max_bytes is not None:
            batch = dataclasses.replace(
                batch,
                max_files=args.max_files if args.max_files is not None else batch.max_files,
                max_bytes=args.max_bytes if args.max_bytes is not None else batch.max_bytes,
            )

        engine = ai.AutonomousReconciliationEngine(
            estate_roots=[REPO_ROOT],
            ledger_path=os.path.join(STATE_DIR, "decisions.db"),
        )
        if getattr(engine, "_assimilation_store", None) is None:
            engine._persistence.load_engine_state(engine)
        decisions: list[dict] = []
        ledger = None
        after_slice = None
        if args.decide_per_slice > 0:
            from Core.archaeology.ledger import Ledger
            from Core.recomposition import loop
            ledger = Ledger()

            def after_slice(entry):
                res = loop.run(ledger, max_pieces=args.decide_per_slice)
                decisions.append({
                    "slice_files": entry.get("files"),
                    "processed": res["processed"],
                    "tally": res["tally"],
                    "pending_after": res["pending_after"],
                })
                log(f"[DECIDE] cap={args.decide_per_slice} processed={res['processed']} "
                    f"pending_after={res['pending_after']} tally={res['tally']}")
        log(f"[RUN] batch={batch.name} roots={len(batch.roots)} "
            f"slice={batch.max_files} files/{batch.max_bytes} bytes "
            f"store={len(engine._assimilation_store)}")

        start_cursor = ""
        if not args.restart and os.path.exists(progress):
            try:
                with open(progress, encoding="utf-8") as fh:
                    previous = json.load(fh)
                if previous.get("batch") == batch.name and previous.get("cursor"):
                    start_cursor = previous["cursor"]
                    log(f"[RESUME] {batch.name} from cursor {start_cursor}")
            except (OSError, ValueError):
                log(f"[RESUME] progress unreadable, starting from zero: {progress}")

        started = time.time()
        previous = _read_progress(progress)
        base_registered = 0 if args.restart else int(previous.get("registered_total") or 0)
        manifest = run_batch(engine, batch, progress_path=progress, log=log,
                             save_every=args.save_every, start_cursor=start_cursor,
                             max_total_files=args.max_total_files,
                             max_seconds=args.max_seconds,
                             after_slice=after_slice)
        manifest["wall_s"] = round(time.time() - started, 1)
        manifest["store_after"] = len(engine._assimilation_store)
        # The progress file is cumulative across resumable chunks; the manifest
        # per-run total is this chunk only. Carry the baseline forward so a
        # resumed chunk cannot report the batch as 5,000 after 128,657.
        cumulative = base_registered + int(manifest.get("registered_total") or 0)
        manifest["registered_total_cumulative"] = cumulative
        final_cursor = previous.get("cursor") or start_cursor
        if manifest.get("slices"):
            final_cursor = manifest["slices"][-1].get("to") or final_cursor
        _write_progress(progress, batch.name, final_cursor, cumulative)
        manifest["decisions"] = decisions
        manifest["decisions_total"] = sum(d["processed"] for d in decisions)
        manifest["pending_after"] = decisions[-1]["pending_after"] if decisions else None
        if ledger is not None:
            # Top up after the final slice so a bounded chunk finishes with
            # the ledger caught up, still capped and never a tight loop.
            while True:
                remaining = len(loop.pending_pieces(ledger))
                if remaining == 0:
                    break
                if args.max_decisions and manifest["decisions_total"] >= args.max_decisions:
                    break
                res = loop.run(ledger, max_pieces=args.decide_per_slice)
                decisions.append({
                    "slice_files": 0,
                    "processed": res["processed"],
                    "tally": res["tally"],
                    "pending_after": res["pending_after"],
                })
                manifest["decisions_total"] = sum(d["processed"] for d in decisions)
                manifest["pending_after"] = res["pending_after"]
                if res["processed"] == 0:
                    break
        with open(manifest_path, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2, sort_keys=True)
        log(f"[DONE] {batch.name} registered={manifest['registered_total']} "
            f"duplicates={manifest['duplicate_total']} completed={manifest['completed']} "
            f"decisions={manifest['decisions_total']} pending_after={manifest['pending_after']} "
            f"store={manifest['store_after']} wall={manifest['wall_s']}s")
        return 0 if manifest["completed"] else 2
    finally:
        if handle is not None:
            handle.close()


if __name__ == "__main__":
    raise SystemExit(main())