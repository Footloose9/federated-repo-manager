#!/usr/bin/env python3
from Core.coordination.work_replenishment import replenish_after_completion


def catalog():
    return {
        "schema":"PB_PORTFOLIO_READY_WORK_CATALOG_V1",
        "catalog_id":"CAT:OLD",
        "status":"ACTIVE_CURRENT_PROJECTION",
        "observed_main_ref":"main@abc",
        "root_portfolio_ref":"ROOT",
        "source_state_ref":"STATE:OLD",
        "source_projects":["P1"],
        "work_records":[
            {
                "work_id":"WORK:DONE","domain_id":"PB-CORE","work_quantum":"WORK:DONE",
                "readiness":"READY","dependency_state":"SATISFIED","authority_state":"ALLOW",
                "authority_refs":["AUTH"],"blocker_scope":[],"occupation_state":"FREE",
                "capability_requirements":[],"context_refs":["CTX:DONE"],
                "completion_criteria":["DONE"],"checkpoint_requirement":{"required":True},
                "selection_vector":{"dimensions":["priority"],"values":[100]},
                "collision_scope":["SCOPE:DONE"],"privacy_locality":"PROJECT_PRIVATE",
                "provider_runtime_constraints":{"required_providers":[]}
            },
            {
                "work_id":"WORK:KEEP","domain_id":"PB-CORE","work_quantum":"WORK:KEEP",
                "readiness":"READY","dependency_state":"SATISFIED","authority_state":"ALLOW",
                "authority_refs":["AUTH"],"blocker_scope":[],"occupation_state":"FREE",
                "capability_requirements":[],"context_refs":["CTX:KEEP"],
                "completion_criteria":["DONE"],"checkpoint_requirement":{"required":True},
                "selection_vector":{"dimensions":["priority"],"values":[50]},
                "collision_scope":["SCOPE:KEEP"],"privacy_locality":"PROJECT_PRIVATE",
                "provider_runtime_constraints":{"required_providers":[]}
            }
        ]
    }


def baton_return():
    return {
        "schema":"PB_WORK_BATON_RETURN_V1",
        "baton_id":"BATON:1",
        "work_id":"WORK:DONE",
        "input_work_state_version":1,
        "output_work_state_version":2,
        "return_status":"COMPLETE",
        "completed_steps":["DONE"],
        "remaining_steps":[],
        "artifact_refs":["ART:1"],
        "evidence_refs":["E:1"],
        "revalidation_required":False,
        "human_decision_required":False,
        "authority_effect":"NONE",
        "control_plane_effect":"COORDINATION_ONLY"
    }


def vector():
    return {
        "goal_relevance":0.9,"dependency_leverage":0.9,
        "uncertainty_reduction":0.8,"decision_impact":0.8,
        "evidence_reliability":0.8,"uniqueness":0.7,
        "time_sensitivity":0.6,"conflict_resolution_value":0.6,
        "cross_domain_unlock_value":0.7,
        "human_only_information_advantage":0.0,
        "privacy_security_cost":0.1,
        "acquisition_computational_cost":0.2,
        "reversibility":0.9
    }


def frontier_candidate(authority="ALLOW", dependency="SATISFIED"):
    return {
        "candidate_id":"FOLLOW:1",
        "candidate_kind":"FRONTIER_WORK",
        "domain_id":"PB-CORE",
        "statement":"Resolve newly exposed gap",
        "frontier_kind":"INFORMATION_GAP",
        "epistemic_class":"MODEL_INFERENCE",
        "value_vector":vector(),
        "authority_state":authority,
        "authority_refs":["AUTH:1"],
        "dependency_state":dependency,
        "provenance_refs":["WORK:DONE","ART:1"],
        "context_refs":["ART:1"],
        "completion_criteria":["GAP_RESOLVED_OR_BOUNDED_UNKNOWN"],
        "capability_requirements":["RESEARCH"],
        "collision_scopes":["SCOPE:FOLLOW"],
        "privacy_locality":"PROJECT_PRIVATE",
        "temporary_role":"RESEARCHER"
    }


def request(candidates, *, evaluated=False, authority="ALLOW"):
    return {
        "schema":"PB_COMPLETION_REPLENISHMENT_INPUT_V1",
        "observed_main_ref":"main@abc",
        "baton_return":baton_return(),
        "follow_on_candidates":candidates,
        "frontier_evaluation_complete":evaluated,
        "frontier_evaluation_authority_state":authority,
        "frontier_evaluation_authority_refs":["AUTH:FRONTIER"],
    }


def test_completion_prunes_terminal_and_adds_frontier_ready_work():
    out=replenish_after_completion(
        request([frontier_candidate()]),
        current_catalog=catalog(),
        current_main_ref="main@abc"
    )
    assert out["status"]=="REFRESHED"
    ids=[x["work_id"] for x in out["refreshed_catalog"]["work_records"]]
    assert "WORK:DONE" not in ids
    assert "WORK:KEEP" in ids
    assert "PB_WORK:REPLENISHED:FOLLOW:1" in ids
    assert out["reselection_required"] is True
    assert out["park_permitted_only_after_refreshed_dispatch_exhaustion"] is True


def test_denied_follow_on_is_preserved_as_disposition_not_ready_work():
    c=frontier_candidate(authority="DENY")
    out=replenish_after_completion(
        request([c]),current_catalog=catalog(),current_main_ref="main@abc"
    )
    assert out["status"]=="REFRESHED"
    ids=[x["work_id"] for x in out["refreshed_catalog"]["work_records"]]
    assert "PB_WORK:REPLENISHED:FOLLOW:1" not in ids
    assert any(x["reason"]=="AUTHORITY_NOT_ALLOW" for x in out["candidate_dispositions"])


def test_blocked_dependency_does_not_become_ready():
    c=frontier_candidate(dependency="BLOCKED")
    out=replenish_after_completion(
        request([c]),current_catalog=catalog(),current_main_ref="main@abc"
    )
    assert out["status"]=="REFRESHED"
    assert any(x["reason"]=="DEPENDENCIES_NOT_SATISFIED" for x in out["candidate_dispositions"])


def test_human_gate_never_becomes_automatic_work():
    c={
        "candidate_id":"HUMAN:1","candidate_kind":"HUMAN_GATE",
        "domain_id":"PB-CORE","statement":"Owner decision required",
        "authority_state":"REVIEW_REQUIRED","dependency_state":"SATISFIED",
        "provenance_refs":["WORK:DONE"],"context_refs":["ART:1"],
        "completion_criteria":["OWNER_DECISION_RECORDED"]
    }
    out=replenish_after_completion(
        request([c]),current_catalog=catalog(),current_main_ref="main@abc"
    )
    assert out["status"]=="REFRESHED"
    assert any(x["reason"]=="HUMAN_GATE_NOT_AUTOMATIC_WORK" for x in out["candidate_dispositions"])


def test_main_drift_forbids_parking_and_requires_revalidation():
    out=replenish_after_completion(
        request([frontier_candidate()]),
        current_catalog=catalog(),
        current_main_ref="main@new"
    )
    assert out["status"]=="REVALIDATE"
    assert out["park_permitted"] is False


def test_no_follow_ons_generate_bounded_frontier_evaluator_before_parking():
    out=replenish_after_completion(
        request([]),current_catalog=catalog(),current_main_ref="main@abc"
    )
    assert out["status"]=="REFRESHED"
    ids=[x["work_id"] for x in out["refreshed_catalog"]["work_records"]]
    assert "WORK:KEEP" in ids
    assert any(x.startswith("PB_WORK:FRONTIER_EVALUATE:") for x in ids)
    assert out["frontier_evaluation_required"] is True
    assert out["frontier_evaluation_blocked"] is False
    assert out["reselection_required"] is True

def test_explicit_no_follow_on_delta_allows_evaluator_to_terminate():
    out=replenish_after_completion(
        request([], evaluated=True),current_catalog=catalog(),current_main_ref="main@abc"
    )
    assert out["status"]=="REFRESHED"
    ids=[x["work_id"] for x in out["refreshed_catalog"]["work_records"]]
    assert ids==["WORK:KEEP"]
    assert out["frontier_evaluation_required"] is False

def test_missing_frontier_evaluation_authority_blocks_parking_not_routes_to_human_transport():
    out=replenish_after_completion(
        request([], authority="UNKNOWN"),
        current_catalog=catalog(),
        current_main_ref="main@abc"
    )
    assert out["status"]=="REFRESHED"
    assert out["frontier_evaluation_blocked"] is True
    assert out["reselection_required"] is False
    assert out["next_boundary"]=="FRONTIER_EVALUATION_AUTHORITY_RESOLUTION"
    assert out["park_permitted"] is False
