"""R224 autonomous self-drive chain.

Runs a scheduled chain of real AutonomousReconciliationEngine cycles without
external prompting and records a durable proven-fidelity trend.  The trend is
scored ONLY from executed (proven) morphisms.  The Excelsior relaxation
hypothesis is stored beside the measurement for transparency and is barred
from scoring by construction: summarize_trend never reads it.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Callable, Optional

TREND_SCHEMA = "proven_fidelity_trend_v1"


class SelfDriveChain:
    """Drive an engine for a fixed number of scheduled cycles."""

    def __init__(
        self,
        engine,
        trend_path,
        *,
        interval: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        interval = float(interval)
        if interval < 0:
            raise ValueError("interval must be non-negative")
        self.engine = engine
        self.trend_path = Path(trend_path)
        self.interval = interval
        self._sleep = sleep

    def _observe(self, result) -> dict:
        proven = [m for m in self.engine._get_all_morphisms() if m.proven]
        record = {
            "schema": TREND_SCHEMA,
            "cycle": result.cycle,
            "timestamp": time.time(),
            "measured_fidelity": result.excelsior_fidelity,
            "hypothesis_fidelity": result.excelsior_hypothesis_fidelity,
            "proven_morphisms": len(proven),
            "total_morphisms": len(self.engine._get_all_morphisms()),
            "total_capabilities": len(self.engine.transfer_engine.capability_index),
            "synthesized_this_cycle": result.synthesis_count,
            "assessment": result.assessment,
        }
        self.trend_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trend_path.open("a", encoding="utf-8", newline="") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def run(self, cycles: int):
        if isinstance(cycles, bool) or not isinstance(cycles, int) or cycles < 1:
            raise ValueError("cycles must be a positive integer")
        records = []
        for index in range(cycles):
            result = self.engine.run_cycle()
            records.append(self._observe(result))
            if index < cycles - 1 and self.interval:
                self._sleep(self.interval)
        summary = summarize_trend(self.trend_path)
        summary["cycles_run"] = len(records)
        summary["run_cycles"] = [r["cycle"] for r in records]
        summary["observations"] = summary.get("observations", 0)
        return summary


def _read_trend(trend_path) -> list:
    path = Path(trend_path)
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def summarize_trend(trend_path) -> dict:
    """Summarize measured proven fidelity; hypothesis values are never scored."""
    records = _read_trend(trend_path)
    measured = []
    for record in records:
        if record.get("schema") not in (None, TREND_SCHEMA):
            raise ValueError("unexpected trend schema")
        value = record.get("measured_fidelity")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("trend record missing measured_fidelity")
        measured.append(float(value))
    if not records:
        return {
            "schema": TREND_SCHEMA,
            "hypothesis_barred_from_scoring": True,
            "observations": 0,
            "first_measured_fidelity": None,
            "latest_measured_fidelity": None,
            "measured_fidelity_delta": None,
            "best_measured_fidelity": None,
            "latest_proven_morphisms": None,
        }
    return {
        "schema": TREND_SCHEMA,
        "hypothesis_barred_from_scoring": True,
        "observations": len(records),
        "first_measured_fidelity": measured[0],
        "latest_measured_fidelity": measured[-1],
        "measured_fidelity_delta": measured[-1] - measured[0],
        "best_measured_fidelity": max(measured),
        "latest_proven_morphisms": records[-1].get("proven_morphisms"),
    }


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Run a scheduled Fabrica Ultima self-drive cycle chain.")
    parser.add_argument("--estate-root", action="append", required=True)
    parser.add_argument("--cycles", type=int, default=1)
    parser.add_argument("--interval", type=float, default=0.0)
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--trend", required=True)
    parser.add_argument("--state-base", default=None)
    args = parser.parse_args(argv)
    if args.cycles < 1:
        parser.error("--cycles must be >= 1")
    if args.interval < 0:
        parser.error("--interval must be >= 0")

    import Core.autonomous_integration as ai
    from Core.persistence_manager import PersistenceManager as RealPersistenceManager

    original = ai.PersistenceManager
    if args.state_base:
        base = Path(args.state_base)
        base.mkdir(parents=True, exist_ok=True)
        ai.PersistenceManager = lambda *a, **kw: RealPersistenceManager(str(base))
    try:
        engine = ai.AutonomousReconciliationEngine(
            estate_roots=args.estate_root, ledger_path=args.ledger
        )
        chain = SelfDriveChain(engine, args.trend, interval=args.interval)
        summary = chain.run(args.cycles)
    finally:
        ai.PersistenceManager = original
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
