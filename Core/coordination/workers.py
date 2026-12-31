"""WORKERS — Fabrica Ultima worker-presence ledger, capacity and dispatch glue (S4).

Provenance: adapted from the Project Brain control plane (HEAD 82268637)
``src/core/worker_presence.py`` (schemas ``PB_WORKER_PRESENCE_V1``,
``PB_WORKER_PRESENCE_REGISTRY_V1``, the evaluation/stale rules and failure reasons) and
``src/core/worker_capacity.py`` (ported verbatim as ``worker_capacity.py``); check-in
validation is the ported ``worker_check_in.validate_worker_check_in``; the pure dispatch
helpers ``work_field.project_work_field``, ``ready_dispatch.*`` and
``worker_return_custody.evaluate_exact_worker_return_custody`` are the prototype modules.

The prototype persists presence objects in its brain store; Fabrica Ultima keeps the same
object shape (worker_id, session_id, process_id, domain_scope, supported_capabilities,
dispatch_mode, constraints, available_providers, max_active_batons, max_mutating_batons,
heartbeat_at_utc, expires_at_utc, presence_status) on one JSON ledger
``engine_state/worker_state.json`` (schema ``fabrica.worker_state.v1``; lock
``worker_state.lock``) with an append-only ``events`` list for stale marks.

No authority is ever granted here (authority_granted False, authority_effect NONE);
authority_effect: NONE — coordination only; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from . import coordinator_leases as cl
from . import driver_leases as dl
from . import worker_capacity as wc
from . import worker_check_in as wci

ENGINE = "WORKERS_R001"
STATE_SCHEMA = "fabrica.worker_state.v1"
STATE_NAME = "worker_state.json"
LOCK_NAME = "worker_state.lock"
SCHEMA = "PB_WORKER_PRESENCE_V1"
REGISTRY_SCHEMA = "PB_WORKER_PRESENCE_REGISTRY_V1"
OBJECT_TYPE = "WORKER_PRESENCE"


def _state_dir(es_or_repo) -> Path:
    return dl._state_dir(es_or_repo)


def new_state(utc: str | None = None) -> dict:
    return {"schema": STATE_SCHEMA, "state_version": 0, "workers": [], "events": [],
            "updated_at_utc": utc or cl.now_utc()}


def validate_state(state) -> None:
    if not isinstance(state, dict) or state.get("schema") != STATE_SCHEMA:
        raise cl.LeaseError("worker state schema mismatch")
    if not isinstance(state.get("state_version"), int) or not isinstance(state.get("workers"), list):
        raise cl.LeaseError("worker state invalid")


def load_state(es_or_repo) -> dict:
    path = _state_dir(es_or_repo) / STATE_NAME
    if not path.is_file():
        return new_state()
    state = json.loads(path.read_text(encoding="utf-8"))
    validate_state(state)
    return state


def save_state(es_or_repo, state: dict) -> None:
    path = _state_dir(es_or_repo) / STATE_NAME
    validate_state(state)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _owned(es_or_repo, fn):
    es = _state_dir(es_or_repo)
    try:
        with dl._LedgerLock(es, name=LOCK_NAME):
            state = load_state(es)
            result, new = fn(state)
            if new is not None:
                save_state(es, new)
            return result
    except cl.LeaseError as exc:
        return _fail(exc.reason)


def _fail(reason: str, **extra) -> dict:
    return {"schema": SCHEMA, "status": "FAIL_CLOSED", "reason": reason, **extra,
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}


def _parse_utc(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("invalid timestamp")
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return dt.astimezone(timezone.utc)


def worker_presence_id(worker_id: str) -> str:
    return cl.stable_id("PB_WORKER_PRESENCE", {"worker_id": worker_id})


def _find(state: dict, presence_id: str) -> dict | None:
    return next((w for w in state["workers"] if w.get("object_id") == presence_id), None)


def register_or_refresh(es_or_repo, *, worker_check_in: Mapping[str, Any], subject_id: str,
                        domain_id: str, heartbeat_at_utc: str, expires_at_utc: str,
                        capacity_profile: Mapping[str, Any]) -> dict:
    """Validate the check-in and record/refresh the worker's presence (mirrors the prototype)."""
    valid = wci.validate_worker_check_in(dict(worker_check_in))
    if valid.get("status") != "PASS":
        return _fail("WORKER_CHECK_IN_INVALID", detail=valid)
    worker = valid["check_in"]
    if not all(isinstance(x, str) and x for x in (subject_id, domain_id, heartbeat_at_utc,
                                                  expires_at_utc)):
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
    if (isinstance(max_mutating, bool) or not isinstance(max_mutating, int)
            or max_mutating < 0 or max_mutating > max_active):
        return _fail("MAX_MUTATING_BATONS_INVALID")

    object_id = worker_presence_id(worker["worker_id"])

    def _op(state):
        existing = _find(state, object_id)
        if existing is not None:
            if existing.get("object_type") != OBJECT_TYPE:
                return _fail("WORKER_PRESENCE_IDENTITY_COLLISION"), None
            if existing.get("subject_id") != subject_id or existing.get("domain_id") != domain_id:
                return _fail("WORKER_PRESENCE_SCOPE_COLLISION"), None
        obj = {
            "object_id": object_id, "object_type": OBJECT_TYPE, "subject_id": subject_id,
            "domain_id": domain_id, "privacy_class": "PROJECT_PRIVATE",
            "epistemic_class": "OBSERVATION", "worker_id": worker["worker_id"],
            "session_id": worker["session_id"], "process_id": worker["process_id"],
            "domain_scope": list(worker["domain_scope"]),
            "supported_capabilities": list(worker["supported_capabilities"]),
            "dispatch_mode": worker["dispatch_mode"],
            "constraints": deepcopy(worker["constraints"]),
            "available_providers": list((worker.get("constraints") or {}).get("available_providers") or []),
            "max_active_batons": max_active, "max_mutating_batons": max_mutating,
            "heartbeat_at_utc": heartbeat_at_utc, "expires_at_utc": expires_at_utc,
            "presence_status": "ACTIVE", "authority_granted": False,
            "specialist_activation": False, "execution_authority": False,
            "updated_at": heartbeat_at_utc,
        }
        state["workers"] = [w for w in state["workers"] if w.get("object_id") != object_id]
        state["workers"].append(obj)
        state["state_version"] += 1
        state["updated_at_utc"] = heartbeat_at_utc
        return {
            "schema": SCHEMA, "status": "ACTIVE", "worker_id": worker["worker_id"],
            "presence_id": object_id, "state_version": state["state_version"],
            "heartbeat_at_utc": heartbeat_at_utc, "expires_at_utc": expires_at_utc,
            "max_active_batons": max_active, "max_mutating_batons": max_mutating,
            "authority_granted": False, "execution_authority": False,
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
        }, state

    return _owned(es_or_repo, _op)


def evaluate(es_or_repo, *, worker_id: str, now_utc: str) -> dict:
    """Read-only presence evaluation for ``worker_id`` at ``now_utc`` (prototype rules)."""
    if not isinstance(worker_id, str) or not worker_id:
        return _fail("WORKER_ID_REQUIRED")
    state = load_state(es_or_repo)
    presence = _find(state, worker_presence_id(worker_id))
    if presence is None:
        return {"schema": SCHEMA, "status": "ABSENT", "worker_id": worker_id,
                "dispatch_eligible": False, "mutation_performed": False,
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}
    if presence.get("object_type") != OBJECT_TYPE:
        return _fail("WORKER_PRESENCE_OBJECT_TYPE_INVALID")
    if presence.get("presence_status") == "STALE":
        return {"schema": SCHEMA, "status": "STALE", "worker_id": worker_id,
                "presence_id": presence["object_id"], "dispatch_eligible": False,
                "mutation_performed": False, "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY"}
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
        "worker_id": worker_id, "presence_id": presence["object_id"],
        "session_id": presence.get("session_id"), "process_id": presence.get("process_id"),
        "heartbeat_at_utc": heartbeat, "expires_at_utc": expires,
        "dispatch_eligible": not stale_candidate, "stale_recovery_candidate": stale_candidate,
        "mutation_performed": False, "authority_granted": False,
        "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
    }


def mark_expired_stale(es_or_repo, *, worker_id: str, now_utc: str,
                       observed_main_ref: str) -> dict:
    """Explicitly mark an expired presence STALE and record a coordination event."""
    if not isinstance(observed_main_ref, str) or not observed_main_ref:
        return _fail("OBSERVED_MAIN_REF_REQUIRED")
    observed = evaluate(es_or_repo, worker_id=worker_id, now_utc=now_utc)
    if observed.get("status") != "STALE_RECOVERY_CANDIDATE":
        if observed.get("status") == "ACTIVE":
            return _fail("WORKER_PRESENCE_NOT_EXPIRED", worker_id=worker_id)
        return observed
    presence_id = worker_presence_id(worker_id)

    def _op(state):
        current = _find(state, presence_id)
        if current is None or current.get("presence_status") != "ACTIVE":
            return _fail("WORKER_PRESENCE_CHANGED_BEFORE_STALE_MARK"), None
        updated = deepcopy(current)
        updated["presence_status"] = "STALE"
        updated["stale_at_utc"] = now_utc
        updated["updated_at"] = now_utc
        state["workers"] = [w for w in state["workers"] if w.get("object_id") != presence_id]
        state["workers"].append(updated)
        event_id = cl.stable_id("PB_COORD_EVENT", {"worker_id": worker_id,
                                                   "presence_id": presence_id,
                                                   "stale_at_utc": now_utc})
        state.setdefault("events", []).append({
            "schema": "PB_SESSION_COORDINATION_EVENT_V1", "event_id": event_id,
            "event_type": "WORK_BLOCKED", "session_id": current.get("session_id"),
            "process_id": current.get("process_id"), "worker_id": worker_id,
            "observed_main_ref": observed_main_ref, "emitted_at_utc": now_utc,
            "source_refs": [presence_id], "related_refs": [worker_id],
            "reselection_required": True,
            "summary": "Worker presence expired; active work/leases require currentness reconciliation.",
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
        })
        state["state_version"] += 1
        state["updated_at_utc"] = now_utc
        return {
            "schema": SCHEMA, "status": "WORKER_MARKED_STALE", "worker_id": worker_id,
            "presence_id": presence_id, "state_version": state["state_version"],
            "event_id": event_id, "dispatch_eligible": False,
            "worker_authority_revoked": False, "lease_reassignment_performed": False,
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
        }, state

    return _owned(es_or_repo, _op)


def registry(es_or_repo, *, now_utc: str) -> dict:
    """Current worker registry (prototype ``current_worker_registry`` rules)."""
    state = load_state(es_or_repo)
    workers, stale_candidates, stale_workers = [], [], []
    for row in state["workers"]:
        worker_id = row.get("worker_id")
        if not isinstance(worker_id, str) or not worker_id:
            return _fail("WORKER_PRESENCE_WORKER_ID_INVALID")
        st = evaluate(es_or_repo, worker_id=worker_id, now_utc=now_utc)
        if st.get("status") == "ACTIVE":
            workers.append({
                "worker_id": worker_id, "session_id": row.get("session_id"),
                "process_id": row.get("process_id"),
                "domain_scope": list(row.get("domain_scope") or []),
                "supported_capabilities": list(row.get("supported_capabilities") or []),
                "max_active_batons": row.get("max_active_batons"),
                "max_mutating_batons": row.get("max_mutating_batons"),
                "presence_id": row.get("object_id"),
                "expires_at_utc": row.get("expires_at_utc"),
            })
        elif st.get("status") == "STALE_RECOVERY_CANDIDATE":
            stale_candidates.append(worker_id)
            stale_workers.append({
                "worker_id": worker_id, "session_id": row.get("session_id"),
                "process_id": row.get("process_id"), "presence_id": row.get("object_id"),
                "expires_at_utc": row.get("expires_at_utc"),
            })
        elif st.get("status") in {"STALE", "ABSENT"}:
            continue
        else:
            return _fail("WORKER_PRESENCE_REGISTRY_EVALUATION_FAILED", worker_id=worker_id,
                         detail=st)
    return {
        "schema": REGISTRY_SCHEMA, "status": "PASS",
        "workers": sorted(workers, key=lambda r: r["worker_id"]),
        "stale_workers": sorted(stale_workers, key=lambda r: r["worker_id"]),
        "stale_recovery_candidates": sorted(stale_candidates),
        "worker_count": len(workers),
        "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
    }


def profile(es_or_repo, worker_id: str) -> dict | None:
    """The presence row (capacity profile: worker_id, max_active_batons, max_mutating_batons)."""
    state = load_state(es_or_repo)
    row = _find(state, worker_presence_id(worker_id))
    return deepcopy(row) if row else None


def capacity(es_or_repo, *, worker_id: str, active_batons, requested_mutation_class: str) -> dict:
    """Worker capacity evaluation from the registered presence profile (ported worker_capacity)."""
    row = profile(es_or_repo, worker_id)
    if row is None:
        return {"schema": wc.SCHEMA, "status": "FAIL_CLOSED", "reason": "WORKER_PRESENCE_ABSENT",
                "worker_id": worker_id, "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY"}
    return wc.evaluate_worker_capacity(
        {"worker_id": row.get("worker_id"), "max_active_batons": row.get("max_active_batons"),
         "max_mutating_batons": row.get("max_mutating_batons")},
        active_batons=active_batons, requested_mutation_class=requested_mutation_class)


def status(es_or_repo, now: str | None = None) -> dict:
    es = _state_dir(es_or_repo)
    path = es / STATE_NAME
    state = load_state(es)
    reg = registry(es, now_utc=now or cl.now_utc())
    return {
        "engine": ENGINE, "schema": STATE_SCHEMA, "ledger": str(path.name),
        "present": path.is_file(), "state_version": state.get("state_version"),
        "updated_at_utc": state.get("updated_at_utc"),
        "worker_count": reg.get("worker_count"),
        "workers": [w.get("worker_id") for w in reg.get("workers") or []],
        "stale_recovery_candidates": reg.get("stale_recovery_candidates"),
        "events": len(state.get("events") or []),
        "authority_effect": "NONE",
    }
