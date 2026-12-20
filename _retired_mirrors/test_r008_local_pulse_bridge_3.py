from __future__ import annotations

import unittest
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from root_local_pulse_bridge_r008 import PulseBridgeRefused, build_receipt, build_snapshot
from root_security_pulse_fabric_r001 import build_component_pulse_fabric


def snapshot(**overrides):
    value = {
        "schema": "BG_ROOT_LOCAL_PULSE_BRIDGE_R008_V1",
        "pulse_id": "ROOT_PULSE_OBSERVATION:A",
        "dispatchable": False,
        "authority_effect": "NONE",
        "observations": {
            "root_local_cycle": {"completed": 0},
            "native_trust_gap": {"root_native_acceptance": False},
            "learning_authority_gap": {"native_librarian_ack": "NOT_ESTABLISHED"},
            "next_work": {"next_work": {"decision": "EMPTY", "next_work_not_a_grant": True}},
        },
        "recommendations": [{"dispatchable": False}],
        "human_gates": [{"actionable": False}],
    }
    value.update(overrides)
    return value


class LocalPulseBridgeTests(unittest.TestCase):
    def lifecycle(self):
        with tempfile.TemporaryDirectory(prefix="root-pulse-lifecycle-") as temp:
            source = Path(temp) / "source.txt"
            source.write_text("source-bound", encoding="utf-8")
            return build_component_pulse_fabric(
                components=[
                    {"component_id": "RUNNER", "observer_id": "BRIDGE", "observes": ["BRIDGE"], "lifecycle_state": "ACTIVE_SUPPORTING", "observation_status": "PASS"},
                    {"component_id": "BRIDGE", "observer_id": "RUNNER", "observes": ["RUNNER"], "lifecycle_state": "SUPERSEDED_ARCHIVABLE", "observation_status": "PASS", "evidence": {"preserve_evidence": True, "superseded_by": "NEW_BRIDGE"}},
                ],
                source_paths={"TEST_SOURCE": source},
                generation=2,
                observed_at_utc="2026-11-08T23:30:00Z",
            )

    def test_lifecycle_fabric_is_carried_into_root_pulse_without_dispatch(self):
        with tempfile.TemporaryDirectory(prefix="root-pulse-adapter-") as temp:
            adapter = Path(temp) / "adapter.py"
            adapter.write_text("adapter", encoding="utf-8")
            pulse = build_snapshot(
                consumer_id="ROOT_CONSUMER",
                mission_id="ROOT_MISSION",
                root_local_cycle={"completed": 1},
                native_trust_gap={"native_root_acceptance": False},
                learning_authority_gap={"native_librarian_ack": "NOT_ESTABLISHED"},
                next_work={"next_work": {"decision": "NEXT", "next_work_not_a_grant": True}},
                adapter_source=adapter,
                lifecycle_fabric=self.lifecycle(),
            )
        self.assertIn("lifecycle_fabric", pulse["observations"])
        self.assertFalse(pulse["dispatchable"])
        self.assertEqual(pulse["authority_effect"], "NONE")

    def test_lifecycle_authority_promotion_is_refused(self):
        bad = self.lifecycle()
        bad["dispatchable"] = True
        with tempfile.TemporaryDirectory(prefix="root-pulse-adapter-") as temp:
            adapter = Path(temp) / "adapter.py"
            adapter.write_text("adapter", encoding="utf-8")
            with self.assertRaisesRegex(PulseBridgeRefused, "PULSE_LIFECYCLE_AUTHORITY_PROMOTION"):
                build_snapshot(
                    consumer_id="ROOT_CONSUMER",
                    mission_id="ROOT_MISSION",
                    root_local_cycle={"completed": 1},
                    native_trust_gap={"native_root_acceptance": False},
                    learning_authority_gap={"native_librarian_ack": "NOT_ESTABLISHED"},
                    next_work={"next_work": {"decision": "NEXT", "next_work_not_a_grant": True}},
                    adapter_source=adapter,
                    lifecycle_fabric=bad,
                )

    def test_unchanged_observation_is_not_duplicated(self):
        receipt = build_receipt(before=snapshot(), after=snapshot())
        self.assertEqual(receipt["disposition"], "NO_MATERIAL_CHANGE")
        self.assertFalse(receipt["dispatchable"])
        self.assertEqual(receipt["authority_effect"], "NONE")

    def test_changed_observation_is_reconciled(self):
        after = snapshot(
            pulse_id="ROOT_PULSE_OBSERVATION:B",
            observations={
                "root_local_cycle": {"completed": 1},
                "native_trust_gap": {"root_native_acceptance": False},
                "learning_authority_gap": {"native_librarian_ack": "NOT_ESTABLISHED"},
                "next_work": {"next_work": {"decision": "NEXT", "next_work_not_a_grant": True}},
            },
        )
        receipt = build_receipt(before=snapshot(), after=after)
        self.assertEqual(receipt["disposition"], "MATERIAL_CHANGE_OBSERVED")
        self.assertEqual({row["field"] for row in receipt["changes"]}, {"root_local_cycle", "next_work"})

    def test_native_or_dispatchable_promotion_is_refused(self):
        with self.assertRaisesRegex(PulseBridgeRefused, "PULSE_DISPATCH_PROMOTION"):
            build_receipt(before=snapshot(), after=snapshot(dispatchable=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
