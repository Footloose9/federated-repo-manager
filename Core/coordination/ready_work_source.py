# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/ready_work_source.py
# Only import paths (if any) are changed to the FU coordination package (S6 assimilation).
import hashlib
import json
from copy import deepcopy

from .dependencies import targets_ready

FAIL_CLOSED = "FAIL_CLOSED"
ALLOW = "ALLOW"
ACTIVE_CLAIM_STATES = {"CLAIMED", "ACTIVE", "RESULT_READY", "VALIDATING", "INTEGRATING"}

REQUIRED_SOURCE_REFS = (
    "canonical_main",
    "frontier_projection",
    "scheduler_projection",
    "task_state",
    "claim_state",
    "lease_state",
    "authority_state",
)


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def stable_source_state_ref(source_refs):
    if not isinstance(source_refs, dict):
        return {"status": FAIL_CLOSED, "reason": "SOURCE_REFS_NOT_OBJECT"}
    missing = [key for key in REQUIRED_SOURCE_REFS if not source_refs.get(key)]
    if missing:
        return {"status": FAIL_CLOSED, "reason": "SOURCE_REFS_INCOMPLETE", "missing": missing}
    normalized = {key: str(source_refs[key]) for key in REQUIRED_SOURCE_REFS}
    digest = hashlib.sha256(canonical_json(normalized).encode("utf-8")).hexdigest()
    return {
        "status": "PASS",
        "source_refs": normalized,
        "source_state_ref": "PB_READY_WORK_SOURCE_STATE_V1:" + digest,
    }


def _flatten_projection(projection, expected_schema, projection_name):
    if not isinstance(projection, dict) or projection.get("schema") != expected_schema:
        return {
            "status": FAIL_CLOSED,
            "reason": projection_name + "_SCHEMA_MISMATCH",
        }
    rows = []
    for domain in projection.get("domains") or []:
        domain_id = domain.get("domain_id")
        if not domain_id:
            return {"status": FAIL_CLOSED, "reason": projection_name + "_DOMAIN_ID_REQUIRED"}
        for row in domain.get("object_refs") or []:
            item = deepcopy(row)
            item["_projection_domain_id"] = domain_id
            rows.append(item)
    return {"status": "PASS", "rows": rows}


def _unique_index(rows, key_fn, collision_reason):
    out = {}
    for row in rows:
        key = key_fn(row)
        if not key:
            continue
        if key in out:
            return {"status": FAIL_CLOSED, "reason": collision_reason, "key": key}
        out[key] = row
    return {"status": "PASS", "index": out}


def _frontier_work_contract(schedule_result, frontier):
    item = schedule_result.get("frontier_item") or {}
    missing = []

    capabilities = item.get("capability_requirements")
    if capabilities is None and item.get("required_capability"):
        capabilities = [item.get("required_capability")]
    if not isinstance(capabilities, list) or not capabilities:
        missing.append("capability_requirements")

    completion = item.get("completion_criteria")
    if not isinstance(completion, list) or not completion:
        missing.append("completion_criteria")

    checkpoint = item.get("checkpoint_requirement")
    if not isinstance(checkpoint, dict):
        missing.append("checkpoint_requirement")

    if missing:
        return {
            "status": FAIL_CLOSED,
            "reason": "MISSING_UPSTREAM_WORK_CONTRACT_FIELDS",
            "missing": missing,
        }

    context_refs = item.get("context_refs")
    if context_refs is None:
        context_refs = (
            [frontier["object_id"]]
            + list(frontier.get("goal_refs") or [])
            + list(frontier.get("dependency_refs") or [])
        )
    if not isinstance(context_refs, list) or not context_refs:
        return {"status": FAIL_CLOSED, "reason": "BOUNDED_CONTEXT_REFS_REQUIRED"}

    return {
        "status": "PASS",
        "capability_requirements": sorted(set(capabilities)),
        "context_refs": sorted(set(context_refs)),
        "completion_criteria": list(completion),
        "checkpoint_requirement": deepcopy(checkpoint),
        "evidence_requirement": deepcopy(item.get("evidence_requirement")),
        "work_quantum": item.get("work_quantum") or frontier["object_id"],
        "temporary_role": item.get("temporary_role"),
        "privacy_locality": deepcopy(item.get("privacy_locality")),
        "provider_runtime_constraints": deepcopy(item.get("provider_runtime_constraints")),
        "risk": deepcopy(item.get("risk")),
        "cost_time": deepcopy(item.get("cost_time")),
        "evidence_need": deepcopy(item.get("evidence_need")),
        "structural_unlock_vector": deepcopy(item.get("structural_unlock_vector")),
    }


def _selection_vector(schedule_result):
    candidate = schedule_result.get("candidate") or {}
    dimensions = candidate.get("priority_dimensions")
    values = candidate.get("priority_tuple")
    if not isinstance(dimensions, list) or not dimensions:
        return {"status": FAIL_CLOSED, "reason": "SCHEDULER_SELECTION_DIMENSIONS_REQUIRED"}
    if not isinstance(values, (list, tuple)) or len(values) != len(dimensions):
        return {"status": FAIL_CLOSED, "reason": "SCHEDULER_SELECTION_VECTOR_ARITY_MISMATCH"}
    return {
        "status": "PASS",
        "selection_vector": {
            "dimensions": list(dimensions),
            "values": list(values),
        },
    }


def _occupation_for_frontier(frontier_id, task_records, lease_records, task_claim_state):
    matching_tasks = [
        task for task in task_records
        if task.get("object_type") == "TASK"
        and task.get("frontier_id") == frontier_id
        and task.get("task_kind") != "BATON_CHILD"
    ]
    if len(matching_tasks) > 1:
        return {
            "status": FAIL_CLOSED,
            "reason": "MULTIPLE_CURRENT_TASKS_FOR_FRONTIER",
            "task_ids": sorted(task.get("object_id") for task in matching_tasks),
        }

    task_ids = {task.get("object_id") for task in matching_tasks if task.get("object_id")}
    active_leases = [
        lease for lease in lease_records
        if lease.get("object_type") == "LEASE"
        and lease.get("lease_class") == "WORK_ITEM"
        and lease.get("lease_status") == "ACTIVE"
        and lease.get("task_id") in task_ids
    ]
    active_claims = [
        claim for claim in task_claim_state.get("tasks", [])
        if claim.get("task_id") in task_ids and claim.get("state") in ACTIVE_CLAIM_STATES
    ]

    occupied_refs = sorted(
        [lease.get("object_id") for lease in active_leases if lease.get("object_id")]
        + [claim.get("task_id") for claim in active_claims if claim.get("task_id")]
    )
    collision_scope = sorted({frontier_id, *task_ids, *occupied_refs})
    return {
        "status": "PASS",
        "occupation_state": "OCCUPIED" if occupied_refs else "FREE",
        "occupied_refs": occupied_refs,
        "collision_scope": collision_scope,
    }


def materialize_ready_work_source(
    *,
    frontier_projection,
    dependency_projection,
    schedule_results,
    task_records,
    lease_records,
    task_claim_state,
    authority_decisions,
    source_refs,
):
    """Build PR #57-compatible work_records from explicit current authoritative inputs.

    Pure adapter only: no task/claim/lease/authority mutation and no specialist activation.
    """
    source = stable_source_state_ref(source_refs)
    if source["status"] != "PASS":
        return source

    frontier_rows = _flatten_projection(
        frontier_projection, "PB_FRONTIER_PROJECTION_V1", "FRONTIER_PROJECTION"
    )
    dependency_rows = _flatten_projection(
        dependency_projection, "PB_DEPENDENCY_PROJECTION_V1", "DEPENDENCY_PROJECTION"
    )
    if frontier_rows["status"] != "PASS":
        return frontier_rows
    if dependency_rows["status"] != "PASS":
        return dependency_rows
    if not isinstance(schedule_results, list):
        return {"status": FAIL_CLOSED, "reason": "SCHEDULE_RESULTS_NOT_ARRAY"}
    if not isinstance(task_records, list) or not isinstance(lease_records, list):
        return {"status": FAIL_CLOSED, "reason": "TASK_OR_LEASE_STATE_NOT_ARRAY"}
    if (
        not isinstance(task_claim_state, dict)
        or task_claim_state.get("schema") != "HF_TASK_CLAIM_STATE_V1"
        or not isinstance(task_claim_state.get("tasks"), list)
    ):
        return {"status": FAIL_CLOSED, "reason": "CURRENT_TASK_CLAIM_STATE_REQUIRED"}
    if not isinstance(authority_decisions, list):
        return {"status": FAIL_CLOSED, "reason": "AUTHORITY_DECISIONS_NOT_ARRAY"}

    schedules = _unique_index(
        schedule_results,
        lambda row: (row.get("frontier_item") or {}).get("object_id") or row.get("frontier_id"),
        "DUPLICATE_SCHEDULER_RESULT",
    )
    authority = _unique_index(
        authority_decisions,
        lambda row: row.get("frontier_id"),
        "DUPLICATE_CURRENT_AUTHORITY_DECISION",
    )
    if schedules["status"] != "PASS":
        return schedules
    if authority["status"] != "PASS":
        return authority

    dependencies = dependency_rows["rows"]
    work_records = []
    excluded = []
    failures = []

    for frontier in sorted(frontier_rows["rows"], key=lambda row: str(row.get("object_id", ""))):
        frontier_id = frontier.get("object_id")
        domain_id = frontier.get("_projection_domain_id")
        if not frontier_id or not domain_id or "state_version" not in frontier:
            failures.append({
                "status": FAIL_CLOSED,
                "reason": "FRONTIER_PROJECTION_IDENTITY_INCOMPLETE",
                "work_id": frontier_id,
            })
            continue
        if frontier.get("frontier_status") != "OPEN":
            excluded.append({"work_id": frontier_id, "reason": "FRONTIER_NOT_OPEN"})
            continue

        schedule = schedules["index"].get(frontier_id)
        if not schedule or schedule.get("status") != "SCHEDULE_CANDIDATE":
            excluded.append({"work_id": frontier_id, "reason": "NOT_CURRENT_SCHEDULE_CANDIDATE"})
            continue

        scheduled_item = schedule.get("frontier_item") or {}
        if scheduled_item.get("state_version") != frontier.get("state_version"):
            failures.append({
                "status": FAIL_CLOSED,
                "reason": "SCHEDULER_FRONTIER_VERSION_MISMATCH",
                "work_id": frontier_id,
            })
            continue

        readiness = targets_ready(dependencies, frontier_id)
        if readiness.get("status") != "PASS":
            failures.append({
                "status": FAIL_CLOSED,
                "reason": "DEPENDENCY_READINESS_UNRESOLVED",
                "work_id": frontier_id,
            })
            continue
        if not readiness.get("ready"):
            excluded.append({
                "work_id": frontier_id,
                "reason": "DEPENDENCIES_NOT_SATISFIED",
                "blocker_dependency_ids": list(readiness.get("blocker_dependency_ids") or []),
            })
            continue

        current_authority = authority["index"].get(frontier_id)
        if not current_authority:
            failures.append({
                "status": FAIL_CLOSED,
                "reason": "CURRENT_AUTHORITY_DECISION_REQUIRED",
                "work_id": frontier_id,
            })
            continue
        if current_authority.get("state_ref") != source["source_refs"]["authority_state"]:
            failures.append({
                "status": FAIL_CLOSED,
                "reason": "AUTHORITY_DECISION_SOURCE_STATE_MISMATCH",
                "work_id": frontier_id,
            })
            continue
        if current_authority.get("decision") != ALLOW:
            excluded.append({
                "work_id": frontier_id,
                "reason": "CURRENT_AUTHORITY_NOT_ALLOW",
                "authority_state": current_authority.get("decision"),
            })
            continue

        occupation = _occupation_for_frontier(
            frontier_id, task_records, lease_records, task_claim_state
        )
        if occupation["status"] != "PASS":
            failures.append({**occupation, "work_id": frontier_id})
            continue
        if occupation["occupation_state"] != "FREE":
            excluded.append({
                "work_id": frontier_id,
                "reason": "CURRENT_WORK_OCCUPIED",
                "occupied_refs": occupation["occupied_refs"],
            })
            continue

        contract = _frontier_work_contract(schedule, frontier)
        if contract["status"] != "PASS":
            failures.append({**contract, "work_id": frontier_id})
            continue

        vector = _selection_vector(schedule)
        if vector["status"] != "PASS":
            failures.append({**vector, "work_id": frontier_id})
            continue

        provenance_refs = sorted({
            *source["source_refs"].values(),
            frontier_id + "@state_version:" + str(frontier["state_version"]),
        })
        record = {
            "work_id": frontier_id,
            "domain_id": domain_id,
            "work_quantum": contract["work_quantum"],
            "readiness": "READY",
            "dependency_state": "SATISFIED",
            "authority_state": "ALLOW",
            "authority_refs": sorted(set(current_authority.get("grant_refs") or [])),
            "blocker_scope": [],
            "occupation_state": "FREE",
            "capability_requirements": contract["capability_requirements"],
            "context_refs": contract["context_refs"],
            "completion_criteria": contract["completion_criteria"],
            "checkpoint_requirement": contract["checkpoint_requirement"],
            "selection_vector": vector["selection_vector"],
            "collision_scope": occupation["collision_scope"],
            "provenance_refs": provenance_refs,
        }
        for key in (
            "evidence_requirement", "temporary_role", "privacy_locality",
            "provider_runtime_constraints", "risk", "cost_time",
            "evidence_need", "structural_unlock_vector",
        ):
            if contract.get(key) is not None:
                record[key] = deepcopy(contract[key])
        work_records.append(record)

    return {
        "status": "PASS" if not failures else FAIL_CLOSED,
        "schema": "PB_READY_WORK_SOURCE_PROJECTION_V1",
        "authoritative": False,
        "source_authority": "DERIVED_FROM_CURRENT_AUTHORITATIVE_STATE",
        "rebuildable": True,
        "incrementally_refreshable_by": "work_id",
        "source_state_ref": source["source_state_ref"],
        "source_refs": source["source_refs"],
        "work_records": work_records,
        "excluded": excluded,
        "failures": failures,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
