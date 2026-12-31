"""Prototype tests for baton_decomposition (ported from project-brain-control-plane)."""
import copy
import unittest

from Core.coordination.baton_decomposition import evaluate_baton_join, plan_baton_decomposition


def parent():
    return {
        "schema": "PB_WORK_BATON_V1",
        "baton_id": "PB_WORK_BATON:PARENT",
        "work_id": "WORK:PARENT",
        "work_state_version": 7,
        "current_stage": "ACTIVE",
        "source_refs": ["STATE:1"],
        "dependency_refs": ["DEP:ROOT"],
        "collision_scopes": ["repo:alpha", "evidence:alpha"],
        "occupation_state": "OCCUPIED_BY_PARENT",
        "required_capabilities": ["IMPLEMENT", "VALIDATE"],
        "authority_prerequisites": ["GRANT:IMPLEMENT", "GRANT:VALIDATE"],
        "bounded_context_refs": ["CTX:SPEC", "CTX:CODE", "CTX:TESTS", "CTX:EVIDENCE"],
        "completion_criteria": ["parent done"],
        "evidence_requirement": {"level": "LEVEL_1_LOCAL_DETERMINISTIC"},
        "checkpoint_requirement": {"required": True},
        "prior_baton_refs": [],
        "revalidation_triggers": ["CANONICAL_MAIN_CHANGED"],
        "fork_join": None,
        "temporary_role_expectation": "MISSION_OWNER",
        "offer_grants_authority": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def children():
    return [
        {
            "child_key": "implementation",
            "objective": "Implement bounded source slice.",
            "collision_scopes": ["repo:alpha:src"],
            "parent_collision_scope_refs": ["repo:alpha"],
            "required_capabilities": ["IMPLEMENT"],
            "authority_prerequisites": ["GRANT:IMPLEMENT"],
            "bounded_context_refs": ["CTX:SPEC", "CTX:CODE"],
            "depends_on_children": [],
            "completion_criteria": ["implementation artifact ready"],
            "temporary_role_expectation": "IMPLEMENTER",
        },
        {
            "child_key": "validation",
            "objective": "Build independent validation slice.",
            "collision_scopes": ["repo:alpha:tests"],
            "parent_collision_scope_refs": ["repo:alpha"],
            "required_capabilities": ["VALIDATE"],
            "authority_prerequisites": ["GRANT:VALIDATE"],
            "bounded_context_refs": ["CTX:SPEC", "CTX:TESTS"],
            "depends_on_children": [],
            "completion_criteria": ["validation artifact ready"],
            "temporary_role_expectation": "VALIDATOR",
        },
        {
            "child_key": "evidence",
            "objective": "Prepare bounded evidence package.",
            "collision_scopes": ["evidence:alpha:bundle"],
            "parent_collision_scope_refs": ["evidence:alpha"],
            "required_capabilities": [],
            "authority_prerequisites": [],
            "bounded_context_refs": ["CTX:SPEC", "CTX:EVIDENCE"],
            "depends_on_children": ["implementation", "validation"],
            "completion_criteria": ["evidence package ready"],
            "temporary_role_expectation": "EVIDENCE_RECOVERER",
        },
    ]


class BatonDecompositionTests(unittest.TestCase):
    def test_three_way_fork_emits_explicit_join_without_authority(self):
        out = plan_baton_decomposition(parent(), children())
        self.assertEqual(out["status"], "DECOMPOSITION_CANDIDATE")
        self.assertEqual(out["child_count"], 3)
        self.assertFalse(out["assignment_created"])
        self.assertFalse(out["claim_created"])
        self.assertFalse(out["lease_created"])
        self.assertEqual(out["join_barrier"]["mode"], "ALL_CHILDREN_COMPLETE")
        self.assertFalse(out["join_barrier"]["join_condition_verified"])
        for baton in out["child_batons"]:
            self.assertEqual(baton["schema"], "PB_WORK_BATON_V1")
            self.assertFalse(baton["offer_grants_authority"])
            self.assertEqual(baton["fork_join"]["role"], "CHILD")

    def test_child_capability_cannot_widen_parent(self):
        specs = children()
        specs[0]["required_capabilities"] = ["IMPLEMENT", "ADMIN"]
        out = plan_baton_decomposition(parent(), specs)
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "CHILD_CAPABILITY_WIDENS_PARENT")

    def test_child_authority_prerequisite_cannot_widen_parent(self):
        specs = children()
        specs[1]["authority_prerequisites"] = ["GRANT:VALIDATE", "GRANT:ADMIN"]
        out = plan_baton_decomposition(parent(), specs)
        self.assertEqual(out["reason"], "CHILD_AUTHORITY_PREREQUISITE_WIDENS_PARENT")

    def test_overlapping_child_collision_scope_fails_closed(self):
        specs = children()
        specs[1]["collision_scopes"] = ["repo:alpha:src"]
        out = plan_baton_decomposition(parent(), specs)
        self.assertEqual(out["reason"], "CHILD_COLLISION_SCOPE_OVERLAP")

    def test_child_context_cannot_escape_parent_envelope(self):
        specs = children()
        specs[2]["bounded_context_refs"] = ["CTX:EVIDENCE", "CTX:SECRET"]
        out = plan_baton_decomposition(parent(), specs)
        self.assertEqual(out["reason"], "CHILD_CONTEXT_ESCAPES_PARENT")

    def test_dependency_cycle_fails_closed(self):
        specs = children()
        specs[0]["depends_on_children"] = ["evidence"]
        out = plan_baton_decomposition(parent(), specs)
        self.assertEqual(out["reason"], "CHILD_DEPENDENCY_CYCLE")

    def test_join_requires_all_children(self):
        out = plan_baton_decomposition(
            parent(),
            children(),
            join_condition={
                "mode": "ALL_CHILDREN_COMPLETE",
                "required_child_keys": ["implementation", "validation"],
            },
        )
        self.assertEqual(out["reason"], "JOIN_MUST_REQUIRE_ALL_CHILDREN")

    def test_side_effect_free_and_deterministic(self):
        p0 = parent()
        specs = children()
        before_p = copy.deepcopy(p0)
        before_specs = copy.deepcopy(specs)
        first = plan_baton_decomposition(p0, specs)
        second = plan_baton_decomposition(p0, specs)
        self.assertEqual(first, second)
        self.assertEqual(p0, before_p)
        self.assertEqual(specs, before_specs)

    def test_join_pending_until_all_children_complete(self):
        plan = plan_baton_decomposition(parent(), children())
        first = plan["child_batons"][0]
        out = evaluate_baton_join(
            plan["join_barrier"],
            [{
                "baton_id": first["baton_id"],
                "join_id": plan["join_barrier"]["join_id"],
                "return_state": {
                    "status": "COMPLETE",
                    "artifact_refs": [],
                    "evidence_refs": [],
                },
            }],
        )
        self.assertEqual(out["status"], "JOIN_PENDING")
        self.assertFalse(out["join_condition_verified"])
        self.assertFalse(out["parent_completion_implied"])

    def test_join_ready_only_after_all_required_children_complete(self):
        plan = plan_baton_decomposition(parent(), children())
        returns = []
        for index, baton in enumerate(plan["child_batons"]):
            returns.append({
                "baton_id": baton["baton_id"],
                "join_id": plan["join_barrier"]["join_id"],
                "return_state": {
                    "status": "COMPLETE",
                    "artifact_refs": [f"ART:{index}"],
                    "evidence_refs": [f"EVID:{index}"],
                    "last_safe_checkpoint_ref": f"CHK:{index}",
                },
            })
        out = evaluate_baton_join(plan["join_barrier"], returns)
        self.assertEqual(out["status"], "JOIN_READY")
        self.assertTrue(out["join_condition_verified"])
        self.assertTrue(out["parent_revalidation_required"])
        self.assertFalse(out["parent_completion_implied"])
        self.assertEqual(len(out["artifact_refs"]), 3)
        self.assertEqual(len(out["evidence_refs"]), 3)

    def test_join_rejects_unexpected_child_return(self):
        plan = plan_baton_decomposition(parent(), children())
        out = evaluate_baton_join(
            plan["join_barrier"],
            [{
                "baton_id": "PB_WORK_BATON:NOT_REQUIRED",
                "join_id": plan["join_barrier"]["join_id"],
                "return_state": {"status": "COMPLETE"},
            }],
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "UNEXPECTED_CHILD_RETURN")


if __name__ == "__main__":
    unittest.main()
