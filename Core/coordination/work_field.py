# Provenance: copied verbatim from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/work_field.py.
# Schemas, validation order and fail-closed reasons unchanged (S4 assimilation).
"""Deterministic honeycomb work-field projection for adaptive worker allocation."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any, Mapping

SCHEMA = "PB_WORK_FIELD_PROJECTION_V1"
BUNDLE_SCHEMA = "PB_WORK_BUNDLE_V1"
FAIL_CLOSED = "FAIL_CLOSED"

MASS_FIELDS = (
    "reasoning_mass",
    "implementation_mass",
    "validation_mass",
    "context_mass",
)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": FAIL_CLOSED,
        "reason": reason,
        **extra,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }


def _number(value: Any, *, minimum: float = 0.0) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return out if out >= minimum else None


def _normalize_quantum(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    required = ("work_id", "domain_id", "region_id", "priority_rank")
    if any(not isinstance(raw.get(key), str if key != "priority_rank" else int) for key in required):
        return None
    masses = {}
    for field in MASS_FIELDS:
        value = _number(raw.get(field, 0.0))
        if value is None:
            return None
        masses[field] = value
    uncertainty = _number(raw.get("uncertainty", 0.0))
    if uncertainty is None or uncertainty > 1.0:
        return None
    unlock = raw.get("dependency_unlock_count", 0)
    if isinstance(unlock, bool) or not isinstance(unlock, int) or unlock < 0:
        return None
    heat_inputs = {
        "critical_path_weight": _number(raw.get("critical_path_weight", 0.0)),
        "urgency": _number(raw.get("urgency", 0.0)),
        "aging": _number(raw.get("aging", 0.0)),
        "collision_pressure": _number(raw.get("collision_pressure", 0.0)),
        "dependency_risk": _number(raw.get("dependency_risk", 0.0)),
    }
    if any(v is None for v in heat_inputs.values()):
        return None
    normalized_mass = sum(masses.values()) * (1.0 + uncertainty)
    heat = (
        4.0 * heat_inputs["critical_path_weight"]
        + 3.0 * unlock
        + 2.0 * heat_inputs["urgency"]
        + heat_inputs["aging"]
        - 2.0 * heat_inputs["collision_pressure"]
        - 2.0 * heat_inputs["dependency_risk"]
    )
    out = deepcopy(dict(raw))
    out["normalized_mass"] = round(normalized_mass, 6)
    out["heat"] = round(heat, 6)
    return out


def _bundle_region(region_id: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    work_ids = sorted(row["work_id"] for row in rows)
    total_mass = round(sum(row["normalized_mass"] for row in rows), 6)
    context_keys = [set(row.get("context_refs") or []) for row in rows]
    shared = set.intersection(*context_keys) if context_keys and all(context_keys) else set()
    all_context = set().union(*context_keys) if context_keys else set()
    reuse_ratio = 0.0 if not all_context else len(shared) / len(all_context)
    parallelism = max(1, min(len(rows), int(max(row.get("parallelism_capacity", 1) for row in rows))))
    basis = {"region_id": region_id, "work_ids": work_ids}
    return {
        "schema": BUNDLE_SCHEMA,
        "bundle_id": _stable("PB_WORK_BUNDLE", basis),
        "region_id": region_id,
        "work_ids": work_ids,
        "total_work_mass": total_mass,
        "mean_heat": round(sum(row["heat"] for row in rows) / len(rows), 6),
        "context_reuse_ratio": round(reuse_ratio, 6),
        "parallelism_capacity": parallelism,
        "splittable": True,
        "coalescible": True,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def project_work_field(quanta: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Project normalized work mass, regional heat, saturation, and bundle candidates."""
    if not isinstance(quanta, list):
        return _fail("QUANTA_NOT_ARRAY")
    normalized = []
    seen = set()
    for raw in quanta:
        if not isinstance(raw, Mapping):
            return _fail("QUANTUM_NOT_OBJECT")
        row = _normalize_quantum(raw)
        if row is None:
            return _fail("QUANTUM_INVALID", work_id=raw.get("work_id"))
        if row["work_id"] in seen:
            return _fail("DUPLICATE_WORK_ID", work_id=row["work_id"])
        seen.add(row["work_id"])
        normalized.append(row)

    regions: dict[str, list[dict[str, Any]]] = {}
    for row in normalized:
        regions.setdefault(row["region_id"], []).append(row)

    region_rows = []
    bundles = []
    for region_id in sorted(regions):
        rows = sorted(regions[region_id], key=lambda x: (x["priority_rank"], x["work_id"]))
        total_mass = round(sum(row["normalized_mass"] for row in rows), 6)
        heat = round(sum(max(0.0, row["heat"]) * max(0.1, row["normalized_mass"]) for row in rows), 6)
        capacity = max(1, min(len(rows), int(max(row.get("parallelism_capacity", 1) for row in rows))))
        occupied = sum(1 for row in rows if row.get("occupation_state") not in (None, "", "FREE", "AVAILABLE", "UNOCCUPIED"))
        saturated = occupied >= capacity
        region_rows.append({
            "region_id": region_id,
            "quantum_count": len(rows),
            "total_work_mass": total_mass,
            "heat": heat,
            "parallelism_capacity": capacity,
            "occupied_count": occupied,
            "saturated": saturated,
            "work_ids": [row["work_id"] for row in rows],
        })
        if len(rows) > 1:
            bundles.append(_bundle_region(region_id, rows))

    ranked_regions = sorted(region_rows, key=lambda x: (-x["heat"], x["saturated"], x["region_id"]))
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "quanta": sorted(normalized, key=lambda x: x["work_id"]),
        "regions": ranked_regions,
        "bundle_candidates": sorted(bundles, key=lambda x: (-x["mean_heat"], x["bundle_id"])),
        "summary": {
            "quantum_count": len(normalized),
            "region_count": len(region_rows),
            "bundle_candidate_count": len(bundles),
            "total_work_mass": round(sum(row["normalized_mass"] for row in normalized), 6),
        },
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }
