# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/knowledge_frontier.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from copy import deepcopy

FAIL_CLOSED = "FAIL_CLOSED"
ALLOW = "ALLOW"
DENY = "DENY"
REVIEW_REQUIRED = "REVIEW_REQUIRED"

FRONTIER_KINDS = {
    "OPEN_QUESTION", "INFORMATION_GAP", "UNKNOWN_RELATION", "UNVERIFIED_CLAIM",
    "COMPETING_EXPLANATIONS", "MISSING_SOURCE", "UNOBSERVED_INTERVAL",
    "BLOCKED_DEPENDENCY", "HIGH_VALUE_HUMAN_QUERY", "HIGH_VALUE_RESEARCH_QUERY",
    "LATENT_OPPORTUNITY", "RISK_SIGNAL", "CONSTITUTIONAL_CONFLICT",
    "DOMAIN_CONFLICT", "PROMOTION_CANDIDATE",
}

VALUE_DIMENSIONS = (
    "goal_relevance", "dependency_leverage", "uncertainty_reduction",
    "decision_impact", "evidence_reliability", "uniqueness", "time_sensitivity",
    "conflict_resolution_value", "cross_domain_unlock_value",
    "human_only_information_advantage", "privacy_security_cost",
    "acquisition_computational_cost", "reversibility",
)

RELATION_TYPES = {
    "FRONTIER_DEPENDS_ON", "FRONTIER_SUPPORTS_UPSTREAM",
    "FRONTIER_WEAKENS_UPSTREAM", "FRONTIER_CONTRADICTS_UPSTREAM",
    "FRONTIER_UNLOCKS_DOWNSTREAM", "FRONTIER_SATISFIES_DEPENDENCY",
    "FRONTIER_EXPOSES_GAP", "FRONTIER_GENERATES_QUERY", "FRONTIER_SUPERSEDES",
}


def _fail(reason, **extra):
    out = {"status": FAIL_CLOSED, "reason": reason}
    out.update(extra)
    return out


def validate_value_vector(vector):
    if not isinstance(vector, dict):
        return _fail("value_vector_not_object")
    missing = [k for k in VALUE_DIMENSIONS if k not in vector]
    if missing:
        return _fail("missing_value_dimensions", missing=missing)
    for key in VALUE_DIMENSIONS:
        value = vector[key]
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return _fail("invalid_value_dimension", dimension=key)
        if value < 0 or value > 1:
            return _fail("value_dimension_out_of_range", dimension=key)
    return {"status": "PASS"}


def classify_value(vector):
    """Interpretable rule classification; no opaque scalar is required or emitted."""
    valid = validate_value_vector(vector)
    if valid["status"] != "PASS":
        return valid

    def v(name):
        value = vector.get(name)
        return 0.0 if value is None else float(value)

    high_leverage = max(
        v("dependency_leverage"), v("decision_impact"),
        v("conflict_resolution_value"), v("cross_domain_unlock_value"),
    )
    if v("goal_relevance") >= 0.6 and high_leverage >= 0.8:
        band = "HIGH"
    elif v("goal_relevance") >= 0.4 and high_leverage >= 0.5:
        band = "MEDIUM"
    else:
        band = "LOW"
    return {
        "status": "PASS",
        "value_band": band,
        "basis": {
            "goal_relevance": vector["goal_relevance"],
            "max_leverage_dimension": high_leverage,
            "dimensions_preserved": list(VALUE_DIMENSIONS),
        },
    }


def frontier_object(
    *, object_id, subject_id, domain_id, frontier_kind, statement,
    provenance, privacy_class, epistemic_class, value_vector,
    goal_refs=None, dependency_refs=None, upstream_refs=None,
    downstream_refs=None, authority_requirement=None, status="OPEN",
):
    if frontier_kind not in FRONTIER_KINDS:
        return _fail("invalid_frontier_kind", frontier_kind=frontier_kind)
    if not object_id or not subject_id or not domain_id or not statement:
        return _fail("missing_identity_or_statement")
    if not isinstance(provenance, list) or not provenance:
        return _fail("missing_provenance")
    vv = validate_value_vector(value_vector)
    if vv["status"] != "PASS":
        return vv
    return {"status": "PASS", "object": {
        "object_id": object_id,
        "object_type": "FRONTIER_ITEM",
        "subject_id": subject_id,
        "domain_id": domain_id,
        "provenance": deepcopy(provenance),
        "privacy_class": privacy_class,
        "epistemic_class": epistemic_class,
        "frontier_kind": frontier_kind,
        "frontier_status": status,
        "statement": statement,
        "goal_refs": sorted(set(goal_refs or [])),
        "dependency_refs": sorted(set(dependency_refs or [])),
        "upstream_refs": sorted(set(upstream_refs or [])),
        "downstream_refs": sorted(set(downstream_refs or [])),
        "value_vector": deepcopy(value_vector),
        "authority_requirement": authority_requirement,
    }}


def add_frontier_item(state, item):
    if item.get("object_type") != "FRONTIER_ITEM":
        return _fail("wrong_object_type"), state
    if item.get("frontier_kind") not in FRONTIER_KINDS:
        return _fail("invalid_frontier_kind"), state
    vv = validate_value_vector(item.get("value_vector"))
    if vv["status"] != "PASS":
        return vv, state
    registry = state.setdefault("objects", {})
    oid = item.get("object_id")
    if not oid:
        return _fail("missing_object_id"), state
    if oid in registry:
        if registry[oid] == item:
            return {"status": "ATTACHED_TO_EXISTING", "object_id": oid}, state
        return _fail("frontier_identity_collision", object_id=oid), state
    registry[oid] = deepcopy(item)
    return {"status": "REGISTERED", "object_id": oid}, state


def add_frontier_relation(state, edge):
    required = ("edge_id", "relation_type", "from_object_id", "to_object_id", "provenance")
    for key in required:
        if key not in edge:
            return _fail("missing_" + key), state
    if edge["relation_type"] not in RELATION_TYPES:
        return _fail("undeclared_frontier_relation"), state
    objects = state.setdefault("objects", {})
    if edge["from_object_id"] not in objects:
        return _fail("unresolved_from_endpoint"), state
    if edge["to_object_id"] not in objects:
        return _fail("unresolved_to_endpoint"), state
    edges = state.setdefault("edges", {})
    eid = edge["edge_id"]
    if eid in edges:
        if edges[eid] == edge:
            return {"status": "ATTACHED_TO_EXISTING", "edge_id": eid}, state
        return _fail("frontier_edge_identity_collision", edge_id=eid), state
    edges[eid] = deepcopy(edge)
    return {"status": "REGISTERED", "edge_id": eid}, state


def impact_map(state, frontier_id):
    item = state.get("objects", {}).get(frontier_id)
    if not item or item.get("object_type") != "FRONTIER_ITEM":
        return _fail("frontier_item_not_found")
    upstream, downstream, dependencies = set(), set(), set()
    for edge in state.get("edges", {}).values():
        if edge.get("from_object_id") != frontier_id:
            continue
        relation = edge.get("relation_type")
        target = edge.get("to_object_id")
        if relation in {"FRONTIER_SUPPORTS_UPSTREAM", "FRONTIER_WEAKENS_UPSTREAM", "FRONTIER_CONTRADICTS_UPSTREAM"}:
            upstream.add(target)
        if relation == "FRONTIER_UNLOCKS_DOWNSTREAM":
            downstream.add(target)
        if relation == "FRONTIER_SATISFIES_DEPENDENCY":
            dependencies.add(target)
    return {
        "status": "PASS", "frontier_id": frontier_id,
        "upstream_impacts": sorted(upstream),
        "downstream_unlocks": sorted(downstream),
        "satisfied_dependencies": sorted(dependencies),
    }


def propagate_dependencies(dependencies, satisfied_refs):
    satisfied = set(satisfied_refs)
    out, newly_satisfied = [], []
    for dependency in dependencies:
        row = deepcopy(dependency)
        required = set(row.get("requires", []))
        before = row.get("state", "BLOCKED")
        unresolved = sorted(required - satisfied)
        row["unresolved"] = unresolved
        if not unresolved and before != "SATISFIED":
            row["state"] = "SATISFIED"
            newly_satisfied.append(row.get("dependency_id"))
        out.append(row)
    return {
        "status": "PASS",
        "dependencies": out,
        "newly_satisfied_dependency_ids": sorted(x for x in newly_satisfied if x),
    }


def authority_state(item, authority_decision):
    value = classify_value(item.get("value_vector", {}))
    if value.get("status") != "PASS":
        return value
    if authority_decision not in {ALLOW, DENY, REVIEW_REQUIRED, FAIL_CLOSED}:
        return _fail("invalid_authority_decision")
    if value["value_band"] == "HIGH" and authority_decision != ALLOW:
        frontier_state = "HIGH_VALUE_BUT_NOT_AUTHORIZED"
    elif authority_decision == ALLOW:
        frontier_state = "AUTHORIZED"
    else:
        frontier_state = "NOT_AUTHORIZED"
    return {
        "status": "PASS",
        "frontier_state": frontier_state,
        "authority_decision": authority_decision,
        "value_band": value["value_band"],
        "value_vector": deepcopy(item["value_vector"]),
    }


def maybe_generate_human_query(item, ask_authority_decision=ALLOW):
    vv = item.get("value_vector", {})
    valid = validate_value_vector(vv)
    if valid["status"] != "PASS":
        return valid
    value = classify_value(vv)

    def n(name):
        return 0.0 if vv[name] is None else float(vv[name])

    qualifies = (
        value["value_band"] == "HIGH"
        and n("human_only_information_advantage") >= 0.8
        and n("decision_impact") >= 0.6
        and n("goal_relevance") >= 0.5
    )
    if not qualifies:
        return {"status": "NO_ACTION", "reason": "human_query_threshold_not_met"}
    if ask_authority_decision != ALLOW:
        return {
            "status": "PASS",
            "frontier_state": "HIGH_VALUE_BUT_NOT_AUTHORIZED",
            "route": None,
            "source_frontier_id": item["object_id"],
            "authority_decision": ask_authority_decision,
        }
    query = deepcopy(item)
    query.update({
        "object_id": item["object_id"] + ":HUMAN_QUERY",
        "frontier_kind": "HIGH_VALUE_HUMAN_QUERY",
        "frontier_status": "OPEN",
        "statement": "Human input requested: " + item["statement"],
        "source_frontier_id": item["object_id"],
    })
    return {
        "status": "PASS", "route": "HUMAN_GATE", "query": query,
        "reason_codes": [
            "HUMAN_UNIQUE_INFORMATION", "MATERIAL_DECISION_IMPACT",
            "HIGH_FRONTIER_VALUE",
        ],
    }


def scheduler_frontier_candidate(
    item, *, authority_decision, dependencies_ready,
    worker_compatible=True, collision_risk=0.0,
):
    authority = authority_state(item, authority_decision)
    if authority.get("status") != "PASS":
        return authority
    if authority["frontier_state"] != "AUTHORIZED":
        return {"status": "BLOCKED", "reason": authority["frontier_state"], "authority": authority}
    if not dependencies_ready:
        return {"status": "BLOCKED", "reason": "DEPENDENCIES_NOT_READY", "authority": authority}
    if not worker_compatible:
        return {"status": "BLOCKED", "reason": "NO_COMPATIBLE_WORKER", "authority": authority}

    vv = item["value_vector"]
    band_rank = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}[authority["value_band"]]

    def n(name):
        return 0.0 if vv[name] is None else float(vv[name])

    priority_tuple = (
        band_rank, n("time_sensitivity"), n("dependency_leverage"),
        n("goal_relevance"), n("decision_impact"), n("conflict_resolution_value"),
        n("cross_domain_unlock_value"), -n("privacy_security_cost"),
        -n("acquisition_computational_cost"), n("reversibility"),
        -float(collision_risk),
    )
    return {
        "status": "CANDIDATE",
        "frontier_id": item["object_id"],
        "value_band": authority["value_band"],
        "priority_tuple": priority_tuple,
        "priority_dimensions": [
            "value_band", "time_sensitivity", "dependency_leverage", "goal_relevance",
            "decision_impact", "conflict_resolution_value", "cross_domain_unlock_value",
            "negative_privacy_security_cost", "negative_acquisition_computational_cost",
            "reversibility", "negative_collision_risk",
        ],
        "authority": authority,
    }


def record_frontier_history(
    state, *, history_id, frontier_id, event_type, cause_refs,
    before, after, provenance, at_utc=None,
):
    item = state.get("objects", {}).get(frontier_id)
    if not item or item.get("object_type") != "FRONTIER_ITEM":
        return _fail("frontier_item_not_found"), state
    history = state.setdefault("events", {})
    candidate = {
        "history_id": history_id,
        "frontier_id": frontier_id,
        "event_type": event_type,
        "cause_refs": sorted(set(cause_refs or [])),
        "before": deepcopy(before),
        "after": deepcopy(after),
        "provenance": deepcopy(provenance),
        "at_utc": at_utc,
    }
    if history_id in history:
        if history[history_id] == candidate:
            return {"status": "ATTACHED_TO_EXISTING", "history_id": history_id}, state
        return _fail("frontier_history_identity_collision"), state
    history[history_id] = candidate
    return {"status": "RECORDED", "history_id": history_id}, state
