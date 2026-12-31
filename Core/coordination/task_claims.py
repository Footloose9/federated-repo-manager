"""TASK_CLAIMS — durable task claim / advance state machine.

Provenance: adapted from the Project Brain control plane checkout
``C:/Users/iamhu/OpenClaw/project-brain-control-plane`` (HEAD 82268637),
``src/core/task_claim_controller.py``.  Schema ``HF_TASK_CLAIM_STATE_V1``, the claim /
advance transitions, ``ATTACHED_TO_EXISTING`` / ``ALREADY_COMPLETE`` answers and refusal
reasons are kept; the prototype's CLI printing and ``SystemExit`` become
:class:`ClaimError` plus returned result dicts.

A TASK claim is not a lease and not execution authority: it records that a worker claimed
a task under a named lease reference and how the work advanced (CLAIMED → ACTIVE →
RESULT_READY → VALIDATING → INTEGRATING → COMPLETE, or CANCELLED / FAILED_CLOSED).
authority_effect: NONE — coordination only.
"""
from __future__ import annotations

import json
from copy import deepcopy

SCHEMA = "HF_TASK_CLAIM_STATE_V1"
ACTIVE_STATES = {"CLAIMED", "ACTIVE", "RESULT_READY", "VALIDATING", "INTEGRATING"}
REQUIRED = ("task_id", "task_type", "owner_role", "owner_instance_id", "lease_id",
            "authority_class", "baseline_exchange_head", "claimed_at_utc")
TRANSITIONS = {
    "CLAIMED": {"ACTIVE", "CANCELLED"},
    "ACTIVE": {"RESULT_READY", "FAILED_CLOSED", "CANCELLED"},
    "RESULT_READY": {"VALIDATING", "FAILED_CLOSED"},
    "VALIDATING": {"INTEGRATING", "FAILED_CLOSED"},
    "INTEGRATING": {"COMPLETE", "FAILED_CLOSED"},
}


class ClaimError(ValueError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def new_state(utc: str | None = None) -> dict:
    return {"schema": SCHEMA, "state_version": 0, "tasks": [],
            "updated_at_utc": utc or ""}


def validate_state(state) -> None:
    if not isinstance(state, dict):
        raise ClaimError("task state must be an object")
    if state.get("schema") != SCHEMA:
        raise ClaimError("task state schema mismatch")
    if not isinstance(state.get("state_version"), int):
        raise ClaimError("invalid state_version")
    if not isinstance(state.get("tasks"), list):
        raise ClaimError("tasks must be array")


def baseline(req: dict, state: dict, head: str | None) -> None:
    if req.get("expected_state_version") != state["state_version"]:
        raise ClaimError("state version mismatch")
    if head is not None and req.get("baseline_exchange_head") != head:
        raise ClaimError("exchange baseline mismatch")


def find(state: dict, task_id: str):
    return next((t for t in state["tasks"] if t.get("task_id") == task_id), None)


def _emit(status: str, state: dict, result: dict) -> dict:
    state["tasks"] = sorted(state["tasks"], key=lambda x: x.get("task_id", ""))
    return {"status": status, "state": state, "state_version": state["state_version"],
            "result": result}


def claim(state: dict, req: dict, head: str | None = None) -> dict:
    """CLAIM a task; an active claim attaches to the existing record, a complete one is
    answered ``ALREADY_COMPLETE`` (idempotent retry), anything else fails closed."""
    state = deepcopy(state)
    validate_state(state)
    baseline(req, state, head)
    task_id = req.get("task_id")
    if not isinstance(task_id, str) or not task_id:
        raise ClaimError("missing task_id")
    existing = find(state, task_id)
    if existing:
        if existing.get("state") in ACTIVE_STATES:
            return {"status": "ATTACHED_TO_EXISTING", "state": state,
                    "state_version": state["state_version"], "result": existing}
        if existing.get("state") == "COMPLETE":
            return {"status": "ALREADY_COMPLETE", "state": state,
                    "state_version": state["state_version"], "result": existing}
        raise ClaimError("task_id already exists in non-attachable state")
    for k in REQUIRED:
        if k not in req:
            raise ClaimError("missing " + k)
    task = {k: deepcopy(req[k]) for k in REQUIRED}
    task.update({"state": "CLAIMED", "result_ref": None, "completed_at_utc": None,
                 "release_ref": None})
    state["tasks"].append(task)
    state["state_version"] += 1
    state["updated_at_utc"] = req["claimed_at_utc"]
    return _emit("CLAIMED", state, task)


def advance(state: dict, req: dict, head: str | None = None) -> dict:
    state = deepcopy(state)
    validate_state(state)
    baseline(req, state, head)
    task = find(state, req.get("task_id"))
    if not task:
        raise ClaimError("task not found")
    if task.get("owner_instance_id") != req.get("owner_instance_id"):
        raise ClaimError("owner mismatch")
    target = req.get("target_state")
    if target not in TRANSITIONS.get(task.get("state"), set()):
        raise ClaimError("invalid task transition")
    task["state"] = target
    if target == "COMPLETE":
        if not req.get("result_ref") or not req.get("release_ref"):
            raise ClaimError("complete requires result_ref and release_ref")
        task["result_ref"] = req["result_ref"]
        task["release_ref"] = req["release_ref"]
        task["completed_at_utc"] = req.get("at_utc")
    elif req.get("result_ref"):
        task["result_ref"] = req["result_ref"]
    state["state_version"] += 1
    state["updated_at_utc"] = req.get("at_utc")
    return _emit(target, state, task)


def to_json(state: dict) -> str:
    return json.dumps(state, indent=1, sort_keys=True)
