"""Regression guards for the autonomous reconciliation cycle.

Guard philosophy (evidence-accumulation, not a fixed constant):
  1. Relaxation convergence (Option A): the seed's relaxation process must
     still reach 0.99 every cycle. This guards the math, not live health.
  2. Evidence must accumulate: the count of proven (measured) morphisms must
     be monotonically non-decreasing, and strictly increasing while unproven
     morphs remain in the exercise queue.
  3. Observed evidence fidelity must not catastrophically regress: a drop of
     more than OBSERVED_DROP_TOLERANCE in a single cycle fails. Gradual drift
     downward is expected and healthy (more honest, lower measurements land);
     only a cliff indicates a bug.

Run:  python tests/test_autonomous_cycle.py
Exit code 0 = all guards pass.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import os
import sys
import unittest
import tempfile
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.autonomous_integration import AutonomousReconciliationEngine

CYCLES = 3
OBSERVED_DROP_TOLERANCE = 0.20  # per-cycle cliff detector, not drift prevention


def proven_morphs(engine):
    return [m for ml in engine.transfer_engine.morphisms.values()
            for m in ml if m.proven]


def main():
    # Never touch live persistence from a test: no-op store under a temp dir.
    from unittest import mock
    import Core.autonomous_integration as ai

    class IsolatedPersistence:
        consolidation_active = False
        def __init__(self):
            base = tempfile.mkdtemp()
            self.state_dir = base
            self.meta_learner_path = os.path.join(base, "meta.json")
        def load_engine_state(self, engine):
            return False
        def save_engine_state(self, engine):
            return True
        def save_cycle_checkpoint(self, *a, **k):
            return True

    tmpdir = tempfile.mkdtemp()
    with mock.patch.object(ai, "PersistenceManager", IsolatedPersistence):
        engine = AutonomousReconciliationEngine(
            estate_roots=[os.path.join(tmpdir, "estate")])
        return _run(engine)


def _run(engine):

    prev_proven = None
    prev_observed = None
    failures = []

    for _ in range(CYCLES):
        t0 = time.time()
        r = engine.run_cycle()
        morphs = [m for ml in engine.transfer_engine.morphisms.values() for m in ml]
        prov = proven_morphs(engine)
        unproven_left = len(morphs) - len(prov)
        observed = engine.excelsior_observed_fidelity
        rubric = Counter(m.metadata.get('provenance') for m in prov)

        # Guard 1: relaxation convergence (Option A invariant)
        if r.excelsior_hypothesis_fidelity is not None and r.excelsior_hypothesis_fidelity != 0.99:
            failures.append(f"cycle {r.cycle}: relaxation hypothesis {r.excelsior_hypothesis_fidelity} != 0.99")

        # Guard 2: evidence accumulation
        if prev_proven is not None:
            if len(prov) < prev_proven:
                failures.append(f"cycle {r.cycle}: proven count regressed {prev_proven} -> {len(prov)}")
            if unproven_left > 0 and len(prov) == prev_proven:
                failures.append(f"cycle {r.cycle}: exercise queue stalled with {unproven_left} unproven remaining")

        # Guard 3: observed-fidelity cliff
        if prev_observed is not None and prev_observed > 0:
            drop = prev_observed - observed
            if drop > OBSERVED_DROP_TOLERANCE:
                failures.append(f"cycle {r.cycle}: observed fidelity cliff {prev_observed:.4f} -> {observed:.4f}")

        print(f"cycle {r.cycle}: evidence={r.excelsior_fidelity} hypothesis={r.excelsior_hypothesis_fidelity} proven={len(prov)} "
              f"unproven={unproven_left} observed={observed:.4f} "
              f"seed_morphs={len(engine._excelsior_seed.transfer_morphisms) if engine._excelsior_seed else 0} "
              f"wall={time.time() - t0:.2f}s rubric={dict(rubric)}", flush=True)

        prev_proven = len(prov)
        prev_observed = observed

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print("\nALL GUARDS PASS")
    return 0


class AutonomousCycleGuards(unittest.TestCase):
    def test_three_cycle_guards(self):
        self.assertEqual(main(), 0)


if __name__ == "__main__":
    sys.exit(main())
