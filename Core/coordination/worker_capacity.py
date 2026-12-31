# Provenance: copied verbatim from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/worker_capacity.py.
# Schemas, validation order and fail-closed reasons unchanged (S4 assimilation).
"""Deterministic worker-capacity evaluation for bounded multi-Baton dispatch."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

SCHEMA = "PB_WORKER_CAPACITY_EVALUATION_V1"
MUTATION_CLASSES = {"READ_ONLY", "MUTATING"}


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def evaluate_worker_capacity(
    profile: Mapping[str, Any],
    *,
    active_batons: Sequence[Mapping[str, Any]],
    requested_mutation_class: str,
) -> dict[str, Any]:
    if not isinstance(profile, Mapping):
        return _fail("PROFILE_NOT_OBJECT")
    worker_id = profile.get("worker_id")
    max_active = profile.get("max_active_batons")
    max_mutating = profile.get("max_mutating_batons")
    if not isinstance(worker_id, str) or not worker_id:
        return _fail("WORKER_ID_REQUIRED")
    if isinstance(max_active, bool) or not isinstance(max_active, int) or max_active < 1:
        return _fail("MAX_ACTIVE_BATONS_INVALID")
    if isinstance(max_mutating, bool) or not isinstance(max_mutating, int):
        return _fail("MAX_MUTATING_BATONS_INVALID")
    if max_mutating < 0 or max_mutating > max_active:
        return _fail("MAX_MUTATING_BATONS_INVALID")
    if requested_mutation_class not in MUTATION_CLASSES:
        return _fail("REQUESTED_MUTATION_CLASS_INVALID")

    active_rows = []
    for row in active_batons:
        if not isinstance(row, Mapping):
            return _fail("ACTIVE_BATON_NOT_OBJECT")
        if row.get("worker_id") != worker_id:
            continue
        if row.get("state") != "ACTIVE":
            continue
        mutation_class = row.get("mutation_class")
        if mutation_class not in MUTATION_CLASSES:
            return _fail("ACTIVE_BATON_MUTATION_CLASS_INVALID")
        work_id = row.get("work_id")
        lease_id = row.get("lease_id")
        if not all(isinstance(x, str) and x for x in (work_id, lease_id)):
            return _fail("ACTIVE_BATON_IDENTITY_INVALID")
        active_rows.append(
            {
                "work_id": work_id,
                "lease_id": lease_id,
                "mutation_class": mutation_class,
            }
        )

    active_count = len(active_rows)
    mutating_count = sum(
        1 for row in active_rows if row["mutation_class"] == "MUTATING"
    )
    active_available = active_count < max_active
    mutation_available = (
        requested_mutation_class == "READ_ONLY" or mutating_count < max_mutating
    )
    capacity_available = active_available and mutation_available

    return {
        "schema": SCHEMA,
        "status": "CAPACITY_AVAILABLE" if capacity_available else "CAPACITY_FULL",
        "worker_id": worker_id,
        "active_baton_count": active_count,
        "active_mutating_baton_count": mutating_count,
        "max_active_batons": max_active,
        "max_mutating_batons": max_mutating,
        "requested_mutation_class": requested_mutation_class,
        "active_batons": sorted(active_rows, key=lambda row: row["work_id"]),
        "capacity_available": capacity_available,
        "assignment_created": False,
        "lease_created": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
