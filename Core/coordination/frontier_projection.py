# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/frontier_projection.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from copy import deepcopy

from .authorization import authorize_and_audit


def _project_goal(obj):
    return {
        "object_id":obj["object_id"],
        "goal_kind":obj.get("goal_kind"),
        "goal_status":obj.get("goal_status"),
        "parent_goal_ids":list(obj.get("parent_goal_ids") or []),
        "state_version":obj["_state_version"],
    }


def _project_dependency(obj):
    return {
        "object_id":obj["object_id"],
        "dependency_kind":obj.get("dependency_kind"),
        "dependency_status":obj.get("dependency_status"),
        "target_object_ids":list(obj.get("target_object_ids") or []),
        "requires":list(obj.get("requires") or []),
        "satisfaction_mode":obj.get("satisfaction_mode"),
        "state_version":obj["_state_version"],
    }


def _project_frontier(obj):
    return {
        "object_id":obj["object_id"],
        "frontier_kind":obj.get("frontier_kind"),
        "frontier_status":obj.get("frontier_status"),
        "goal_refs":list(obj.get("goal_refs") or []),
        "dependency_refs":list(obj.get("dependency_refs") or []),
        "value_vector":deepcopy(obj.get("value_vector")),
        "state_version":obj["_state_version"],
    }


def resolve_durable_frontier_projections(
    store, *, actor_id, subject_id, domains, request_id,
    privacy_classes=None, created_at_utc=None,
):
    """Return minimized durable Goal/Dependency/Frontier state after current RETRIEVE authority."""
    privacy=sorted(set(privacy_classes or [
        "PROJECT_PRIVATE","SHARED_EXPLICIT","PUBLIC"
    ]))
    goal_domains=[]; dependency_domains=[]; frontier_domains=[]; authority=[]
    for index,domain_id in enumerate(sorted(set(domains or []))):
        decision=authorize_and_audit(
            store,
            actor_id=actor_id,
            subject_id=subject_id,
            domain_id=domain_id,
            capability="RETRIEVE",
            audit_event_id=f"BOOTSTRAP:{request_id}:FRONTIER:{index}",
            created_at_utc=created_at_utc,
            details={"projection_kind":"DURABLE_FRONTIER_STATE"},
        )
        authority.append({
            "domain_id":domain_id,
            "decision":decision["decision"],
            "reason_code":decision["reason_code"],
            "grant_refs":list(decision.get("grant_refs") or []),
        })
        refs={"goal":[],"dependency":[],"frontier":[]}
        if decision["decision"]=="ALLOW":
            objects=store.list_objects(
                subject_id=subject_id,
                domain_id=domain_id,
                object_types=["GOAL","DEPENDENCY","FRONTIER_ITEM"],
                privacy_classes=privacy,
            )
            refs["goal"]=[_project_goal(o) for o in objects if o.get("object_type")=="GOAL"]
            refs["dependency"]=[_project_dependency(o) for o in objects if o.get("object_type")=="DEPENDENCY"]
            refs["frontier"]=[_project_frontier(o) for o in objects if o.get("object_type")=="FRONTIER_ITEM"]
        goal_domains.append({"domain_id":domain_id,"object_refs":refs["goal"]})
        dependency_domains.append({"domain_id":domain_id,"object_refs":refs["dependency"]})
        frontier_domains.append({"domain_id":domain_id,"object_refs":refs["frontier"]})
    return {
        "authority_projection":{"source":"CURRENT_DURABLE_AUTHORITY","domains":authority},
        "goal_projection":{"schema":"PB_GOAL_PROJECTION_V1","domains":goal_domains},
        "dependency_projection":{"schema":"PB_DEPENDENCY_PROJECTION_V1","domains":dependency_domains},
        "frontier_projection":{"schema":"PB_FRONTIER_PROJECTION_V1","domains":frontier_domains},
    }


def frontier_projection_visible_ids(projection):
    return {
        item["object_id"]
        for domain in (projection or {}).get("domains",[])
        for item in domain.get("object_refs",[])
    }
