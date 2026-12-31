# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/task_lease_frontier.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
import hashlib
import json
from copy import deepcopy

from .authorization import authorize_and_audit


def canonical_json(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)


def stable_id(prefix,value):
    return prefix+":"+hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _fail(reason, **extra):
    return {"status":"FAIL_CLOSED","reason":reason,**extra}


def build_task_candidate(*, schedule_result, subject_id, domain_id, work_capability,
                         source_event_id, privacy_class="PROJECT_PRIVATE"):
    """Translate a Frontier schedule candidate into a deterministic, non-durable TASK candidate."""
    if not isinstance(schedule_result,dict) or schedule_result.get("status")!="SCHEDULE_CANDIDATE":
        return _fail("NOT_SCHEDULE_CANDIDATE")
    frontier_id=(schedule_result.get("frontier_item") or {}).get("object_id") or schedule_result.get("frontier_id")
    workers=sorted(set(schedule_result.get("eligible_worker_ids") or []))
    specialist_eligibility=schedule_result.get("specialist_eligibility") or {}
    canonical_specialists=sorted(set(specialist_eligibility.get("eligible_specialist_ids") or []))
    if specialist_eligibility.get("status")!="ELIGIBLE":
        return _fail("CANONICAL_SPECIALIST_ELIGIBILITY_REQUIRED")
    if workers != canonical_specialists:
        return _fail("SCHEDULER_SPECIALIST_ELIGIBILITY_MISMATCH")
    if not all((frontier_id,subject_id,domain_id,work_capability,source_event_id)) or not workers:
        return _fail("INCOMPLETE_SCHEDULE_CANDIDATE")
    identity={
        "source_event_id":source_event_id,
        "frontier_id":frontier_id,
        "subject_id":subject_id,
        "domain_id":domain_id,
        "work_capability":work_capability,
    }
    task_id=stable_id("TASK",identity)
    task={
        "object_id":task_id,
        "object_type":"TASK",
        "subject_id":subject_id,
        "domain_id":domain_id,
        "privacy_class":privacy_class,
        "epistemic_class":"DECISION",
        "provenance":[{"source_type":"FRONTIER_SCHEDULER","source_ref":source_event_id}],
        "task_kind":"FRONTIER_WORK",
        "task_status":"CANDIDATE",
        "required_capability":work_capability,
        "eligible_specialist_ids":workers,
        "source_event_id":source_event_id,
        "frontier_id":frontier_id,
        "task_identity":identity,
        "priority":{
            "value_band":(schedule_result.get("candidate") or {}).get("value_band"),
            "priority_tuple":deepcopy((schedule_result.get("candidate") or {}).get("priority_tuple")),
            "priority_dimensions":deepcopy((schedule_result.get("candidate") or {}).get("priority_dimensions")),
        },
        "causal_trace":deepcopy(schedule_result.get("causal_trace") or []),
    }
    return {"status":"TASK_CANDIDATE","task":task}


def _same_task_identity(existing, candidate):
    return existing.get("task_identity")==candidate.get("task_identity")


def register_task_candidate(store, candidate_result, *, actor_id, audit_event_id,
                            created_at_utc=None):
    """Revalidate current authority before making the deterministic TASK durable."""
    if not isinstance(candidate_result,dict) or candidate_result.get("status")!="TASK_CANDIDATE":
        return _fail("INVALID_TASK_CANDIDATE")
    task=deepcopy(candidate_result["task"])
    decision=authorize_and_audit(
        store,actor_id=actor_id,subject_id=task["subject_id"],domain_id=task["domain_id"],
        capability=task["required_capability"],audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,
        details={"boundary":"TASK_REGISTRATION","task_id":task["object_id"],
                 "source_event_id":task["source_event_id"],"frontier_id":task["frontier_id"]},
    )
    if decision["decision"]!="ALLOW":
        return {
            "status":"BLOCKED","reason":"TASK_AUTHORITY_NOT_CURRENT",
            "authority_decision":decision["decision"],"grant_refs":decision.get("grant_refs",[]),
            "task_id":task["object_id"],
        }
    existing=store.get_object(task["object_id"])
    if existing:
        if existing.get("object_type")!="TASK" or not _same_task_identity(existing,task):
            return _fail("TASK_IDENTITY_COLLISION",task_id=task["object_id"])
        return {
            "status":"ATTACHED_TO_EXISTING","task_id":task["object_id"],
            "state_version":existing["_state_version"],"authority_decision":"ALLOW",
            "grant_refs":list(decision.get("grant_refs") or []),
        }
    task["task_status"]="REGISTERED"
    task["authority_snapshot"]={
        "decision":"ALLOW","grant_refs":list(decision.get("grant_refs") or []),
        "capability":task["required_capability"],
    }
    persisted=store.upsert_object(task)
    return {
        "status":"REGISTERED","task_id":task["object_id"],
        "state_version":persisted["state_version"],"authority_decision":"ALLOW",
        "grant_refs":list(decision.get("grant_refs") or []),
    }


def evaluate_lease_eligibility(store, *, task_id, specialist_id, actor_id,
                               audit_event_id, created_at_utc=None):
    """Evaluate current authority and collision state. Does not acquire a lease."""
    task=store.get_object(task_id)
    if not task or task.get("object_type")!="TASK":
        return _fail("TASK_NOT_FOUND",task_id=task_id)
    if task.get("task_status") not in {"REGISTERED","LEASE_ELIGIBLE"}:
        return _fail("TASK_NOT_LEASE_ELIGIBLE_STATE",task_id=task_id)
    if specialist_id not in set(task.get("eligible_specialist_ids") or []):
        return {
            "status":"BLOCKED","reason":"SPECIALIST_NOT_SCHEDULE_ELIGIBLE",
            "task_id":task_id,"specialist_id":specialist_id,
        }
    decision=authorize_and_audit(
        store,actor_id=actor_id,subject_id=task["subject_id"],domain_id=task["domain_id"],
        capability=task["required_capability"],audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,
        details={"boundary":"LEASE_ELIGIBILITY","task_id":task_id,"specialist_id":specialist_id},
    )
    if decision["decision"]!="ALLOW":
        return {
            "status":"BLOCKED","reason":"LEASE_AUTHORITY_NOT_CURRENT","task_id":task_id,
            "specialist_id":specialist_id,"authority_decision":decision["decision"],
            "grant_refs":decision.get("grant_refs",[]),
        }
    active=[
        o for o in store.list_objects(
            subject_id=task["subject_id"],domain_id=task["domain_id"],object_types=["LEASE"]
        )
        if o.get("lease_class")=="WORK_ITEM" and o.get("task_id")==task_id
        and o.get("lease_status")=="ACTIVE"
    ]
    if active:
        matching=[o for o in active if o.get("specialist_id")==specialist_id]
        if len(active)==1 and matching:
            return {
                "status":"ATTACHED_TO_EXISTING","reason":"ACTIVE_LEASE_ALREADY_HELD",
                "task_id":task_id,"lease_id":matching[0]["object_id"],
                "authority_decision":"ALLOW","grant_refs":list(decision.get("grant_refs") or []),
            }
        return _fail(
            "WORK_ITEM_LEASE_COLLISION",task_id=task_id,
            conflicting_lease_ids=sorted(o["object_id"] for o in active)
        )
    lease_id=stable_id("LEASE",{"task_id":task_id,"specialist_id":specialist_id})
    return {
        "status":"LEASE_ELIGIBLE","task_id":task_id,"lease_id":lease_id,
        "specialist_id":specialist_id,"authority_decision":"ALLOW",
        "grant_refs":list(decision.get("grant_refs") or []),
    }


def acquire_work_item_lease(store, eligibility, *, actor_id, audit_event_id,
                            acquired_at_utc=None, expires_at_utc=None):
    """Acquire a WORK_ITEM lease only from a fresh eligibility result; never activates a specialist."""
    if not isinstance(eligibility,dict) or eligibility.get("status")!="LEASE_ELIGIBLE":
        return _fail("FRESH_LEASE_ELIGIBILITY_REQUIRED")
    task=store.get_object(eligibility["task_id"])
    if not task:
        return _fail("TASK_NOT_FOUND",task_id=eligibility.get("task_id"))
    decision=authorize_and_audit(
        store,actor_id=actor_id,subject_id=task["subject_id"],domain_id=task["domain_id"],
        capability=task["required_capability"],audit_event_id=audit_event_id,
        created_at_utc=acquired_at_utc,
        details={"boundary":"LEASE_ACQUIRE","task_id":task["object_id"],
                 "specialist_id":eligibility["specialist_id"]},
    )
    if decision["decision"]!="ALLOW":
        return {
            "status":"BLOCKED","reason":"LEASE_ACQUIRE_AUTHORITY_NOT_CURRENT",
            "authority_decision":decision["decision"],"task_id":task["object_id"],
        }
    current=evaluate_lease_eligibility(
        store,task_id=task["object_id"],specialist_id=eligibility["specialist_id"],
        actor_id=actor_id,audit_event_id=audit_event_id+":COLLISION",
        created_at_utc=acquired_at_utc,
    )
    if current["status"]=="ATTACHED_TO_EXISTING":
        return current
    if current["status"]!="LEASE_ELIGIBLE" or current["lease_id"]!=eligibility["lease_id"]:
        return _fail("LEASE_ELIGIBILITY_STALE_OR_COLLIDED",task_id=task["object_id"])
    lease={
        "object_id":eligibility["lease_id"],"object_type":"LEASE",
        "subject_id":task["subject_id"],"domain_id":task["domain_id"],
        "privacy_class":task["privacy_class"],"epistemic_class":"DECISION",
        "provenance":[{"source_type":"TASK_CONTROLLER","source_ref":task["object_id"]}],
        "lease_class":"WORK_ITEM","lease_status":"ACTIVE","task_id":task["object_id"],
        "specialist_id":eligibility["specialist_id"],
        "required_capability":task["required_capability"],
        "authority_snapshot":{"decision":"ALLOW","grant_refs":list(decision.get("grant_refs") or [])},
        "acquired_at_utc":acquired_at_utc,"expires_at_utc":expires_at_utc,
        "specialist_activation":False,"execution_authority":False,
        "lineage":{
            "source_event_id":task.get("source_event_id"),"frontier_id":task.get("frontier_id"),
            "task_id":task["object_id"],
        },
    }
    persisted=store.upsert_object(lease)
    return {
        "status":"LEASE_ACQUIRED","lease_id":lease["object_id"],"task_id":task["object_id"],
        "state_version":persisted["state_version"],"specialist_activation":False,
        "execution_authority":False,
    }


def revalidate_lease_authority(store, *, lease_id, actor_id, audit_event_id,
                               created_at_utc=None):
    lease=store.get_object(lease_id)
    if not lease or lease.get("object_type")!="LEASE":
        return _fail("LEASE_NOT_FOUND",lease_id=lease_id)
    task=store.get_object(lease.get("task_id"))
    if not task:
        return _fail("TASK_NOT_FOUND",task_id=lease.get("task_id"))
    decision=authorize_and_audit(
        store,actor_id=actor_id,subject_id=task["subject_id"],domain_id=task["domain_id"],
        capability=task["required_capability"],audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,
        details={"boundary":"LEASE_REVALIDATION","task_id":task["object_id"],"lease_id":lease_id},
    )
    if decision["decision"]=="ALLOW":
        return {
            "status":"ELIGIBLE","lease_id":lease_id,"task_id":task["object_id"],
            "specialist_activation":False,"execution_authority":False,
        }
    if lease.get("lease_status")=="ACTIVE":
        clean=deepcopy(lease); clean.pop("_state_version",None); clean.pop("_source_ids",None)
        clean["lease_status"]="AUTHORITY_INVALIDATED"
        clean["invalidated_reason"]="CURRENT_AUTHORITY_REVOKED_OR_STALE"
        clean["invalidated_at_utc"]=created_at_utc
        store.upsert_object(clean,expected_state_version=lease["_state_version"])
    return {
        "status":"INELIGIBLE","reason":"CURRENT_AUTHORITY_NOT_VALID",
        "lease_id":lease_id,"task_id":task["object_id"],
        "authority_decision":decision["decision"],
        "specialist_activation":False,"execution_authority":False,
    }


def evaluate_execution_authority(store, *, lease_id, actor_id, execution_capability,
                                 audit_event_id, created_at_utc=None):
    """A lease and specialist eligibility are insufficient for consequential execution."""
    lease=store.get_object(lease_id)
    if not lease or lease.get("lease_status")!="ACTIVE":
        return {"status":"BLOCKED","reason":"ACTIVE_LEASE_REQUIRED","execution_authority":False}
    decision=authorize_and_audit(
        store,actor_id=actor_id,subject_id=lease["subject_id"],domain_id=lease["domain_id"],
        capability=execution_capability,audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,
        details={"boundary":"EXECUTION_AUTHORITY","lease_id":lease_id,
                 "specialist_id":lease.get("specialist_id")},
    )
    return {
        "status":"EXECUTION_ELIGIBLE" if decision["decision"]=="ALLOW" else "BLOCKED",
        "reason":None if decision["decision"]=="ALLOW" else "SEPARATE_EXECUTION_AUTHORITY_REQUIRED",
        "execution_authority":decision["decision"]=="ALLOW",
        "specialist_activation":False,
        "grant_refs":list(decision.get("grant_refs") or []),
    }
