#!/usr/bin/env python3
import unittest

from Core.coordination.work_intent_presence_binding import bind_work_intent_to_presence


def event():
    return {
        "schema": "PB_SESSION_COORDINATION_EVENT_V1",
        "event_id": "EVENT:1",
        "event_type": "WORK_INTENT",
        "session_id": "SESSION:1",
        "process_id": "PROCESS:1",
        "work_id": "WORK:1",
        "observed_main_ref": "main@test",
        "emitted_at_utc": "2026-09-24T20:00:00Z",
        "source_refs": ["SRC:1"],
        "collision_scopes": ["SCOPE:1"],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def registry():
    return {
        "schema": "PB_WORKER_PRESENCE_REGISTRY_V1",
        "status": "PASS",
        "workers": [
            {
                "worker_id": "WORKER:1",
                "session_id": "SESSION:1",
                "process_id": "PROCESS:1",
                "presence_id": "PB_WORKER_PRESENCE_SIDECAR:abc",
                "expires_at_utc": "2026-09-24T20:02:00Z",
            }
        ],
        "stale_workers": [],
        "stale_recovery_candidates": [],
        "worker_count": 1,
    }


class WorkIntentPresenceBindingTests(unittest.TestCase):
    def test_active_presence_binds_work_intent(self):
        out = bind_work_intent_to_presence(
            work_intent_event=event(),
            worker_registry=registry(),
        )
        self.assertEqual("BOUND", out["status"])
        self.assertEqual("WORKER:1", out["worker_id"])
        self.assertIn(
            "PB_WORKER_PRESENCE_SIDECAR:abc",
            out["bound_event"]["related_refs"],
        )
        self.assertFalse(out["automatic_release_on_expiry"])
        self.assertTrue(out["expiry_requires_reconciliation"])
        self.assertFalse(out["authority_granted"])

    def test_missing_presence_fails_closed(self):
        r = registry()
        r["workers"] = []
        r["worker_count"] = 0
        out = bind_work_intent_to_presence(
            work_intent_event=event(),
            worker_registry=r,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("ACTIVE_WORKER_PRESENCE_REQUIRED", out["reason"])

    def test_process_mismatch_fails_closed(self):
        r = registry()
        r["workers"][0]["process_id"] = "OTHER"
        out = bind_work_intent_to_presence(
            work_intent_event=event(),
            worker_registry=r,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("ACTIVE_WORKER_PRESENCE_REQUIRED", out["reason"])


if __name__ == "__main__":
    unittest.main()
