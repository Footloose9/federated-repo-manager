#!/usr/bin/env python3
import hashlib
from pathlib import Path
import tempfile
import unittest

from Core.coordination.worker_presence_sidecar import (
    current_sidecar_worker_registry,
    register_or_refresh_sidecar_presence,
    revoke_sidecar_presence,
)
from Core.coordination.sqlite_store import ProjectBrainStore


def check_in(session="SESSION:1", process="PROCESS:1"):
    return {
        "schema": "PB_WORKER_CHECK_IN_V1",
        "worker_id": "WORKER:1",
        "session_id": session,
        "process_id": process,
        "domain_scope": ["PROJECT_BRAIN_PLATFORM"],
        "supported_capabilities": ["RETRIEVE", "IMPLEMENT"],
        "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
        "constraints": {
            "allowed_domains": ["PROJECT_BRAIN_PLATFORM"],
            "available_providers": [],
            "denied_collision_scopes": [],
        },
        "authority_granted": False,
    }


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class WorkerPresenceSidecarTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sidecar = self.root / "worker-presence.sqlite"
        self.brain = self.root / "brain.sqlite"
        store = ProjectBrainStore(self.brain)
        store.initialize()

    def tearDown(self):
        self.temp.cleanup()

    def register(self, *, hb="2026-09-24T20:00:00Z", exp="2026-09-24T20:02:00Z"):
        return register_or_refresh_sidecar_presence(
            self.sidecar,
            worker_check_in=check_in(),
            subject_id="PB_SUBJECT:TEST",
            domain_id="PROJECT_BRAIN_PLATFORM",
            heartbeat_at_utc=hb,
            expires_at_utc=exp,
            max_active_batons=2,
            max_mutating_batons=1,
        )

    def test_heartbeat_does_not_mutate_canonical_brain_store(self):
        before = sha(self.brain)
        out = self.register()
        after = sha(self.brain)
        self.assertEqual(before, after)
        self.assertFalse(out["canonical_brain_store_mutated"])
        self.assertEqual("ACTIVE", out["status"])

    def test_active_registry_contains_matching_session(self):
        self.register()
        registry = current_sidecar_worker_registry(
            self.sidecar,
            now_utc="2026-09-24T20:01:00Z",
        )
        self.assertEqual("PASS", registry["status"])
        self.assertEqual("LOCAL_SIDECAR_SQLITE", registry["registry_source"])
        self.assertEqual(1, registry["worker_count"])
        self.assertEqual("SESSION:1", registry["workers"][0]["session_id"])
        self.assertEqual(0, registry["stale_worker_count"])

    def test_expired_presence_moves_to_stale_without_release(self):
        self.register()
        registry = current_sidecar_worker_registry(
            self.sidecar,
            now_utc="2026-09-24T20:03:00Z",
        )
        self.assertEqual(0, registry["worker_count"])
        self.assertEqual(1, registry["stale_worker_count"])
        self.assertEqual("WORKER:1", registry["stale_workers"][0]["worker_id"])

    def test_refresh_can_rotate_session_and_process(self):
        self.register()
        out = register_or_refresh_sidecar_presence(
            self.sidecar,
            worker_check_in=check_in("SESSION:2", "PROCESS:2"),
            subject_id="PB_SUBJECT:TEST",
            domain_id="PROJECT_BRAIN_PLATFORM",
            heartbeat_at_utc="2026-09-24T20:01:00Z",
            expires_at_utc="2026-09-24T20:04:00Z",
            max_active_batons=2,
            max_mutating_batons=1,
        )
        self.assertEqual("SESSION:2", out["session_id"])
        registry = current_sidecar_worker_registry(
            self.sidecar,
            now_utc="2026-09-24T20:02:00Z",
        )
        self.assertEqual("SESSION:2", registry["workers"][0]["session_id"])
        self.assertEqual("PROCESS:2", registry["workers"][0]["process_id"])

    def test_revoke_removes_worker_from_active_registry(self):
        self.register()
        out = revoke_sidecar_presence(
            self.sidecar,
            worker_id="WORKER:1",
            revoked_at_utc="2026-09-24T20:01:00Z",
        )
        self.assertEqual("REVOKED", out["status"])
        registry = current_sidecar_worker_registry(
            self.sidecar,
            now_utc="2026-09-24T20:01:30Z",
        )
        self.assertEqual(0, registry["worker_count"])
        self.assertEqual(0, registry["stale_worker_count"])


if __name__ == "__main__":
    unittest.main()
