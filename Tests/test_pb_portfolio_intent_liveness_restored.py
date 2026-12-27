#!/usr/bin/env python3
import unittest

from Core.control_plane.portfolio_intent_liveness import (
    build_intent_presence_requirement,
    project_portfolio_intent_liveness,
)


def projection():
    return {
        "schema": "PB_SESSION_CLERICAL_PROJECTION_V1",
        "status": "PASS",
        "feed_revision": "REV:1",
        "active_work_intents": [
            {
                "work_id": "WORK:1",
                "session_id": "SESSION:1",
                "event_id": "EVENT:1",
                "collision_scopes": ["SCOPE:1"],
                "observed_main_ref": "main@test",
            }
        ],
        "terminal_work": [],
        "collision_warnings": [],
    }


def registry(*, active=None, stale=None):
    active = list(active or [])
    stale = list(stale or [])
    return {
        "schema": "PB_WORKER_PRESENCE_REGISTRY_V1",
        "status": "PASS",
        "workers": active,
        "stale_workers": stale,
        "stale_recovery_candidates": [row["worker_id"] for row in stale],
        "worker_count": len(active),
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


class PortfolioIntentLivenessTests(unittest.TestCase):
    def test_active_matching_presence_is_healthy_occupied(self):
        out = project_portfolio_intent_liveness(
            coordination_projection=projection(),
            worker_registry=registry(
                active=[
                    {
                        "worker_id": "WORKER:1",
                        "session_id": "SESSION:1",
                        "process_id": "PROCESS:1",
                        "presence_id": "PRESENCE:1",
                        "expires_at_utc": "2026-09-24T23:30:00Z",
                    }
                ]
            ),
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual("HEALTHY_OCCUPIED", out["intents"][0]["liveness_state"])
        self.assertEqual(1, out["healthy_occupied_count"])
        self.assertFalse(out["reconciliation_required"])
        self.assertTrue(out["safe_to_treat_all_active_intents_as_live"])
        self.assertFalse(out["automatic_release_performed"])

    def test_missing_presence_is_unbound_not_released(self):
        out = project_portfolio_intent_liveness(
            coordination_projection=projection(),
            worker_registry=registry(),
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual("UNBOUND_LIVENESS", out["intents"][0]["liveness_state"])
        self.assertEqual(1, out["unbound_liveness_count"])
        self.assertTrue(out["reconciliation_required"])
        self.assertFalse(out["work_released"])
        self.assertFalse(out["automatic_release_performed"])

    def test_completed_terminal_work_suppresses_prior_active_intent(self):
        p = projection()
        p["terminal_work"] = [
            {
                "work_id": "WORK:1",
                "state": "COMPLETE",
                "event_id": "EVENT:COMPLETE:1",
            }
        ]
        out = project_portfolio_intent_liveness(
            coordination_projection=p,
            worker_registry=registry(),
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual([], out["intents"])
        self.assertEqual(0, out["active_intent_count"])
        self.assertEqual(1, out["terminal_suppressed_count"])
        self.assertEqual(0, out["unbound_liveness_count"])
        self.assertFalse(out["reconciliation_required"])
        self.assertTrue(out["safe_to_treat_all_active_intents_as_live"])
        self.assertFalse(out["automatic_release_performed"])
        self.assertFalse(out["work_released"])

    def test_noncomplete_terminal_state_does_not_suppress_intent(self):
        p = projection()
        p["terminal_work"] = [{"work_id": "WORK:1", "state": "BLOCKED"}]
        out = project_portfolio_intent_liveness(
            coordination_projection=p,
            worker_registry=registry(),
        )
        self.assertEqual("UNBOUND_LIVENESS", out["intents"][0]["liveness_state"])
        self.assertEqual(0, out["terminal_suppressed_count"])
        self.assertTrue(out["reconciliation_required"])

    def test_expired_presence_is_stale_recovery_candidate(self):
        out = project_portfolio_intent_liveness(
            coordination_projection=projection(),
            worker_registry=registry(
                stale=[
                    {
                        "worker_id": "WORKER:1",
                        "session_id": "SESSION:1",
                        "process_id": "PROCESS:1",
                        "presence_id": "PRESENCE:1",
                        "expires_at_utc": "2026-09-24T22:00:00Z",
                    }
                ]
            ),
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual(
            "STALE_RECOVERY_CANDIDATE",
            out["intents"][0]["liveness_state"],
        )
        self.assertEqual("WORKER:1", out["intents"][0]["worker_id"])
        self.assertEqual(1, out["stale_recovery_candidate_count"])
        self.assertTrue(out["reconciliation_required"])
        self.assertFalse(out["automatic_release_performed"])

    def test_presence_requirement_binds_heartbeat_and_expiry(self):
        out = build_intent_presence_requirement(
            work_id="WORK:1",
            session_id="SESSION:1",
            worker_id="WORKER:1",
            heartbeat_seconds=30,
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual(30, out["heartbeat_seconds"])
        self.assertEqual(90, out["expiry_seconds"])
        self.assertTrue(out["required_before_durable_work_intent"])
        self.assertFalse(out["expiry_releases_work_automatically"])
        self.assertFalse(out["authority_granted"])

    def test_bad_registry_fails_closed(self):
        bad = registry()
        bad["schema"] = "WRONG"
        out = project_portfolio_intent_liveness(
            coordination_projection=projection(),
            worker_registry=bad,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("WORKER_REGISTRY_SCHEMA_MISMATCH", out["reason"])


if __name__ == "__main__":
    unittest.main()
