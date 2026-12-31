# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/frontier_scheduler.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from copy import deepcopy

from .goals import goal_alignment_projection
from .dependencies import propagate_dependency_set, targets_ready
from .knowledge_frontier import scheduler_frontier_candidate


def reevaluate_goal_relevance(item, goal_state):
    projection=goal_alignment_projection(goal_state,item.get("goal_refs",[]))
    if projection.get("status")!="PASS":
        return projection
    out=deepcopy(item)
    before=out["value_vector"].get("goal_relevance")
    after=projection["goal_relevance"]
    out["value_vector"]["goal_relevance"]=after
    return {
        "status":"PASS","item":out,"changed":before!=after,
        "before":before,"after":after,"projection":projection,
    }


def discover_workers(*, item, workers, required_capability=None):
    eligible=[]; rejected=[]
    for worker in workers:
        wid=worker.get("worker_id")
        reasons=[]
        domains=set(worker.get("domain_scope",[]))
        if "*" not in domains and item.get("domain_id") not in domains:
            reasons.append("DOMAIN_SCOPE")
        if required_capability:
            capabilities=set(worker.get("supported_capabilities",[]))
            if required_capability not in capabilities:
                reasons.append("CAPABILITY")
        if reasons:
            rejected.append({"worker_id":wid,"reason_codes":reasons})
        else:
            eligible.append(wid)
    return {"status":"PASS","eligible_worker_ids":sorted(x for x in eligible if x),"rejected":rejected}


def propagate_new_knowledge(*, item, goal_state, dependencies, satisfied_refs,
                            authority_refs, authority_decision, workers,
                            required_capability=None, collision_risk=0.0):
    trace=[]
    goal_result=reevaluate_goal_relevance(item,goal_state)
    if goal_result.get("status")!="PASS":
        return goal_result
    updated=goal_result["item"]
    trace.append({
        "stage":"GOAL_RELEVANCE_REEVALUATION",
        "frontier_id":item["object_id"],
        "changed":goal_result["changed"],
        "before":goal_result["before"],"after":goal_result["after"],
        "basis":goal_result["projection"]["basis"],
        "goal_ids":goal_result["projection"]["direct_active_goal_ids"]+
                   goal_result["projection"]["inherited_active_goal_ids"],
    })

    dep_result=propagate_dependency_set(
        dependencies,satisfied_refs=satisfied_refs,authority_refs=authority_refs
    )
    trace.append({
        "stage":"DEPENDENCY_PROPAGATION",
        "newly_satisfied_dependency_ids":dep_result["newly_satisfied_dependency_ids"],
        "transitions":dep_result["transitions"],
    })
    readiness=targets_ready(dep_result["dependencies"],item["object_id"])
    trace.append({
        "stage":"READINESS",
        "ready":readiness["ready"],
        "blocker_dependency_ids":readiness.get("blocker_dependency_ids",[]),
    })

    candidate=scheduler_frontier_candidate(
        updated,authority_decision=authority_decision,
        dependencies_ready=readiness["ready"],worker_compatible=True,
        collision_risk=collision_risk,
    )
    trace.append({
        "stage":"AUTHORITY_AND_PRIORITY",
        "status":candidate["status"],
        "reason":candidate.get("reason"),
        "value_band":candidate.get("value_band"),
        "priority_tuple":candidate.get("priority_tuple"),
    })
    if candidate["status"]!="CANDIDATE":
        return {
            "status":"BLOCKED","frontier_item":updated,
            "dependencies":dep_result["dependencies"],
            "candidate":candidate,"eligible_worker_ids":[],"causal_trace":trace,
        }

    discovery=discover_workers(item=updated,workers=workers,required_capability=required_capability)
    trace.append({
        "stage":"WORKER_DISCOVERY",
        "eligible_worker_ids":discovery["eligible_worker_ids"],
        "rejected":discovery["rejected"],
    })
    if not discovery["eligible_worker_ids"]:
        return {
            "status":"BLOCKED","reason":"NO_COMPATIBLE_WORKER",
            "frontier_item":updated,"dependencies":dep_result["dependencies"],
            "candidate":candidate,"eligible_worker_ids":[],"causal_trace":trace,
        }
    return {
        "status":"SCHEDULE_CANDIDATE","frontier_item":updated,
        "dependencies":dep_result["dependencies"],"candidate":candidate,
        "eligible_worker_ids":discovery["eligible_worker_ids"],
        "causal_trace":trace,
    }
