# Provenance: copied verbatim from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/worker_return_custody.py.
# Schemas, validation order and fail-closed reasons unchanged (S4 assimilation).
"""Exact, race-recheckable TASK/WORK_ITEM lease custody for typed worker return.

A durable WORK_COMPLETE is a mutation, not a RETRIEVE/VALIDATE projection.
Neither a user-supplied catalog ALLOW nor a self-declared worker ID proves
custody, execution authority, or an independent live IMPLEMENT grant.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

SCHEMA = "PB_EXACT_WORKER_RETURN_CUSTODY_V1"
TASK_STATUSES = {"REGISTERED", "LEASE_ELIGIBLE"}


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        "execution_authority_granted": False,
        "mutation_performed": False,
        "authority_effect": "NONE",
        **extra,
    }


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when.astimezone(timezone.utc) if when.tzinfo is not None else None


def _version(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def evaluate_exact_worker_return_custody(
    *,
    frontier: Mapping[str, Any] | None,
    task: Mapping[str, Any] | None,
    lease: Mapping[str, Any] | None,
    active_task_leases: Sequence[Mapping[str, Any]],
    frontier_id: str,
    task_id: str,
    lease_id: str,
    worker_id: str,
    session_id: str,
    process_id: str,
    expected_task_state_version: int,
    expected_lease_state_version: int,
    evaluation_time: datetime | None = None,
) -> dict[str, Any]:
    """No side effects; use on initial read AND under the commit transaction."""
    values = (frontier_id, task_id, lease_id, worker_id, session_id, process_id)
    if not all(isinstance(x, str) and x for x in values):
        return _fail("RETURN_IDENTITY_INCOMPLETE")
    if not _version(expected_task_state_version) or not _version(expected_lease_state_version):
        return _fail("RETURN_EXPECTED_STATE_VERSION_INVALID")
    if not isinstance(frontier, Mapping) or frontier.get("object_id") != frontier_id:
        return _fail("FRONTIER_NOT_BOUND")
    if not isinstance(task, Mapping) or task.get("object_type") != "TASK" or task.get("object_id") != task_id:
        return _fail("TASK_NOT_BOUND")
    if not isinstance(lease, Mapping) or lease.get("object_type") != "LEASE" or lease.get("object_id") != lease_id:
        return _fail("LEASE_NOT_BOUND")
    if task.get("_state_version") != expected_task_state_version:
        return _fail("TASK_VERSION_STALE")
    if lease.get("_state_version") != expected_lease_state_version:
        return _fail("LEASE_VERSION_STALE")
    if task.get("task_status") not in TASK_STATUSES:
        return _fail("TASK_NOT_EXECUTABLE_STATE")
    if task.get("frontier_id") != frontier_id:
        return _fail("TASK_FRONTIER_MISMATCH")
    if any(task.get(k) != frontier.get(k) or lease.get(k) != frontier.get(k)
           for k in ("subject_id", "domain_id")):
        return _fail("TASK_LEASE_FRONTIER_SCOPE_MISMATCH")
    if worker_id not in set(task.get("eligible_specialist_ids") or []):
        return _fail("WORKER_NOT_TASK_ELIGIBLE")
    lineage = task.get("dispatch_lineage")
    if not isinstance(lineage, Mapping):
        return _fail("TASK_DISPATCH_LINEAGE_UNAVAILABLE")
    for key, expected in (("worker_id",worker_id),("session_id",session_id),("process_id",process_id)):
        if lineage.get(key) != expected:
            return _fail("TASK_DISPATCH_LINEAGE_MISMATCH", field=key)
    if lease.get("lease_class") != "WORK_ITEM":
        return _fail("WORK_ITEM_LEASE_REQUIRED")
    if lease.get("task_id") != task_id or lease.get("specialist_id") != worker_id:
        return _fail("LEASE_TASK_OR_WORKER_MISMATCH")
    if lease.get("required_capability") not in (
        task.get("required_capability"), "IMPLEMENT"
    ):
        return _fail("LEASE_REQUIRED_CAPABILITY_MISMATCH")
    if lease.get("lease_status") != "ACTIVE":
        return _fail("ACTIVE_WORK_ITEM_LEASE_REQUIRED")
    lease_lineage = lease.get("lineage") or {}
    if (isinstance(lease_lineage, Mapping) and lease_lineage.get("frontier_id") is not None
            and lease_lineage.get("frontier_id") != frontier_id):
        return _fail("LEASE_FRONTIER_LINEAGE_MISMATCH")
    if not isinstance(active_task_leases, Sequence) or isinstance(active_task_leases, (str,bytes)):
        return _fail("ACTIVE_LEASE_CENSUS_UNAVAILABLE")
    exact_active = [
        row for row in active_task_leases
        if isinstance(row, Mapping)
        and row.get("lease_class") == "WORK_ITEM"
        and row.get("task_id") == task_id
        and row.get("lease_status") == "ACTIVE"
    ]
    if len(exact_active) != 1 or exact_active[0].get("object_id") != lease_id:
        return _fail("EXACTLY_ONE_ACTIVE_WORK_ITEM_LEASE_REQUIRED",
                     current_active_lease_count=len(exact_active))
    if lease.get("execution_custody") is not True:
        return _fail("EXPLICIT_EXECUTION_CUSTODY_REQUIRED")
    if lease.get("execution_authority") is not True:
        return _fail("EXPLICIT_EXECUTION_AUTHORITY_REQUIRED")
    now = evaluation_time if evaluation_time is not None else datetime.now(timezone.utc)
    if now.tzinfo is None:
        return _fail("EVALUATION_CLOCK_INVALID")
    now = now.astimezone(timezone.utc)
    acquired = _instant(lease.get("acquired_at_utc"))
    expires = _instant(lease.get("expires_at_utc")) if lease.get("expires_at_utc") is not None else None
    if acquired is None or acquired > now:
        return _fail("LEASE_ACQUISITION_TIME_INVALID")
    if lease.get("expires_at_utc") is not None and expires is None:
        return _fail("LEASE_EXPIRY_TIME_INVALID")
    if expires is not None and (expires <= now or expires <= acquired):
        return _fail("LEASE_EXPIRED")
    return {
        "schema": SCHEMA,
        "status": "PASS_CUSTODY_ONLY",
        "frontier_id": frontier_id,
        "task_id": task_id,
        "lease_id": lease_id,
        "worker_id": worker_id,
        "session_id": session_id,
        "process_id": process_id,
        "task_state_version":expected_task_state_version,
        "lease_state_version":expected_lease_state_version,
        "active_lease_count":1,
        "exact_authority_grant_check_still_required":True,
        "external_worker_identity_cryptographically_verified":False,
        "mutation_performed":False,
        "authority_effect":"NONE",
    }
