# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/frontier_terminal_reconciliation.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping, Sequence

from .frontier_persistence import persist_frontier_item

SCHEMA = "PB_FRONTIER_TERMINAL_RECONCILIATION_V1"


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "frontiers_resolved": 0,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "BOUNDED_STATE_RECONCILIATION",
    }


def _latest_events(events: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [row for row in events if isinstance(row, Mapping)]


def _terminal_work_event(
    events: Sequence[Mapping[str, Any]],
    *,
    work_id: str,
    current_main_ref: str,
) -> Mapping[str, Any] | None:
    found = None
    for event in _latest_events(events):
        if (
            event.get("work_id") == work_id
            and event.get("event_type") in {"WORK_COMPLETE", "WORK_SUPERSEDED"}
            and event.get("observed_main_ref") == current_main_ref
            and event.get("authority_effect") in (None, "NONE")
        ):
            found = event
    return found


def _no_follow_on_evaluation(
    events: Sequence[Mapping[str, Any]],
    *,
    source_work_id: str,
    current_main_ref: str,
) -> Mapping[str, Any] | None:
    found = None
    for event in _latest_events(events):
        related = event.get("related_refs") or []
        if (
            event.get("event_type") in {"WORK_COMPLETE", "EVIDENCE_PUBLISHED"}
            and event.get("observed_main_ref") == current_main_ref
            and event.get("authority_effect") in (None, "NONE")
            and event.get("frontier_evaluation_complete") is True
            and event.get("follow_on_candidates") == []
            and isinstance(related, list)
            and source_work_id in related
        ):
            found = event
    return found


def reconcile_terminal_frontiers(
    store,
    *,
    events: Sequence[Mapping[str, Any]],
    current_main_ref: str,
) -> dict[str, Any]:
    if not isinstance(current_main_ref, str) or not current_main_ref:
        return _fail("CURRENT_MAIN_REF_REQUIRED")
    frontiers = list(store.list_objects(object_types=["FRONTIER_ITEM"]))
    resolved: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for frontier in frontiers:
        frontier_id = frontier.get("object_id")
        if frontier.get("frontier_status") != "OPEN":
            continue
        work_quantum = frontier.get("work_quantum")
        if not isinstance(frontier_id, str) or not frontier_id:
            return _fail("FRONTIER_ID_INVALID")
        if not isinstance(work_quantum, str) or not work_quantum:
            skipped.append({"frontier_id": frontier_id, "reason": "WORK_QUANTUM_UNRESOLVED"})
            continue

        terminal = _terminal_work_event(
            events, work_id=work_quantum, current_main_ref=current_main_ref
        )
        if terminal is None:
            skipped.append({"frontier_id": frontier_id, "reason": "TERMINAL_WORK_NOT_PROVEN"})
            continue

        evaluation = _no_follow_on_evaluation(
            events,
            source_work_id=work_quantum,
            current_main_ref=current_main_ref,
        )
        if evaluation is None:
            skipped.append({
                "frontier_id": frontier_id,
                "work_quantum": work_quantum,
                "reason": "NO_FOLLOW_ON_EVALUATION_NOT_PROVEN",
            })
            continue

        state_version = frontier.get("_state_version")
        if not isinstance(state_version, int) or isinstance(state_version, bool):
            return _fail("FRONTIER_STATE_VERSION_REQUIRED", frontier_id=frontier_id)

        updated = deepcopy(frontier)
        updated.pop("_state_version", None)
        updated.pop("_source_ids", None)
        updated["frontier_status"] = "RESOLVED"
        updated["resolution_class"] = "TERMINAL_WORK_WITH_EXPLICIT_NO_FOLLOW_ON"
        updated["resolution_refs"] = sorted({
            str(terminal.get("event_id")),
            str(evaluation.get("event_id")),
            work_quantum,
        })
        result = persist_frontier_item(
            store,
            updated,
            expected_state_version=state_version,
        )
        resolved.append({
            "frontier_id": frontier_id,
            "work_quantum": work_quantum,
            "terminal_event_id": terminal.get("event_id"),
            "evaluation_event_id": evaluation.get("event_id"),
            "persist_status": result.get("status"),
            "state_version": result.get("state_version"),
        })

    return {
        "schema": SCHEMA,
        "status": "RECONCILED" if resolved else "NO_ACTION",
        "frontiers_resolved": len(resolved),
        "resolved": resolved,
        "skipped": skipped,
        "runtime_rebind_required": bool(resolved),
        "catalog_refresh_required": bool(resolved),
        "work_invented": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "BOUNDED_STATE_RECONCILIATION",
    }
