#!/usr/bin/env python3
import unittest

from Core.coordination.universal_worker_presence import project_universal_worker_presence


def local_registry():
    return {
        "schema": "PB_WORKER_PRESENCE_REGISTRY_V1",
        "status": "PASS",
        "workers": [
            {
                "worker_id": "WORKER:LOCAL",
                "session_id": "SESSION:LOCAL",
                "process_id": "PROCESS:LOCAL",
                "subject_id": "SUBJECT:1",
                "domain_id": "ROOT",
                "domain_scope": ["ROOT"],
                "supported_capabilities": ["IMPLEMENT", "VERIFY"],
                "heartbeat_at_utc": "2026-09-25T04:00:00Z",
                "expires_at_utc": "2026-09-25T04:10:00Z",
                "source_class": "LOCAL_HIVE_PROVIDER_WORKER",
                "presence_id": "PB_WORKER_PRESENCE_SIDECAR:LOCAL",
                "max_active_batons": 2,
                "max_mutating_batons": 1,
            }
        ],
        "stale_workers": [],
        "worker_count": 1,
        "stale_worker_count": 0,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def hosted(
    *,
    worker_id="WORKER:HOSTED",
    session_id="SESSION:HOSTED",
    process_id="PROCESS:HOSTED",
    subject_id="SUBJECT:2",
    domain_id="ROOT",
    expiry="2026-09-25T04:10:00Z",
    status="VERIFIED_BY_ADAPTER",
):
    return {
        "schema": "PB_HOSTED_WORKER_PRESENCE_ATTESTATION_V1",
        "status": status,
        "worker_id": worker_id,
        "session_id": session_id,
        "process_id": process_id,
        "subject_id": subject_id,
        "domain_id": domain_id,
        "domain_scope": [domain_id],
        "supported_capabilities": ["VERIFY"],
        "heartbeat_at_utc": "2026-09-25T04:00:00Z",
        "expires_at_utc": expiry,
        "adapter_verification_ref": "ADAPTER:VERIFY:1",
        "source_class": "HOSTED_CHAT_ADAPTER",
        "max_active_batons": 1,
        "max_mutating_batons": 0,
    }


class UniversalWorkerPresenceTests(unittest.TestCase):
    def test_local_and_hosted_workers_project_together(self):
        out = project_universal_worker_presence(
            local_registry=local_registry(),
            hosted_attestations=[hosted()],
            now_utc="2026-09-25T04:01:00Z",
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual(2, out["worker_count"])
        self.assertEqual(
            ["WORKER:HOSTED", "WORKER:LOCAL"],
            [row["worker_id"] for row in out["workers"]],
        )
        self.assertFalse(out["authority_granted"])
        self.assertFalse(out["automatic_release_performed"])

    def test_expired_hosted_attestation_becomes_stale_not_released(self):
        out = project_universal_worker_presence(
            local_registry=None,
            hosted_attestations=[hosted(expiry="2026-09-25T04:00:00Z")],
            now_utc="2026-09-25T04:01:00Z",
        )
        self.assertEqual(0, out["worker_count"])
        self.assertEqual(1, out["stale_worker_count"])
        self.assertFalse(out["automatic_release_performed"])
        self.assertFalse(out["reassignment_performed"])

    def test_unverified_hosted_attestation_is_invalid_not_active(self):
        out = project_universal_worker_presence(
            local_registry=None,
            hosted_attestations=[hosted(status="SELF_ASSERTED")],
            now_utc="2026-09-25T04:01:00Z",
        )
        self.assertEqual(0, out["worker_count"])
        self.assertEqual(1, out["invalid_source_count"])

    def test_same_identity_compatible_sources_merge(self):
        registry = local_registry()
        attestation = hosted(
            worker_id="WORKER:LOCAL",
            session_id="SESSION:LOCAL",
            process_id="PROCESS:LOCAL",
            subject_id="SUBJECT:1",
            domain_id="ROOT",
        )
        out = project_universal_worker_presence(
            local_registry=registry,
            hosted_attestations=[attestation],
            now_utc="2026-09-25T04:01:00Z",
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual(1, out["worker_count"])
        worker = out["workers"][0]
        self.assertEqual(
            ["IMPLEMENT", "VERIFY"],
            worker["supported_capabilities"],
        )
        self.assertIn("ADAPTER:VERIFY:1", worker["presence_refs"])

    def test_same_identity_conflicting_subject_fails_to_active_conflict(self):
        registry = local_registry()
        attestation = hosted(
            worker_id="WORKER:LOCAL",
            session_id="SESSION:LOCAL",
            process_id="PROCESS:LOCAL",
            subject_id="SUBJECT:DIFFERENT",
            domain_id="ROOT",
        )
        out = project_universal_worker_presence(
            local_registry=registry,
            hosted_attestations=[attestation],
            now_utc="2026-09-25T04:01:00Z",
        )
        self.assertEqual("ATTENTION", out["status"])
        self.assertEqual(0, out["worker_count"])
        self.assertEqual(1, out["conflict_count"])
        self.assertEqual("PRESENCE_SOURCE_CONFLICT", out["conflicts"][0]["reason"])

    def test_invalid_local_registry_fails_closed(self):
        out = project_universal_worker_presence(
            local_registry={"schema": "WRONG", "status": "PASS"},
            hosted_attestations=[],
            now_utc="2026-09-25T04:01:00Z",
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("LOCAL_REGISTRY_INVALID", out["reason"])

    def test_presence_never_grants_authority(self):
        out = project_universal_worker_presence(
            local_registry=local_registry(),
            hosted_attestations=[],
            now_utc="2026-09-25T04:01:00Z",
        )
        self.assertFalse(out["authority_granted"])
        self.assertEqual("NONE", out["authority_effect"])
        self.assertEqual("COORDINATION_ONLY", out["control_plane_effect"])

    def test_completed_session_leaves_active_presence_without_releasing_work(self):
        coord = {
            "schema": "PB_SESSION_CLERICAL_PROJECTION_V1",
            "status": "PASS",
            "terminal_work": [{
                "work_id": "WORK:1",
                "session_id": "SESSION:LOCAL",
                "event_id": "EVENT:DONE",
                "state": "COMPLETE",
            }],
        }
        out = project_universal_worker_presence(
            local_registry=local_registry(),
            hosted_attestations=[],
            now_utc="2026-09-25T04:01:00Z",
            coordination_projection=coord,
        )
        self.assertEqual(0, out["worker_count"])
        self.assertEqual(1, out["completed_worker_count"])
        self.assertEqual("COMPLETED", out["completed_workers"][0]["lifecycle_state"])
        self.assertFalse(out["automatic_release_performed"])


if __name__ == "__main__":
    unittest.main()
