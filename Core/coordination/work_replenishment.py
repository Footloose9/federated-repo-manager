# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/work_replenishment.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
"""Completion -> frontier -> Ready Work replenishment.

This module closes the control-loop gap between a completed Baton and worker
reselection. It consumes structured follow-on candidates carried by a durable
completion return, applies authority/dependency/frontier gates, prunes terminal
work from the previous catalog, and emits a fresh portfolio Ready Work catalog.

It never infers authority, creates claims/leases/assignments, or executes work.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any, Mapping, Sequence

from .knowledge_frontier import (
    FRONTIER_KINDS,
    frontier_object,
    scheduler_frontier_candidate,
)
from .ready_dispatch import build_ready_work_index

SCHEMA = "PB_COMPLETION_WORK_REPLENISHMENT_RESULT_V1"
INPUT_SCHEMA = "PB_COMPLETION_REPLENISHMENT_INPUT_V1"

CANDIDATE_KINDS = {
    "FRONTIER_WORK",
    "MAINTENANCE_WORK",
    "HUMAN_GATE",
}
AUTHORITY_STATES = {"ALLOW", "DENY", "REVIEW_REQUIRED", "UNKNOWN"}
DEPENDENCY_STATES = {"SATISFIED", "BLOCKED", "UNKNOWN"}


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


def _strings(value: Any, *, required: bool = False) -> list[str] | None:
    if value is None:
        return None if required else []
    if not isinstance(value, list):
        return None
    if any(not isinstance(x, str) or not x for x in value):
        return None
    values = sorted(set(value))
    if required and not values:
        return None
    return values


def _validate_return(ret: Mapping[str, Any]) -> dict[str, Any] | None:
    if not isinstance(ret, Mapping):
        return None
    if ret.get("schema") != "PB_WORK_BATON_RETURN_V1":
        return None
    if ret.get("return_status") not in {"COMPLETE", "SUPERSEDED", "BLOCKED"}:
        return None
    work_id = ret.get("work_id")
    if not isinstance(work_id, str) or not work_id:
        return None
    return dict(ret)


def _normalize_candidate(raw: Mapping[str, Any], *, source_work_id: str) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ValueError("FOLLOW_ON_CANDIDATE_NOT_OBJECT")
    cid = raw.get("candidate_id")
    kind = raw.get("candidate_kind")
    domain_id = raw.get("domain_id")
    statement = raw.get("statement")
    if not isinstance(cid, str) or not cid:
        raise ValueError("FOLLOW_ON_CANDIDATE_ID_INVALID")
    if kind not in CANDIDATE_KINDS:
        raise ValueError("FOLLOW_ON_CANDIDATE_KIND_INVALID")
    if not isinstance(domain_id, str) or not domain_id:
        raise ValueError("FOLLOW_ON_DOMAIN_INVALID")
    if not isinstance(statement, str) or not statement:
        raise ValueError("FOLLOW_ON_STATEMENT_INVALID")

    authority_state = raw.get("authority_state", "UNKNOWN")
    dependency_state = raw.get("dependency_state", "UNKNOWN")
    if authority_state not in AUTHORITY_STATES:
        raise ValueError("FOLLOW_ON_AUTHORITY_STATE_INVALID")
    if dependency_state not in DEPENDENCY_STATES:
        raise ValueError("FOLLOW_ON_DEPENDENCY_STATE_INVALID")

    provenance_refs = _strings(raw.get("provenance_refs"), required=True)
    context_refs = _strings(raw.get("context_refs"), required=True)
    completion = _strings(raw.get("completion_criteria"), required=True)
    capabilities = _strings(raw.get("capability_requirements"))
    collisions = _strings(raw.get("collision_scopes"))
    authority_refs = _strings(raw.get("authority_refs"))
    goal_refs = _strings(raw.get("goal_refs"))
    dependency_refs = _strings(raw.get("dependency_refs"))
    if None in (
        provenance_refs, context_refs, completion, capabilities, collisions,
        authority_refs, goal_refs, dependency_refs,
    ):
        raise ValueError("FOLLOW_ON_REFERENCE_LIST_INVALID")

    priority = raw.get("priority", 0)
    if isinstance(priority, bool) or not isinstance(priority, (int, float)):
        raise ValueError("FOLLOW_ON_PRIORITY_INVALID")

    out = {
        "candidate_id": cid,
        "candidate_kind": kind,
        "domain_id": domain_id,
        "statement": statement,
        "source_work_id": source_work_id,
        "authority_state": authority_state,
        "authority_refs": authority_refs,
        "dependency_state": dependency_state,
        "dependency_refs": dependency_refs,
        "goal_refs": goal_refs,
        "provenance_refs": provenance_refs,
        "context_refs": context_refs,
        "completion_criteria": completion,
        "capability_requirements": capabilities,
        "collision_scopes": collisions,
        "privacy_locality": raw.get("privacy_locality", "PROJECT_PRIVATE"),
        "temporary_role": raw.get("temporary_role"),
        "checkpoint_requirement": deepcopy(
            raw.get("checkpoint_requirement")
            or {"required": True, "kind": "DURABLE_CHECKPOINT_OR_NO_DELTA"}
        ),
        "evidence_requirement": deepcopy(raw.get("evidence_requirement")),
        "provider_runtime_constraints": deepcopy(
            raw.get("provider_runtime_constraints") or {"required_providers": []}
        ),
        "priority": priority,
    }

    if kind == "FRONTIER_WORK":
        frontier_kind = raw.get("frontier_kind")
        if frontier_kind not in FRONTIER_KINDS:
            raise ValueError("FOLLOW_ON_FRONTIER_KIND_INVALID")
        vv = raw.get("value_vector")
        if not isinstance(vv, Mapping):
            raise ValueError("FOLLOW_ON_VALUE_VECTOR_REQUIRED")
        epistemic_class = raw.get("epistemic_class", "MODEL_INFERENCE")
        out.update({
            "frontier_kind": frontier_kind,
            "value_vector": dict(vv),
            "epistemic_class": epistemic_class,
        })
    return out


def _candidate_to_work(candidate: Mapping[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    if candidate["candidate_kind"] == "HUMAN_GATE":
        return None, {
            "candidate_id": candidate["candidate_id"],
            "reason": "HUMAN_GATE_NOT_AUTOMATIC_WORK",
        }

    if candidate["authority_state"] != "ALLOW":
        return None, {
            "candidate_id": candidate["candidate_id"],
            "reason": "AUTHORITY_NOT_ALLOW",
            "authority_state": candidate["authority_state"],
        }
    if candidate["dependency_state"] != "SATISFIED":
        return None, {
            "candidate_id": candidate["candidate_id"],
            "reason": "DEPENDENCIES_NOT_SATISFIED",
            "dependency_state": candidate["dependency_state"],
        }

    selection_vector = {
        "dimensions": ["priority"],
        "values": [candidate["priority"]],
    }
    frontier_projection = None

    if candidate["candidate_kind"] == "FRONTIER_WORK":
        f = frontier_object(
            object_id="PB_FRONTIER:" + candidate["candidate_id"],
            subject_id="SUBJECT:PROJECT_BRAIN_CONSCIOUSNESS:001",
            domain_id=candidate["domain_id"],
            frontier_kind=candidate["frontier_kind"],
            statement=candidate["statement"],
            provenance=[
                {"source_type": "WORK_COMPLETION", "source_ref": ref}
                for ref in candidate["provenance_refs"]
            ],
            privacy_class=candidate["privacy_locality"],
            epistemic_class=candidate["epistemic_class"],
            value_vector=candidate["value_vector"],
            goal_refs=candidate["goal_refs"],
            dependency_refs=candidate["dependency_refs"],
        )
        if f.get("status") != "PASS":
            return None, {
                "candidate_id": candidate["candidate_id"],
                "reason": "FRONTIER_OBJECT_INVALID",
                "frontier_result": f,
            }
        sched = scheduler_frontier_candidate(
            f["object"],
            authority_decision="ALLOW",
            dependencies_ready=True,
            worker_compatible=True,
            collision_risk=0.0,
        )
        if sched.get("status") != "CANDIDATE":
            return None, {
                "candidate_id": candidate["candidate_id"],
                "reason": "FRONTIER_SCHEDULER_BLOCKED",
                "frontier_scheduler": sched,
            }
        frontier_projection = {
            "frontier_id": sched["frontier_id"],
            "value_band": sched["value_band"],
            "priority_tuple": list(sched["priority_tuple"]),
            "priority_dimensions": list(sched["priority_dimensions"]),
        }
        selection_vector = {
            "dimensions": list(sched["priority_dimensions"]),
            "values": list(sched["priority_tuple"]),
        }

    work_id = "PB_WORK:REPLENISHED:" + candidate["candidate_id"]
    record = {
        "work_id": work_id,
        "domain_id": candidate["domain_id"],
        "work_quantum": work_id,
        "readiness": "READY",
        "dependency_state": "SATISFIED",
        "authority_state": "ALLOW",
        "authority_refs": list(candidate["authority_refs"]),
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": list(candidate["capability_requirements"]),
        "context_refs": list(candidate["context_refs"]),
        "completion_criteria": list(candidate["completion_criteria"]),
        "checkpoint_requirement": deepcopy(candidate["checkpoint_requirement"]),
        "selection_vector": selection_vector,
        "collision_scope": list(candidate["collision_scopes"]),
        "temporary_role": candidate["temporary_role"],
        "evidence_requirement": deepcopy(candidate["evidence_requirement"]),
        "privacy_locality": candidate["privacy_locality"],
        "provider_runtime_constraints": deepcopy(candidate["provider_runtime_constraints"]),
        "provenance_refs": list(candidate["provenance_refs"]),
        "source_completion_work_id": candidate["source_work_id"],
        "frontier_projection": frontier_projection,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    return record, {
        "candidate_id": candidate["candidate_id"],
        "reason": "READY_WORK_GENERATED",
        "work_id": work_id,
    }



def _frontier_evaluation_work(
    *,
    baton_return: Mapping[str, Any],
    source_record: Mapping[str, Any] | None,
    authority_state: str,
    authority_refs: list[str],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Create one bounded evaluator quantum when completion was not frontier-evaluated."""
    if authority_state != "ALLOW":
        return None, {
            "candidate_id": "FRONTIER_EVALUATION:" + baton_return["work_id"],
            "reason": "FRONTIER_EVALUATION_AUTHORITY_NOT_ALLOW",
            "authority_state": authority_state,
        }

    domain_id = None if source_record is None else source_record.get("domain_id")
    if not isinstance(domain_id, str) or not domain_id:
        return None, {
            "candidate_id": "FRONTIER_EVALUATION:" + baton_return["work_id"],
            "reason": "FRONTIER_EVALUATION_SOURCE_DOMAIN_UNRESOLVED",
        }

    source_refs = sorted(set(
        [baton_return["work_id"]]
        + list(baton_return.get("artifact_refs") or [])
        + list(baton_return.get("evidence_refs") or [])
    ))
    context_refs = sorted(set(
        source_refs + list((source_record or {}).get("context_refs") or [])
    ))
    basis = {
        "source_work_id": baton_return["work_id"],
        "output_work_state_version": baton_return.get("output_work_state_version"),
        "artifact_refs": list(baton_return.get("artifact_refs") or []),
        "evidence_refs": list(baton_return.get("evidence_refs") or []),
    }
    work_id = _stable("PB_WORK:FRONTIER_EVALUATE", basis)
    return {
        "work_id": work_id,
        "domain_id": domain_id,
        "work_quantum": work_id,
        "readiness": "READY",
        "dependency_state": "SATISFIED",
        "authority_state": "ALLOW",
        "authority_refs": list(authority_refs),
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": [],
        "context_refs": context_refs,
        "completion_criteria": [
            "CLASSIFY_COMPLETION_MATERIAL_DELTA",
            "EMIT_STRUCTURED_FOLLOW_ON_CANDIDATES_OR_EXPLICIT_NO_FOLLOW_ON_DELTA",
            "PRESERVE_AUTHORITY_DEPENDENCY_AND_PROVENANCE_BOUNDARIES",
            "DO_NOT_INVENT_UNBOUNDED_OR_UNRELATED_WORK",
        ],
        "checkpoint_requirement": {
            "required": True,
            "kind": "DURABLE_FRONTIER_EVALUATION_RETURN",
        },
        "selection_vector": {
            "dimensions": ["priority"],
            "values": [95],
        },
        "collision_scope": [
            _stable("PB_COLLISION:FRONTIER_EVALUATION", {"source_work_id": baton_return["work_id"]})
        ],
        "temporary_role": "FRONTIER_EVALUATOR",
        "service_function": "FRONTIER_EVALUATION",
        "evidence_requirement": None,
        "privacy_locality": (source_record or {}).get("privacy_locality", "PROJECT_PRIVATE"),
        "provider_runtime_constraints": deepcopy(
            (source_record or {}).get("provider_runtime_constraints")
            or {"required_providers": []}
        ),
        "provenance_refs": source_refs,
        "source_completion_work_id": baton_return["work_id"],
        "frontier_evaluation_of_completion": True,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }, {
        "candidate_id": "FRONTIER_EVALUATION:" + baton_return["work_id"],
        "reason": "FRONTIER_EVALUATION_WORK_GENERATED",
        "work_id": work_id,
    }

def replenish_after_completion(
    request: Mapping[str, Any],
    *,
    current_catalog: Mapping[str, Any],
    current_main_ref: str,
    terminal_work_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Regenerate portfolio work after one terminal work return.

    The caller must supply structured follow-on candidates. This processor does
    not mine arbitrary prose or invent new goals.
    """
    if not isinstance(request, Mapping) or request.get("schema") != INPUT_SCHEMA:
        return _fail("REPLENISHMENT_INPUT_SCHEMA_MISMATCH")
    if not isinstance(current_main_ref, str) or not current_main_ref:
        return _fail("CURRENT_MAIN_REF_REQUIRED")
    if not isinstance(current_catalog, Mapping):
        return _fail("CURRENT_CATALOG_NOT_OBJECT")
    if current_catalog.get("schema") != "PB_PORTFOLIO_READY_WORK_CATALOG_V1":
        return _fail("CURRENT_CATALOG_SCHEMA_MISMATCH")

    baton_return = _validate_return(request.get("baton_return"))
    if baton_return is None:
        return _fail("TERMINAL_BATON_RETURN_REQUIRED")

    observed = request.get("observed_main_ref")
    if observed != current_main_ref:
        return _base(
            "REVALIDATE",
            reason="COMPLETION_MAIN_DRIFT",
            observed_main_ref=observed,
            current_main_ref=current_main_ref,
            park_permitted=False,
        )

    raw_candidates = request.get("follow_on_candidates")
    if not isinstance(raw_candidates, list):
        return _fail("FOLLOW_ON_CANDIDATES_NOT_ARRAY")

    frontier_evaluation_complete = request.get("frontier_evaluation_complete", False)
    if not isinstance(frontier_evaluation_complete, bool):
        return _fail("FRONTIER_EVALUATION_COMPLETE_INVALID")
    frontier_eval_authority_state = request.get(
        "frontier_evaluation_authority_state", "UNKNOWN"
    )
    if frontier_eval_authority_state not in AUTHORITY_STATES:
        return _fail("FRONTIER_EVALUATION_AUTHORITY_STATE_INVALID")
    frontier_eval_authority_refs = _strings(
        request.get("frontier_evaluation_authority_refs")
    )
    if frontier_eval_authority_refs is None:
        return _fail("FRONTIER_EVALUATION_AUTHORITY_REFS_INVALID")

    try:
        candidates = [
            _normalize_candidate(row, source_work_id=baton_return["work_id"])
            for row in raw_candidates
        ]
    except ValueError as exc:
        return _fail(str(exc))

    ids = [c["candidate_id"] for c in candidates]
    if len(ids) != len(set(ids)):
        return _fail("FOLLOW_ON_CANDIDATE_ID_DUPLICATE")

    terminal = set(terminal_work_ids)
    terminal.add(baton_return["work_id"])
    old_records = current_catalog.get("work_records")
    if not isinstance(old_records, list):
        return _fail("CURRENT_CATALOG_WORK_RECORDS_INVALID")

    def _record_identity_refs(row: Mapping[str, Any]) -> set[str]:
        refs: set[str] = set()
        for value in (row.get("work_id"), row.get("work_quantum")):
            if isinstance(value, str) and value:
                refs.add(value)
        for value in row.get("context_refs") or []:
            if isinstance(value, str) and value:
                refs.add(value)
        return refs

    source_record = next(
        (
            deepcopy(row)
            for row in old_records
            if isinstance(row, Mapping)
            and baton_return["work_id"] in _record_identity_refs(row)
        ),
        None,
    )
    retained = [
        deepcopy(row)
        for row in old_records
        if isinstance(row, Mapping)
        and not (_record_identity_refs(row) & terminal)
    ]
    if any(not isinstance(row, Mapping) for row in old_records):
        return _fail("CURRENT_CATALOG_WORK_RECORD_NOT_OBJECT")

    generated, candidate_dispositions = [], []
    for candidate in candidates:
        work, disposition = _candidate_to_work(candidate)
        candidate_dispositions.append(disposition)
        if work is not None:
            generated.append(work)

    frontier_evaluation_required = not frontier_evaluation_complete and not candidates
    frontier_evaluation_blocked = False
    if frontier_evaluation_required:
        eval_work, eval_disposition = _frontier_evaluation_work(
            baton_return=baton_return,
            source_record=source_record,
            authority_state=frontier_eval_authority_state,
            authority_refs=frontier_eval_authority_refs,
        )
        candidate_dispositions.append(eval_disposition)
        if eval_work is not None:
            generated.append(eval_work)
        else:
            frontier_evaluation_blocked = True

    by_id: dict[str, dict[str, Any]] = {}
    for row in retained + generated:
        wid = row.get("work_id")
        if not isinstance(wid, str) or not wid:
            return _fail("REPLENISHED_WORK_ID_INVALID")
        if wid in by_id and _canonical(by_id[wid]) != _canonical(row):
            return _fail("REPLENISHED_WORK_ID_COLLISION", work_id=wid)
        by_id[wid] = row

    records = [by_id[k] for k in sorted(by_id)]
    source_state = _stable("PB_PORTFOLIO_READY_WORK_SOURCE_STATE", {
        "current_main_ref": current_main_ref,
        "source_completion_work_id": baton_return["work_id"],
        "terminal_work_ids": sorted(terminal),
        "work_ids": sorted(by_id),
        "candidate_dispositions": candidate_dispositions,
    })
    ready_index = build_ready_work_index(records, source_state_ref=source_state)
    if ready_index.get("status") != "PASS":
        return _fail("REPLENISHED_READY_INDEX_FAILED", ready_index=ready_index)

    catalog_id = _stable("PB_PORTFOLIO_READY_WORK_CATALOG", {
        "current_main_ref": current_main_ref,
        "source_state_ref": source_state,
        "work_ids": [r["work_id"] for r in records],
    })
    catalog = {
        "schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
        "catalog_id": catalog_id,
        "status": "ACTIVE_CURRENT_PROJECTION",
        "observed_main_ref": current_main_ref,
        "root_portfolio_ref": current_catalog.get("root_portfolio_ref"),
        "source_state_ref": source_state,
        "source_projects": deepcopy(current_catalog.get("source_projects") or []),
        "work_records": records,
        "generated_from_completion": baton_return["work_id"],
        "terminal_work_ids_applied": sorted(terminal),
        "candidate_dispositions": candidate_dispositions,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }

    return _base(
        "REFRESHED",
        source_completion_work_id=baton_return["work_id"],
        candidate_count=len(candidates),
        generated_ready_work_count=len(generated),
        retained_work_count=len(retained),
        ready_entry_count=len(ready_index["entries"]),
        excluded_count=len(ready_index["excluded"]),
        candidate_dispositions=candidate_dispositions,
        refreshed_catalog=catalog,
        ready_index=ready_index,
        frontier_evaluation_complete=frontier_evaluation_complete,
        frontier_evaluation_required=frontier_evaluation_required,
        frontier_evaluation_blocked=frontier_evaluation_blocked,
        reselection_required=not frontier_evaluation_blocked,
        next_boundary=(
            "FRONTIER_EVALUATION_AUTHORITY_RESOLUTION"
            if frontier_evaluation_blocked
            else "BEFORE_WORK_SELECTION"
        ),
        park_permitted=False if frontier_evaluation_blocked else None,
        park_permitted_only_after_refreshed_dispatch_exhaustion=(
            not frontier_evaluation_blocked
        ),
        assignment_created=False,
        claim_created=False,
        lease_created=False,
        authority_granted=False,
    )
