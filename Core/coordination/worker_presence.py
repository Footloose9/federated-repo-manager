# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/worker_presence.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
"""Durable worker-presence primitives for Brain-native unattended scheduling.

WORKER_PRESENCE != AUTHORITY
PROVIDER_PRESENCE != AUTHORITY
SILENCE != DEAD_UNTIL_LIVENESS_CONTRACT_VIOLATED
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Mapping

from .task_lease_frontier import stable_id
from .worker_check_in import validate_worker_check_in

SCHEMA = "PB_WORKER_PRESENCE_V1"
OBJECT_TYPE = "WORKER_PRESENCE"


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def _parse_utc(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("TIMESTAMP_REQUIRED")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError("TIMESTAMP_TIMEZONE_REQUIRED")
    return dt.astimezone(timezone.utc)


def worker_presence_id(worker_id: str) -> str:
    return stable_id("PB_WORKER_PRESENCE", {"worker_id": worker_id})


def _clean(obj: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(obj)
    out.pop("_state_version", None)
    out.pop("_source_ids", None)
    return out


def register_or_refresh_worker_presence(
    store,
    *,
    worker_check_in: Mapping[str, Any],
    subject_id: str,
    domain_id: str,
    heartbeat_at_utc: str,
    expires_at_utc: str,
    capacity_profile: Mapping[str, Any],
) -> dict[str, Any]:
    valid = validate_worker_check_in(dict(worker_check_in))
    if valid.get("status") != "PASS":
        return _fail("WORKER_CHECK_IN_INVALID", detail=valid)
    worker = valid["check_in"]

    if not all(isinstance(x, str) and x for x in (
        subject_id,
        domain_id,
        heartbeat_at_utc,
        expires_at_utc,
    )):
        return _fail("PRESENCE_IDENTITY_INCOMPLETE")

    try:
        hb = _parse_utc(heartbeat_at_utc)
        exp = _parse_utc(expires_at_utc)
    except (TypeError, ValueError):
        return _fail("PRESENCE_TIMESTAMP_INVALID")
    if exp <= hb:
        return _fail("PRESENCE_EXPIRY_MUST_BE_FUTURE")

    if not isinstance(capacity_profile, Mapping):
        return _fail("CAPACITY_PROFILE_REQUIRED")
    if capacity_profile.get("worker_id") != worker["worker_id"]:
        return _fail("CAPACITY_PROFILE_WORKER_MISMATCH")

    max_active = capacity_profile.get("max_active_batons")
    max_mutating = capacity_profile.get("max_mutating_batons")
    if isinstance(max_active, bool) or not isinstance(max_active, int) or max_active < 1:
        return _fail("MAX_ACTIVE_BATONS_INVALID")
    if (
        isinstance(max_mutating, bool)
        or not isinstance(max_mutating, int)
        or max_mutating < 0
        or max_mutating > max_active
    ):
        return _fail("MAX_MUTATING_BATONS_INVALID")

    object_id = worker_presence_id(worker["worker_id"])
    existing = store.get_object(object_id)
    if existing is not None:
        if existing.get("object_type") != OBJECT_TYPE:
            return _fail("WORKER_PRESENCE_IDENTITY_COLLISION")
        if existing.get("subject_id") != subject_id or existing.get("domain_id") != domain_id:
            return _fail("WORKER_PRESENCE_SCOPE_COLLISION")

    obj = {
        "object_id": object_id,
        "object_type": OBJECT_TYPE,
        "subject_id": subject_id,
        "domain_id": domain_id,
        "privacy_class": "PROJECT_PRIVATE",
        "epistemic_class": "OBSERVATION",
        "worker_id": worker["worker_id"],
        "session_id": worker["session_id"],
        "process_id": worker["process_id"],
        "domain_scope": list(worker["domain_scope"]),
        "supported_capabilities": list(worker["supported_capabilities"]),
        "dispatch_mode": worker["dispatch_mode"],
        "constraints": deepcopy(worker["constraints"]),
        "available_providers": list(
            (worker.get("constraints") or {}).get("available_providers") or []
        ),
        "max_active_batons": max_active,
        "max_mutating_batons": max_mutating,
        "heartbeat_at_utc": heartbeat_at_utc,
        "expires_at_utc": expires_at_utc,
        "presence_status": "ACTIVE",
        "authority_granted": False,
        "specialist_activation": False,
        "execution_authority": False,
        "updated_at": heartbeat_at_utc,
    }

    expected = 0 if existing is None else existing["_state_version"]
    persisted = store.upsert_object(obj, expected_state_version=expected)
    return {
        "schema": SCHEMA,
        "status": "ACTIVE",
        "worker_id": worker["worker_id"],
        "presence_id": object_id,
        "state_version": persisted["state_version"],
        "heartbeat_at_utc": heartbeat_at_utc,
        "expires_at_utc": expires_at_utc,
        "max_active_batons": max_active,
        "max_mutating_batons": max_mutating,
        "authority_granted": False,
        "execution_authority": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def evaluate_worker_presence(
    store,
    *,
    worker_id: str,
    now_utc: str,
) -> dict[str, Any]:
    if not isinstance(worker_id, str) or not worker_id:
        return _fail("WORKER_ID_REQUIRED")
    presence = store.get_object(worker_presence_id(worker_id))
    if presence is None:
        return {
            "schema": SCHEMA,
            "status": "ABSENT",
            "worker_id": worker_id,
            "dispatch_eligible": False,
            "mutation_performed": False,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    if presence.get("object_type") != OBJECT_TYPE:
        return _fail("WORKER_PRESENCE_OBJECT_TYPE_INVALID")

    if presence.get("presence_status") == "STALE":
        return {
            "schema": SCHEMA,
            "status": "STALE",
            "worker_id": worker_id,
            "presence_id": presence["object_id"],
            "dispatch_eligible": False,
            "mutation_performed": False,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    if presence.get("presence_status") != "ACTIVE":
        return _fail("WORKER_PRESENCE_STATUS_INVALID")

    expires = presence.get("expires_at_utc")
    heartbeat = presence.get("heartbeat_at_utc")
    if not expires:
        return _fail("WORKER_PRESENCE_EXPIRY_UNBOUND", worker_id=worker_id)
    try:
        now = _parse_utc(now_utc)
        exp = _parse_utc(expires)
        _parse_utc(heartbeat)
    except (TypeError, ValueError):
        return _fail("WORKER_PRESENCE_TIMESTAMP_INVALID", worker_id=worker_id)

    stale_candidate = now >= exp
    return {
        "schema": SCHEMA,
        "status": "STALE_RECOVERY_CANDIDATE" if stale_candidate else "ACTIVE",
        "worker_id": worker_id,
        "presence_id": presence["object_id"],
        "session_id": presence.get("session_id"),
        "process_id": presence.get("process_id"),
        "heartbeat_at_utc": heartbeat,
        "expires_at_utc": expires,
        "dispatch_eligible": not stale_candidate,
        "stale_recovery_candidate": stale_candidate,
        "mutation_performed": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def mark_expired_worker_presence_stale(
    store,
    *,
    worker_id: str,
    now_utc: str,
    observed_main_ref: str,
) -> dict[str, Any]:
    if not isinstance(observed_main_ref, str) or not observed_main_ref:
        return _fail("OBSERVED_MAIN_REF_REQUIRED")
    observed = evaluate_worker_presence(store, worker_id=worker_id, now_utc=now_utc)
    if observed.get("status") != "STALE_RECOVERY_CANDIDATE":
        if observed.get("status") == "ACTIVE":
            return _fail("WORKER_PRESENCE_NOT_EXPIRED", worker_id=worker_id)
        return observed

    presence_id = worker_presence_id(worker_id)
    current = store.get_object(presence_id)
    if current is None or current.get("presence_status") != "ACTIVE":
        return _fail("WORKER_PRESENCE_CHANGED_BEFORE_STALE_MARK")

    updated = _clean(current)
    updated["presence_status"] = "STALE"
    updated["stale_at_utc"] = now_utc
    updated["updated_at"] = now_utc
    persisted = store.upsert_object(
        updated,
        expected_state_version=current["_state_version"],
    )

    event_id = stable_id(
        "PB_COORD_EVENT",
        {
            "worker_id": worker_id,
            "presence_id": presence_id,
            "stale_at_utc": now_utc,
        },
    )
    store.record_event(
        {
            "schema": "PB_SESSION_COORDINATION_EVENT_V1",
            "event_id": event_id,
            "event_type": "WORK_BLOCKED",
            "session_id": current.get("session_id"),
            "process_id": current.get("process_id"),
            "work_id": None,
            "observed_main_ref": observed_main_ref,
            "emitted_at_utc": now_utc,
            "source_refs": [presence_id],
            "related_refs": [worker_id],
            "affected_work_refs": [],
            "reselection_required": True,
            "summary": "Worker presence expired; active work/leases require currentness reconciliation.",
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    )
    return {
        "schema": SCHEMA,
        "status": "WORKER_MARKED_STALE",
        "worker_id": worker_id,
        "presence_id": presence_id,
        "state_version": persisted["state_version"],
        "event_id": event_id,
        "dispatch_eligible": False,
        "worker_authority_revoked": False,
        "lease_reassignment_performed": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def current_worker_registry(
    store,
    *,
    now_utc: str,
) -> dict[str, Any]:
    workers: list[dict[str, Any]] = []
    stale_candidates: list[str] = []
    stale_workers: list[dict[str, Any]] = []
    for row in store.list_objects(object_types=[OBJECT_TYPE]):
        worker_id = row.get("worker_id")
        if not isinstance(worker_id, str) or not worker_id:
            return _fail("WORKER_PRESENCE_WORKER_ID_INVALID")
        state = evaluate_worker_presence(store, worker_id=worker_id, now_utc=now_utc)
        if state.get("status") == "ACTIVE":
            workers.append(
                {
                    "worker_id": worker_id,
                    "session_id": row.get("session_id"),
                    "process_id": row.get("process_id"),
                    "domain_scope": list(row.get("domain_scope") or []),
                    "supported_capabilities": list(row.get("supported_capabilities") or []),
                    "max_active_batons": row.get("max_active_batons"),
                    "max_mutating_batons": row.get("max_mutating_batons"),
                    "presence_id": row.get("object_id"),
                    "expires_at_utc": row.get("expires_at_utc"),
                }
            )
        elif state.get("status") == "STALE_RECOVERY_CANDIDATE":
            stale_candidates.append(worker_id)
            stale_workers.append(
                {
                    "worker_id": worker_id,
                    "session_id": row.get("session_id"),
                    "process_id": row.get("process_id"),
                    "presence_id": row.get("object_id"),
                    "expires_at_utc": row.get("expires_at_utc"),
                }
            )
        elif state.get("status") in {"STALE", "ABSENT"}:
            continue
        else:
            return _fail(
                "WORKER_PRESENCE_REGISTRY_EVALUATION_FAILED",
                worker_id=worker_id,
                detail=state,
            )

    return {
        "schema": "PB_WORKER_PRESENCE_REGISTRY_V1",
        "status": "PASS",
        "workers": sorted(workers, key=lambda row: row["worker_id"]),
        "stale_workers": sorted(stale_workers, key=lambda row: row["worker_id"]),
        "stale_recovery_candidates": sorted(stale_candidates),
        "worker_count": len(workers),
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
