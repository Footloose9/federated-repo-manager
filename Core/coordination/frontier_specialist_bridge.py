# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/bootstrap/frontier_specialist_bridge.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).

from .control import eligible_specialists

BOUNDARY_INVARIANTS={
    "SCHEDULE_CANDIDATE_IS_NOT_TASK": True,
    "TASK_IS_NOT_LEASE": True,
    "LEASE_IS_NOT_SPECIALIST_ACTIVATION": True,
    "SPECIALIST_ACTIVATION_IS_NOT_EXECUTION_AUTHORITY": True,
}

class FrontierSpecialistBridgeError(Exception):
    pass

def evaluate_schedule_specialist_eligibility(
    schedule_result, registry, *, required_capability, privacy_classes,
):
    """Validate a canonical scheduler candidate against the current specialist registry.

    This function does not create a task, acquire a lease, mutate specialist activation,
    or grant execution authority.
    """
    if not isinstance(schedule_result,dict):
        raise FrontierSpecialistBridgeError("invalid_schedule_result")
    if schedule_result.get("status")!="SCHEDULE_CANDIDATE":
        return {
            "schema":"PB_SCHEDULE_SPECIALIST_ELIGIBILITY_V1",
            "status":"NO_ACTION",
            "reason":"NOT_SCHEDULE_CANDIDATE",
            "eligible_specialist_ids":[],
            "boundary":_boundary(False),
        }
    item=schedule_result.get("frontier_item") or {}
    domain_id=item.get("domain_id")
    if not domain_id:
        return {
            "schema":"PB_SCHEDULE_SPECIALIST_ELIGIBILITY_V1",
            "status":"FAIL_CLOSED",
            "reason":"UNRESOLVED_FRONTIER_DOMAIN",
            "eligible_specialist_ids":[],
            "boundary":_boundary(True),
        }

    eligible,reasons=eligible_specialists(
        registry,
        requested_capability=required_capability,
        requested_domains=[domain_id],
        privacy_classes=privacy_classes,
    )
    deterministic_ids=[s["specialist_id"] for s in eligible]
    scheduler_ids=sorted(set(schedule_result.get("eligible_worker_ids") or []))
    if scheduler_ids != sorted(deterministic_ids):
        return {
            "schema":"PB_SCHEDULE_SPECIALIST_ELIGIBILITY_V1",
            "status":"FAIL_CLOSED",
            "reason":"SCHEDULER_SPECIALIST_ELIGIBILITY_MISMATCH",
            "scheduler_ids":scheduler_ids,
            "registry_eligible_ids":sorted(deterministic_ids),
            "eligible_specialist_ids":[],
            "reasons":reasons,
            "boundary":_boundary(True),
        }

    return {
        "schema":"PB_SCHEDULE_SPECIALIST_ELIGIBILITY_V1",
        "status":"ELIGIBLE" if deterministic_ids else "BLOCKED",
        "reason":"ELIGIBLE_SPECIALIST_EXISTS" if deterministic_ids else "NO_ELIGIBLE_SPECIALIST",
        "eligible_specialist_ids":sorted(deterministic_ids),
        "reasons":reasons,
        "boundary":_boundary(True),
    }

def _boundary(schedule_candidate):
    return {
        **BOUNDARY_INVARIANTS,
        "schedule_candidate":bool(schedule_candidate),
        "task_created":False,
        "lease_acquired":False,
        "specialist_registry_mutated":False,
        "specialist_activated_by_bridge":False,
        "execution_authority_granted":False,
    }
