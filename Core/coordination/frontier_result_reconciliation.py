# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/frontier_result_reconciliation.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

SCHEMA = "PB_FRONTIER_RESULT_RECONCILIATION_V1"


def _validate_reconciled_result(
    value: Mapping[str, Any],
    *,
    work_id: str,
    allowed_provenance_refs: Sequence[str],
) -> dict[str, Any]:
    if value.get("schema") != "PB_FRONTIER_EVALUATION_RESULT_V1":
        return {"status": "FAIL_CLOSED", "reason": "RESULT_SCHEMA_MISMATCH"}
    if value.get("status") != "PASS" or value.get("work_id") != work_id:
        return {"status": "FAIL_CLOSED", "reason": "RESULT_IDENTITY_INVALID"}
    if value.get("frontier_evaluation_complete") is not True:
        return {"status": "FAIL_CLOSED", "reason": "RESULT_NOT_COMPLETE"}
    if value.get("authority_granted") is not False:
        return {"status": "FAIL_CLOSED", "reason": "RESULT_AUTHORITY_INVALID"}
    if value.get("material_delta") is not False:
        return {"status": "FAIL_CLOSED", "reason": "RECONCILIATION_MUST_BE_NO_UNAPPLIED_DELTA"}
    if value.get("follow_on_candidates") != []:
        return {"status": "FAIL_CLOSED", "reason": "RECONCILIATION_CANNOT_EMIT_WORK"}
    provenance = value.get("provenance_refs")
    if not isinstance(provenance, list) or not provenance:
        return {"status": "FAIL_CLOSED", "reason": "PROVENANCE_REQUIRED"}
    if any(not isinstance(ref, str) or not ref for ref in provenance):
        return {"status": "FAIL_CLOSED", "reason": "PROVENANCE_INVALID"}
    if set(provenance) - set(allowed_provenance_refs):
        return {"status": "FAIL_CLOSED", "reason": "PROVENANCE_OUTSIDE_EVIDENCE"}
    if not isinstance(value.get("summary"), str) or not value.get("summary").strip():
        return {"status": "FAIL_CLOSED", "reason": "SUMMARY_REQUIRED"}
    return dict(value)


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "result_files_written": 0,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def _event_order(events: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [row for row in events if isinstance(row, Mapping)]


def _terminal_event(event: Mapping[str, Any]) -> bool:
    return event.get("event_type") in {"WORK_COMPLETE", "WORK_BLOCKED"}
def _result_path(frontier_result_dir: Path, work_id: str) -> Path:
    return frontier_result_dir / (work_id.replace(":", "_") + ".json")


def _find_completion(
    events: Sequence[Mapping[str, Any]],
    *,
    work_id: str,
    current_main_ref: str,
) -> tuple[int, Mapping[str, Any]] | None:
    found = None
    for index, event in enumerate(_event_order(events)):
        if (
            event.get("event_type") == "WORK_COMPLETE"
            and event.get("work_id") == work_id
            and event.get("observed_main_ref") == current_main_ref
            and event.get("authority_effect") in (None, "NONE")
        ):
            found = (index, event)
    return found


def _find_terminal_downstream(
    events: Sequence[Mapping[str, Any]],
    *,
    after_index: int,
    source_completion_work_id: str,
    evaluator_work_id: str,
    current_main_ref: str,
) -> Mapping[str, Any] | None:
    for event in _event_order(events)[after_index + 1 :]:
        work_id = event.get("work_id")
        if (
            not _terminal_event(event)
            or not isinstance(work_id, str)
            or not work_id
            or work_id in {source_completion_work_id, evaluator_work_id}
            or event.get("observed_main_ref") != current_main_ref
            or event.get("authority_effect") not in (None, "NONE")
        ):
            continue
        related = event.get("related_refs") or []
        if (
            isinstance(related, list)
            and source_completion_work_id in related
        ):
            return event
    return None
def reconcile_missing_frontier_results(
    *,
    replenishment_state: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
    current_main_ref: str,
    frontier_result_dir: Path,
) -> dict[str, Any]:
    if not isinstance(replenishment_state, Mapping):
        return _fail("REPLENISHMENT_STATE_NOT_OBJECT")
    if replenishment_state.get("schema") != "PB_COMPLETION_REPLENISHMENT_DRIVER_V1":
        return _fail("REPLENISHMENT_STATE_SCHEMA_MISMATCH")
    if not isinstance(current_main_ref, str) or not current_main_ref:
        return _fail("CURRENT_MAIN_REF_REQUIRED")

    awaiting = replenishment_state.get("awaiting_frontier_results") or []
    if not isinstance(awaiting, list):
        return _fail("AWAITING_FRONTIER_RESULTS_NOT_ARRAY")

    frontier_result_dir = frontier_result_dir.resolve()
    written: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    already_present: list[str] = []

    for row in awaiting:
        if not isinstance(row, Mapping):
            unresolved.append({"reason": "AWAITING_ROW_NOT_OBJECT"})
            continue
        evaluator_work_id = row.get("work_id")
        source_work_id = row.get("source_completion_work_id")
        if not all(
            isinstance(value, str) and value
            for value in (evaluator_work_id, source_work_id)
        ):
            unresolved.append({
                "work_id": evaluator_work_id,
                "reason": "AWAITING_IDENTITY_INVALID",
            })
            continue

        target = _result_path(frontier_result_dir, evaluator_work_id)
        if target.is_file():
            already_present.append(evaluator_work_id)
            continue

        completion = _find_completion(
            events,
            work_id=evaluator_work_id,
            current_main_ref=current_main_ref,
        )
        if completion is None:
            unresolved.append({
                "work_id": evaluator_work_id,
                "reason": "EVALUATOR_COMPLETION_NOT_FOUND",
            })
            continue
        completion_index, completion_event = completion
        downstream = _find_terminal_downstream(
            events,
            after_index=completion_index,
            source_completion_work_id=source_work_id,
            evaluator_work_id=evaluator_work_id,
            current_main_ref=current_main_ref,
        )
        if downstream is None:
            unresolved.append({
                "work_id": evaluator_work_id,
                "reason": "TERMINAL_DOWNSTREAM_FOLLOW_ON_NOT_PROVEN",
            })
            continue

        completion_event_id = completion_event.get("event_id")
        downstream_event_id = downstream.get("event_id")
        allowed_refs = [
            ref
            for ref in (
                completion_event_id,
                downstream_event_id,
                source_work_id,
                downstream.get("work_id"),
            )
            if isinstance(ref, str) and ref
        ]
        value = {
            "schema": "PB_FRONTIER_EVALUATION_RESULT_V1",
            "status": "PASS",
            "work_id": evaluator_work_id,
            "frontier_evaluation_complete": True,
            "material_delta": False,
            "follow_on_candidates": [],
            "summary": (
                "Current-state reconciliation only: durable evidence proves a "
                "follow-on tied to the evaluated completion was already materialized "
                "and has reached a terminal state; no unapplied follow-on delta remains."
            ),
            "provenance_refs": allowed_refs,
            "authority_granted": False,
            "authority_effect": "NONE",
            "control_plane_effect": "ANALYSIS_ONLY",
            "reconciliation_class": "CURRENT_STATE_ALREADY_APPLIED_FOLLOW_ON",
            "historical_evaluation_result_reconstructed": False,
            "downstream_terminal_state": (
                "COMPLETE"
                if downstream.get("event_type") == "WORK_COMPLETE"
                else "BLOCKED"
            ),
            "downstream_work_id": downstream.get("work_id"),
        }
        validated = _validate_reconciled_result(
            value,
            work_id=evaluator_work_id,
            allowed_provenance_refs=allowed_refs,
        )
        if validated.get("status") != "PASS":
            unresolved.append({
                "work_id": evaluator_work_id,
                "reason": "RECONCILIATION_RESULT_VALIDATION_FAILED",
                "validation": validated,
            })
            continue
        reconciled = {
            **validated,
            "reconciliation_class": value["reconciliation_class"],
            "historical_evaluation_result_reconstructed": False,
            "downstream_terminal_state": value["downstream_terminal_state"],
            "downstream_work_id": value["downstream_work_id"],
        }
        _atomic_json(target, reconciled)
        written.append({
            "work_id": evaluator_work_id,
            "result_path": str(target),
            "downstream_work_id": downstream.get("work_id"),
            "downstream_terminal_state": value["downstream_terminal_state"],
        })

    status = (
        "RECONCILED"
        if written and not unresolved
        else (
            "PARTIAL"
            if written
            else (
                "ALREADY_PRESENT"
                if already_present and not unresolved
                else ("NO_ACTION" if not awaiting else "NO_SAFE_RECONCILIATION")
            )
        )
    )
    return {
        "schema": SCHEMA,
        "status": status,
        "result_files_written": len(written),
        "written": written,
        "already_present": sorted(already_present),
        "unresolved": unresolved,
        "unresolved_count": len(unresolved),
        "portfolio_exhaustion_proven": False,
        "work_invented": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
