# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/portfolio_intent_liveness.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any, Mapping

SCHEMA = "PB_PORTFOLIO_INTENT_LIVENESS_PROJECTION_V1"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "mutation_performed": False,
        "work_released": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def project_portfolio_intent_liveness(
    *,
    coordination_projection: Mapping[str, Any],
    worker_registry: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(coordination_projection, Mapping):
        return _fail("COORDINATION_PROJECTION_NOT_OBJECT")
    if coordination_projection.get("schema") != "PB_SESSION_CLERICAL_PROJECTION_V1":
        return _fail("COORDINATION_PROJECTION_SCHEMA_MISMATCH")
    if coordination_projection.get("status") != "PASS":
        return _fail("COORDINATION_PROJECTION_NOT_PASS")

    if not isinstance(worker_registry, Mapping):
        return _fail("WORKER_REGISTRY_NOT_OBJECT")
    if worker_registry.get("schema") != "PB_WORKER_PRESENCE_REGISTRY_V1":
        return _fail("WORKER_REGISTRY_SCHEMA_MISMATCH")
    if worker_registry.get("status") != "PASS":
        return _fail("WORKER_REGISTRY_NOT_PASS")

    workers = worker_registry.get("workers")
    if not isinstance(workers, list):
        return _fail("WORKER_REGISTRY_WORKERS_INVALID")

    active_by_session: dict[str, dict[str, Any]] = {}
    for idx, worker in enumerate(workers):
        if not isinstance(worker, Mapping):
            return _fail("WORKER_REGISTRY_ENTRY_INVALID", index=idx)
        session_id = worker.get("session_id")
        worker_id = worker.get("worker_id")
        if not isinstance(session_id, str) or not session_id:
            return _fail("WORKER_REGISTRY_SESSION_ID_INVALID", index=idx)
        if not isinstance(worker_id, str) or not worker_id:
            return _fail("WORKER_REGISTRY_WORKER_ID_INVALID", index=idx)
        if session_id in active_by_session:
            return _fail(
                "WORKER_REGISTRY_SESSION_AMBIGUOUS",
                session_id=session_id,
            )
        active_by_session[session_id] = dict(worker)

    stale_workers = worker_registry.get("stale_workers") or []
    if not isinstance(stale_workers, list):
        return _fail("WORKER_REGISTRY_STALE_WORKERS_INVALID")
    stale_by_session: dict[str, list[dict[str, Any]]] = {}
    for idx, worker in enumerate(stale_workers):
        if not isinstance(worker, Mapping):
            return _fail("WORKER_REGISTRY_STALE_ENTRY_INVALID", index=idx)
        session_id = worker.get("session_id")
        worker_id = worker.get("worker_id")
        if not isinstance(session_id, str) or not session_id:
            return _fail("WORKER_REGISTRY_STALE_SESSION_INVALID", index=idx)
        if not isinstance(worker_id, str) or not worker_id:
            return _fail("WORKER_REGISTRY_STALE_WORKER_INVALID", index=idx)
        # Preserve duplicate stale session candidates as ambiguous evidence.
        # They must not block unrelated work, but an active intent that refers
        # to one of these sessions must still fail closed (no inferred owner).
        stale_by_session.setdefault(session_id, []).append(dict(worker))

    active_intents = coordination_projection.get("active_work_intents")
    if not isinstance(active_intents, list):
        return _fail("ACTIVE_WORK_INTENTS_INVALID")

    terminal_work = coordination_projection.get("terminal_work") or []
    if not isinstance(terminal_work, list):
        return _fail("TERMINAL_WORK_INVALID")
    completed_work_ids: set[str] = set()
    for idx, terminal in enumerate(terminal_work):
        if not isinstance(terminal, Mapping):
            return _fail("TERMINAL_WORK_ENTRY_INVALID", index=idx)
        work_id = terminal.get("work_id")
        if not isinstance(work_id, str) or not work_id:
            return _fail("TERMINAL_WORK_IDENTITY_INVALID", index=idx)
        if terminal.get("state") == "COMPLETE":
            completed_work_ids.add(work_id)

    intents: list[dict[str, Any]] = []
    terminal_suppressed_count = 0
    healthy_count = 0
    unbound_count = 0
    stale_count = 0
    for idx, intent in enumerate(active_intents):
        if not isinstance(intent, Mapping):
            return _fail("ACTIVE_WORK_INTENT_INVALID", index=idx)
        work_id = intent.get("work_id")
        session_id = intent.get("session_id")
        event_id = intent.get("event_id")
        if not all(isinstance(value, str) and value for value in (work_id, session_id, event_id)):
            return _fail("ACTIVE_WORK_INTENT_IDENTITY_INVALID", index=idx)
        if work_id in completed_work_ids:
            terminal_suppressed_count += 1
            continue

        active_worker = active_by_session.get(session_id)
        if active_worker is not None:
            state = "HEALTHY_OCCUPIED"
            worker_id = active_worker["worker_id"]
            healthy_count += 1
            expires_at_utc = active_worker.get("expires_at_utc")
            recovery_required = False
        else:
            stale_candidates = stale_by_session.get(session_id, [])
            if len(stale_candidates) > 1:
                return _fail(
                    "WORKER_REGISTRY_STALE_SESSION_AMBIGUOUS",
                    session_id=session_id,
                    work_id=work_id,
                )
            if stale_candidates:
                stale_worker = stale_candidates[0]
                state = "STALE_RECOVERY_CANDIDATE"
                worker_id = stale_worker["worker_id"]
                expires_at_utc = stale_worker.get("expires_at_utc")
                stale_count += 1
            else:
                state = "UNBOUND_LIVENESS"
                worker_id = None
                expires_at_utc = None
                unbound_count += 1
            recovery_required = True

        intents.append(
            {
                "work_id": work_id,
                "session_id": session_id,
                "event_id": event_id,
                "collision_scopes": list(intent.get("collision_scopes") or []),
                "liveness_state": state,
                "worker_id": worker_id,
                "expires_at_utc": expires_at_utc,
                "recovery_required": recovery_required,
                "work_released": False,
                "mutation_performed": False,
            }
        )

    basis = {
        "feed_revision": coordination_projection.get("feed_revision"),
        "active_work_intents": intents,
        "completed_work_ids": sorted(completed_work_ids),
        "terminal_suppressed_count": terminal_suppressed_count,
        "worker_count": worker_registry.get("worker_count"),
    }
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "projection_ref": _stable("PB_PORTFOLIO_INTENT_LIVENESS", basis),
        "intents": intents,
        "active_intent_count": len(intents),
        "terminal_suppressed_count": terminal_suppressed_count,
        "unreferenced_ambiguous_stale_session_count": sum(
            1 for session_id, candidates in stale_by_session.items()
            if len(candidates) > 1
            and all(intent["session_id"] != session_id for intent in intents)
        ),
        "healthy_occupied_count": healthy_count,
        "unbound_liveness_count": unbound_count,
        "stale_recovery_candidate_count": stale_count,
        "automatic_release_performed": False,
        "reconciliation_required": bool(unbound_count or stale_count),
        "safe_to_treat_all_active_intents_as_live": (
            len(intents) == healthy_count
        ),
        "mutation_performed": False,
        "work_released": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def build_intent_presence_requirement(
    *,
    work_id: str,
    session_id: str,
    worker_id: str,
    heartbeat_seconds: int,
) -> dict[str, Any]:
    if not all(isinstance(value, str) and value for value in (work_id, session_id, worker_id)):
        return _fail("INTENT_PRESENCE_IDENTITY_REQUIRED")
    if (
        not isinstance(heartbeat_seconds, int)
        or isinstance(heartbeat_seconds, bool)
        or heartbeat_seconds < 10
    ):
        return _fail("HEARTBEAT_SECONDS_INVALID")

    basis = {
        "work_id": work_id,
        "session_id": session_id,
        "worker_id": worker_id,
        "heartbeat_seconds": heartbeat_seconds,
    }
    return {
        "schema": "PB_WORK_INTENT_PRESENCE_REQUIREMENT_V1",
        "status": "PASS",
        "requirement_ref": _stable("PB_WORK_INTENT_PRESENCE_REQUIREMENT", basis),
        "work_id": work_id,
        "session_id": session_id,
        "worker_id": worker_id,
        "heartbeat_seconds": heartbeat_seconds,
        "expiry_seconds": heartbeat_seconds * 3,
        "required_before_durable_work_intent": True,
        "silence_means_dead": False,
        "expiry_means_recovery_candidate": True,
        "expiry_releases_work_automatically": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
