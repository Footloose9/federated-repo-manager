#!/usr/bin/env python3
"""Blueprint Genesis federated Control Center read model.

The projection is intentionally read-only. Visibility of a managed project,
Ready Work, authority state, or a human gate never creates cross-project
mutation authority.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

SCHEMA = "PB_BLUEPRINT_GENESIS_CONTROL_CENTER_V1"
ROOT_SCHEMA_PREFIX = "PB_PRIVATE_ROOT_PORTFOLIO_MODEL_"
CATALOG_SCHEMA = "PB_PORTFOLIO_READY_WORK_CATALOG_V1"


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "mutation_performed": False,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }


def _strings(value: Any, *, required: bool = False) -> list[str] | None:
    if value is None:
        return None if required else []
    if not isinstance(value, list):
        return None
    if any(not isinstance(item, str) or not item for item in value):
        return None
    return sorted(set(value))


def _priority(row: Mapping[str, Any]) -> float:
    vector = row.get("selection_vector") or {}
    values = vector.get("values") if isinstance(vector, Mapping) else None
    if isinstance(values, list) and values:
        value = values[0]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    value = row.get("priority")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _project_ready_work(records: list[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
    ready: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    for row in records:
        if not isinstance(row, Mapping):
            return None
        work_id = row.get("work_id")
        if not isinstance(work_id, str) or not work_id:
            return None
        collision = _strings(row.get("collision_scope"))
        authority_refs = _strings(row.get("authority_refs"))
        blocker_scope = _strings(row.get("blocker_scope"))
        if None in (collision, authority_refs, blocker_scope):
            return None
        item = {
            "work_id": work_id,
            "title": row.get("title"),
            "domain_id": row.get("domain_id"),
            "managed_project_ref": row.get("managed_project_ref"),
            "readiness": row.get("readiness"),
            "dependency_state": row.get("dependency_state"),
            "occupation_state": row.get("occupation_state"),
            "authority_state": row.get("authority_state"),
            "authority_refs": authority_refs,
            "collision_scope": collision,
            "priority": _priority(row),
            "service_function": row.get("service_function"),
        }
        if row.get("readiness") == "READY" and row.get("dependency_state") == "SATISFIED":
            ready.append(item)
        else:
            blockers.append({
                "work_id": work_id,
                "title": row.get("title"),
                "readiness": row.get("readiness"),
                "dependency_state": row.get("dependency_state"),
                "blocker_scope": blocker_scope,
                "depends_on": _strings(row.get("depends_on")) or [],
            })
    ready.sort(key=lambda row: (-row["priority"], row["work_id"]))
    blockers.sort(key=lambda row: row["work_id"])
    return ready, blockers


def _project_managed_projects(rows: Any) -> list[dict[str, Any]] | None:
    if not isinstance(rows, list):
        return None
    out = []
    for row in rows:
        if not isinstance(row, Mapping):
            return None
        project_id = row.get("project_id")
        if not isinstance(project_id, str) or not project_id:
            return None
        out.append({
            "project_id": project_id,
            "project_role": row.get("project_role"),
            "relation_to_root": row.get("relation_to_root"),
            "state": row.get("state"),
        })
    return sorted(out, key=lambda row: row["project_id"])


def _project_human_gates(rows: Any) -> list[dict[str, Any]] | None:
    if not isinstance(rows, list):
        return None
    out = []
    for row in rows:
        if not isinstance(row, Mapping):
            return None
        gate_id = row.get("gate_id")
        if not isinstance(gate_id, str) or not gate_id:
            return None
        refs = _strings(row.get("source_refs"), required=True)
        if refs is None:
            return None
        out.append({
            "gate_id": gate_id,
            "reason": row.get("reason"),
            "state": row.get("state"),
            "source_refs": refs,
        })
    return sorted(out, key=lambda row: row["gate_id"])


def _project_stale_leases(rows: Any) -> list[dict[str, Any]] | None:
    if not isinstance(rows, list):
        return None
    out = []
    for row in rows:
        if not isinstance(row, Mapping):
            return None
        lease_id = row.get("lease_id")
        if not isinstance(lease_id, str) or not lease_id:
            return None
        out.append({
            "lease_id": lease_id,
            "task_id": row.get("task_id"),
            "lease_status": row.get("lease_status"),
            "liveness_state": row.get("liveness_state"),
            "checkpoint_ref": row.get("checkpoint_ref"),
        })
    return sorted(out, key=lambda row: row["lease_id"])


def _project_details(
    managed_projects: list[dict[str, Any]],
    projections: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], str | None]:
    projections = projections or {}
    allowed_projects = {row["project_id"] for row in managed_projects}
    out: dict[str, Any] = {}
    for project_id in sorted(allowed_projects):
        projection = projections.get(project_id)
        if projection is None:
            out[project_id] = {
                "status": "WITHHELD",
                "reason": "NO_COMPARTMENT_SCOPED_PROJECTION",
            }
            continue
        if not isinstance(projection, Mapping):
            return {}, "PROJECT_DETAIL_PROJECTION_INVALID"
        if projection.get("projection_status") != "ALLOWED":
            out[project_id] = {
                "status": "WITHHELD",
                "reason": "PROJECTION_NOT_ALLOWED",
            }
            continue
        scope_ref = projection.get("compartment_scope_ref")
        refs = _strings(projection.get("provenance_refs"), required=True)
        detail = projection.get("detail")
        if (
            not isinstance(scope_ref, str)
            or not scope_ref
            or not refs
            or not isinstance(detail, Mapping)
        ):
            return {}, "PROJECT_DETAIL_PROVENANCE_OR_SCOPE_REQUIRED"
        out[project_id] = {
            "status": "VISIBLE",
            "compartment_scope_ref": scope_ref,
            "provenance_refs": refs,
            "detail": deepcopy(dict(detail)),
        }
    return out, None


def build_blueprint_genesis_control_center(
    *,
    root_portfolio: Mapping[str, Any],
    ready_work_catalog: Mapping[str, Any],
    runtime_health: Mapping[str, Any],
    human_gates: list[Mapping[str, Any]] | None = None,
    stale_leases: list[Mapping[str, Any]] | None = None,
    project_detail_projections: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(root_portfolio, Mapping):
        return _fail("ROOT_PORTFOLIO_NOT_OBJECT")
    if not str(root_portfolio.get("schema") or "").startswith(ROOT_SCHEMA_PREFIX):
        return _fail("ROOT_PORTFOLIO_SCHEMA_INVALID")
    if root_portfolio.get("status") != "ACTIVE_CURRENT_PROJECTION":
        return _fail("ROOT_PORTFOLIO_NOT_CURRENT")

    if not isinstance(ready_work_catalog, Mapping):
        return _fail("READY_WORK_CATALOG_NOT_OBJECT")
    if ready_work_catalog.get("schema") != CATALOG_SCHEMA:
        return _fail("READY_WORK_CATALOG_SCHEMA_INVALID")
    if ready_work_catalog.get("status") != "ACTIVE_CURRENT_PROJECTION":
        return _fail("READY_WORK_CATALOG_NOT_CURRENT")

    if not isinstance(runtime_health, Mapping):
        return _fail("RUNTIME_HEALTH_NOT_OBJECT")
    runtime_status = runtime_health.get("runtime_status")
    current_runtime_epoch_ref = runtime_health.get("current_runtime_epoch_ref")
    scheduler_observation_ref = runtime_health.get("scheduler_observation_ref")
    if not all(
        isinstance(value, str) and value
        for value in (runtime_status, current_runtime_epoch_ref, scheduler_observation_ref)
    ):
        return _fail("RUNTIME_HEALTH_FIELDS_REQUIRED")
    limitations = _strings(runtime_health.get("limitations"))
    if limitations is None:
        return _fail("RUNTIME_HEALTH_LIMITATIONS_INVALID")

    projects = _project_managed_projects(root_portfolio.get("managed_projects"))
    if projects is None:
        return _fail("MANAGED_PROJECTS_INVALID")
    work = _project_ready_work(list(ready_work_catalog.get("work_records") or []))
    if work is None:
        return _fail("READY_WORK_RECORDS_INVALID")
    ready, blockers = work
    gates = _project_human_gates(human_gates or [])
    leases = _project_stale_leases(stale_leases or [])
    if gates is None:
        return _fail("HUMAN_GATES_INVALID")
    if leases is None:
        return _fail("STALE_LEASES_INVALID")

    details, detail_error = _project_details(projects, project_detail_projections)
    if detail_error:
        return _fail(detail_error)

    currentness = root_portfolio.get("currentness")
    if not isinstance(currentness, Mapping):
        return _fail("ROOT_CURRENTNESS_INVALID")

    return {
        "schema": SCHEMA,
        "status": "PASS",
        "root": {
            "brain_instance_id": (root_portfolio.get("root_brain") or {}).get("brain_instance_id"),
            "source_of_truth": (root_portfolio.get("operational_control_plane") or {}).get("source_of_truth"),
            "portfolio_model_id": root_portfolio.get("model_id"),
        },
        "health": {
            "runtime_status": runtime_status,
            "current_runtime_epoch_ref": current_runtime_epoch_ref,
            "scheduler_observation_ref": scheduler_observation_ref,
            "limitations": limitations,
        },
        "currentness": {
            "root_observed_main_ref": currentness.get("observed_main_ref"),
            "checkpoint_ref": currentness.get("checkpoint_ref"),
            "catalog_observed_main_ref": ready_work_catalog.get("observed_main_ref"),
            "catalog_source_state_ref": ready_work_catalog.get("source_state_ref"),
        },
        "managed_projects": projects,
        "project_details": details,
        "ready_work": ready,
        "blockers": blockers,
        "human_gates": gates,
        "stale_leases": leases,
        "authority_boundaries": {
            "visibility_grants_authority": False,
            "ready_work_selection_grants_authority": False,
            "cross_project_mutation_authority": False,
            "project_detail_requires_compartment_scope": True,
            "project_detail_requires_provenance": True,
        },
        "mutation_performed": False,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }
