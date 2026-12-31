# Provenance: copied verbatim from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/workers/check_in.py.
# Schemas, validation order and fail-closed reasons unchanged (S4 assimilation).
"""Non-authoritative worker check-in adapter for Project Brain SH7."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

SCHEMA = "PB_WORKER_CHECK_IN_V1"
DISPATCH_MODES = {"DIRECTED_DISPATCH", "OPPORTUNISTIC_DISPATCH"}


def validate_worker_check_in(check_in: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(check_in, dict) or check_in.get("schema") != SCHEMA:
        return {"status": "FAIL_CLOSED", "reason": "WORKER_CHECK_IN_SCHEMA_MISMATCH"}

    required = (
        "worker_id",
        "session_id",
        "process_id",
        "domain_scope",
        "supported_capabilities",
        "dispatch_mode",
        "constraints",
    )
    missing = [key for key in required if key not in check_in]
    if missing:
        return {
            "status": "FAIL_CLOSED",
            "reason": "WORKER_CHECK_IN_INCOMPLETE",
            "missing": missing,
        }

    for key in ("worker_id", "session_id", "process_id"):
        if not isinstance(check_in[key], str) or not check_in[key]:
            return {"status": "FAIL_CLOSED", "reason": f"{key.upper()}_INVALID"}

    for key in ("domain_scope", "supported_capabilities"):
        value = check_in[key]
        if (
            not isinstance(value, list)
            or not value
            or any(not isinstance(x, str) or not x for x in value)
            or len(value) != len(set(value))
        ):
            return {"status": "FAIL_CLOSED", "reason": f"{key.upper()}_INVALID"}

    if check_in["dispatch_mode"] not in DISPATCH_MODES:
        return {"status": "FAIL_CLOSED", "reason": "DISPATCH_MODE_INVALID"}
    if (
        check_in["dispatch_mode"] == "DIRECTED_DISPATCH"
        and (not isinstance(check_in.get("directed_target"), str) or not check_in["directed_target"])
    ):
        return {"status": "FAIL_CLOSED", "reason": "DIRECTED_TARGET_REQUIRED"}

    constraints = check_in["constraints"]
    if not isinstance(constraints, dict):
        return {"status": "FAIL_CLOSED", "reason": "CONSTRAINTS_INVALID"}
    for key in ("allowed_domains", "available_providers", "denied_collision_scopes"):
        value = constraints.get(key, [])
        if not isinstance(value, list) or any(not isinstance(x, str) or not x for x in value):
            return {"status": "FAIL_CLOSED", "reason": f"CONSTRAINT_{key.upper()}_INVALID"}

    if check_in.get("authority_granted") not in (None, False):
        return {"status": "FAIL_CLOSED", "reason": "WORKER_CHECK_IN_MUST_NOT_GRANT_AUTHORITY"}

    normalized = deepcopy(check_in)
    normalized["domain_scope"] = sorted(set(normalized["domain_scope"]))
    normalized["supported_capabilities"] = sorted(set(normalized["supported_capabilities"]))
    normalized["constraints"] = deepcopy(constraints)
    normalized["constraints"]["allowed_domains"] = sorted(
        set(constraints.get("allowed_domains") or ["*"])
    )
    normalized["constraints"]["available_providers"] = sorted(
        set(constraints.get("available_providers") or [])
    )
    normalized["constraints"]["denied_collision_scopes"] = sorted(
        set(constraints.get("denied_collision_scopes") or [])
    )
    normalized["authority_granted"] = False
    return {
        "status": "PASS",
        "check_in": normalized,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def scheduler_worker_registry(check_in: dict[str, Any]) -> dict[str, Any]:
    valid = validate_worker_check_in(check_in)
    if valid["status"] != "PASS":
        return valid
    value = valid["check_in"]
    return {
        "status": "PASS",
        "workers": [
            {
                "worker_id": value["worker_id"],
                "domain_scope": list(value["domain_scope"]),
                "supported_capabilities": list(value["supported_capabilities"]),
            }
        ],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def dispatch_check_in(check_in: dict[str, Any]) -> dict[str, Any]:
    valid = validate_worker_check_in(check_in)
    if valid["status"] != "PASS":
        return valid
    value = valid["check_in"]
    out = {
        "session_id": value["session_id"],
        "process_id": value["process_id"],
        "dispatch_mode": value["dispatch_mode"],
        "capabilities": list(value["supported_capabilities"]),
        "constraints": deepcopy(value["constraints"]),
    }
    if value.get("directed_target"):
        out["directed_target"] = value["directed_target"]
    return {
        "status": "PASS",
        "check_in": out,
        "worker_id": value["worker_id"],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
