"""WORKER_RETURNS — typed worker return flow for Fabrica Ultima (S4).

Provenance: adapted from the Project Brain control plane (HEAD 82268637)
``src/core/worker_return.py`` (``PB_TYPED_WORKER_RETURN_RESULT_V1``).  The prototype's
custody checks run over TASK/LEASE store objects, a runtime epoch manifest and a frontier
authority grant; Fabrica Ultima's work unit is the baton (``batons.py``) and its worker
identity check is the presence ledger (``workers.py``).  ``record_worker_return``:

  1. the worker's presence must evaluate ACTIVE at return time (``workers.evaluate``) —
     ABSENT / STALE / STALE_RECOVERY_CANDIDATE refuse with ``WORKER_PRESENCE_NOT_ACTIVE``;
  2. the baton must exist, be ACTIVE and held by this worker;
  3. ``result_ref`` and a non-empty ``evidence_refs`` list are required
     (``EVIDENCE_REQUIRED``);
  4. an optional ``custody_view`` runs the ported exact custody evaluator
     (``worker_return_custody.evaluate_exact_worker_return_custody`` over a supplied
     frontier/TASK/LEASE view) and must answer ``PASS_CUSTODY_ONLY``;
  5. ``dry_run`` returns the validated return payload without mutation;
  6. otherwise the baton is completed with the typed return record attached
     (``RETURN_RECORDED``, mutation_performed True).

No authority is granted (authority_effect NONE, control_plane_effect COORDINATION_ONLY).
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from . import batons as bm
from . import coordinator_leases as cl
from . import worker_return_custody as wrc
from . import workers as wk

ENGINE = "WORKER_RETURNS_R001"
RETURN_SCHEMA = "PB_TYPED_WORKER_RETURN_V1"
RESULT_SCHEMA = "PB_TYPED_WORKER_RETURN_RESULT_V1"


def _fail(reason: str, **extra) -> dict:
    return {"schema": RESULT_SCHEMA, "status": "FAIL_CLOSED", "reason": reason, **extra,
            "mutation_performed": False, "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY"}


def record_worker_return(es_or_repo, *, baton_id: str, worker: str, result_ref: str,
                         evidence_refs, artifacts=None, summary: str = "",
                         now_utc: str | None = None, dry_run: bool = False,
                         custody_view: Mapping[str, Any] | None = None) -> dict:
    """Validate and record a typed worker return against a baton (no authority granted)."""
    now = now_utc or cl.now_utc()
    if not isinstance(baton_id, str) or not baton_id:
        return _fail("BATON_ID_REQUIRED")
    if not isinstance(worker, str) or not worker:
        return _fail("WORKER_ID_REQUIRED")
    presence = wk.evaluate(es_or_repo, worker_id=worker, now_utc=now)
    if presence.get("status") != "ACTIVE":
        return _fail("WORKER_PRESENCE_NOT_ACTIVE", worker_id=worker,
                     presence_status=presence.get("status"))
    baton = bm.get(es_or_repo, baton_id)
    if baton.get("status") == "FAIL_CLOSED":
        return _fail("BATON_NOT_FOUND", baton_id=baton_id)
    stage = baton.get("current_stage")
    if stage == "COMPLETE":
        return _fail("BATON_ALREADY_COMPLETE", baton_id=baton_id,
                     result_ref=baton.get("result_ref"))
    if stage != "ACTIVE":
        return _fail("BATON_NOT_ACTIVE", baton_id=baton_id, stage=stage)
    if baton.get("holder") != worker:
        return _fail("LEASE_WORKER_MISMATCH", baton_id=baton_id)
    if not isinstance(result_ref, str) or not result_ref:
        return _fail("EVIDENCE_REQUIRED", detail="result_ref is required")
    if (not isinstance(evidence_refs, (list, tuple)) or not evidence_refs
            or any(not isinstance(x, str) or not x for x in evidence_refs)):
        return _fail("EVIDENCE_REQUIRED", detail="non-empty evidence_refs are required")
    art = list(artifacts or [])
    custody_status = "NOT_EVALUATED_NO_FRONTIER_TASK_LEASE_VIEW"
    if custody_view is not None:
        if not isinstance(custody_view, Mapping):
            return _fail("CUSTODY_VIEW_INVALID")
        try:
            custody = wrc.evaluate_exact_worker_return_custody(**dict(custody_view))
        except TypeError:
            return _fail("CUSTODY_VIEW_INVALID")
        if custody.get("status") != "PASS_CUSTODY_ONLY":
            return _fail("CUSTODY_REFUSED", custody_status=custody.get("status"),
                         custody_reason=custody.get("reason"))
        custody_status = "PASS_CUSTODY_ONLY"

    evidence_sorted = sorted(set(evidence_refs))
    payload = {
        "schema": RETURN_SCHEMA,
        "return_id": cl.stable_id("PB_TYPED_WORKER_RETURN", {
            "baton_id": baton_id, "worker": worker, "result_ref": result_ref,
            "evidence_refs": evidence_sorted}),
        "baton_id": baton_id, "work_id": baton.get("work_id"), "worker_id": worker,
        "session_id": presence.get("session_id"), "process_id": presence.get("process_id"),
        "result_ref": result_ref, "evidence_refs": evidence_sorted, "artifacts": art,
        "summary": str(summary or "")[:400],
        "checkpoint_ref": baton.get("last_checkpoint_ref"),
        "baton_state_version": int(baton.get("work_state_version") or 0),
        "returned_at_utc": now, "custody_status": custody_status,
        "authority_granted": False, "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    if dry_run:
        return {"schema": RESULT_SCHEMA, "status": "RETURN_VALIDATED", "dry_run": True,
                "mutation_performed": False, "baton_id": baton_id,
                "return_id": payload["return_id"], "return": payload,
                "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}
    done = bm.complete(es_or_repo, baton_id, worker=worker, result_ref=result_ref,
                       return_record=payload)
    if done.get("status") != "BATON_COMPLETE":
        return _fail("BATON_COMPLETE_REFUSED", baton_status=done.get("status"),
                     detail=done.get("reason"))
    return {"schema": RESULT_SCHEMA, "status": "RETURN_RECORDED", "dry_run": False,
            "mutation_performed": True, "baton_id": baton_id, "work_id": baton.get("work_id"),
            "return_id": payload["return_id"], "result_ref": result_ref,
            "custody_status": custody_status, "return": payload,
            "state_version": done.get("state_version"),
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}


def status(es_or_repo) -> dict:
    state = bm.load_state(bm._state_dir(es_or_repo))
    rows = []
    for baton in state.get("batons", []):
        for rec in baton.get("returns") or []:
            rows.append({"baton_id": baton.get("baton_id"), "work_id": baton.get("work_id"),
                         "return_id": rec.get("return_id"), "worker_id": rec.get("worker_id"),
                         "result_ref": rec.get("result_ref"),
                         "evidence_count": len(rec.get("evidence_refs") or []),
                         "custody_status": rec.get("custody_status"),
                         "returned_at_utc": rec.get("returned_at_utc")})
    return {"engine": ENGINE, "schema": RESULT_SCHEMA, "returns": rows, "count": len(rows),
            "authority_effect": "NONE"}
