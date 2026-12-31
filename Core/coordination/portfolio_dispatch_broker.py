# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/portfolio_dispatch_broker.py.
# Only the three import paths are changed to the FU coordination package (S4 assimilation).
"""Blueprint Genesis portfolio-level generic-worker dispatch broker.

This composes current root portfolio Ready Work with worker check-in,
session-coordination collision state, service-function metadata, and the
existing deterministic Ready Work dispatcher.

It creates no claims, leases, assignments, or authority.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any, Mapping

from .dispatch_coordination import apply_coordination_constraints
from .ready_dispatch import (
    build_dispatch_queue,
    build_ready_work_index,
    dispatch_offer,
)
from .worker_check_in import dispatch_check_in, validate_worker_check_in

SCHEMA = "PB_PORTFOLIO_DISPATCH_BROKER_RESULT_V1"
CATALOG_SCHEMA = "PB_PORTFOLIO_READY_WORK_CATALOG_V1"
CURRENTNESS_SCHEMA = "PB_PORTFOLIO_CATALOG_CURRENTNESS_OBSERVATION_V1"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _base(status: str, **extra: Any) -> dict[str, Any]:
    out = {
        "schema": SCHEMA,
        "status": status,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    out.update(extra)
    return out


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return _base("FAIL_CLOSED", reason=reason, **extra)


def _terminal_work_ids(coordination_projection: Mapping[str, Any] | None) -> set[str]:
    if coordination_projection is None:
        return set()
    terminal = coordination_projection.get("terminal_work")
    if not isinstance(terminal, list):
        raise ValueError("TERMINAL_WORK_INVALID")
    out: set[str] = set()
    for row in terminal:
        if not isinstance(row, Mapping):
            raise ValueError("TERMINAL_WORK_ENTRY_INVALID")
        work_id = row.get("work_id")
        if not isinstance(work_id, str) or not work_id:
            raise ValueError("TERMINAL_WORK_ID_INVALID")
        # Only completion retires a Ready Work quantum. BLOCKED and SUPERSEDED
        # require separate frontier evaluation; their presence alone is not proof
        # that this catalog record has completed.
        if row.get("state") == "COMPLETE":
            out.add(work_id)
    return out



def _active_work_ids(coordination_projection: Mapping[str, Any] | None) -> set[str]:
    if coordination_projection is None:
        return set()
    active = coordination_projection.get("active_work_intents")
    if not isinstance(active, list):
        raise ValueError("ACTIVE_WORK_INVALID")
    out: set[str] = set()
    for row in active:
        if not isinstance(row, Mapping):
            raise ValueError("ACTIVE_WORK_ENTRY_INVALID")
        work_id = row.get("work_id")
        if not isinstance(work_id, str) or not work_id:
            raise ValueError("ACTIVE_WORK_ID_INVALID")
        out.add(work_id)
    return out


def _record_identities(row: Mapping[str, Any]) -> set[str]:
    # work_quantum is the explicit durable identity behind a frontier/catalog ID.
    # Context references are not identities and must never suppress unrelated work.
    return {value for value in (row.get("work_id"), row.get("work_quantum"))
            if isinstance(value, str) and value}


def _selected_record(records: list[dict[str, Any]], work_id: str) -> dict[str, Any] | None:
    for row in records:
        if row.get("work_id") == work_id:
            return row
    return None



def _validate_catalog_currentness(
    *,
    catalog: Mapping[str, Any],
    current_main_ref: str,
    observation: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Validate material currentness without requiring immutable whole-main equality.

    Exact source-main equality is a valid fast path. Otherwise the caller must
    provide a fresh observation establishing that the catalog is present on the
    current lineage, its material dependencies remain current, and intervening
    changes do not collide with the catalog's work-selection assumptions.
    """
    catalog_main_ref = catalog.get("observed_main_ref")
    catalog_id = catalog.get("catalog_id")
    if not isinstance(catalog_main_ref, str) or not catalog_main_ref:
        return _fail("PORTFOLIO_CATALOG_OBSERVED_MAIN_REF_INVALID")
    if not isinstance(catalog_id, str) or not catalog_id:
        return _fail("PORTFOLIO_CATALOG_ID_INVALID")

    if catalog_main_ref == current_main_ref:
        return {
            "status": "PASS",
            "currentness_class": "EXACT_SOURCE_MAIN_MATCH",
            "catalog_id": catalog_id,
            "catalog_source_main_ref": catalog_main_ref,
            "current_main_ref": current_main_ref,
            "revalidated_source_refs": [],
        }

    if not isinstance(observation, Mapping):
        return _base(
            "REVALIDATE",
            reason="PORTFOLIO_CATALOG_MATERIAL_CURRENTNESS_OBSERVATION_REQUIRED",
            catalog_id=catalog_id,
            catalog_main_ref=catalog_main_ref,
            current_main_ref=current_main_ref,
            park_permitted=False,
            portfolio_exhaustion_proven=False,
        )

    required_matches = {
        "schema": CURRENTNESS_SCHEMA,
        "status": "PASS",
        "catalog_id": catalog_id,
        "catalog_source_main_ref": catalog_main_ref,
        "current_main_ref": current_main_ref,
    }
    for key, expected in required_matches.items():
        if observation.get(key) != expected:
            return _base(
                "REVALIDATE",
                reason="PORTFOLIO_CATALOG_CURRENTNESS_OBSERVATION_MISMATCH",
                mismatch_field=key,
                expected=expected,
                observed=observation.get(key),
                catalog_id=catalog_id,
                park_permitted=False,
                portfolio_exhaustion_proven=False,
            )

    for key in (
        "catalog_lineage_valid",
        "catalog_present_on_current_main",
        "relevant_dependencies_current",
        "intervening_changes_noncolliding",
    ):
        if observation.get(key) is not True:
            return _base(
                "REVALIDATE",
                reason="PORTFOLIO_CATALOG_MATERIAL_CURRENTNESS_NOT_PROVEN",
                failed_predicate=key,
                catalog_id=catalog_id,
                park_permitted=False,
                portfolio_exhaustion_proven=False,
            )

    refs = observation.get("revalidated_source_refs")
    if not isinstance(refs, list) or any(
        not isinstance(ref, str) or not ref for ref in refs
    ):
        return _fail("PORTFOLIO_CATALOG_REVALIDATED_SOURCE_REFS_INVALID")

    return {
        "status": "PASS",
        "currentness_class": "MATERIAL_DEPENDENCY_REVALIDATION",
        "catalog_id": catalog_id,
        "catalog_source_main_ref": catalog_main_ref,
        "current_main_ref": current_main_ref,
        "revalidated_source_refs": sorted(set(refs)),
        "observation_ref": observation.get("observation_ref"),
    }


def offer_portfolio_work(
    *,
    catalog: Mapping[str, Any],
    worker_check_in: Mapping[str, Any],
    current_main_ref: str,
    coordination_projection: Mapping[str, Any] | None = None,
    currentness_observation: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Issue at most one bounded portfolio offer to a generic worker.

    Distinguishes:
      * stale catalog -> REVALIDATE, no parking;
      * current catalog with zero Ready Work -> PORTFOLIO_READY_WORK_EXHAUSTED;
      * Ready Work exists but this worker is incompatible ->
        PARKED_NO_COMPATIBLE_WORK_FOR_THIS_WORKER;
      * compatible Ready Work -> PORTFOLIO_DISPATCH_OFFER.

    The broker does not infer a global processor capability gap from one
    incompatible worker.
    """
    if not isinstance(current_main_ref, str) or not current_main_ref:
        return _fail("CURRENT_MAIN_REF_REQUIRED")

    if not isinstance(catalog, Mapping):
        return _fail("PORTFOLIO_CATALOG_NOT_OBJECT")
    if catalog.get("schema") != CATALOG_SCHEMA:
        return _fail("PORTFOLIO_CATALOG_SCHEMA_MISMATCH")
    if catalog.get("status") != "ACTIVE_CURRENT_PROJECTION":
        return _fail("PORTFOLIO_CATALOG_NOT_ACTIVE")

    currentness = _validate_catalog_currentness(
        catalog=catalog,
        current_main_ref=current_main_ref,
        observation=currentness_observation,
    )
    if currentness.get("status") != "PASS":
        return currentness

    work_records = catalog.get("work_records")
    if not isinstance(work_records, list):
        return _fail("PORTFOLIO_WORK_RECORDS_INVALID")

    invalid_rows = [
        idx for idx, row in enumerate(work_records) if not isinstance(row, Mapping)
    ]
    if invalid_rows:
        return _fail("PORTFOLIO_WORK_RECORD_NOT_OBJECT", indices=invalid_rows)

    valid_worker = validate_worker_check_in(dict(worker_check_in))
    if valid_worker.get("status") != "PASS":
        return _fail(
            "WORKER_CHECK_IN_INVALID",
            worker_validation=valid_worker,
        )
    dispatch = dispatch_check_in(valid_worker["check_in"])
    if dispatch.get("status") != "PASS":
        return _fail("WORKER_DISPATCH_PROJECTION_FAILED")

    if coordination_projection is not None:
        if (
            not isinstance(coordination_projection, Mapping)
            or coordination_projection.get("schema") != "PB_SESSION_CLERICAL_PROJECTION_V1"
            or coordination_projection.get("status") != "PASS"
        ):
            return _fail("COORDINATION_PROJECTION_INVALID")
        constrained = apply_coordination_constraints(
            dispatch["check_in"],
            dict(coordination_projection),
        )
        if constrained.get("status") != "PASS":
            return _fail(
                "COORDINATION_CONSTRAINT_APPLICATION_FAILED",
                coordination_result=constrained,
            )
        dispatch_input = constrained["check_in"]
        coordination_state_ref = constrained.get("coordination_state_ref")
        active_other_work = deepcopy(constrained.get("active_other_work") or [])
    else:
        dispatch_input = dispatch["check_in"]
        coordination_state_ref = None
        active_other_work = []

    try:
        terminal_ids = _terminal_work_ids(coordination_projection)
        active_ids = _active_work_ids(coordination_projection)
    except ValueError as exc:
        return _fail(str(exc))

    occupied_ids = terminal_ids | active_ids
    current_records = [
        deepcopy(dict(row))
        for row in work_records
        if not (_record_identities(row) & occupied_ids)
    ]

    ready = build_ready_work_index(
        current_records,
        source_state_ref=str(catalog.get("source_state_ref") or ""),
    )
    if ready.get("status") != "PASS":
        return _fail("PORTFOLIO_READY_INDEX_FAILED", ready_index=ready)

    ready_entries = ready.get("entries") or []
    if not ready_entries:
        basis = {
            "catalog_id": catalog.get("catalog_id"),
            "current_main_ref": current_main_ref,
            "worker_id": valid_worker["check_in"]["worker_id"],
            "session_id": valid_worker["check_in"]["session_id"],
            "coordination_state_ref": coordination_state_ref,
            "terminal_work_ids": sorted(terminal_ids),
        }
        return _base(
            "PORTFOLIO_READY_WORK_EXHAUSTED",
            decision_ref=_stable("PB_PORTFOLIO_EXHAUSTION_DECISION", basis),
            portfolio_exhaustion_proven=True,
            park_permitted=True,
            catalog_id=catalog.get("catalog_id"),
            current_main_ref=current_main_ref,
            currentness_basis=deepcopy(currentness),
            ready_entry_count=0,
            excluded=deepcopy(ready.get("excluded") or []),
            active_other_work=active_other_work,
            coordination_state_ref=coordination_state_ref,
            runtime_scheduler_offer_required=False,
            reason="NO_CURRENT_READY_PORTFOLIO_WORK_AFTER_RECONCILIATION",
        )

    queue = build_dispatch_queue(ready, dispatch_input)
    if queue.get("status") != "PASS":
        return _fail("PORTFOLIO_DISPATCH_QUEUE_FAILED", dispatch_queue=queue)

    if not queue.get("entries"):
        basis = {
            "catalog_id": catalog.get("catalog_id"),
            "current_main_ref": current_main_ref,
            "worker_id": valid_worker["check_in"]["worker_id"],
            "session_id": valid_worker["check_in"]["session_id"],
            "ready_work_ids": sorted(
                str(row.get("work_id")) for row in ready_entries
            ),
            "coordination_state_ref": coordination_state_ref,
        }
        return _base(
            "PARKED_NO_COMPATIBLE_WORK_FOR_THIS_WORKER",
            decision_ref=_stable("PB_WORKER_LOCAL_PARK_DECISION", basis),
            portfolio_exhaustion_proven=False,
            park_permitted=True,
            catalog_id=catalog.get("catalog_id"),
            current_main_ref=current_main_ref,
            currentness_basis=deepcopy(currentness),
            ready_entry_count=len(ready_entries),
            rejected_by_worker=deepcopy(queue.get("rejected") or []),
            active_other_work=active_other_work,
            coordination_state_ref=coordination_state_ref,
            runtime_scheduler_offer_required=False,
            global_processor_gap_inferred=False,
            root_portfolio_state="READY_WORK_EXISTS",
            reason="CURRENT_READY_WORK_EXISTS_BUT_THIS_WORKER_IS_INCOMPATIBLE",
        )

    offer = dispatch_offer(ready, dispatch_input)
    if offer.get("status") != "DISPATCH_OFFER":
        return _fail("PORTFOLIO_DISPATCH_FAILED", dispatch_result=offer)

    selected = _selected_record(current_records, str(offer.get("work_id")))
    if selected is None:
        return _fail("SELECTED_WORK_RECORD_NOT_FOUND")

    bounded_offer = deepcopy(offer)
    bounded_offer["service_function"] = selected.get("service_function")
    # Optional marginal resource estimates travel only with the source-bound
    # selected current catalog record; no caller-provided override.
    resource_envelope = selected.get("resource_envelope")
    if resource_envelope is not None:
        bounded_offer["resource_envelope"] = deepcopy(resource_envelope)
    if isinstance(bounded_offer.get("context_envelope"), dict):
        bounded_offer["context_envelope"]["service_function"] = selected.get(
            "service_function"
        )

    basis = {
        "catalog_id": catalog.get("catalog_id"),
        "current_main_ref": current_main_ref,
        "worker_id": valid_worker["check_in"]["worker_id"],
        "session_id": valid_worker["check_in"]["session_id"],
        "work_id": bounded_offer["work_id"],
        "service_function": bounded_offer.get("service_function"),
        "source_state_ref": bounded_offer["source_state_ref"],
        "coordination_state_ref": coordination_state_ref,
    }
    return _base(
        "PORTFOLIO_DISPATCH_OFFER",
        broker_offer_id=_stable("PB_PORTFOLIO_DISPATCH_OFFER", basis),
        worker_id=valid_worker["check_in"]["worker_id"],
        session_id=valid_worker["check_in"]["session_id"],
        process_id=valid_worker["check_in"]["process_id"],
        catalog_id=catalog.get("catalog_id"),
        current_main_ref=current_main_ref,
        currentness_basis=deepcopy(currentness),
        coordination_state_ref=coordination_state_ref,
        active_other_work=active_other_work,
        offer=bounded_offer,
        service_function=bounded_offer.get("service_function"),
        selection_is_assignment=False,
        selection_creates_claim=False,
        selection_creates_lease=False,
        selection_grants_authority=False,
        work_intent_required_before_substantive_execution=True,
        runtime_scheduler_offer_required=False,
        park_permitted=False,
        portfolio_exhaustion_proven=False,
    )


def build_portfolio_work_intent_event(
    broker_result: Mapping[str, Any],
    *,
    emitted_at_utc: str,
) -> dict[str, Any]:
    """Build the existing coordination WORK_INTENT event for an accepted offer."""
    if (
        not isinstance(broker_result, Mapping)
        or broker_result.get("schema") != SCHEMA
        or broker_result.get("status") != "PORTFOLIO_DISPATCH_OFFER"
    ):
        return _fail("PORTFOLIO_DISPATCH_OFFER_REQUIRED")
    if not isinstance(emitted_at_utc, str) or not emitted_at_utc:
        return _fail("EMITTED_AT_REQUIRED")

    offer = broker_result.get("offer")
    if not isinstance(offer, Mapping) or offer.get("status") != "DISPATCH_OFFER":
        return _fail("NESTED_DISPATCH_OFFER_INVALID")

    basis = {
        "broker_offer_id": broker_result.get("broker_offer_id"),
        "session_id": broker_result.get("session_id"),
        "work_id": offer.get("work_id"),
        "emitted_at_utc": emitted_at_utc,
    }
    event = {
        "schema": "PB_SESSION_COORDINATION_EVENT_V1",
        "event_id": _stable("PB_COORD_EVENT", basis),
        "event_type": "WORK_INTENT",
        "session_id": broker_result.get("session_id"),
        "process_id": broker_result.get("process_id"),
        "work_id": offer.get("work_id"),
        "temporary_role": offer.get("temporary_role"),
        "service_function": offer.get("service_function"),
        "observed_main_ref": broker_result.get("current_main_ref"),
        "emitted_at_utc": emitted_at_utc,
        "collision_scopes": list(
            (offer.get("collision_occupation_state") or {}).get("collision_scope")
            or []
        ),
        "related_refs": [
            str(broker_result.get("catalog_id")),
            str(broker_result.get("broker_offer_id")),
        ],
        "source_refs": [
            str(broker_result.get("current_main_ref")),
            str(offer.get("source_state_ref")),
        ],
        "summary": (
            "Generic worker accepted one bounded Blueprint Genesis portfolio "
            "work offer for the declared temporary service function."
        ),
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    return _base("PASS", event=event)
