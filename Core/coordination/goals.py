# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/goals.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from copy import deepcopy

FAIL_CLOSED = "FAIL_CLOSED"

GOAL_KINDS = {
    "CORE_CONSTITUTIONAL_INVARIANT", "PERSONAL_LONG_TERM", "DOMAIN",
    "PROJECT", "MILESTONE", "TASK_OBJECTIVE",
}
GOAL_STATUSES = {"ACTIVE", "ACHIEVED", "PAUSED", "SUPERSEDED", "CANCELLED"}


def _fail(reason, **extra):
    out = {"status": FAIL_CLOSED, "reason": reason}
    out.update(extra)
    return out


def goal_object(*, object_id, subject_id, domain_id, objective, goal_kind,
                provenance, privacy_class="PROJECT_PRIVATE",
                epistemic_class="DECISION", parent_goal_ids=None,
                success_criteria=None, authority_refs=None, goal_status="ACTIVE"):
    if not all(isinstance(x, str) and x for x in (object_id, subject_id, domain_id, objective)):
        return _fail("missing_goal_identity_or_objective")
    if goal_kind not in GOAL_KINDS:
        return _fail("invalid_goal_kind")
    if goal_status not in GOAL_STATUSES:
        return _fail("invalid_goal_status")
    if not isinstance(provenance, list) or not provenance:
        return _fail("missing_provenance")
    criteria = list(success_criteria or [])
    if not criteria:
        return _fail("missing_success_criteria")
    parents = sorted(set(parent_goal_ids or []))
    if object_id in parents:
        return _fail("goal_self_parent")
    return {"status": "PASS", "object": {
        "object_id": object_id, "object_type": "GOAL",
        "subject_id": subject_id, "domain_id": domain_id,
        "provenance": deepcopy(provenance), "privacy_class": privacy_class,
        "epistemic_class": epistemic_class, "goal_kind": goal_kind,
        "goal_status": goal_status, "objective": objective,
        "parent_goal_ids": parents, "success_criteria": criteria,
        "authority_refs": sorted(set(authority_refs or [])),
    }}


def register_goal(state, goal):
    if goal.get("object_type") != "GOAL":
        return _fail("wrong_object_type"), state
    if goal.get("goal_kind") not in GOAL_KINDS or goal.get("goal_status") not in GOAL_STATUSES:
        return _fail("invalid_goal"), state
    objects = state.setdefault("objects", {})
    oid = goal.get("object_id")
    if not oid:
        return _fail("missing_object_id"), state
    if oid in objects:
        if objects[oid] == goal:
            return {"status": "ATTACHED_TO_EXISTING", "object_id": oid}, state
        return _fail("goal_identity_collision", object_id=oid), state
    missing = [p for p in goal.get("parent_goal_ids", []) if p not in objects]
    if missing:
        return _fail("unresolved_parent_goal", missing=sorted(missing)), state
    for parent_id in goal.get("parent_goal_ids", []):
        parent = objects[parent_id]
        if parent.get("object_type") != "GOAL":
            return _fail("parent_not_goal", parent_id=parent_id), state
        if parent.get("subject_id") != goal.get("subject_id"):
            return _fail("cross_subject_goal_parent"), state
    objects[oid] = deepcopy(goal)
    cycle = validate_goal_hierarchy(state)
    if cycle["status"] != "PASS":
        del objects[oid]
        return cycle, state
    return {"status": "REGISTERED", "object_id": oid}, state


def validate_goal_hierarchy(state):
    goals = {k: v for k, v in state.get("objects", {}).items() if v.get("object_type") == "GOAL"}
    visiting, visited = set(), set()

    def visit(gid, trail):
        if gid in visiting:
            return trail + [gid]
        if gid in visited:
            return None
        visiting.add(gid)
        for parent in goals[gid].get("parent_goal_ids", []):
            if parent in goals:
                cycle = visit(parent, trail + [gid])
                if cycle:
                    return cycle
        visiting.remove(gid)
        visited.add(gid)
        return None

    for gid in sorted(goals):
        cycle = visit(gid, [])
        if cycle:
            return _fail("goal_hierarchy_cycle", cycle=cycle)
    return {"status": "PASS"}


def goal_ancestors(state, goal_id):
    goals = state.get("objects", {})
    if goal_id not in goals or goals[goal_id].get("object_type") != "GOAL":
        return _fail("goal_not_found")
    out, stack = set(), list(goals[goal_id].get("parent_goal_ids", []))
    while stack:
        gid = stack.pop()
        if gid in out:
            continue
        parent = goals.get(gid)
        if not parent or parent.get("object_type") != "GOAL":
            return _fail("unresolved_goal_ancestor", goal_id=gid)
        out.add(gid)
        stack.extend(parent.get("parent_goal_ids", []))
    return {"status": "PASS", "goal_id": goal_id, "ancestor_goal_ids": sorted(out)}


def goal_alignment_projection(state, goal_refs):
    """Explainable relevance projection: direct active goals outrank inherited active ancestors."""
    direct, inherited, inactive = set(), set(), set()
    for gid in sorted(set(goal_refs or [])):
        goal = state.get("objects", {}).get(gid)
        if not goal or goal.get("object_type") != "GOAL":
            return _fail("unresolved_goal_ref", goal_id=gid)
        if goal.get("goal_status") == "ACTIVE":
            direct.add(gid)
        else:
            inactive.add(gid)
        ancestors = goal_ancestors(state, gid)
        if ancestors.get("status") != "PASS":
            return ancestors
        for aid in ancestors["ancestor_goal_ids"]:
            if state["objects"][aid].get("goal_status") == "ACTIVE":
                inherited.add(aid)
    if direct:
        relevance = 1.0
        basis = "DIRECT_ACTIVE_GOAL"
    elif inherited:
        relevance = 0.8
        basis = "ACTIVE_ANCESTOR_ONLY"
    else:
        relevance = 0.0
        basis = "NO_ACTIVE_GOAL"
    return {
        "status": "PASS", "goal_relevance": relevance, "basis": basis,
        "direct_active_goal_ids": sorted(direct),
        "inherited_active_goal_ids": sorted(inherited - direct),
        "inactive_goal_ids": sorted(inactive),
    }
