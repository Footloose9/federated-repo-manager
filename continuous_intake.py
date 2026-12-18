"""Continuous piece-by-piece intake of the historical/contaminated estate into
the one clean Ultima runtime. Thin consumer of the native GodModeContinuous
(no new authority plane, registry, or scheduler). Resumes from the checkpointed
catalog, assimilates bounded batches in value-score order, retires superseded
components, syncs canonical stores (F:\\canonical + R:\\canonical_encrypted),
and saves state. A run-lock serializes intake. --loop runs continuously,
idling and re-scanning when the estate is fully distilled. The reconciliation
engine is disabled here; its heavy run_cycle is qualified separately.
"""
import sys, argparse, shutil, msvcrt, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from god_mode_continuous import GodModeContinuous

EXPANDED_ROOTS = [
    "C:/Users/iamhu/FabricaUltima",
    "R:/FabricaUltima",
    "F:/FabricaUltima",
    "C:/Users/iamhu/Documents/ChatGPT/Root Brain/work",
    "C:/Users/iamhu/Documents/ChatGPT/Root Brain/OwnerCheckpoints",
    # Dead-root repair 2026-12-18 (R052 inc 6): was "Project Brain" (absent);
    # real directory carries an em-dash suffix. Verified via os.path.isdir.
    "C:/Users/iamhu/Documents/ChatGPT/Project Brain — Constituent Engineering",
    "C:/Users/iamhu/Documents/ChatGPT/Hyperfabric Evolution",
    "C:/Users/iamhu/Documents/ChatGPT/Ubiquity Forge",
    # Dead-root repair 2026-12-18 (R052 inc 6): was "Fabrica Ultima" (absent);
    # real directory carries an em-dash suffix. Verified via os.path.isdir.
    "C:/Users/iamhu/Documents/ChatGPT/Fabrica Ultima — Private Root Convergence",
    # RETIRED 2026-12-18 (dead-root repair): "C:/Users/iamhu/Documents/ChatGPT/Codex R101"
    # was absent. R101-era material lives under Documents/Codex (Nov-era historical
    # reference: custody inventory, not bulk assimilation; C: space is tight).
    "R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL",
    # RETIRED 2026-12-18 (dead-root repair): "R:/ROOT_M001_OWNERLOCAL_R_RECOVERY_20261126T175320Z"
    # was absent. R: recovery custody is covered by ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL
    # and R:/FabricaUltima; protected capsules (founder keys, RecoveryCapsules) stay untouched.
]
LOCK = ROOT / "continuous_intake.lock"


def acquire_lock():
    fh = open(LOCK, "a+")
    try:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        return fh
    except OSError:
        fh.close()
        return None


def main():
    ap = argparse.ArgumentParser(description="Continuous bounded estate intake")
    ap.add_argument("--batch", type=int, default=200)
    ap.add_argument("--rescan", action="store_true")
    ap.add_argument("--census-only", action="store_true")
    ap.add_argument("--no-sync", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--interval", type=int, default=600, help="idle sleep when exhausted")
    ap.add_argument("--pause", type=int, default=2, help="sleep between batches")
    ap.add_argument("--roots", default=None)
    ap.add_argument("--state", default=str(ROOT / "god_mode_state.json"))
    ap.add_argument("--db", default=str(ROOT / "god_mode_state.db"))
    args = ap.parse_args()

    free = shutil.disk_usage("C:/").free / 1e9
    if free < 20:
        print(f"ABORT: C: free {free:.1f}GB < 20GB safety threshold", flush=True)
        return

    fh = acquire_lock()
    if fh is None:
        print("SKIP: another intake run holds the lock", flush=True)
        return
    roots = args.roots.split(",") if args.roots else EXPANDED_ROOTS
    # R052 inc 6: dead roots must fail loudly, not silently shrink coverage.
    for _r in roots:
        if not Path(_r).is_dir():
            print(f"[INTAKE-WARN] Root path does not exist (silently skipped downstream): {_r}", flush=True)
    try:
        god = GodModeContinuous(roots=roots, db_path=args.db, enable_reconciliation_engine=False)
        if args.rescan or not Path(args.state).exists():
            god.scan_all()
        else:
            god.load_state(args.state)
            if not god.catalog.components:
                god.scan_all()
        if args.census_only:
            god.save_state(args.state)
            print("CENSUS_ONLY components=", len(god.catalog.components), flush=True)
            return

        def one_batch():
            res = god.engine.run_assimilation_cycle(max_components=args.batch)
            if not args.no_sync:
                god._sync_canonical_stores()
            god.save_state(args.state)
            print("INTAKE_RESULT", res, flush=True)
            return res

        if not args.loop:
            one_batch()
            return
        while True:
            if shutil.disk_usage("C:/").free / 1e9 < 20:
                print("ABORT loop: C: space below threshold", flush=True)
                break
            res = one_batch()
            if res["assimilated"] + res["retired"] == 0:
                print(f"IDLE {args.interval}s then rescan", flush=True)
                time.sleep(args.interval)
                god.scan_all()
            else:
                time.sleep(args.pause)
    finally:
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        fh.close()


if __name__ == "__main__":
    main()
