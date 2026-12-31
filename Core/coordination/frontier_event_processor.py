# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/frontier_event_processor.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from copy import deepcopy

from .control import eligible_specialists
from .frontier_specialist_bridge import evaluate_schedule_specialist_eligibility
from .frontier_persistence import persist_dependency, persist_frontier_item
from .frontier_projection import resolve_durable_frontier_projections
from .frontier_scheduler import propagate_new_knowledge
from .authorization import authorize_and_audit


def expand_exchange_promotion_event(event):
    if not isinstance(event,dict) or event.get("event_type")!="PB_EXCHANGE_PROMOTION_DURABLE":
        return {"status":"FAIL_CLOSED","reason":"unsupported_event","events":[]}
    for key in ("event_id","import_id","subject_id","promoted_targets"):
        if key not in event:
            return {"status":"FAIL_CLOSED","reason":"missing_"+key,"events":[]}
    out=[]
    for target in event.get("promoted_targets") or []:
        if not target.get("candidate_id") or not target.get("stable_target_id"):
            return {"status":"FAIL_CLOSED","reason":"invalid_promoted_target","events":[]}
        if not target.get("domain_id"):
            return {"status":"FAIL_CLOSED","reason":"promoted_target_missing_domain","events":[]}
        out.append({
            "event_id":event["event_id"]+":TARGET:"+target["candidate_id"],
            "event_type":"FRONTIER_CHANGED",
            "parent_event_id":event["event_id"],
            "import_id":event["import_id"],
            "subject_id":event["subject_id"],
            "domain_id":target["domain_id"],
            "source_object_id":target["stable_target_id"],
            "content_sha256":target.get("content_sha256"),
            "candidate_kind":target.get("candidate_kind"),
        })
    return {"status":"PASS","events":out}


def _specialist_workers(registry, *, domain_id, capability, privacy_classes):
    eligible,reasons=eligible_specialists(
        registry,
        requested_capability=capability,
        requested_domains=[domain_id],
        privacy_classes=privacy_classes,
    )
    workers=[{
        "worker_id":spec["specialist_id"],
        "domain_scope":list(spec.get("domains") or []),
        "supported_capabilities":list(spec.get("capabilities") or []),
    } for spec in eligible]
    return {
        "eligible_specialist_ids":[s["specialist_id"] for s in eligible],
        "reasons":reasons,
        "workers":workers,
    }


def _process_frontier_change(
    store, event, *, actor_id, projection_request_id, work_audit_event_id,
    specialist_registry, work_capability, privacy_classes,
    additional_satisfied_refs=None, collision_risk=0.0, created_at_utc=None,
):
    projection=resolve_durable_frontier_projections(
        store,
        actor_id=actor_id,
        subject_id=event["subject_id"],
        domains=[event["domain_id"]],
        request_id=projection_request_id,
        privacy_classes=privacy_classes,
        created_at_utc=created_at_utc,
    )
    projection_auth=projection["authority_projection"]["domains"][0]
    if projection_auth["decision"]!="ALLOW":
        return {
            "status":"BLOCKED",
            "reason":"FRONTIER_PROJECTION_NOT_AUTHORIZED",
            "event":event,
            "projection_authority":projection_auth,
            "results":[],
        }

    work_decision=authorize_and_audit(
        store,
        actor_id=actor_id,
        subject_id=event["subject_id"],
        domain_id=event["domain_id"],
        capability=work_capability,
        audit_event_id=work_audit_event_id,
        created_at_utc=created_at_utc,
        details={
            "projection_kind":"FRONTIER_SCHEDULER",
            "source_event_id":event["event_id"],
            "parent_exchange_event_id":event.get("parent_event_id"),
        },
    )
    privacy=sorted(set(privacy_classes or [
        "PROJECT_PRIVATE","SHARED_EXPLICIT","PUBLIC"
    ]))
    objects=store.list_objects(
        subject_id=event["subject_id"],
        domain_id=event["domain_id"],
        object_types=["GOAL","DEPENDENCY","FRONTIER_ITEM"],
        privacy_classes=privacy,
    )
    goals={o["object_id"]:o for o in objects if o.get("object_type")=="GOAL"}
    dependencies=[o for o in objects if o.get("object_type")=="DEPENDENCY"]
    frontiers=[o for o in objects if o.get("object_type")=="FRONTIER_ITEM"]

    specialists=_specialist_workers(
        specialist_registry,
        domain_id=event["domain_id"],
        capability=work_capability,
        privacy_classes=privacy,
    )
    satisfied=set(additional_satisfied_refs or [])
    satisfied.add(event["source_object_id"])
    goal_state={"objects":goals}
    results=[]

    for item in frontiers:
        relevant=[d for d in dependencies if item["object_id"] in d.get("target_object_ids",[])]
        outcome=propagate_new_knowledge(
            item=item,
            goal_state=goal_state,
            dependencies=relevant,
            satisfied_refs=sorted(satisfied),
            authority_refs=list(work_decision.get("grant_refs") or []),
            authority_decision=work_decision["decision"],
            workers=specialists["workers"],
            required_capability=work_capability,
            collision_risk=collision_risk,
        )
        persisted=[]
        updated_item=outcome.get("frontier_item")
        if updated_item and updated_item.get("value_vector") != item.get("value_vector"):
            persisted.append(persist_frontier_item(
                store,updated_item,expected_state_version=item["_state_version"]
            ))
        prior_by_id={d["object_id"]:d for d in relevant}
        for updated in outcome.get("dependencies",[]):
            prior=prior_by_id[updated["object_id"]]
            if (
                updated.get("dependency_status") != prior.get("dependency_status")
                or updated.get("satisfied_by_refs") != prior.get("satisfied_by_refs")
            ):
                persisted.append(persist_dependency(
                    store,updated,expected_state_version=prior["_state_version"]
                ))
        result=deepcopy(outcome)
        result["frontier_id"]=item["object_id"]
        result["persisted_transitions"]=persisted
        result["specialist_eligibility"]=evaluate_schedule_specialist_eligibility(
            outcome,
            specialist_registry,
            required_capability=work_capability,
            privacy_classes=privacy,
        )
        results.append(result)

    return {
        "status":"REEVALUATED",
        "event":event,
        "projection_authority":projection_auth,
        "work_authority_decision":work_decision["decision"],
        "work_grant_refs":list(work_decision.get("grant_refs") or []),
        "specialist_candidates":{
            "eligible_specialist_ids":specialists["eligible_specialist_ids"],
            "reasons":specialists["reasons"],
        },
        "results":results,
    }


def process_exchange_promotion_event(
    store, event, *, actor_id, projection_request_id,
    work_audit_event_id_prefix, specialist_registry, work_capability,
    privacy_classes=None, additional_satisfied_refs=None,
    collision_risk=0.0, created_at_utc=None,
):
    """Consume canonical durable Exchange promotion and stop at schedule candidacy."""
    if not isinstance(event,dict) or not event.get("event_id"):
        return {"status":"FAIL_CLOSED","reason":"invalid_event"}
    reevaluation_event_id="FRONTIER-REEVAL:"+event["event_id"]
    existing=store.get_event(reevaluation_event_id)
    if existing is not None:
        return {
            "status":"NO_ACTION","reason":"EVENT_REPLAY",
            "reevaluation_event":existing,"event_record_status":"NO_ACTION",
        }

    expanded=expand_exchange_promotion_event(event)
    if expanded["status"]!="PASS":
        return expanded
    child_results=[]
    for index,child in enumerate(expanded["events"]):
        child_results.append(_process_frontier_change(
            store,child,
            actor_id=actor_id,
            projection_request_id=f"{projection_request_id}:{index}",
            work_audit_event_id=f"{work_audit_event_id_prefix}:{index}",
            specialist_registry=specialist_registry,
            work_capability=work_capability,
            privacy_classes=privacy_classes,
            additional_satisfied_refs=additional_satisfied_refs,
            collision_risk=collision_risk,
            created_at_utc=created_at_utc,
        ))

    reevaluation_event={
        "event_id":reevaluation_event_id,
        "event_type":"FRONTIER_REEVALUATED",
        "source_event_id":event["event_id"],
        "import_id":event.get("import_id"),
        "subject_id":event.get("subject_id"),
        "child_results":[{
            "frontier_change_event_id":r.get("event",{}).get("event_id"),
            "domain_id":r.get("event",{}).get("domain_id"),
            "source_object_id":r.get("event",{}).get("source_object_id"),
            "status":r.get("status"),
            "reason":r.get("reason"),
            "work_authority_decision":r.get("work_authority_decision"),
            "eligible_specialist_ids":r.get("specialist_candidates",{}).get("eligible_specialist_ids",[]),
            "frontier_results":[{
                "frontier_id":fr.get("frontier_id"),
                "status":fr.get("status"),
                "candidate_status":fr.get("candidate",{}).get("status"),
                "eligible_worker_ids":fr.get("eligible_worker_ids",[]),
                "specialist_eligibility":fr.get("specialist_eligibility"),
                "causal_trace":fr.get("causal_trace",[]),
            } for fr in r.get("results",[])],
        } for r in child_results],
        "created_at":created_at_utc,
    }
    recorded=store.record_event(reevaluation_event)
    return {
        "status":"REEVALUATED",
        "child_results":child_results,
        "reevaluation_event":reevaluation_event,
        "event_record_status":recorded["status"],
    }
