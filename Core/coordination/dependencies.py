# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/dependencies.py
# Only import paths (if any) are changed to the FU coordination package (S6 assimilation).
from copy import deepcopy

FAIL_CLOSED = "FAIL_CLOSED"
DEPENDENCY_KINDS = {"INFORMATION","EVIDENCE","ARTIFACT","TASK_COMPLETION","DECISION","CAPABILITY","AUTHORITY"}
DEPENDENCY_STATES = {"BLOCKED","READY_FOR_EVALUATION","SATISFIED","INVALIDATED","SUPERSEDED"}


def _fail(reason, **extra):
    out={"status":FAIL_CLOSED,"reason":reason}; out.update(extra); return out


def dependency_object(*, object_id, subject_id, domain_id, dependency_kind,
                      requires, target_object_ids, provenance,
                      satisfaction_mode="ALL", dependency_status="BLOCKED",
                      privacy_class="PROJECT_PRIVATE", epistemic_class="DECISION",
                      authority_capability=None):
    if dependency_kind not in DEPENDENCY_KINDS:
        return _fail("invalid_dependency_kind")
    if dependency_status not in DEPENDENCY_STATES:
        return _fail("invalid_dependency_status")
    if satisfaction_mode not in {"ALL","ANY"}:
        return _fail("invalid_satisfaction_mode")
    if not requires or not target_object_ids:
        return _fail("dependency_requires_and_targets_required")
    if dependency_kind == "AUTHORITY" and not authority_capability:
        return _fail("authority_dependency_requires_capability")
    return {"status":"PASS","object":{
        "object_id":object_id,"object_type":"DEPENDENCY","subject_id":subject_id,
        "domain_id":domain_id,"provenance":deepcopy(provenance),
        "privacy_class":privacy_class,"epistemic_class":epistemic_class,
        "dependency_kind":dependency_kind,"dependency_status":dependency_status,
        "requires":sorted(set(requires)),"satisfaction_mode":satisfaction_mode,
        "target_object_ids":sorted(set(target_object_ids)),
        "satisfied_by_refs":[],"authority_capability":authority_capability,
    }}


def register_dependency(state, dependency):
    if dependency.get("object_type")!="DEPENDENCY":
        return _fail("wrong_object_type"),state
    oid=dependency.get("object_id")
    objects=state.setdefault("objects",{})
    if oid in objects:
        if objects[oid]==dependency:
            return {"status":"ATTACHED_TO_EXISTING","object_id":oid},state
        return _fail("dependency_identity_collision"),state
    if dependency.get("dependency_kind") not in DEPENDENCY_KINDS:
        return _fail("invalid_dependency_kind"),state
    objects[oid]=deepcopy(dependency)
    return {"status":"REGISTERED","object_id":oid},state


def evaluate_dependency(dependency, *, satisfied_refs=None, authority_refs=None):
    refs=set(satisfied_refs or [])
    authority=set(authority_refs or [])
    required=set(dependency.get("requires",[]))
    kind=dependency.get("dependency_kind")
    if kind=="AUTHORITY":
        matched=required & authority
        # Ordinary information/evidence refs are constitutionally incapable of satisfying authority.
        effective=authority
    else:
        matched=required & refs
        effective=refs
    mode=dependency.get("satisfaction_mode","ALL")
    satisfied=(required <= effective) if mode=="ALL" else bool(matched)
    out=deepcopy(dependency)
    out["satisfied_by_refs"]=sorted(matched)
    out["unresolved_refs"]=sorted(required-effective)
    previous=out.get("dependency_status","BLOCKED")
    out["dependency_status"]="SATISFIED" if satisfied else "BLOCKED"
    return {
        "status":"PASS","dependency":out,
        "transition": None if previous==out["dependency_status"] else {
            "from":previous,"to":out["dependency_status"],"dependency_id":out.get("object_id")
        },
        "authority_isolation_enforced": kind=="AUTHORITY",
    }


def propagate_dependency_set(dependencies, *, satisfied_refs=None, authority_refs=None):
    evaluated=[]; transitions=[]
    for dependency in dependencies:
        result=evaluate_dependency(
            dependency,satisfied_refs=satisfied_refs,authority_refs=authority_refs
        )
        evaluated.append(result["dependency"])
        if result["transition"]:
            transitions.append(result["transition"])
    return {
        "status":"PASS","dependencies":evaluated,
        "transitions":transitions,
        "newly_satisfied_dependency_ids":sorted(
            t["dependency_id"] for t in transitions if t["to"]=="SATISFIED"
        ),
    }


def targets_ready(dependencies, target_object_id):
    relevant=[d for d in dependencies if target_object_id in d.get("target_object_ids",[])]
    if not relevant:
        return {"status":"PASS","ready":True,"dependency_ids":[]}
    blockers=[d["object_id"] for d in relevant if d.get("dependency_status")!="SATISFIED"]
    return {
        "status":"PASS","ready":not blockers,
        "dependency_ids":sorted(d["object_id"] for d in relevant),
        "blocker_dependency_ids":sorted(blockers),
    }
