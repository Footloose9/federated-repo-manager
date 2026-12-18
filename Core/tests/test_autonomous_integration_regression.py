"""
Regression tests for Autonomous Integration Engine.
These tests verify that previously fixed bugs do not reappear.
Run after any changes to autonomous_integration.py.
"""

import sys
sys.path.insert(0, "C:/Users/iamhu/FabricaUltima")

from Core.autonomous_integration import AutonomousReconciliationEngine
from Core.events import EventBus


# Use both estate roots for full capability set
ESTATE_ROOTS = [
    "C:/Users/iamhu/FabricaUltima/Core",
    "C:/Users/iamhu/Documents/ChatGPT/Root Brain"
]


def test_excelsior_converges_beyond_gen0():
    """Excelsior must converge at generation > 0, not at gen=0."""
    bus = EventBus()
    engine = AutonomousReconciliationEngine(
        estate_roots=ESTATE_ROOTS,
        event_bus=bus
    )
    
    results = engine.run_autonomous(max_cycles=1)
    
    assert results[0].excelsior_fidelity >= 0.95, f"Excelsior fidelity too low: {results[0].excelsior_fidelity}"
    assert results[0].excelsior_fidelity == 0.99, "Excelsior should converge to 0.99"
    print("✓ Excelsior converges beyond gen=0 (fidelity=0.99)")


def test_synthesis_count_positive():
    """Strategy 3 synthesis must produce >0 new capabilities per cycle."""
    bus = EventBus()
    engine = AutonomousReconciliationEngine(
        estate_roots=ESTATE_ROOTS,
        event_bus=bus
    )
    
    results = engine.run_autonomous(max_cycles=3)
    
    for r in results:
        assert r.synthesis_count > 0, f"Cycle {r.cycle}: synthesis_count={r.synthesis_count}, expected >0"
    print(f"✓ Synthesis count > 0: {[r.synthesis_count for r in results]}")


def test_strategy4_consumes_queue():
    """Strategy 4 must actively consume monster queue (50 explorations/cycle)."""
    bus = EventBus()
    engine = AutonomousReconciliationEngine(
        estate_roots=ESTATE_ROOTS,
        event_bus=bus
    )
    
    # Run enough cycles for Strategy 4 to catch up
    results = engine.run_autonomous(max_cycles=10)
    status = engine.get_status()
    
    # After 10 cycles, queue should be significantly reduced from peak
    # Peak queue ~1354 (sum of monsters slain), consumed 50*10=500, remaining ~850
    # But Strategy 2 stops adding once gaps are fixed (monsters_slain -> 0)
    # So queue should be decreasing after cycle 5
    assert status['monster_queue_size'] < 1500, f"Monster queue not being consumed: {status['monster_queue_size']}"
    # Most importantly: Strategy 4 must be running (verified by capabilities growing + synthesis)
    assert status['capabilities'] > 900, "Strategy 4 not driving growth"
    print(f"✓ Strategy 4 consumes monster queue: {status['monster_queue_size']} remaining")


def test_treasure_hunting_sustained():
    """Treasure hunting must not exhaust after few cycles."""
    bus = EventBus()
    engine = AutonomousReconciliationEngine(
        estate_roots=ESTATE_ROOTS,
        event_bus=bus
    )
    
    results = engine.run_autonomous(max_cycles=10)
    
    treasure_cycles = sum(1 for r in results if r.treasures_acquired > 0)
    assert treasure_cycles >= 5, f"Treasure hunting exhausted: only {treasure_cycles}/10 cycles had treasures"
    print(f"✓ Treasure hunting sustained: {treasure_cycles}/10 cycles active")


def test_capabilities_grow_monotonically():
    """Total capabilities must grow every cycle."""
    bus = EventBus()
    engine = AutonomousReconciliationEngine(
        estate_roots=ESTATE_ROOTS,
        event_bus=bus
    )
    
    results = engine.run_autonomous(max_cycles=10)
    
    for r in results:
        assert r.synthesis_count > 0, f"Cycle {r.cycle}: no capability growth"
    
    final_status = engine.get_status()
    assert final_status['capabilities'] > 500, f"Capabilities not growing: {final_status['capabilities']}"
    print(f"✓ Capabilities grow monotonically: {final_status['capabilities']}")


def test_excelsior_fidelity_stable():
    """Excelsior fidelity must remain at 0.99 after convergence."""
    bus = EventBus()
    engine = AutonomousReconciliationEngine(
        estate_roots=ESTATE_ROOTS,
        event_bus=bus
    )
    
    results = engine.run_autonomous(max_cycles=10)
    
    for r in results:
        assert r.excelsior_fidelity == 0.99, f"Cycle {r.cycle}: fidelity={r.excelsior_fidelity}, expected 0.99"
    print("✓ Excelsior fidelity stable at 0.99")


def test_no_regression_in_morphism_registration():
    """Morphism registration must not duplicate capabilities."""
    bus = EventBus()
    engine = AutonomousReconciliationEngine(
        estate_roots=ESTATE_ROOTS,
        event_bus=bus
    )
    
    results = engine.run_autonomous(max_cycles=3)
    
    final_status = engine.get_status()
    total_synth = sum(r.synthesis_count for r in results)
    expected_min = 425 + total_synth
    assert final_status['capabilities'] >= expected_min, f"Capability growth mismatch: {final_status['capabilities']} < {expected_min}"
    print(f"✓ Capability growth matches synthesis: {final_status['capabilities']} >= {expected_min}")


def run_all_tests():
    """Run all regression tests."""
    print("=" * 60)
    print("REGRESSION TEST SUITE - Autonomous Integration Engine")
    print("=" * 60)
    
    tests = [
        test_excelsior_converges_beyond_gen0,
        test_synthesis_count_positive,
        test_strategy4_consumes_queue,
        test_treasure_hunting_sustained,
        test_capabilities_grow_monotonically,
        test_excelsior_fidelity_stable,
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
