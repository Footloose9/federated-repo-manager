from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from root_security_pulse_fabric_r001 import SecurityPulseFabricRefused, build_component_pulse_fabric


class SecurityPulseFabricTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="root-security-pulse-")
        self.source = Path(self.temp.name) / "source.txt"
        self.source.write_text("source-bound", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def build(self, components):
        return build_component_pulse_fabric(
            components=components,
            source_paths={"TEST_SOURCE": self.source},
            generation=1,
            observed_at_utc="2026-11-08T22:00:00Z",
        )

    def test_peer_observed_retired_components_are_non_authoritative(self):
        fabric = self.build([
            {"component_id": "RUNNER", "observer_id": "BRIDGE", "observes": ["BRIDGE"], "lifecycle_state": "RETIRED", "observation_status": "PASS"},
            {"component_id": "BRIDGE", "observer_id": "RUNNER", "observes": ["RUNNER", "CONSUMER"], "lifecycle_state": "RETIRED", "observation_status": "PASS"},
            {"component_id": "CONSUMER", "observer_id": "BRIDGE", "observes": ["CUSTODY"], "lifecycle_state": "RETIRED", "observation_status": "PASS"},
            {"component_id": "CUSTODY", "observer_id": "CONSUMER", "observes": ["CONSUMER"], "lifecycle_state": "RETIRED", "observation_status": "PASS"},
        ])
        self.assertTrue(fabric["observer_coverage"]["all_components_peer_observed"])
        self.assertEqual(fabric["observer_coverage"]["edge_count"], 5)
        self.assertEqual(fabric["lifecycle_findings"], [])
        self.assertEqual(fabric["retirement_effects_performed"], 0)
        self.assertFalse(fabric["dispatchable"])
        self.assertEqual(fabric["authority_effect"], "NONE")

    def test_stale_worker_is_flagged_for_review_without_auto_retirement(self):
        fabric = self.build([
            {"component_id": "OBSERVER", "observer_id": "WORKER", "observes": ["WORKER"], "lifecycle_state": "ACTIVE", "observation_status": "PASS"},
            {"component_id": "WORKER", "observer_id": "OBSERVER", "observes": ["OBSERVER"], "lifecycle_state": "STALE", "observation_status": "STALE"},
        ])
        self.assertEqual(fabric["lifecycle_findings"][0]["disposition"], "REVIEW_REQUIRED_NO_AUTO_RETIRE")
        self.assertEqual(fabric["retirement_effects_performed"], 0)
        self.assertFalse(fabric["root_native_acceptance"])

    def test_missing_peer_and_duplicate_component_fail_closed(self):
        with self.assertRaisesRegex(SecurityPulseFabricRefused, "PULSE_FABRIC_OBSERVER_MISSING"):
            self.build([
                {"component_id": "RUNNER", "observer_id": "MISSING", "observes": [], "lifecycle_state": "ACTIVE", "observation_status": "PASS"},
            ])
        with self.assertRaisesRegex(SecurityPulseFabricRefused, "PULSE_FABRIC_DUPLICATE_COMPONENT"):
            self.build([
                {"component_id": "RUNNER", "observer_id": "BRIDGE", "observes": ["BRIDGE"], "lifecycle_state": "ACTIVE", "observation_status": "PASS"},
                {"component_id": "RUNNER", "observer_id": "BRIDGE", "observes": ["BRIDGE"], "lifecycle_state": "ACTIVE", "observation_status": "PASS"},
                {"component_id": "BRIDGE", "observer_id": "RUNNER", "observes": ["RUNNER"], "lifecycle_state": "ACTIVE", "observation_status": "PASS"},
            ])


if __name__ == "__main__":
    unittest.main(verbosity=2)
