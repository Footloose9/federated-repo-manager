import unittest

from Core.coordination.goals import goal_object, register_goal, goal_alignment_projection
from Core.coordination.dependencies import dependency_object, evaluate_dependency
from Core.coordination.frontier_scheduler import propagate_new_knowledge
from Core.coordination.knowledge_frontier import frontier_object


def provenance():
    return [{"source_type":"TEST","source_ref":"fixture"}]


def vv(goal_relevance=0.1):
    return {
        "goal_relevance":goal_relevance,
        "dependency_leverage":0.9,
        "uncertainty_reduction":0.8,
        "decision_impact":0.9,
        "evidence_reliability":0.8,
        "uniqueness":0.7,
        "time_sensitivity":0.6,
        "conflict_resolution_value":0.7,
        "cross_domain_unlock_value":0.6,
        "human_only_information_advantage":0.1,
        "privacy_security_cost":0.2,
        "acquisition_computational_cost":0.2,
        "reversibility":0.9,
    }


class GoalDependencySchedulerTest(unittest.TestCase):
    def make_goal(self, oid, kind, parents=None):
        result=goal_object(
            object_id=oid,subject_id="S",domain_id="PB-CORE",
            objective=oid,goal_kind=kind,provenance=provenance(),
            parent_goal_ids=parents or [],success_criteria=["done"],
        )
        self.assertEqual(result["status"],"PASS")
        return result["object"]

    def test_nested_goal_hierarchy_and_projection(self):
        state={}
        root=self.make_goal("G-ROOT","PROJECT")
        child=self.make_goal("G-CHILD","MILESTONE",["G-ROOT"])
        leaf=self.make_goal("G-LEAF","TASK_OBJECTIVE",["G-CHILD"])
        for goal in [root,child,leaf]:
            result,state=register_goal(state,goal)
            self.assertEqual(result["status"],"REGISTERED")
        projection=goal_alignment_projection(state,["G-LEAF"])
        self.assertEqual(projection["goal_relevance"],1.0)
        self.assertEqual(projection["direct_active_goal_ids"],["G-LEAF"])
        self.assertEqual(projection["inherited_active_goal_ids"],["G-CHILD","G-ROOT"])

    def test_unresolved_parent_and_cycle_fail_closed(self):
        state={}
        child=self.make_goal("G-CHILD","MILESTONE",["MISSING"])
        result,state=register_goal(state,child)
        self.assertEqual(result["status"],"FAIL_CLOSED")

    def test_information_cannot_satisfy_authority_dependency(self):
        result=dependency_object(
            object_id="D-AUTH",subject_id="S",domain_id="PB-CORE",
            dependency_kind="AUTHORITY",requires=["GRANT-1"],
            target_object_ids=["F1"],provenance=provenance(),
            authority_capability="DISCLOSE",
        )
        dep=result["object"]
        evaluated=evaluate_dependency(dep,satisfied_refs=["GRANT-1"],authority_refs=[])
        self.assertEqual(evaluated["dependency"]["dependency_status"],"BLOCKED")
        evaluated=evaluate_dependency(dep,satisfied_refs=[],authority_refs=["GRANT-1"])
        self.assertEqual(evaluated["dependency"]["dependency_status"],"SATISFIED")

    def test_causal_chain_goal_change_dependency_unlock_scheduler_priority(self):
        goal_state={}
        goal=self.make_goal("G1","PROJECT")
        _,goal_state=register_goal(goal_state,goal)

        f=frontier_object(
            object_id="F1",subject_id="S",domain_id="PB-CORE",
            frontier_kind="INFORMATION_GAP",statement="Resolve exact contract",
            provenance=provenance(),privacy_class="PROJECT_PRIVATE",
            epistemic_class="MODEL_INFERENCE",value_vector=vv(),
            goal_refs=["G1"],
        )["object"]
        dep=dependency_object(
            object_id="D1",subject_id="S",domain_id="PB-CORE",
            dependency_kind="INFORMATION",requires=["FACT-1"],
            target_object_ids=["F1"],provenance=provenance(),
        )["object"]
        workers=[
            {"worker_id":"W-WRONG","domain_scope":["LEGAL"],"supported_capabilities":["RESEARCH"]},
            {"worker_id":"W-CORE","domain_scope":["PB-CORE"],"supported_capabilities":["RESEARCH"]},
        ]
        result=propagate_new_knowledge(
            item=f,goal_state=goal_state,dependencies=[dep],
            satisfied_refs=["FACT-1"],authority_refs=[],
            authority_decision="ALLOW",workers=workers,
            required_capability="RESEARCH",
        )
        self.assertEqual(result["status"],"SCHEDULE_CANDIDATE")
        self.assertEqual(result["frontier_item"]["value_vector"]["goal_relevance"],1.0)
        self.assertEqual(result["dependencies"][0]["dependency_status"],"SATISFIED")
        self.assertEqual(result["candidate"]["value_band"],"HIGH")
        self.assertEqual(result["eligible_worker_ids"],["W-CORE"])
        stages=[x["stage"] for x in result["causal_trace"]]
        self.assertEqual(stages,[
            "GOAL_RELEVANCE_REEVALUATION","DEPENDENCY_PROPAGATION",
            "READINESS","AUTHORITY_AND_PRIORITY","WORKER_DISCOVERY"
        ])

    def test_authority_denial_blocks_after_information_unlock(self):
        goal_state={}
        goal=self.make_goal("G1","PROJECT")
        _,goal_state=register_goal(goal_state,goal)
        f=frontier_object(
            object_id="F1",subject_id="S",domain_id="PB-CORE",
            frontier_kind="INFORMATION_GAP",statement="High value but denied",
            provenance=provenance(),privacy_class="PROJECT_PRIVATE",
            epistemic_class="MODEL_INFERENCE",value_vector=vv(),goal_refs=["G1"],
        )["object"]
        dep=dependency_object(
            object_id="D1",subject_id="S",domain_id="PB-CORE",
            dependency_kind="INFORMATION",requires=["FACT-1"],
            target_object_ids=["F1"],provenance=provenance(),
        )["object"]
        result=propagate_new_knowledge(
            item=f,goal_state=goal_state,dependencies=[dep],
            satisfied_refs=["FACT-1"],authority_refs=[],
            authority_decision="DENY",workers=[{"worker_id":"W","domain_scope":["PB-CORE"]}],
        )
        self.assertEqual(result["status"],"BLOCKED")
        self.assertEqual(result["candidate"]["reason"],"HIGH_VALUE_BUT_NOT_AUTHORIZED")
        self.assertEqual(result["dependencies"][0]["dependency_status"],"SATISFIED")
        self.assertEqual(result["eligible_worker_ids"],[])


if __name__=="__main__":
    unittest.main()
