"""G6.5 monster class: arbitrary timeouts, ceilings and fences reconciled.

Every bound must have a causal justification. These tests pin the reconciliation:
- local probes / driver scans carry no arbitrary timeout fences;
- owned threads stop deterministically via events and join to actual completion
  (no arbitrary join timeouts);
- the unproven-morphism exercise step has no per-cycle ceiling;
- composable-path discovery exhausts the finite graph without a node cap or
  breadth slices;
- no arbitrary file-size ceiling in the estate scanner;
- the scheduled task registration carries a causally justified 45-minute
  liveness limit (the task-level bound is the sole external guard after the
  internal driver-scan timeout was removed).
"""
import os
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8", errors="replace") as f:
        return f.read()


class NoArbitraryTimeoutFences(unittest.TestCase):
    def test_native_probe_has_no_timeout(self):
        s = read("system.py")
        self.assertIn("result = subprocess.run(cmd, capture_output=True, text=True)", s)
        self.assertNotIn("subprocess.run(cmd, capture_output=True, text=True, timeout=3)", s)

    def test_self_drive_driver_scan_has_no_timeout(self):
        s = read(os.path.join("Core", "self_drive.py"))
        self.assertNotIn("timeout=20", s)

    def test_spartan_adapter_has_no_default_timeout(self):
        s = read("spartan_full_adapter.py")
        self.assertNotIn("timeout: int = 300", s)

    def test_scheduled_task_has_justified_execution_time_limit(self):
        s = read(os.path.join("Scripts", "Register-SelfDriveTask.ps1"))
        self.assertIn("[TimeSpan]::FromMinutes(45)", s)
        self.assertNotIn("[TimeSpan]::Zero", s)
        self.assertIn("ExecutionTimeLimit = 'PT45M'", s)
        x = read(os.path.join("Scripts", "BlueprintGenesis-M001-SelfDrive-Autonomous.xml"))
        self.assertIn("<ExecutionTimeLimit>PT45M</ExecutionTimeLimit>", x)
        self.assertNotIn("<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>", x)

    def test_no_arbitrary_thread_join_timeouts(self):
        for rel in ("god_mode.py", "god_mode_continuous.py", os.path.join("Core", "autonomous_integration.py")):
            s = read(rel)
            self.assertNotIn(".join(timeout=", s, rel)


class DeterministicStop(unittest.TestCase):
    def test_cloud_glory_runner_stops_promptly(self):
        from Core.autonomous_integration import CloudGloryRunner
        from types import SimpleNamespace

        class _Engine:
            def run_cycle(self):
                time.sleep(0.01)
                return SimpleNamespace(treasures_acquired=0, monsters_detected=0,
                                       synthesis_count=0, excelsior_fidelity=0.5, cycle=1)

        r = CloudGloryRunner(_Engine(), interval=3600.0)
        r.augmenter = SimpleNamespace(research_and_inject=lambda cycle: {"researched": False})
        r.start()
        time.sleep(0.2)
        t0 = time.time()
        r.stop()
        self.assertLess(time.time() - t0, 5.0)   # was up to 30s (join timeout) + 3600s interval wait
        self.assertFalse(r.thread.is_alive())

    def test_continuous_cycle_stops_promptly(self):
        from god_mode_continuous import GodModeContinuous
        g = GodModeContinuous.__new__(GodModeContinuous)
        g.running = True
        g.cycle_interval = 3600
        g._cycle_stop = threading.Event()
        g._run_maintenance_cycle = lambda: None
        t = threading.Thread(target=g._continuous_cycle, daemon=True)
        g.cycle_thread = t
        t.start()
        time.sleep(0.15)
        t0 = time.time()
        g.stop_continuous_cycle()
        self.assertLess(time.time() - t0, 5.0)
        self.assertFalse(t.is_alive())


class NoArbitraryCeilings(unittest.TestCase):
    def test_exercise_step_has_no_per_cycle_ceiling(self):
        s = read(os.path.join("Core", "autonomous_integration.py"))
        self.assertNotIn("MAX_EXERCISE", s)

    def test_scanner_has_no_file_size_ceiling(self):
        self.assertNotIn("100_000_000", read("god_mode_continuous.py"))

    def test_path_discovery_has_no_node_cap_or_breadth_slices(self):
        s = read(os.path.join("Core", "mathematics", "deep_cross_transfer.py"))
        self.assertNotIn("max_nodes", s)
        self.assertNotIn("target_incoming[:20]", s)
        self.assertNotIn(")[:30]", s)

    def test_path_discovery_exhausts_chain_beyond_old_node_cap(self):
        from Core.mathematics.transfer_learning import (
            Capability, CapabilityMorphism, TransferDirection, TransferEngine)
        from Core.mathematics.deep_cross_transfer import create_recursive_transfer_discovery

        def cap(name):
            return Capability(name=name, faculty="test", description=name,
                              input_contract="in", output_contract="out",
                              requires=(), provides=(), version="1.0")

        te = TransferEngine()
        caps = [cap(f"N{i}") for i in range(520)]
        for a, b in zip(caps, caps[1:]):
            te.register_morphism(CapabilityMorphism(
                source_capability=a, target_capability=b,
                direction=TransferDirection.FORWARD,
                transfer_function=lambda v: v, fidelity=0.9))
        discover = create_recursive_transfer_discovery(te)
        # 519 hops: the old hard cap of 500 explored nodes could never reach this.
        m = discover("N0", "N519")
        self.assertIsNotNone(m)
        self.assertEqual(m.target_capability.name, "N519")


if __name__ == "__main__":
    unittest.main(verbosity=2)
