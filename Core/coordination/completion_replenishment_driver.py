# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/completion_replenishment_driver.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from .work_replenishment import replenish_after_completion

SCHEMA = "PB_COMPLETION_REPLENISHMENT_DRIVER_V1"


def _base(status: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": status,
        **extra,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return _base("FAIL_CLOSED", reason=reason, **extra)


def _record_refs(record: Mapping[str, Any]) -> set[str]:
    refs: set[str] = set()
    for value in (record.get("work_id"), record.get("work_quantum")):
        if isinstance(value, str) and value:
            refs.add(value)
    for value in record.get("context_refs") or []:
        if isinstance(value, str) and value:
            refs.add(value)
    return refs


def replenish_catalog_from_terminal_projection(
    *,
    current_catalog: Mapping[str, Any],
    coordination_projection: Mapping[str, Any],
    current_main_ref: str,
    frontier_results: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Materialize bounded frontier-evaluation work for completed catalog cells.

    The driver does not invent domain work. It only creates the existing
    work_replenishment module's bounded FRONTIER_EVALUATOR quantum when:
    - a current catalog record is durably COMPLETE under one of its exact
      identities/aliases; and
    - that record already carries ALLOW authority and authority refs.

    The generated evaluator must itself produce structured follow-on candidates
    or an explicit no-follow-on result.
    """
    if not isinstance(current_catalog, Mapping):
        return _fail("CURRENT_CATALOG_NOT_OBJECT")
    if current_catalog.get("schema") != "PB_PORTFOLIO_READY_WORK_CATALOG_V1":
        return _fail("CURRENT_CATALOG_SCHEMA_MISMATCH")
    if not isinstance(coordination_projection, Mapping):
        return _fail("COORDINATION_PROJECTION_NOT_OBJECT")
    if coordination_projection.get("schema") != "PB_SESSION_CLERICAL_PROJECTION_V1":
        return _fail("COORDINATION_PROJECTION_SCHEMA_MISMATCH")
    if coordination_projection.get("status") != "PASS":
        return _fail("COORDINATION_PROJECTION_NOT_PASS")
    if not isinstance(current_main_ref, str) or not current_main_ref:
        return _fail("CURRENT_MAIN_REF_REQUIRED")

    terminal = coordination_projection.get("terminal_work") or []
    if not isinstance(terminal, list):
        return _fail("TERMINAL_WORK_NOT_ARRAY")

    completed: dict[str, Mapping[str, Any]] = {}
    for row in terminal:
        if (
            isinstance(row, Mapping)
            and row.get("state") == "COMPLETE"
            and isinstance(row.get("work_id"), str)
            and row.get("work_id")
        ):
            completed[str(row["work_id"])] = row

    records = current_catalog.get("work_records")
    if not isinstance(records, list):
        return _fail("CURRENT_CATALOG_WORK_RECORDS_INVALID")

    already_applied = {
        value
        for value in current_catalog.get("terminal_work_ids_applied") or []
        if isinstance(value, str) and value
    }
    work = deepcopy(dict(current_catalog))
    frontier_results = frontier_results or {}
    processed: list[str] = []
    generated_ids: list[str] = []
    skipped: list[dict[str, Any]] = []
    awaiting_frontier_results: list[dict[str, Any]] = []

    # Preserve catalog order to make processing deterministic and to retain
    # its existing priority ordering semantics.
    matches: list[tuple[Mapping[str, Any], str, Mapping[str, Any]]] = []
    for record in records:
        if not isinstance(record, Mapping):
            return _fail("CURRENT_CATALOG_WORK_RECORD_NOT_OBJECT")
        refs = _record_refs(record)
        candidates = (refs & set(completed)) - already_applied
        if candidates:
            # Prefer the explicit canonical work_quantum over aliases or
            # provenance references. Fall back to work_id, then sorted refs.
            quantum = record.get("work_quantum")
            work_id = record.get("work_id")
            if isinstance(quantum, str) and quantum in candidates:
                canonical = quantum
            elif isinstance(work_id, str) and work_id in candidates:
                canonical = work_id
            else:
                canonical = sorted(candidates)[0]
            matches.append((record, canonical, completed[canonical]))

    for record, canonical_work_id, terminal_row in matches:
        if record.get("frontier_evaluation_of_completion") is True:
            frontier_result = frontier_results.get(canonical_work_id)
            if frontier_result is None:
                awaiting_frontier_results.append(
                    {
                        "work_id": canonical_work_id,
                        "source_completion_work_id": record.get("source_completion_work_id"),
                        "reason": "STRUCTURED_FRONTIER_EVALUATION_RESULT_REQUIRED",
                    }
                )
                continue
            if (
                not isinstance(frontier_result, Mapping)
                or frontier_result.get("schema") != "PB_FRONTIER_EVALUATION_RESULT_V1"
                or frontier_result.get("status") != "PASS"
                or frontier_result.get("work_id") != canonical_work_id
                or frontier_result.get("frontier_evaluation_complete") is not True
                or frontier_result.get("authority_granted") is not False
                or not isinstance(frontier_result.get("follow_on_candidates"), list)
            ):
                return _fail(
                    "FRONTIER_EVALUATION_RESULT_INVALID",
                    source_work_id=canonical_work_id,
                    processed_work_ids=processed,
                )
            result = replenish_after_completion(
                {
                    "schema": "PB_COMPLETION_REPLENISHMENT_INPUT_V1",
                    "observed_main_ref": current_main_ref,
                    "baton_return": {
                        "schema": "PB_WORK_BATON_RETURN_V1",
                        "work_id": canonical_work_id,
                        "return_status": "COMPLETE",
                        "output_work_state_version": terminal_row.get("event_id"),
                        "artifact_refs": [],
                        "evidence_refs": list(frontier_result.get("provenance_refs") or []),
                    },
                    "follow_on_candidates": [
                        dict(row) for row in frontier_result.get("follow_on_candidates") or []
                    ],
                    "frontier_evaluation_complete": True,
                    "frontier_evaluation_authority_state": "UNKNOWN",
                    "frontier_evaluation_authority_refs": [],
                },
                current_catalog=work,
                current_main_ref=current_main_ref,
                terminal_work_ids=(),
            )
            if result.get("status") != "REFRESHED":
                return _fail(
                    "FRONTIER_RESULT_REPLENISHMENT_FAILED",
                    source_work_id=canonical_work_id,
                    replenishment_result=result,
                    processed_work_ids=processed,
                )
            work = deepcopy(result["refreshed_catalog"])
            processed.append(canonical_work_id)
            continue
        if record.get("authority_state") != "ALLOW":
            skipped.append(
                {
                    "work_id": canonical_work_id,
                    "reason": "FRONTIER_EVALUATION_AUTHORITY_NOT_ALLOW",
                    "authority_state": record.get("authority_state"),
                }
            )
            continue
        authority_refs = [
            value
            for value in record.get("authority_refs") or []
            if isinstance(value, str) and value
        ]
        if not authority_refs:
            skipped.append(
                {
                    "work_id": canonical_work_id,
                    "reason": "FRONTIER_EVALUATION_AUTHORITY_REFS_REQUIRED",
                }
            )
            continue

        request = {
            "schema": "PB_COMPLETION_REPLENISHMENT_INPUT_V1",
            "observed_main_ref": current_main_ref,
            "baton_return": {
                "schema": "PB_WORK_BATON_RETURN_V1",
                "work_id": canonical_work_id,
                "return_status": "COMPLETE",
                "output_work_state_version": terminal_row.get("event_id"),
                "artifact_refs": [],
                "evidence_refs": [terminal_row.get("event_id")]
                if isinstance(terminal_row.get("event_id"), str)
                else [],
            },
            "follow_on_candidates": [],
            "frontier_evaluation_complete": False,
            "frontier_evaluation_authority_state": "ALLOW",
            "frontier_evaluation_authority_refs": sorted(set(authority_refs)),
        }
        result = replenish_after_completion(
            request,
            current_catalog=work,
            current_main_ref=current_main_ref,
            terminal_work_ids=(),
        )
        if result.get("status") != "REFRESHED":
            return _fail(
                "REPLENISHMENT_STEP_FAILED",
                source_work_id=canonical_work_id,
                replenishment_result=result,
                processed_work_ids=processed,
            )
        work = deepcopy(result["refreshed_catalog"])
        processed.append(canonical_work_id)
        for disposition in result.get("candidate_dispositions") or []:
            if (
                isinstance(disposition, Mapping)
                and disposition.get("reason") == "FRONTIER_EVALUATION_WORK_GENERATED"
                and isinstance(disposition.get("work_id"), str)
            ):
                generated_ids.append(str(disposition["work_id"]))

    status = (
        "REFRESHED"
        if processed
        else (
            "AWAITING_FRONTIER_RESULT"
            if awaiting_frontier_results
            else ("AUTHORITY_BLOCKED" if skipped else "NO_DELTA")
        )
    )
    return _base(
        status,
        refreshed_catalog=work,
        processed_completion_count=len(processed),
        processed_work_ids=processed,
        generated_frontier_evaluator_count=len(generated_ids),
        generated_frontier_evaluator_work_ids=generated_ids,
        skipped=skipped,
        awaiting_frontier_results=awaiting_frontier_results,
        awaiting_frontier_result_count=len(awaiting_frontier_results),
        catalog_mutation_required=bool(processed),
        reselection_required=bool(processed),
        foreman_reprioritization_required=bool(processed),
        portfolio_exhaustion_proven=False,
        work_invented=False,
    )
