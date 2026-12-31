# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/local_hive_supervisor.py.
# Only the import path is changed to the FU coordination package (S5 assimilation).
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any, Mapping

from .portfolio_dispatch_broker import offer_portfolio_work

PLAN_SCHEMA = "PB_LOCAL_HIVE_PLAN_V1"
CAPSULE_SCHEMA = "PB_LOCAL_HIVE_WORK_CAPSULE_V1"
SLOT_SCHEMA = "PB_LOCAL_HIVE_WORKER_SLOT_V1"

SUPPORTED_SLOT_KINDS = {
    "DETERMINISTIC_LOCAL",
    "REASONING_PROVIDER_NEUTRAL",
}


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _base(status: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": PLAN_SCHEMA,
        "status": status,
        **extra,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return _base("FAIL_CLOSED", reason=reason, **extra)


def _validate_slot(slot: Mapping[str, Any]) -> str | None:
    if not isinstance(slot, Mapping):
        return "WORKER_SLOT_NOT_OBJECT"
    if slot.get("schema") != SLOT_SCHEMA:
        return "WORKER_SLOT_SCHEMA_MISMATCH"
    for key in ("slot_id", "slot_kind"):
        if not isinstance(slot.get(key), str) or not slot.get(key):
            return f"WORKER_SLOT_{key.upper()}_INVALID"
    if slot.get("slot_kind") not in SUPPORTED_SLOT_KINDS:
        return "WORKER_SLOT_KIND_UNSUPPORTED"
    domains = slot.get("domain_scope")
    capabilities = slot.get("supported_capabilities")
    providers = slot.get("available_providers")
    if not isinstance(domains, list) or not domains:
        return "WORKER_SLOT_DOMAIN_SCOPE_INVALID"
    if any(not isinstance(x, str) or not x for x in domains):
        return "WORKER_SLOT_DOMAIN_SCOPE_INVALID"
    if not isinstance(capabilities, list) or not capabilities:
        return "WORKER_SLOT_CAPABILITIES_INVALID"
    if any(not isinstance(x, str) or not x for x in capabilities):
        return "WORKER_SLOT_CAPABILITIES_INVALID"
    if not isinstance(providers, list):
        return "WORKER_SLOT_PROVIDERS_INVALID"
    if any(not isinstance(x, str) or not x for x in providers):
        return "WORKER_SLOT_PROVIDERS_INVALID"
    locality = slot.get("privacy_locality", "LOCAL_FIRST")
    if not isinstance(locality, str) or not locality:
        return "WORKER_SLOT_PRIVACY_LOCALITY_INVALID"
    return None


def _slot_check_in(
    slot: Mapping[str, Any],
    *,
    hive_id: str,
    cycle_id: str,
    sequence: int,
) -> dict[str, Any]:
    slot_id = str(slot["slot_id"])
    return {
        "schema": "PB_WORKER_CHECK_IN_V1",
        "worker_id": f"PB_WORKER:HIVE:{hive_id}:{slot_id}",
        "session_id": f"PB_SESSION:HIVE:{cycle_id}:{slot_id}",
        "process_id": f"PB_PROCESS:HIVE:{cycle_id}:{slot_id}:{sequence}",
        "domain_scope": list(slot["domain_scope"]),
        "supported_capabilities": list(slot["supported_capabilities"]),
        "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
        "constraints": {
            "allowed_domains": list(slot["domain_scope"]),
            "available_providers": list(slot["available_providers"]),
            "denied_collision_scopes": list(slot.get("denied_collision_scopes") or []),
            "privacy_locality": slot.get("privacy_locality", "LOCAL_FIRST"),
        },
        "authority_granted": False,
    }


def _virtualize_offer_occupation(
    coordination_projection: dict[str, Any],
    *,
    broker_result: Mapping[str, Any],
    slot_id: str,
    sequence: int,
) -> None:
    offer = broker_result.get("offer") or {}
    occupation = offer.get("collision_occupation_state") or {}
    scopes = list(occupation.get("collision_scope") or [])
    work_id = offer.get("work_id")
    session_id = broker_result.get("session_id")
    if not isinstance(work_id, str) or not work_id:
        return
    if not isinstance(session_id, str) or not session_id:
        return
    coordination_projection.setdefault("active_work_intents", []).append(
        {
            "work_id": work_id,
            "session_id": session_id,
            "event_id": f"PB_HIVE_VIRTUAL_INTENT:{slot_id}:{sequence}",
            "collision_scopes": scopes,
            "observed_main_ref": broker_result.get("current_main_ref"),
        }
    )


def _reconcile_catalog_with_terminal_work(
    catalog: Mapping[str, Any],
    coordination_projection: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    terminal = coordination_projection.get("terminal_work") or []
    completed = {
        row.get("work_id")
        for row in terminal
        if isinstance(row, Mapping)
        and row.get("state") == "COMPLETE"
        and isinstance(row.get("work_id"), str)
        and row.get("work_id")
    }
    reconciled = deepcopy(dict(catalog))
    records = catalog.get("work_records") or []
    kept = []
    retired: list[str] = []
    for record in records:
        if not isinstance(record, Mapping):
            kept.append(record)
            continue
        quantum = record.get("work_quantum")
        work_id = record.get("work_id")
        # Only explicit work identities may retire a catalog cell.
        # context_refs are dependencies/provenance and may legitimately point
        # at completed predecessor work for successor/frontier evaluation.
        refs = [quantum, work_id]
        matched = next(
            (ref for ref in refs if isinstance(ref, str) and ref in completed),
            None,
        )
        if matched is not None:
            retired.append(matched)
            continue
        kept.append(deepcopy(dict(record)))
    reconciled["work_records"] = kept
    availability = deepcopy(dict(reconciled.get("current_availability") or {}))
    if retired and availability:
        free = sum(
            1
            for row in kept
            if isinstance(row, Mapping)
            and row.get("readiness") == "READY"
            and row.get("occupation_state") == "FREE"
        )
        availability["free_ready_work_count"] = free
        availability["automatic_offer_count"] = free
        availability["occupied_ready_work_count"] = sum(
            1
            for row in kept
            if isinstance(row, Mapping)
            and row.get("readiness") == "READY"
            and row.get("occupation_state") == "OCCUPIED"
        )
        availability["global_portfolio_exhausted"] = False
        availability["reason"] = "COMPLETED_WORK_RETIRED_RESELECTION_REQUIRED"
        reconciled["current_availability"] = availability
    return reconciled, sorted(set(retired))


def _capsule(
    *,
    hive_id: str,
    cycle_id: str,
    slot: Mapping[str, Any],
    broker_result: Mapping[str, Any],
    sequence: int,
) -> dict[str, Any]:
    offer = deepcopy(dict(broker_result["offer"]))
    # Keep capsule identity stable across repeated planner cycles while the
    # same bounded work remains unoccupied. Cycle/session identity is metadata,
    # not part of the durable capsule identity.
    basis = {
        "hive_id": hive_id,
        "slot_id": slot["slot_id"],
        "work_id": offer.get("work_id"),
        "catalog_id": broker_result.get("catalog_id"),
        "current_main_ref": broker_result.get("current_main_ref"),
        "source_state_ref": offer.get("source_state_ref"),
        "collision_scopes": list(
            (offer.get("collision_occupation_state") or {}).get("collision_scope") or []
        ),
    }
    return {
        "schema": CAPSULE_SCHEMA,
        "status": "READY_FOR_PROVIDER_OR_LOCAL_EXECUTOR",
        "capsule_id": _stable("PB_LOCAL_HIVE_WORK_CAPSULE", basis),
        "hive_id": hive_id,
        "cycle_id": cycle_id,
        "slot_id": slot["slot_id"],
        "slot_kind": slot["slot_kind"],
        "worker_id": broker_result.get("worker_id"),
        "session_id": broker_result.get("session_id"),
        "process_id": broker_result.get("process_id"),
        "work_id": offer.get("work_id"),
        "temporary_role": offer.get("temporary_role"),
        "service_function": offer.get("service_function"),
        "collision_scopes": list(
            (offer.get("collision_occupation_state") or {}).get("collision_scope") or []
        ),
        "context_envelope": deepcopy(offer.get("context_envelope")),
        "completion_criteria": deepcopy(offer.get("completion_criteria") or []),
        "evidence_requirement": deepcopy(offer.get("evidence_requirement")),
        "checkpoint_requirement": deepcopy(offer.get("checkpoint_requirement")),
        "source_state_ref": offer.get("source_state_ref"),
        **(
            {"resource_envelope": deepcopy(offer["resource_envelope"])}
            if "resource_envelope" in offer else {}
        ),
        "catalog_id": broker_result.get("catalog_id"),
        "current_main_ref": broker_result.get("current_main_ref"),
        "available_providers": list(slot.get("available_providers") or []),
        "supported_capabilities": list(slot.get("supported_capabilities") or []),
        "execution_performed": False,
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def plan_local_hive(
    *,
    hive_id: str,
    cycle_id: str,
    catalog: Mapping[str, Any],
    current_main_ref: str,
    worker_slots: list[Mapping[str, Any]],
    coordination_projection: Mapping[str, Any],
    currentness_observation: Mapping[str, Any] | None = None,
    max_active_slots: int | None = None,
) -> dict[str, Any]:
    """Project a non-colliding local worker pool plan without executing work.

    The planner uses the canonical portfolio broker for each slot and extends a
    private in-cycle coordination projection after every accepted offer. This
    prevents later slots in the same cycle from receiving colliding work.

    It creates no claims, leases, assignments, authority, subprocesses, or model
    calls.
    """
    if not isinstance(hive_id, str) or not hive_id:
        return _fail("HIVE_ID_REQUIRED")
    if not isinstance(cycle_id, str) or not cycle_id:
        return _fail("CYCLE_ID_REQUIRED")
    if not isinstance(current_main_ref, str) or not current_main_ref:
        return _fail("CURRENT_MAIN_REF_REQUIRED")
    if not isinstance(worker_slots, list):
        return _fail("WORKER_SLOTS_NOT_ARRAY")
    if not isinstance(coordination_projection, Mapping):
        return _fail("COORDINATION_PROJECTION_NOT_OBJECT")
    if coordination_projection.get("schema") != "PB_SESSION_CLERICAL_PROJECTION_V1":
        return _fail("COORDINATION_PROJECTION_SCHEMA_MISMATCH")
    if coordination_projection.get("status") != "PASS":
        return _fail("COORDINATION_PROJECTION_NOT_PASS")

    if max_active_slots is None:
        max_active_slots = len(worker_slots)
    if (
        not isinstance(max_active_slots, int)
        or isinstance(max_active_slots, bool)
        or max_active_slots < 0
    ):
        return _fail("MAX_ACTIVE_SLOTS_INVALID")

    seen_slot_ids: set[str] = set()
    normalized_slots: list[Mapping[str, Any]] = []
    for slot in worker_slots:
        error = _validate_slot(slot)
        if error:
            return _fail(error)
        slot_id = str(slot["slot_id"])
        if slot_id in seen_slot_ids:
            return _fail("WORKER_SLOT_ID_DUPLICATED", slot_id=slot_id)
        seen_slot_ids.add(slot_id)
        normalized_slots.append(slot)

    reconciled_catalog, retired_work_quantums = _reconcile_catalog_with_terminal_work(
        catalog,
        coordination_projection,
    )
    virtual_coordination = deepcopy(dict(coordination_projection))
    capsules: list[dict[str, Any]] = []
    slot_results: list[dict[str, Any]] = []
    active_count = 0

    for sequence, slot in enumerate(normalized_slots, start=1):
        if active_count >= max_active_slots:
            slot_results.append(
                {
                    "slot_id": slot["slot_id"],
                    "status": "RESOURCE_LIMITED",
                    "reason": "MAX_ACTIVE_SLOTS_REACHED",
                    "authority_effect": "NONE",
                    "control_plane_effect": "COORDINATION_ONLY",
                }
            )
            continue

        check_in = _slot_check_in(
            slot,
            hive_id=hive_id,
            cycle_id=cycle_id,
            sequence=sequence,
        )
        broker = offer_portfolio_work(
            catalog=reconciled_catalog,
            worker_check_in=check_in,
            current_main_ref=current_main_ref,
            coordination_projection=virtual_coordination,
            currentness_observation=currentness_observation,
        )

        result = {
            "slot_id": slot["slot_id"],
            "slot_kind": slot["slot_kind"],
            "broker_status": broker.get("status"),
            "reason": broker.get("reason"),
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }

        if broker.get("status") == "PORTFOLIO_DISPATCH_OFFER":
            capsule = _capsule(
                hive_id=hive_id,
                cycle_id=cycle_id,
                slot=slot,
                broker_result=broker,
                sequence=sequence,
            )
            capsules.append(capsule)
            active_count += 1
            result.update(
                {
                    "status": "CAPSULE_READY",
                    "work_id": capsule["work_id"],
                    "capsule_id": capsule["capsule_id"],
                    "collision_scopes": capsule["collision_scopes"],
                }
            )
            _virtualize_offer_occupation(
                virtual_coordination,
                broker_result=broker,
                slot_id=str(slot["slot_id"]),
                sequence=sequence,
            )
        else:
            rejected = broker.get("rejected_by_worker") or []
            collision_only = (
                broker.get("status") == "PARKED_NO_COMPATIBLE_WORK_FOR_THIS_WORKER"
                and bool(rejected)
                and all(
                    isinstance(row, Mapping)
                    and set(row.get("reason_codes") or []) == {"COLLISION_SCOPE"}
                    for row in rejected
                )
            )
            if collision_only:
                result.update(
                    {
                        "status": "WAITING_ON_OCCUPIED_WORK",
                        "reason": "ALL_CURRENT_COMPATIBLE_READY_WORK_OCCUPIED",
                        "occupied_work_ids": [
                            row.get("work_id")
                            for row in rejected
                            if isinstance(row, Mapping) and row.get("work_id")
                        ],
                    }
                )
            else:
                result["status"] = "NO_CAPSULE"

        slot_results.append(result)

    plan_basis = {
        "hive_id": hive_id,
        "cycle_id": cycle_id,
        "catalog_id": reconciled_catalog.get("catalog_id") if isinstance(reconciled_catalog, Mapping) else None,
        "current_main_ref": current_main_ref,
        "capsule_ids": [row["capsule_id"] for row in capsules],
        "slot_results": slot_results,
    }

    return _base(
        "PASS",
        hive_id=hive_id,
        cycle_id=cycle_id,
        plan_id=_stable("PB_LOCAL_HIVE_PLAN", plan_basis),
        catalog_id=reconciled_catalog.get("catalog_id") if isinstance(reconciled_catalog, Mapping) else None,
        current_main_ref=current_main_ref,
        worker_slot_count=len(normalized_slots),
        active_slot_limit=max_active_slots,
        capsule_count=len(capsules),
        capsules=capsules,
        slot_results=slot_results,
        virtual_collision_occupation_only=True,
        durable_work_intents_emitted=False,
        subprocesses_started=False,
        provider_calls_performed=False,
        assignment_created=False,
        claim_created=False,
        lease_created=False,
        authority_granted=False,
        completed_catalog_records_retired=len(retired_work_quantums),
        retired_work_quantums=retired_work_quantums,
        reselection_required=bool(retired_work_quantums),
        frontier_evaluation_required=bool(retired_work_quantums),
        replenishment_evaluation_required=bool(retired_work_quantums),
    )
