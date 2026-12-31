#!/usr/bin/env python3
import unittest

from Core.coordination.hive_capsule_executor import build_capsule_prompt, execute_hive_capsule
from Core.coordination.worker_interface import EchoProvider


def capsule():
    return {
        "schema": "PB_LOCAL_HIVE_WORK_CAPSULE_V1",
        "status": "READY_FOR_PROVIDER_OR_LOCAL_EXECUTOR",
        "capsule_id": "CAPSULE:1",
        "hive_id": "HIVE:1",
        "cycle_id": "CYCLE:1",
        "slot_id": "SLOT:1",
        "slot_kind": "REASONING_PROVIDER_NEUTRAL",
        "worker_id": "WORKER:1",
        "session_id": "SESSION:1",
        "process_id": "PROCESS:1",
        "work_id": "WORK:1",
        "temporary_role": "GLOBAL_PORTFOLIO_WORKER",
        "service_function": "IMPLEMENTATION",
        "collision_scopes": ["SCOPE:1"],
        "context_envelope": {
            "schema": "PB_SESSION_CONTEXT_ENVELOPE_V1",
            "session_id": "SESSION:1",
            "process_id": "PROCESS:1",
            "work_id": "WORK:1",
            "domain_id": "PROJECT_BRAIN_PLATFORM",
            "context_refs": ["CTX:ONE", "CTX:TWO"],
            "privacy_locality": "LOCAL_FIRST",
            "provider_runtime_constraints": {
                "required_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"]
            },
            "bounded": True,
            "authoritative": False,
        },
        "completion_criteria": [
            "produce a bounded result",
            "do not mutate canonical state",
        ],
        "evidence_requirement": None,
        "checkpoint_requirement": {
            "kind": "DURABLE_PROJECT_BRAIN_CHECKPOINT_OR_NO_DELTA",
            "required": True,
        },
        "source_state_ref": "STATE:1",
        "catalog_id": "CAT:1",
        "current_main_ref": "main@test",
        "available_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"],
        "execution_performed": False,
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def context_items():
    return [
        {
            "domain_id": "PROJECT_BRAIN_PLATFORM",
            "privacy_class": "PROJECT_PRIVATE",
            "source_ids": ["CTX:ONE"],
            "content": "bounded source one",
        },
        {
            "domain_id": "PROJECT_BRAIN_PLATFORM",
            "privacy_class": "PUBLIC",
            "source_ids": ["CTX:TWO"],
            "content": "bounded source two",
        },
    ]


class HiveCapsuleExecutorTests(unittest.TestCase):
    def test_echo_provider_executes_capsule_without_mutation_or_authority(self):
        out = execute_hive_capsule(
            provider=EchoProvider(),
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
        )
        self.assertEqual("READY_FOR_VALIDATION", out["status"])
        self.assertTrue(out["execution_performed"])
        self.assertFalse(out["durable_mutation_performed"])
        self.assertFalse(out["promotion_performed"])
        self.assertTrue(out["validation_required"])
        self.assertFalse(out["authority_granted"])
        self.assertEqual(["CTX:ONE", "CTX:TWO"], out["provenance_refs"])
        self.assertIn("completion_criteria:", out["answer"])
        self.assertIn("context_items=2", out["answer"])

    def test_context_outside_capsule_refs_fails_closed(self):
        items = context_items()
        items[0]["source_ids"] = ["CTX:UNKNOWN"]
        out = execute_hive_capsule(
            provider=EchoProvider(),
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=items,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("MATERIALIZED_CONTEXT_OUTSIDE_CAPSULE_REFS", out["reason"])
        self.assertFalse(out["execution_performed"])

    def test_domain_mismatch_fails_before_provider(self):
        items = context_items()
        items[0]["domain_id"] = "HYPERFABRIC_EVOLUTION"
        out = execute_hive_capsule(
            provider=EchoProvider(),
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=items,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("MATERIALIZED_CONTEXT_DOMAIN_MISMATCH", out["reason"])

    def test_root_private_is_denied_by_default(self):
        items = context_items()
        items[0]["privacy_class"] = "ROOT_PRIVATE"
        out = execute_hive_capsule(
            provider=EchoProvider(),
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=items,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("MATERIALIZED_CONTEXT_PRIVACY_NOT_ALLOWED", out["reason"])

    def test_unbounded_capsule_fails_closed(self):
        c = capsule()
        c["context_envelope"]["bounded"] = False
        out = execute_hive_capsule(
            provider=EchoProvider(),
            capsule=c,
            subject_id="SUBJECT:1",
            context_items=context_items(),
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("CONTEXT_ENVELOPE_NOT_BOUNDED", out["reason"])

    def test_implementation_prompt_requires_structured_change_proposal(self):
        c = capsule()
        c["current_main_ref"] = "main@" + ("a" * 40)
        prompt = build_capsule_prompt(c)
        self.assertIn("PB_CODE_CHANGE_PROPOSAL_V1", prompt)
        self.assertIn("READY_FOR_MATERIALIZATION", prompt)
        self.assertIn("base_commit must equal " + ("a" * 40), prompt)
        self.assertIn("promotion_authorized=false", prompt)
        self.assertIn("Do not emit shell commands", prompt)

    def test_implementation_prompt_does_not_invent_missing_base_commit(self):
        prompt = build_capsule_prompt(capsule())
        self.assertIn("exact 40-hex base_commit is unavailable", prompt)
        self.assertIn("do not invent one", prompt)

    def test_strategic_frontier_prompt_requires_exact_structured_result(self):
        c = capsule()
        c["service_function"] = None
        c["work_id"] = "PB_FRONTIER:FRONTIER_EVALUATION:abc"
        c["context_envelope"]["work_id"] = c["work_id"]
        c["checkpoint_requirement"] = {
            "kind": "DURABLE_STRATEGIC_FRONTIER_REVIEW_RETURN",
            "required": True,
        }
        prompt = build_capsule_prompt(c)
        self.assertIn("PB_FRONTIER_EVALUATION_RESULT_V1", prompt)
        self.assertIn("Return ONLY one JSON object", prompt)
        self.assertIn("material_delta=false", prompt)
        self.assertIn("Never invent candidate IDs", prompt)
        self.assertIn('"CTX:ONE"', prompt)
        self.assertIn('"CTX:TWO"', prompt)
        self.assertIn("Do not emit markdown fences", prompt)

    def test_capsule_with_claim_or_lease_fails_closed(self):
        for field, reason in (
            ("claim_created", "CAPSULE_CLAIM_STATE_INVALID"),
            ("lease_created", "CAPSULE_LEASE_STATE_INVALID"),
        ):
            with self.subTest(field=field):
                c = capsule()
                c[field] = True
                out = execute_hive_capsule(
                    provider=EchoProvider(),
                    capsule=c,
                    subject_id="SUBJECT:1",
                    context_items=context_items(),
                )
                self.assertEqual("FAIL_CLOSED", out["status"])
                self.assertEqual(reason, out["reason"])


if __name__ == "__main__":
    unittest.main()
