import copy
import unittest

from root_owned_recovery_consumer_r001 import (
    admit_result,
    consume_recovery_plan,
    selective_rollback,
    state_digest,
)
from root_owned_work_recovery_r001 import reconcile_unfinished_work


NOW = "2026-10-29T00:00:00Z"


def expired_lease():
    return {
        "lease_id": "L1",
        "lease_status": "ACTIVE",
        "acquired_at_utc": "2026-10-28T23:00:00Z",
        "heartbeat_at_utc": "2026-10-28T23:01:00Z",
        "expires_at_utc": "2026-10-28T23:05:00Z",
    }


def dev_context():
    return {
        "mode": "OWNER_LOCAL_NONCANONICAL_DEVELOPMENT",
        "development_transition_authorized": True,
        "protected_store_mutation": False,
        "native_effect_authorized": False,
        "authenticated_native_interface": False,
    }


class RootOwnedRecoveryConsumerTests(unittest.TestCase):
    def state(self):
        return {
            "work_items": [{"work_id": "W", "status": "OPEN"}],
            "attempts": [{
                "work_id": "W",
                "attempt_id": "A1",
                "worker_id": "worker-a",
                "lease_id": "L1",
                "fencing_generation": 1,
                "result_status": "PARTIAL",
            }],
            "leases": [expired_lease()],
            "results": [{
                "attempt_id": "A1",
                "effect_state": "NO_EFFECT_PROVEN",
                "remaining_scope": "scope-remaining",
            }],
            "reselection_decisions": [{"decision_id": "D1", "decision": "RESELECT"}],
        }

    def plan(self, state):
        return reconcile_unfinished_work(
            work_items=state["work_items"],
            attempts=state["attempts"],
            leases=state["leases"],
            results=state["results"],
            reselection_decisions=state["reselection_decisions"],
            now_utc=NOW,
        )

    def test_consumes_dev_recovery_and_preserves_progress(self):
        before = self.state()
        out = consume_recovery_plan(self.plan(before), before, authority_context=dev_context())
        self.assertEqual(out["status"], "CONSUMED_IN_DEV")
        self.assertFalse(out["protected_store_mutated"])
        self.assertEqual(out["receipt"]["transition_count"], 1)
        self.assertEqual(out["receipt"]["fenced_attempt_ids"], ["A1"])
        self.assertEqual(out["state"]["work_items"][0]["status"], "OPEN")
        successor = out["state"]["attempts"][-1]
        self.assertEqual(successor["attempt_status"], "RECOVERY_READY")
        self.assertEqual(successor["remaining_scope"], "scope-remaining")
        self.assertIsNone(successor["lease_id"])
        self.assertFalse(successor["dispatch_authorized"])
        self.assertTrue(out["state"]["reselection_decisions"][0]["consumed"])

    def test_replay_is_idempotent_and_stale_worker_is_fenced(self):
        before = self.state()
        plan = self.plan(before)
        first = consume_recovery_plan(plan, before, authority_context=dev_context())
        late = admit_result(
            first["state"],
            work_id="W",
            attempt_id="A1",
            fencing_generation=1,
            result={"effect_state": "NO_EFFECT_PROVEN"},
        )
        self.assertEqual(late["status"], "REJECTED_STALE_FENCED")
        replay = consume_recovery_plan(plan, first["state"], authority_context=dev_context())
        self.assertEqual(replay["status"], "IDEMPOTENT_REPLAY")
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(replay["receipt"], first["receipt"])
        self.assertEqual(state_digest(replay["state"]), state_digest(first["state"]))

    def test_selective_rollback_restores_only_dev_transition(self):
        before = self.state()
        plan = self.plan(before)
        out = consume_recovery_plan(plan, before, authority_context=dev_context())
        rollback = selective_rollback(out["state"], out["receipt"], before)
        self.assertEqual(rollback["status"], "ROLLED_BACK_IN_DEV")
        self.assertTrue(rollback["rolled_back"])
        self.assertEqual(state_digest(rollback["state"]), state_digest(before))
        self.assertFalse(rollback["protected_store_mutated"])

    def test_source_change_and_missing_dev_authority_fail_closed(self):
        before = self.state()
        plan = self.plan(before)
        changed = copy.deepcopy(before)
        changed["results"][0]["remaining_scope"] = "changed"
        with self.assertRaisesRegex(ValueError, "RECOVERY_PLAN_SOURCE_CHANGED"):
            consume_recovery_plan(plan, changed, authority_context=dev_context())
        blocked = consume_recovery_plan(
            plan,
            before,
            authority_context={"mode": "OWNER_LOCAL_NONCANONICAL_DEVELOPMENT"},
        )
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertFalse(blocked["protected_store_mutated"])


if __name__ == "__main__":
    unittest.main()
