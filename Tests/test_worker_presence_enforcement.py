#!/usr/bin/env python3
import tempfile
from pathlib import Path
import unittest

from Core.coordination.worker_presence_enforcement import (
    classify_legacy_unbound_intent,
    prepare_enforced_work_intent,
)
from Core.coordination.worker_presence_sidecar import register_or_refresh_sidecar_presence

def event():
    return {
        "schema":"PB_SESSION_COORDINATION_EVENT_V1",
        "event_id":"E:1","event_type":"WORK_INTENT",
        "session_id":"SESSION:1","process_id":"PROCESS:1","work_id":"WORK:1",
        "observed_main_ref":"main@test","emitted_at_utc":"2026-09-24T20:00:00Z",
        "source_refs":["SRC:1"],"collision_scopes":["SCOPE:1"],
        "authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY",
    }

class PresenceEnforcementTests(unittest.TestCase):
    def test_local_presence_binds_exact_session_process(self):
        with tempfile.TemporaryDirectory() as td:
            store=Path(td)/"presence.sqlite"
            register_or_refresh_sidecar_presence(store,
                worker_check_in={"worker_id":"WORKER:1","session_id":"SESSION:1","process_id":"PROCESS:1",
                    "domain_scope":["ROOT"],"supported_capabilities":["IMPLEMENT"],"authority_granted":False},
                subject_id="SUBJECT:1",domain_id="ROOT",
                heartbeat_at_utc="2026-09-24T20:00:00Z",expires_at_utc="2026-09-24T20:10:00Z")
            out=prepare_enforced_work_intent(work_intent_event=event(),
                now_utc="2026-09-24T20:01:00Z",local_presence_store=store)
            self.assertEqual("BOUND_LOCAL",out["status"])
            self.assertEqual("WORKER:1",out["worker_id"])
            self.assertIn("PB_WORKER_PRESENCE_SIDECAR:",out["bound_event"]["related_refs"][0])

    def test_hosted_presence_uses_adapter_attestation_not_local_fabrication(self):
        att={"schema":"PB_HOSTED_WORKER_PRESENCE_ATTESTATION_V1","status":"VERIFIED_BY_ADAPTER",
             "worker_id":"HOSTED:1","session_id":"SESSION:1","process_id":"PROCESS:1",
             "expires_at_utc":"2026-09-24T20:10:00Z","adapter_verification_ref":"ADAPTER:VERIFY:1"}
        out=prepare_enforced_work_intent(work_intent_event=event(),
            now_utc="2026-09-24T20:01:00Z",hosted_attestation=att)
        self.assertEqual("BOUND_HOSTED",out["status"])
        self.assertEqual("HOSTED_ATTESTED",out["presence_class"])
        self.assertIn("PB_PRESENCE_CLASS:HOSTED_ATTESTED",out["bound_event"]["related_refs"])

    def test_expired_hosted_presence_fails_closed(self):
        att={"schema":"PB_HOSTED_WORKER_PRESENCE_ATTESTATION_V1","status":"VERIFIED_BY_ADAPTER",
             "worker_id":"HOSTED:1","session_id":"SESSION:1","process_id":"PROCESS:1",
             "expires_at_utc":"2026-09-24T20:00:00Z","adapter_verification_ref":"ADAPTER:VERIFY:1"}
        out=prepare_enforced_work_intent(work_intent_event=event(),
            now_utc="2026-09-24T20:01:00Z",hosted_attestation=att)
        self.assertEqual("FAIL_CLOSED",out["status"])
        self.assertEqual("HOSTED_ATTESTATION_EXPIRED",out["reason"])
    def test_legacy_unbound_requires_reconciliation_without_release(self):
        out=classify_legacy_unbound_intent(event())
        self.assertEqual("LEGACY_RECONCILIATION_REQUIRED",out["status"])
        self.assertFalse(out["automatic_release_performed"])
        self.assertFalse(out["reassignment_performed"])

    def test_exactly_one_presence_mode_required(self):
        out=prepare_enforced_work_intent(work_intent_event=event(),
            now_utc="2026-09-24T20:01:00Z")
        self.assertEqual("FAIL_CLOSED",out["status"])
        self.assertEqual("EXACTLY_ONE_PRESENCE_MODE_REQUIRED",out["reason"])

if __name__=="__main__":
    unittest.main()
