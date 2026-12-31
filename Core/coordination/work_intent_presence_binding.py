# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/work_intent_presence_binding.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

SCHEMA = "PB_BOUND_WORK_INTENT_V1"


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "event_emitted": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def bind_work_intent_to_presence(
    *,
    work_intent_event: Mapping[str, Any],
    worker_registry: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(work_intent_event, Mapping):
        return _fail("WORK_INTENT_NOT_OBJECT")
    if work_intent_event.get("schema") != "PB_SESSION_COORDINATION_EVENT_V1":
        return _fail("WORK_INTENT_SCHEMA_MISMATCH")
    if work_intent_event.get("event_type") != "WORK_INTENT":
        return _fail("EVENT_TYPE_NOT_WORK_INTENT")
    if not isinstance(worker_registry, Mapping):
        return _fail("WORKER_REGISTRY_NOT_OBJECT")
    if worker_registry.get("schema") != "PB_WORKER_PRESENCE_REGISTRY_V1":
        return _fail("WORKER_REGISTRY_SCHEMA_MISMATCH")
    if worker_registry.get("status") != "PASS":
        return _fail("WORKER_REGISTRY_NOT_PASS")

    session_id = work_intent_event.get("session_id")
    process_id = work_intent_event.get("process_id")
    work_id = work_intent_event.get("work_id")
    if not all(isinstance(x, str) and x for x in (session_id, process_id, work_id)):
        return _fail("WORK_INTENT_IDENTITY_INVALID")

    matches = [
        row
        for row in worker_registry.get("workers") or []
        if isinstance(row, Mapping)
        and row.get("session_id") == session_id
        and row.get("process_id") == process_id
    ]
    if not matches:
        return _fail(
            "ACTIVE_WORKER_PRESENCE_REQUIRED",
            session_id=session_id,
            process_id=process_id,
            work_id=work_id,
        )
    if len(matches) != 1:
        return _fail(
            "ACTIVE_WORKER_PRESENCE_AMBIGUOUS",
            session_id=session_id,
            process_id=process_id,
        )

    presence = matches[0]
    presence_id = presence.get("presence_id")
    worker_id = presence.get("worker_id")
    if not isinstance(presence_id, str) or not presence_id:
        return _fail("PRESENCE_ID_REQUIRED")
    if not isinstance(worker_id, str) or not worker_id:
        return _fail("PRESENCE_WORKER_ID_REQUIRED")

    event = deepcopy(dict(work_intent_event))
    related = list(event.get("related_refs") or [])
    if presence_id not in related:
        related.append(presence_id)
    event["related_refs"] = sorted(set(related))

    return {
        "schema": SCHEMA,
        "status": "BOUND",
        "work_id": work_id,
        "worker_id": worker_id,
        "session_id": session_id,
        "process_id": process_id,
        "presence_id": presence_id,
        "presence_expires_at_utc": presence.get("expires_at_utc"),
        "bound_event": event,
        "event_emitted": False,
        "automatic_release_on_expiry": False,
        "expiry_requires_reconciliation": True,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
