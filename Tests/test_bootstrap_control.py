import tempfile
import unittest
from pathlib import Path

from Core.coordination.sqlite_store import ProjectBrainStore
from Core.coordination.control import (
    BootstrapError, eligible_specialists, resolve_bootstrap,
    validate_future_skill_manifest, validate_specialist_registry,
    validate_specialist_return
)

def registry(active=True):
    return {
        "schema":"PB_SPECIALIST_REGISTRY_V1","version":"1.0.0",
        "specialists":[{
            "specialist_id":"LEGAL-V1","status":"ACTIVE" if active else "DISABLED",
            "domains":["LEGAL"],"capabilities":["DOMAIN_ANALYSIS"],
            "supported_outputs":["CLAIM","INFORMATION_GAP","NO_DELTA"],
            "prohibited_authority":["CANONICAL_WRITE"],
            "required_deterministic_services":["AUTHORITY_EVALUATION"],
            "allowed_privacy_classes":["SENSITIVE_DOMAIN","PROJECT_PRIVATE"],
            "priority":100
        },{
            "specialist_id":"GENERIC-V1","status":"ACTIVE",
            "domains":["LEGAL"],"capabilities":["DOMAIN_ANALYSIS"],
            "supported_outputs":["NO_DELTA"],
            "prohibited_authority":[],
            "required_deterministic_services":[],
            "allowed_privacy_classes":["PROJECT_PRIVATE"],
            "priority":10
        }]
    }

def request(**overrides):
    base={
        "schema":"PB_BOOTSTRAP_REQUEST_V1","request_id":"REQ-1","actor_id":"WORKER-1",
        "requested_capability":"DOMAIN_ANALYSIS","subject_id":"PERSON-1",
        "requested_domains":["LEGAL"],"query":"protected fact","max_context_chars":2000
    }
    base.update(overrides); return base

class BootstrapControlTest(unittest.TestCase):
    def make_store(self):
        td=tempfile.TemporaryDirectory()
        s=ProjectBrainStore(Path(td.name)/"brain.db"); s.initialize()
        s.upsert_object({
            "object_id":"LEGAL-1","object_type":"CLAIM","subject_id":"PERSON-1",
            "domain_id":"LEGAL","privacy_class":"SENSITIVE_DOMAIN",
            "epistemic_class":"USER_ASSERTION","text":"protected fact one"
        })
        s.upsert_object({
            "object_id":"LEGAL-OTHER","object_type":"CLAIM","subject_id":"PERSON-2",
            "domain_id":"LEGAL","privacy_class":"SENSITIVE_DOMAIN",
            "epistemic_class":"USER_ASSERTION","text":"protected fact other"
        })
        return td,s

    def grant(self,s,capability,grant_id):
        s.register_authority_grant({
            "grant_id":grant_id,"actor_id":"WORKER-1","subject_id":"PERSON-1",
            "domain_id":"LEGAL","capability":capability,"authorized_by":"HUMAN_OWNER"
        },audit_event_id="AUDIT-"+grant_id)

    def test_registry_validation_and_deterministic_selection(self):
        self.assertTrue(validate_specialist_registry(registry()))
        eligible,reasons=eligible_specialists(
            registry(),requested_capability="DOMAIN_ANALYSIS",
            requested_domains=["LEGAL"],privacy_classes=["PROJECT_PRIVATE"]
        )
        self.assertEqual([x["specialist_id"] for x in eligible],["LEGAL-V1","GENERIC-V1"])
        self.assertEqual(reasons["LEGAL-V1"],["ELIGIBLE"])

    def test_bootstrap_uses_current_durable_authority_not_caller_claim(self):
        td,s=self.make_store()
        with self.assertRaisesRegex(BootstrapError,"caller_declared_authority_forbidden"):
            resolve_bootstrap(s,request(authority_grant=True),registry())
        denied=resolve_bootstrap(s,request(request_id="REQ-DENY"),registry(),privacy_classes=["SENSITIVE_DOMAIN"])
        self.assertEqual(denied["decision"],"DENY")
        self.assertIsNone(denied["context_envelope"])
        self.grant(s,"DOMAIN_ANALYSIS","GRANT-DOMAIN")
        self.grant(s,"RETRIEVE","GRANT-RETRIEVE")
        allowed=resolve_bootstrap(s,request(request_id="REQ-ALLOW"),registry(),privacy_classes=["SENSITIVE_DOMAIN"])
        self.assertEqual(allowed["decision"],"ALLOW")
        self.assertEqual(allowed["selected_specialist_ids"],["LEGAL-V1"])
        self.assertEqual(allowed["authority_projection"]["source"],"CURRENT_DURABLE_AUTHORITY")
        self.assertEqual([x["object_id"] for x in allowed["context_envelope"]["context_items"]],["LEGAL-1"])
        td.cleanup()

    def test_revocation_between_bootstraps_is_observed(self):
        td,s=self.make_store()
        self.grant(s,"DOMAIN_ANALYSIS","GRANT-DOMAIN")
        self.grant(s,"RETRIEVE","GRANT-RETRIEVE")
        first=resolve_bootstrap(s,request(request_id="REQ-A"),registry(),privacy_classes=["SENSITIVE_DOMAIN"])
        self.assertEqual(first["decision"],"ALLOW")
        s.revoke_authority_grant("GRANT-DOMAIN",audit_event_id="AUDIT-REVOKE",revoked_by="HUMAN_OWNER")
        second=resolve_bootstrap(s,request(request_id="REQ-B"),registry(),privacy_classes=["SENSITIVE_DOMAIN"])
        self.assertEqual(second["decision"],"DENY")
        self.assertIsNone(second["context_envelope"])
        td.cleanup()

    def test_context_minimization_and_frontier_is_directly_durable_bound(self):
        td,s=self.make_store()
        self.grant(s,"DOMAIN_ANALYSIS","GRANT-DOMAIN")
        self.grant(s,"RETRIEVE","GRANT-RETRIEVE")
        out=resolve_bootstrap(
            s,request(),registry(),privacy_classes=["SENSITIVE_DOMAIN"],
            state_refs={"bootstrap_fixture":"stable"}
        )
        env=out["context_envelope"]
        self.assertEqual(env["state_refs"]["goal_projection"]["schema"],"PB_GOAL_PROJECTION_V1")
        self.assertEqual(env["state_refs"]["dependency_projection"]["schema"],"PB_DEPENDENCY_PROJECTION_V1")
        self.assertEqual(env["state_refs"]["frontier_projection"]["schema"],"PB_FRONTIER_PROJECTION_V1")
        self.assertEqual(env["state_refs"]["bootstrap_fixture"],"stable")
        self.assertNotIn("payload_json",env["context_items"][0])
        self.assertNotIn("subject_id",env["context_items"][0])
        td.cleanup()

    def test_specialist_return_is_candidate_not_durable_authority(self):
        work={
            "request_id":"REQ-1","envelope_id":"CTX:REQ-1","specialist_ids":["LEGAL-V1"]
        }
        candidate={
            "schema":"PB_SPECIALIST_RETURN_ENVELOPE_V1","return_id":"RET-1",
            "request_id":"REQ-1","envelope_id":"CTX:REQ-1","specialist_id":"LEGAL-V1",
            "output_type":"CLAIM","payload":{"text":"candidate"},
            "provenance":[{"source_type":"TEST","source_ref":"fixture"}]
        }
        result=validate_specialist_return(candidate,registry(),work)
        self.assertFalse(result["durable_transition_authorized"])
        bad=dict(candidate); bad["payload"]={"authority_grant":True}
        with self.assertRaisesRegex(BootstrapError,"manufacture_authority"):
            validate_specialist_return(bad,registry(),work)

    def test_future_skill_manifest_rejects_mutable_current_state(self):
        self.assertTrue(validate_future_skill_manifest({
            "skill_id":"PROJECT_BRAIN_V1","bootstrap_protocol":"PB_BOOTSTRAP_PROTOCOL_V1"
        }))
        with self.assertRaisesRegex(BootstrapError,"mutable_current_state_in_skill"):
            validate_future_skill_manifest({
                "skill_id":"PROJECT_BRAIN_V1","current_task_state":{"task":"NOW"}
            })

if __name__=="__main__":
    unittest.main()
