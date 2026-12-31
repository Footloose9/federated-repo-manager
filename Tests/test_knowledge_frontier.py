import unittest

from Core.coordination.knowledge_frontier import (
    ALLOW, DENY, add_frontier_item, add_frontier_relation, authority_state,
    classify_value, frontier_object, impact_map, maybe_generate_human_query,
    propagate_dependencies, record_frontier_history, scheduler_frontier_candidate,
    validate_value_vector,
)


def vector(**overrides):
    base = {
        "goal_relevance": 0.9, "dependency_leverage": 0.9,
        "uncertainty_reduction": 0.7, "decision_impact": 0.9,
        "evidence_reliability": 0.8, "uniqueness": 0.7,
        "time_sensitivity": 0.6, "conflict_resolution_value": 0.8,
        "cross_domain_unlock_value": 0.7,
        "human_only_information_advantage": 0.9,
        "privacy_security_cost": 0.4,
        "acquisition_computational_cost": 0.3, "reversibility": 0.8,
    }
    base.update(overrides)
    return base


def item(oid="F1", **kwargs):
    result = frontier_object(
        object_id=oid, subject_id="S", domain_id="PB-CORE",
        frontier_kind=kwargs.pop("frontier_kind", "INFORMATION_GAP"),
        statement=kwargs.pop("statement", "Need exact human-held fact"),
        provenance=[{"source_type": "TEST", "source_ref": "fixture"}],
        privacy_class="PROJECT_PRIVATE", epistemic_class="MODEL_INFERENCE",
        value_vector=kwargs.pop("value_vector", vector()), **kwargs,
    )
    assert result["status"] == "PASS"
    return result["object"]


class KnowledgeFrontierTest(unittest.TestCase):
    def test_value_vector_remains_multidimensional(self):
        vv = vector()
        self.assertEqual(validate_value_vector(vv)["status"], "PASS")
        result = classify_value(vv)
        self.assertEqual(result["value_band"], "HIGH")
        self.assertEqual(len(result["basis"]["dimensions_preserved"]), 13)
        self.assertNotIn("score", result)

    def test_high_value_does_not_grant_authority(self):
        result = authority_state(item(), DENY)
        self.assertEqual(result["frontier_state"], "HIGH_VALUE_BUT_NOT_AUTHORIZED")
        self.assertEqual(result["authority_decision"], DENY)

    def test_human_query_generation_is_routed_and_authority_bounded(self):
        result = maybe_generate_human_query(item(), ALLOW)
        self.assertEqual(result["route"], "HUMAN_GATE")
        self.assertEqual(result["query"]["frontier_kind"], "HIGH_VALUE_HUMAN_QUERY")
        blocked = maybe_generate_human_query(item(), DENY)
        self.assertEqual(blocked["frontier_state"], "HIGH_VALUE_BUT_NOT_AUTHORIZED")
        self.assertIsNone(blocked["route"])

    def test_upstream_downstream_and_dependency_impact(self):
        state = {"objects": {"UP": {}, "DOWN": {}, "DEP": {}}, "edges": {}, "events": {}}
        _, state = add_frontier_item(state, item())
        for edge in [
            {"edge_id": "E1", "relation_type": "FRONTIER_SUPPORTS_UPSTREAM", "from_object_id": "F1", "to_object_id": "UP", "provenance": [{}]},
            {"edge_id": "E2", "relation_type": "FRONTIER_UNLOCKS_DOWNSTREAM", "from_object_id": "F1", "to_object_id": "DOWN", "provenance": [{}]},
            {"edge_id": "E3", "relation_type": "FRONTIER_SATISFIES_DEPENDENCY", "from_object_id": "F1", "to_object_id": "DEP", "provenance": [{}]},
        ]:
            result, state = add_frontier_relation(state, edge)
            self.assertEqual(result["status"], "REGISTERED")
        impact = impact_map(state, "F1")
        self.assertEqual(impact["upstream_impacts"], ["UP"])
        self.assertEqual(impact["downstream_unlocks"], ["DOWN"])
        self.assertEqual(impact["satisfied_dependencies"], ["DEP"])

    def test_dependency_propagation_is_explicit(self):
        deps = [
            {"dependency_id": "D1", "requires": ["A", "B"], "state": "BLOCKED"},
            {"dependency_id": "D2", "requires": ["C"], "state": "BLOCKED"},
        ]
        result = propagate_dependencies(deps, ["A", "B"])
        self.assertEqual(result["newly_satisfied_dependency_ids"], ["D1"])
        self.assertEqual(result["dependencies"][0]["state"], "SATISFIED")
        self.assertEqual(result["dependencies"][1]["unresolved"], ["C"])

    def test_scheduler_checks_authority_before_value(self):
        blocked = scheduler_frontier_candidate(item(), authority_decision=DENY, dependencies_ready=True)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertEqual(blocked["reason"], "HIGH_VALUE_BUT_NOT_AUTHORIZED")
        candidate = scheduler_frontier_candidate(item(), authority_decision=ALLOW, dependencies_ready=True)
        self.assertEqual(candidate["status"], "CANDIDATE")
        self.assertEqual(len(candidate["priority_tuple"]), len(candidate["priority_dimensions"]))
        self.assertNotIn("score", candidate)

    def test_history_is_durable_and_idempotent(self):
        state = {}
        _, state = add_frontier_item(state, item())
        args = dict(
            history_id="H1", frontier_id="F1", event_type="VALUE_REEVALUATED",
            cause_refs=["NEW_FACT_1"], before={"value_band": "MEDIUM"},
            after={"value_band": "HIGH"},
            provenance=[{"source_type": "TEST", "source_ref": "fixture"}],
            at_utc="2026-09-21T08:30:00Z",
        )
        result, state = record_frontier_history(state, **args)
        self.assertEqual(result["status"], "RECORDED")
        result, state = record_frontier_history(state, **args)
        self.assertEqual(result["status"], "ATTACHED_TO_EXISTING")

    def test_invalid_dimension_fails_closed(self):
        self.assertEqual(
            validate_value_vector(vector(goal_relevance=1.1))["status"],
            "FAIL_CLOSED",
        )


if __name__ == "__main__":
    unittest.main()
