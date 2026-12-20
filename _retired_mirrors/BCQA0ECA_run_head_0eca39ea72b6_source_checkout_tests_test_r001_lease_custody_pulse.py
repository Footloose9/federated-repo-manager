from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from root_lease_custody_pulse_r001 import (
    LeaseCustodyPulseRefused,
    build_lease_custody_observation,
)


def valid_payload() -> dict:
    return {
        "schema": "BG_ROOT_ACTIVE_LEASE_CUSTODY_RECONCILIATION_R016_V1",
        "classification": "OWNER_LOCAL_IMPORTED_NATIVE_READ_ONLY_EVIDENCE_NONCANONICAL",
        "native_envelope": {
            "lease_schema": "PB_LEASE_CUSTODY_INSPECTION_V1",
            "lease_status": "FOUND_AND_VERIFIED",
            "worker_schema": "PB_LOCAL_BRIDGE_TOOL_RESULT_V1",
            "worker_status": "PASS",
            "authority_effect": "NONE",
            "control_plane_effect": "READ_ONLY",
        },
        "lease": {
            "lease_id": "LEASE:test",
            "task_id": "TASK:test",
            "lease_status": "ACTIVE",
            "dispatch_state": "OCCUPIED",
            "lifecycle_state": "ACTIVE",
            "custodian_worker_id": "PB_WORKER:test",
            "session_id": None,
            "heartbeat_at_utc": None,
            "collision_scope": ["PB_COLLISION:test"],
            "execution_authority": False,
        },
        "custodian_presence": {
            "worker_id": "PB_WORKER:test",
            "liveness": "EXPIRED",
        },
        "reconciliation": {
            "automatic_reconciliation_performed": False,
            "required_native_transition": "EXACT_ORPHAN_GATE_MATERIALIZE_THEN_HUMAN_OWNER_DECISION_THEN_CANONICAL_RECONCILE",
        },
    }


class LeaseCustodyPulseTests(unittest.TestCase):
    def test_exact_orphan_is_projected_without_reconciliation(self):
        observation = build_lease_custody_observation(valid_payload())
        self.assertEqual(observation["status"], "REVIEW_REQUIRED_ORPHAN_GATE")
        self.assertEqual(observation["lifecycle_state"], "STALE")
        self.assertEqual(observation["findings"][0]["kind"], "ACTIVE_LEASE_WITH_EXPIRED_CUSTODIAN")
        self.assertFalse(observation["automatic_reconciliation_performed"])
        self.assertEqual(observation["authority_effect"], "NONE")

    def test_custodian_mismatch_is_refused(self):
        payload = valid_payload()
        payload["custodian_presence"]["worker_id"] = "PB_WORKER:other"
        with self.assertRaisesRegex(LeaseCustodyPulseRefused, "LEASE_CUSTODY_CUSTODIAN_MISMATCH"):
            build_lease_custody_observation(payload)

    def test_unqualified_envelope_is_refused(self):
        payload = valid_payload()
        payload["native_envelope"]["control_plane_effect"] = "WRITE"
        with self.assertRaisesRegex(LeaseCustodyPulseRefused, "LEASE_CUSTODY_NATIVE_ENVELOPE_INVALID"):
            build_lease_custody_observation(payload)

    def test_automatic_reconciliation_promotion_is_refused(self):
        payload = valid_payload()
        payload["reconciliation"]["automatic_reconciliation_performed"] = True
        with self.assertRaisesRegex(LeaseCustodyPulseRefused, "LEASE_CUSTODY_AUTO_RECONCILIATION_PROMOTION"):
            build_lease_custody_observation(payload)

    def test_execution_authority_promotion_is_refused(self):
        payload = valid_payload()
        payload["lease"]["execution_authority"] = True
        with self.assertRaisesRegex(LeaseCustodyPulseRefused, "LEASE_CUSTODY_NOT_ACTIVE_OCCUPIED"):
            build_lease_custody_observation(payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
