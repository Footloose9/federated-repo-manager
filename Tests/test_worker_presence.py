import tempfile
import unittest
from pathlib import Path

from Core.coordination.worker_presence import (
    current_worker_registry,
    evaluate_worker_presence,
    mark_expired_worker_presence_stale,
    register_or_refresh_worker_presence,
)
from Core.coordination.sqlite_store import ProjectBrainStore


WORKER_ID = "PB_WORKER:PRESENCE:001"
SUBJECT_ID = "SUBJECT:PROJECT_BRAIN:001"
DOMAIN_ID = "PROJECT_BRAIN_CONTROL_PLANE"


def check_in(*, session_id="SESSION:1", process_id="PROCESS:1"):
    return {
        "schema": "PB_WORKER_CHECK_IN_V1",
        "worker_id": WORKER_ID,
        "session_id": session_id,
        "process_id": process_id,
        "domain_scope": [DOMAIN_ID],
        "supported_capabilities": ["IMPLEMENT", "RETRIEVE"],
        "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
        "constraints": {
            "allowed_domains": [DOMAIN_ID],
            "available_providers": ["LOCAL_TEST"],
            "denied_collision_scopes": [],
        },
        "authority_granted": False,
    }


def capacity():
    return {
        "worker_id": WORKER_ID,
        "max_active_batons": 2,
        "max_mutating_batons": 1,
    }


class WorkerPresenceTests(unittest.TestCase):
    def make(self):
        td = tempfile.TemporaryDirectory()
        store = ProjectBrainStore(Path(td.name) / "brain.db")
        store.initialize()
        return td, store

    def register(self, store, *, hb="2026-09-23T14:00:00Z", exp="2026-09-23T15:00:00Z"):
        return register_or_refresh_worker_presence(
            store,
            worker_check_in=check_in(),
            subject_id=SUBJECT_ID,
            domain_id=DOMAIN_ID,
            heartbeat_at_utc=hb,
            expires_at_utc=exp,
            capacity_profile=capacity(),
        )

    def test_register_presence_and_registry(self):
        td, store = self.make()
        out = self.register(store)
        self.assertEqual(out["status"], "ACTIVE")
        registry = current_worker_registry(store, now_utc="2026-09-23T14:30:00Z")
        self.assertEqual(registry["status"], "PASS")
        self.assertEqual(registry["worker_count"], 1)
        self.assertEqual(registry["workers"][0]["worker_id"], WORKER_ID)
        self.assertEqual(registry["workers"][0]["max_active_batons"], 2)
        td.cleanup()

    def test_expired_presence_is_candidate_without_mutation(self):
        td, store = self.make()
        self.register(store)
        out = evaluate_worker_presence(
            store,
            worker_id=WORKER_ID,
            now_utc="2026-09-23T15:00:00Z",
        )
        self.assertEqual(out["status"], "STALE_RECOVERY_CANDIDATE")
        self.assertFalse(out["dispatch_eligible"])
        self.assertFalse(out["mutation_performed"])
        td.cleanup()

    def test_mark_stale_emits_event_without_reassignment(self):
        td, store = self.make()
        self.register(store)
        out = mark_expired_worker_presence_stale(
            store,
            worker_id=WORKER_ID,
            now_utc="2026-09-23T15:01:00Z",
            observed_main_ref="main@abc",
        )
        self.assertEqual(out["status"], "WORKER_MARKED_STALE")
        self.assertFalse(out["lease_reassignment_performed"])
        event = store.get_event(out["event_id"])
        self.assertEqual(event["event_type"], "WORK_BLOCKED")
        self.assertEqual(event["observed_main_ref"], "main@abc")
        self.assertTrue(event["reselection_required"])
        registry = current_worker_registry(store, now_utc="2026-09-23T15:01:00Z")
        self.assertEqual(registry["worker_count"], 0)
        td.cleanup()

    def test_stale_mark_requires_currentness_before_mutation(self):
        td, store = self.make()
        self.register(store)
        out = mark_expired_worker_presence_stale(
            store,
            worker_id=WORKER_ID,
            now_utc="2026-09-23T15:01:00Z",
            observed_main_ref="",
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "OBSERVED_MAIN_REF_REQUIRED")
        registry = current_worker_registry(store, now_utc="2026-09-23T15:01:00Z")
        self.assertEqual(registry["stale_recovery_candidates"], [WORKER_ID])
        self.assertEqual(registry["stale_workers"][0]["worker_id"], WORKER_ID)
        self.assertEqual(registry["stale_workers"][0]["session_id"], "SESSION:1")
        td.cleanup()

    def test_live_presence_cannot_be_marked_stale(self):
        td, store = self.make()
        self.register(store)
        out = mark_expired_worker_presence_stale(
            store,
            worker_id=WORKER_ID,
            now_utc="2026-09-23T14:59:59Z",
            observed_main_ref="main@abc",
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "WORKER_PRESENCE_NOT_EXPIRED")
        td.cleanup()

    def test_refresh_updates_session_and_expiry(self):
        td, store = self.make()
        self.register(store)
        out = register_or_refresh_worker_presence(
            store,
            worker_check_in=check_in(session_id="SESSION:2", process_id="PROCESS:2"),
            subject_id=SUBJECT_ID,
            domain_id=DOMAIN_ID,
            heartbeat_at_utc="2026-09-23T14:45:00Z",
            expires_at_utc="2026-09-23T15:45:00Z",
            capacity_profile=capacity(),
        )
        self.assertEqual(out["status"], "ACTIVE")
        presence = store.get_object(out["presence_id"])
        self.assertEqual(presence["session_id"], "SESSION:2")
        self.assertEqual(presence["process_id"], "PROCESS:2")
        self.assertEqual(presence["expires_at_utc"], "2026-09-23T15:45:00Z")
        td.cleanup()

    def test_capacity_profile_must_match_worker(self):
        td, store = self.make()
        bad = capacity()
        bad["worker_id"] = "PB_WORKER:OTHER"
        out = register_or_refresh_worker_presence(
            store,
            worker_check_in=check_in(),
            subject_id=SUBJECT_ID,
            domain_id=DOMAIN_ID,
            heartbeat_at_utc="2026-09-23T14:00:00Z",
            expires_at_utc="2026-09-23T15:00:00Z",
            capacity_profile=bad,
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "CAPACITY_PROFILE_WORKER_MISMATCH")
        td.cleanup()

    def test_expiry_must_be_future(self):
        td, store = self.make()
        out = register_or_refresh_worker_presence(
            store,
            worker_check_in=check_in(),
            subject_id=SUBJECT_ID,
            domain_id=DOMAIN_ID,
            heartbeat_at_utc="2026-09-23T15:00:00Z",
            expires_at_utc="2026-09-23T15:00:00Z",
            capacity_profile=capacity(),
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "PRESENCE_EXPIRY_MUST_BE_FUTURE")
        td.cleanup()


if __name__ == "__main__":
    unittest.main()
