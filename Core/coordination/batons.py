"""BATONS — Fabrica Ultima baton ledger + checkpoint / release / resume continuity (S3).

Provenance: adapted from the Project Brain control plane (HEAD 82268637)
``src/core/baton_continuity.py`` and the ``PB_WORK_BATON_V1`` baton shape / ``PB_BATON_*``
schemas of ``src/core/baton_decomposition.py``.  The prototype binds batons to its brain
store TASK/LEASE rows and the worker check-in contract; Fabrica Ultima keeps the same
schemas and transition semantics on one JSON ledger ``engine_state/baton_state.json``
(schema ``fabrica.baton_state.v1``; lock ``baton_state.lock``):

  * a baton is the durable work unit of an increment — work_id, objective, collision_scopes,
    required_capabilities, authority_prerequisites, bounded_context_refs,
    completion_criteria, evidence_requirement, checkpoint_requirement; it always carries
    offer_grants_authority False, authority_effect NONE, control_plane_effect COORDINATION_ONLY;
  * stages: OPEN → ACTIVE → (CHECKPOINT*) → RELEASED_FOR_HANDOFF → ACTIVE (resumed by a
    distinct replacement worker) → COMPLETE | CANCELLED;
  * ``decompose()`` runs the ported ``plan_baton_decomposition`` over the stored parent
    baton and records its child batons (FORK_CANDIDATE) plus the join barrier;
    ``join()`` runs the ported ``evaluate_baton_join`` over child returns (or builds the
    returns from the ledger's COMPLETE children with ``join_from_ledger``).

This module creates no lease (scope claims stay in ``scope_leases``) and no authority.
authority_effect: NONE; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

from . import coordinator_leases as cl
from . import driver_leases as dl
from .baton_decomposition import (
    BATON_SCHEMA, JOIN_SCHEMA, evaluate_baton_join, plan_baton_decomposition)

ENGINE = "BATONS_R001"
STATE_SCHEMA = "fabrica.baton_state.v1"
STATE_NAME = "baton_state.json"
LOCK_NAME = "baton_state.lock"
CONTINUITY_SCHEMA = "PB_BATON_CONTINUITY_TRANSITION_V1"
PLAN_SCHEMA = "PB_BATON_DECOMPOSITION_PLAN_V1"


def _state_dir(es_or_repo) -> Path:
    return dl._state_dir(es_or_repo)


def _now() -> str:
    return cl.now_utc()


def _fail(reason: str, **extra) -> dict:
    return {"schema": CONTINUITY_SCHEMA, "status": "FAIL_CLOSED", "reason": reason, **extra,
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}


def new_state(utc: str | None = None) -> dict:
    return {"schema": STATE_SCHEMA, "state_version": 0, "batons": [], "plans": {},
            "updated_at_utc": utc or _now()}


def validate_state(state) -> None:
    if not isinstance(state, dict) or state.get("schema") != STATE_SCHEMA:
        raise cl.LeaseError("baton state schema mismatch")
    if not isinstance(state.get("state_version"), int) or not isinstance(state.get("batons"), list):
        raise cl.LeaseError("baton state invalid")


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


def _find(state: dict, baton_id: str) -> dict | None:
    return next((b for b in state["batons"] if b.get("baton_id") == baton_id), None)


def _owned(es_or_repo, fn):
    """Run ``fn(state)`` under the baton-ledger lock; save only when it returns a new state."""
    es = _state_dir(es_or_repo)
    try:
        with dl._LedgerLock(es, name=LOCK_NAME):
            state = load_state(es)
            result, new_state_ = fn(state)
            if new_state_ is not None:
                save_state(es, new_state_)
            return result
    except cl.LeaseError as exc:
        return _fail(exc.reason)


# ---------------------------------------------------------------------------- baton shape

def make_baton(*, work_id: str, objective: str, collision_scopes, required_capabilities=(),
               authority_prerequisites=(), bounded_context_refs=(), completion_criteria=(),
               source_refs=(), evidence_requirement=None, checkpoint_requirement=None,
               temporary_role_expectation=None, baton_id: str | None = None) -> dict:
    """Build one PB_WORK_BATON_V1 dict (never grants authority)."""
    bid = baton_id or cl.stable_id("PB_WORK_BATON", {"work_id": work_id, "objective": objective})
    return {
        "schema": BATON_SCHEMA,
        "baton_id": bid,
        "work_id": str(work_id),
        "work_state_version": 1,
        "current_stage": "OPEN",
        "objective": str(objective),
        "source_refs": sorted(set(str(x) for x in source_refs)),
        "dependency_refs": [],
        "collision_scopes": sorted(set(str(x) for x in collision_scopes)),
        "occupation_state": "FREE",
        "required_capabilities": sorted(set(str(x) for x in required_capabilities)),
        "authority_prerequisites": sorted(set(str(x) for x in authority_prerequisites)),
        "bounded_context_refs": sorted(set(str(x) for x in bounded_context_refs)),
        "completion_criteria": sorted(set(str(x) for x in completion_criteria)),
        "evidence_requirement": deepcopy(evidence_requirement or {"level": "LEVEL_1_LOCAL_DETERMINISTIC"}),
        "checkpoint_requirement": deepcopy(checkpoint_requirement or {"required": True}),
        "prior_baton_refs": [],
        "revalidation_triggers": [],
        "fork_join": None,
        "temporary_role_expectation": temporary_role_expectation,
        "holder": None,
        "checkpoints": [],
        "last_checkpoint_ref": None,
        "continuity": {"resume_count": 0, "handoff_count": 0},
        "offer_grants_authority": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def open_baton(es_or_repo, **kwargs) -> dict:
    """Record a new baton in stage OPEN.  Returns BATON_OPEN or FAIL_CLOSED."""
    baton = make_baton(**kwargs)

    def _op(state):
        if _find(state, baton["baton_id"]) is not None:
            return _fail("BATON_ALREADY_EXISTS", baton_id=baton["baton_id"]), None
        state["batons"].append(baton)
        state["state_version"] += 1
        state["updated_at_utc"] = _now()
        return {"schema": CONTINUITY_SCHEMA, "status": "BATON_OPEN", "baton": baton,
                "state_version": state["state_version"],
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}, state

    return _owned(es_or_repo, _op)


def activate(es_or_repo, baton_id: str, *, worker: str) -> dict:
    """OPEN → ACTIVE, held by ``worker``."""
    def _op(state):
        baton = _find(state, baton_id)
        if baton is None:
            return _fail("BATON_NOT_FOUND", baton_id=baton_id), None
        if not worker:
            return _fail("WORKER_REQUIRED"), None
        if baton.get("current_stage") not in ("OPEN", "FORK_CANDIDATE"):
            return _fail("BATON_NOT_OPEN", baton_id=baton_id,
                         stage=baton.get("current_stage")), None
        baton["current_stage"] = "ACTIVE"
        baton["holder"] = str(worker)
        baton["occupation_state"] = "OCCUPIED_BY_WORKER"
        baton["work_state_version"] = int(baton.get("work_state_version") or 0) + 1
        state["state_version"] += 1
        state["updated_at_utc"] = _now()
        return {"schema": CONTINUITY_SCHEMA, "status": "BATON_ACTIVE", "baton_id": baton_id,
                "worker": str(worker), "stage": "ACTIVE", "state_version": state["state_version"],
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}, state

    return _owned(es_or_repo, _op)


def checkpoint(es_or_repo, baton_id: str, *, worker: str, checkpoint_data: dict,
               note: str = "") -> dict:
    """ACTIVE (own worker only): append a checkpoint; the baton stays ACTIVE."""
    def _op(state):
        baton = _find(state, baton_id)
        if baton is None:
            return _fail("BATON_NOT_FOUND", baton_id=baton_id), None
        if baton.get("current_stage") != "ACTIVE":
            return _fail("BATON_NOT_ACTIVE", baton_id=baton_id, stage=baton.get("current_stage")), None
        if baton.get("holder") != str(worker):
            return _fail("LEASE_WORKER_MISMATCH", baton_id=baton_id), None
        seq = len(baton.get("checkpoints") or []) + 1
        at = _now()
        ref = cl.stable_id("PB_BATON_CHECKPOINT", {"baton_id": baton_id, "seq": seq,
                                                   "checkpoint": checkpoint_data})
        baton.setdefault("checkpoints", []).append({
            "checkpoint_ref": ref, "seq": seq, "worker": str(worker),
            "checkpoint": deepcopy(checkpoint_data), "note": str(note or "")[:400], "at_utc": at})
        baton["last_checkpoint_ref"] = ref
        state["state_version"] += 1
        state["updated_at_utc"] = at
        return {"schema": CONTINUITY_SCHEMA, "status": "CHECKPOINTED", "baton_id": baton_id,
                "checkpoint_ref": ref, "checkpoints": seq, "state_version": state["state_version"],
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}, state

    return _owned(es_or_repo, _op)


def release_for_handoff(es_or_repo, baton_id: str, *, worker: str,
                        checkpoint_ref: str | None = None, note: str = "") -> dict:
    """ACTIVE (own worker only) → RELEASED_FOR_HANDOFF, pinned to a checkpoint."""
    def _op(state):
        baton = _find(state, baton_id)
        if baton is None:
            return _fail("BATON_NOT_FOUND", baton_id=baton_id), None
        if baton.get("current_stage") != "ACTIVE":
            return _fail("BATON_NOT_ACTIVE", baton_id=baton_id, stage=baton.get("current_stage")), None
        if baton.get("holder") != str(worker):
            return _fail("LEASE_WORKER_MISMATCH", baton_id=baton_id), None
        ref = checkpoint_ref or baton.get("last_checkpoint_ref")
        if not ref:
            return _fail("HANDOFF_IDENTITY_INCOMPLETE",
                         detail="checkpoint_ref is required (checkpoint the baton first)"), None
        at = _now()
        release_ref = cl.stable_id("PB_WORK_RELEASE", {"baton_id": baton_id,
                                                       "checkpoint_ref": ref,
                                                       "worker": str(worker), "at_utc": at})
        baton["current_stage"] = "RELEASED_FOR_HANDOFF"
        baton["occupation_state"] = "FREE"
        baton["released_at_utc"] = at
        baton["released_by"] = str(worker)
        baton["release_ref"] = release_ref
        baton["release_checkpoint_ref"] = ref
        baton["release_note"] = str(note or "")[:400]
        cont = baton.setdefault("continuity", {"resume_count": 0, "handoff_count": 0})
        cont["handoff_count"] = int(cont.get("handoff_count") or 0) + 1
        state["state_version"] += 1
        state["updated_at_utc"] = at
        return {"schema": CONTINUITY_SCHEMA, "status": "BATON_RELEASED", "baton_id": baton_id,
                "release_ref": release_ref, "checkpoint_ref": ref,
                "state_version": state["state_version"],
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}, state

    return _owned(es_or_repo, _op)


def resume(es_or_repo, baton_id: str, *, worker: str, note: str = "") -> dict:
    """RELEASED_FOR_HANDOFF → ACTIVE by a DISTINCT replacement worker (prototype rule)."""
    def _op(state):
        baton = _find(state, baton_id)
        if baton is None:
            return _fail("BATON_NOT_FOUND", baton_id=baton_id), None
        if baton.get("current_stage") != "RELEASED_FOR_HANDOFF":
            return _fail("BATON_NOT_RELEASED", baton_id=baton_id, stage=baton.get("current_stage")), None
        if not worker:
            return _fail("WORKER_REQUIRED"), None
        if str(worker) == str(baton.get("released_by")):
            return _fail("REPLACEMENT_WORKER_MUST_BE_DISTINCT", baton_id=baton_id), None
        prior = baton.get("holder")
        at = _now()
        baton["current_stage"] = "ACTIVE"
        baton["holder"] = str(worker)
        baton["occupation_state"] = "OCCUPIED_BY_WORKER"
        baton["work_state_version"] = int(baton.get("work_state_version") or 0) + 1
        baton["resumed_at_utc"] = at
        cont = baton.setdefault("continuity", {"resume_count": 0, "handoff_count": 0})
        cont["resume_count"] = int(cont.get("resume_count") or 0) + 1
        cont["predecessor_worker"] = prior
        cont["checkpoint_ref"] = baton.get("last_checkpoint_ref")
        cont.setdefault("resume_notes", []).append(str(note or "")[:400])
        state["state_version"] += 1
        state["updated_at_utc"] = at
        return {"schema": CONTINUITY_SCHEMA, "status": "BATON_RESUMED", "baton_id": baton_id,
                "worker": str(worker), "predecessor_worker": prior,
                "checkpoint_ref": baton.get("last_checkpoint_ref"),
                "resume_count": cont["resume_count"], "state_version": state["state_version"],
                "specialist_activation": False, "execution_authority": False,
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}, state

    return _owned(es_or_repo, _op)


def complete(es_or_repo, baton_id: str, *, worker: str, result_ref: str,
             return_record: dict | None = None) -> dict:
    """ACTIVE (own worker only) → COMPLETE with a result reference (optional return record)."""
    def _op(state):
        baton = _find(state, baton_id)
        if baton is None:
            return _fail("BATON_NOT_FOUND", baton_id=baton_id), None
        if baton.get("current_stage") != "ACTIVE":
            return _fail("BATON_NOT_ACTIVE", baton_id=baton_id, stage=baton.get("current_stage")), None
        if baton.get("holder") != str(worker):
            return _fail("LEASE_WORKER_MISMATCH", baton_id=baton_id), None
        if not isinstance(result_ref, str) or not result_ref:
            return _fail("RESULT_REF_REQUIRED", baton_id=baton_id), None
        at = _now()
        baton["current_stage"] = "COMPLETE"
        baton["occupation_state"] = "RELEASED"
        baton["result_ref"] = result_ref
        baton["completed_at_utc"] = at
        if return_record is not None:
            baton.setdefault("returns", []).append(deepcopy(return_record))
        state["state_version"] += 1
        state["updated_at_utc"] = at
        return {"schema": CONTINUITY_SCHEMA, "status": "BATON_COMPLETE", "baton_id": baton_id,
                "result_ref": result_ref, "state_version": state["state_version"],
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}, state

    return _owned(es_or_repo, _op)


def cancel(es_or_repo, baton_id: str, *, worker: str | None = None, reason: str = "") -> dict:
    """OPEN or ACTIVE → CANCELLED (ACTIVE requires its holder)."""
    def _op(state):
        baton = _find(state, baton_id)
        if baton is None:
            return _fail("BATON_NOT_FOUND", baton_id=baton_id), None
        if baton.get("current_stage") not in ("OPEN", "ACTIVE"):
            return _fail("BATON_NOT_CANCELLABLE", baton_id=baton_id,
                         stage=baton.get("current_stage")), None
        if baton.get("current_stage") == "ACTIVE" and baton.get("holder") != str(worker or ""):
            return _fail("LEASE_WORKER_MISMATCH", baton_id=baton_id), None
        baton["current_stage"] = "CANCELLED"
        baton["cancel_reason"] = str(reason or "")[:400]
        baton["occupation_state"] = "RELEASED"
        state["state_version"] += 1
        state["updated_at_utc"] = _now()
        return {"schema": CONTINUITY_SCHEMA, "status": "BATON_CANCELLED", "baton_id": baton_id,
                "state_version": state["state_version"],
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}, state

    return _owned(es_or_repo, _op)


# ---------------------------------------------------------------------------- fork / join

def decompose(es_or_repo, parent_id: str, child_specs, join_condition=None) -> dict:
    """Run the ported decomposition plan over the stored parent baton and record the fork."""
    from .baton_decomposition import plan_baton_decomposition as _plan

    def _op(state):
        parent = _find(state, parent_id)
        if parent is None:
            return _fail("PARENT_BATON_NOT_FOUND", baton_id=parent_id), None
        plan = _plan(parent, child_specs, join_condition=join_condition)
        if plan.get("status") != "DECOMPOSITION_CANDIDATE":
            return plan, None
        added = []
        for child in plan["child_batons"]:
            child = deepcopy(child)
            child.setdefault("holder", None)
            child.setdefault("checkpoints", [])
            child.setdefault("last_checkpoint_ref", None)
            child.setdefault("continuity", {"resume_count": 0, "handoff_count": 0})
            if _find(state, child["baton_id"]) is None:
                state["batons"].append(child)
                added.append(child["baton_id"])
        state.setdefault("plans", {})[parent_id] = {
            "decomposition_id": plan["decomposition_id"],
            "join_barrier": plan["join_barrier"],
            "child_baton_ids": [c["baton_id"] for c in plan["child_batons"]],
            "child_keys": {c["baton_id"]: (c.get("fork_join") or {}).get("child_key")
                           for c in plan["child_batons"]},
            "at_utc": _now(),
        }
        parent["fork_join"] = {"role": "PARENT", "decomposition_id": plan["decomposition_id"],
                               "join_id": plan["join_barrier"]["join_id"]}
        parent["occupation_state"] = "OCCUPIED_BY_PARENT"
        state["state_version"] += 1
        state["updated_at_utc"] = _now()
        recorded = dict(plan)
        recorded["recorded"] = True
        recorded["added_child_baton_ids"] = added
        recorded["state_version"] = state["state_version"]
        return recorded, state

    return _owned(es_or_repo, _op)


def child_returns(es_or_repo, parent_id: str) -> list:
    """Build evaluate_baton_join returns from the ledger's COMPLETE children of ``parent_id``."""
    es = _state_dir(es_or_repo)
    state = load_state(es)
    plan = (state.get("plans") or {}).get(parent_id)
    if not plan:
        return []
    barrier = plan.get("join_barrier") or {}
    out = []
    for bid in plan.get("child_baton_ids") or []:
        baton = _find(state, bid)
        if not baton or baton.get("current_stage") != "COMPLETE":
            continue
        out.append({
            "baton_id": bid, "join_id": barrier.get("join_id"),
            "return_state": {
                "status": "COMPLETE",
                "artifact_refs": [baton.get("result_ref")] if baton.get("result_ref") else [],
                "evidence_refs": [],
                "last_safe_checkpoint_ref": baton.get("last_checkpoint_ref"),
            },
        })
    return out


def join(es_or_repo, parent_id: str, returns=None) -> dict:
    """Evaluate the recorded join barrier (returns from the ledger unless supplied)."""
    es = _state_dir(es_or_repo)
    state = load_state(es)
    plan = (state.get("plans") or {}).get(parent_id)
    if not plan:
        return _fail("NO_DECOMPOSITION_PLAN", baton_id=parent_id)
    if returns is None:
        returns = child_returns(es, parent_id)
    barrier = plan.get("join_barrier") or {}
    out = evaluate_baton_join(barrier, returns)
    if out.get("status") == "JOIN_READY":
        def _op(st):
            pl = (st.get("plans") or {}).get(parent_id)
            if pl is None:
                return _fail("NO_DECOMPOSITION_PLAN", baton_id=parent_id), None
            pl["join_condition_verified"] = True
            pl["join_ready_at_utc"] = _now()
            st["state_version"] += 1
            st["updated_at_utc"] = _now()
            out["recorded"] = True
            out["state_version"] = st["state_version"]
            return out, st
        return _owned(es, _op)
    return out


# ---------------------------------------------------------------------------- read views

def status(es_or_repo) -> dict:
    es = _state_dir(es_or_repo)
    path = es / STATE_NAME
    state = load_state(es)
    stages = {}
    for b in state["batons"]:
        st = b.get("current_stage") or "OPEN"
        stages[st] = stages.get(st, 0) + 1
    return {
        "engine": ENGINE, "schema": STATE_SCHEMA, "ledger": str(path.name),
        "present": path.is_file(), "state_version": state.get("state_version"),
        "updated_at_utc": state.get("updated_at_utc"), "counts": stages,
        "batons": [{"baton_id": b.get("baton_id"), "work_id": b.get("work_id"),
                    "objective": b.get("objective"), "current_stage": b.get("current_stage"),
                    "holder": b.get("holder"), "checkpoints": len(b.get("checkpoints") or []),
                    "parent": (b.get("fork_join") or {}).get("parent_baton_id"),
                    "result_ref": b.get("result_ref")}
                   for b in state["batons"]],
        "plans": {k: {"decomposition_id": v.get("decomposition_id"),
                      "join_condition_verified": bool(v.get("join_condition_verified"))}
                  for k, v in (state.get("plans") or {}).items()},
        "authority_effect": "NONE",
    }


def get(es_or_repo, baton_id: str) -> dict:
    state = load_state(_state_dir(es_or_repo))
    baton = _find(state, baton_id)
    return deepcopy(baton) if baton else _fail("BATON_NOT_FOUND", baton_id=baton_id)
