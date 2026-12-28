"""
Regression tests for Autonomous Integration Engine.
These tests verify that previously fixed bugs do not reappear.
Run after any changes to autonomous_integration.py.

Honesty contract asserted here (R219/R237/R239/R240):
  * excelsior_hypothesis_fidelity is the Excelsior relaxation maximum (0.99);
    it is a hypothesis and never evidence.
  * excelsior_fidelity is measured evidence: the mean fidelity of proven
    (independently accepted) morphisms, and always equals evidence["fidelity"].
  * synthesis_count is bounded by MAX_SYNTHESIS_PER_CYCLE and may honestly be
    zero when no proven parent route exists (no phantom synthesis).
  * every test runs on an isolated temp persistence: the live engine_state is
    never read or written (R231).
"""

import atexit
import os
import shutil
import sys
import tempfile

sys.path.insert(0, "C:/Users/iamhu/FabricaUltima")

from unittest import mock  # noqa: E402

import Core.autonomous_integration as ai  # noqa: E402
from Core.autonomous_integration import AutonomousReconciliationEngine  # noqa: E402
from Core.events import EventBus  # noqa: E402

# Use both estate roots for full capability set
ESTATE_ROOTS = [
    "C:/Users/iamhu/FabricaUltima/Core",
    "C:/Users/iamhu/Documents/ChatGPT/Root Brain",
]

_TMP_DIRS = []


@atexit.register
def _cleanup_tmp_state():
    for d in _TMP_DIRS:
        shutil.rmtree(d, ignore_errors=True)


class _IsolatedPersistence:
    """No-op persistence: a test run must never touch the live engine_state (R231)."""

    consolidation_active = False

    def __init__(self):
        base = tempfile.mkdtemp(prefix="fabrica_regression_state_")
        _TMP_DIRS.append(base)
        self.state_dir = base
        self.meta_learner_path = os.path.join(base, "meta.json")

    def load_engine_state(self, engine):
        return False

    def save_engine_state(self, engine, *args, **kwargs):
        return True

    def save_cycle_checkpoint(self, *args, **kwargs):
        return True


def _make_engine():
    with mock.patch.object(ai, "PersistenceManager", _IsolatedPersistence):
        return AutonomousReconciliationEngine(
            estate_roots=ESTATE_ROOTS, event_bus=EventBus())


def test_excelsior_converges_beyond_gen0():
    """The relaxation hypothesis converges to 0.99 at gen > 0; it is not evidence."""
    engine = _make_engine()
    results = engine.run_autonomous(max_cycles=1)
    r = results[0]

    assert r.excelsior_hypothesis_fidelity == 0.99, (
        f"Relaxation did not converge: {r.excelsior_hypothesis_fidelity}")
    assert engine._excelsior_seed is not None
    assert engine._excelsior_seed.generation > 0, "Excelsior converged at gen=0"
    # Evidence is the measured mean; only a proven morph may raise it.
    assert r.excelsior_fidelity == engine._measured_fidelity()
    assert r.excelsior_fidelity == r.evidence["fidelity"]


def test_synthesis_count_bounded():
    """R240: synthesis is bounded and may honestly be zero (no phantom synthesis)."""
    engine = _make_engine()
    results = engine.run_autonomous(max_cycles=3)
    for r in results:
        assert 0 <= r.synthesis_count <= engine.MAX_SYNTHESIS_PER_CYCLE, (
            f"Cycle {r.cycle}: synthesis_count={r.synthesis_count} out of "
            f"0..{engine.MAX_SYNTHESIS_PER_CYCLE}")


def test_strategy4_consumes_queue():
    """Strategy 4 keeps the monster queue bounded while exploration runs."""
    engine = _make_engine()
    engine.run_autonomous(max_cycles=10)
    status = engine.get_status()

    assert status['monster_queue_size'] < 1500, (
        f"Monster queue not being consumed: {status['monster_queue_size']}")
    assert status['capabilities'] > 0, "Strategy 4 not driving growth"


def test_treasure_credit_never_from_relaxation():
    """R219: relaxation output earns no treasure credit."""
    engine = _make_engine()
    results = engine.run_autonomous(max_cycles=10)
    for r in results:
        for t in r.evidence.get('treasures', []):
            assert 'excelsior' not in str(t.get('reason', '')).lower(), (
                f"Cycle {r.cycle}: relaxation earned treasure credit: {t}")


def test_capabilities_never_shrink():
    """Capability count is non-decreasing across cycles (no registration regression)."""
    engine = _make_engine()
    results = engine.run_autonomous(max_cycles=3)
    counts = [r.evidence['total_capabilities'] for r in results]
    assert counts == sorted(counts), f"Capabilities shrank: {counts}"
    assert engine.get_status()['capabilities'] >= counts[0]


def test_excelsior_evidence_never_inflated():
    """Each cycle's evidence fidelity is the measured mean, never the relaxation max."""
    engine = _make_engine()
    results = engine.run_autonomous(max_cycles=10)
    for r in results:
        assert r.excelsior_hypothesis_fidelity == 0.99, (
            f"Cycle {r.cycle}: relaxation {r.excelsior_hypothesis_fidelity} != 0.99")
        assert r.excelsior_fidelity == r.evidence['fidelity'], (
            f"Cycle {r.cycle}: evidence mismatch")
        assert r.excelsior_fidelity == engine._measured_fidelity(), (
            f"Cycle {r.cycle}: fidelity is not the measured mean")


def test_no_regression_in_morphism_registration():
    """Morphism registration must not shrink the capability index."""
    engine = _make_engine()
    results = engine.run_autonomous(max_cycles=3)
    final_status = engine.get_status()
    first_caps = results[0].evidence['total_capabilities']
    assert final_status['capabilities'] >= first_caps, (
        f"Capability shrink: {final_status['capabilities']} < {first_caps}")


def run_all_tests():
    """Run all regression tests."""
    print("=" * 60)
    print("REGRESSION TEST SUITE - Autonomous Integration Engine")
    print("=" * 60)

    tests = [
        test_excelsior_converges_beyond_gen0,
        test_synthesis_count_bounded,
        test_strategy4_consumes_queue,
        test_treasure_credit_never_from_relaxation,
        test_capabilities_never_shrink,
        test_excelsior_evidence_never_inflated,
        test_no_regression_in_morphism_registration,
    ]

    passed = 0
    failed = 0

    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            print(f"✗ FAILED: {test.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"✗ ERROR: {test.__name__}: {e}")
            failed += 1

    print("=" * 60)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
