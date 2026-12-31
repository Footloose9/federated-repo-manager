"""STEWARD_BATONS — materialise steward repair needs as work batons and record typed returns.

Bridge between the L5 steward (``Core/recomposition/steward.py``) and the S3/S4/S6
coordination layer: every repair need the steward detects becomes one baton
(work_id ``STEWARD_ACTION:<action>``) held by the stable steward worker ``steward:fu``
(presence registered in the worker ledger, TTL ``PRESENCE_TTL_S``).  When the action
exits 0 the baton is completed through ``worker_returns.record_worker_return`` (typed
return, result_ref ``steward_action:<seq>:rc:0``); on failure a checkpoint records the
failure evidence and the baton stays ACTIVE for the next attempt.  ``reconcile()`` cancels
baton work whose need is no longer reported and marks an expired steward presence STALE.

No authority is granted (authority_effect NONE); the steward's own spiral guards and
driver lock stay the authority for what runs when.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import coordinator_leases as cl
from Core.coordination import worker_returns as wr
from Core.coordination import workers as wk

ENGINE = "STEWARD_BATONS_R001"
WORKER_ID = "steward:fu"
SUBJECT_ID = "SUBJ:FU_STEWARD"
DOMAIN_ID = "fu-estate"
PRESENCE_TTL_S = 6 * 3600.0


def _es(repo) -> Path:
    return Path(repo) / "engine_state"


def _sha(obj) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _expires(now: str, ttl_s: float = PRESENCE_TTL_S) -> str:
    base = datetime.fromisoformat(now.replace("Z", "+00:00"))
    return (base.astimezone(timezone.utc) + timedelta(seconds=float(ttl_s))).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def ensure_presence(es, now: str | None = None) -> dict:
    """Refresh the steward worker presence (ACTIVE → unchanged; missing/stale → register)."""
    now = now or cl.now_utc()
    ev = wk.evaluate(es, worker_id=WORKER_ID, now_utc=now)
    if ev.get("status") == "ACTIVE":
        return ev
    check_in = {
        "schema": "PB_WORKER_CHECK_IN_V1", "worker_id": WORKER_ID,
        "session_id": "FU_STEWARD_SESSION", "process_id": f"pid:{os.getpid()}",
        "domain_scope": [DOMAIN_ID], "supported_capabilities": ["IMPLEMENT"],
        "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
        "constraints": {"allowed_domains": [DOMAIN_ID], "available_providers": [],
                        "denied_collision_scopes": []},
        "authority_granted": False,
    }
    return wk.register_or_refresh(
        es, worker_check_in=check_in, subject_id=SUBJECT_ID, domain_id=DOMAIN_ID,
        heartbeat_at_utc=now, expires_at_utc=_expires(now),
        capacity_profile={"worker_id": WORKER_ID, "max_active_batons": 16,
                          "max_mutating_batons": 16})


def _batons_for(state: dict, action: str) -> list:
    wid = f"STEWARD_ACTION:{action}"
    return [b for b in state.get("batons", []) if b.get("work_id") == wid]


def claim(repo, action: str, evidence: dict, now: str | None = None) -> dict:
    """Ensure an ACTIVE baton for this steward need and return its baton_id."""
    es = _es(repo)
    now = now or cl.now_utc()
    pres = ensure_presence(es, now)
    if pres.get("status") != "ACTIVE":
        return {"ok": False, "reason": "presence_refused", "presence_status": pres.get("status")}
    state = bm.load_state(es)
    mine = [b for b in _batons_for(state, action)
            if b.get("current_stage") == "ACTIVE" and b.get("holder") == WORKER_ID]
    if mine:
        return {"ok": True, "baton_id": mine[0]["baton_id"], "reused": True}
    digest = _sha(evidence)[:12]
    cands = [b for b in _batons_for(state, action)
             if b.get("current_stage") in ("OPEN", "FORK_CANDIDATE")
             and digest in str(b.get("objective") or "")]
    if cands:
        bid = cands[0]["baton_id"]
        act = bm.activate(es, bid, worker=WORKER_ID)
        if act.get("status") == "BATON_ACTIVE":
            return {"ok": True, "baton_id": bid, "activated": True}
    episode = 1 + len(_batons_for(state, action))
    objective = f"steward repair need {action} evidence {digest} episode {episode}"
    bid = cl.stable_id("PB_WORK_BATON", {"work_id": f"STEWARD_ACTION:{action}",
                                          "objective": objective})
    opened = bm.open_baton(
        es, work_id=f"STEWARD_ACTION:{action}", objective=objective,
        collision_scopes=[f"steward:{action}"], required_capabilities=["IMPLEMENT"],
        bounded_context_refs=[f"CTX:STEWARD:{action}"],
        completion_criteria=[f"need {action} cleared"], source_refs=[f"steward:needs:{action}"],
        baton_id=bid)
    if opened.get("status") != "BATON_OPEN":
        return {"ok": False, "reason": opened.get("reason")}
    act = bm.activate(es, bid, worker=WORKER_ID)
    if act.get("status") != "BATON_ACTIVE":
        return {"ok": False, "reason": act.get("reason")}
    return {"ok": True, "baton_id": bid, "opened": True}


def settle(repo, action: str, rc: int, evidence: dict, seq: int | None = None,
           now: str | None = None) -> dict:
    """rc 0 → typed return (baton COMPLETE); rc != 0 → checkpoint with the failure evidence."""
    es = _es(repo)
    now = now or cl.now_utc()
    state = bm.load_state(es)
    mine = [b for b in _batons_for(state, action)
            if b.get("current_stage") == "ACTIVE" and b.get("holder") == WORKER_ID]
    if not mine:
        return {"ok": False, "reason": "no_active_baton"}
    bid = mine[0]["baton_id"]
    if rc == 0:
        ret = wr.record_worker_return(
            es, baton_id=bid, worker=WORKER_ID,
            result_ref=f"steward_action:{seq if seq is not None else 'x'}:rc:0",
            evidence_refs=[f"steward:evidence_sha:{_sha(evidence)[:16]}"],
            summary=f"steward action {action} completed rc 0", now_utc=now)
        return {"ok": ret.get("status") == "RETURN_RECORDED", "baton_id": bid,
                "return": ret.get("status"), "reason": ret.get("reason")}
    cp = bm.checkpoint(es, bid, worker=WORKER_ID,
                       checkpoint_data={"action": action, "rc": rc, "evidence": evidence},
                       note="steward action failed rc %s" % rc)
    return {"ok": cp.get("status") == "CHECKPOINTED", "baton_id": bid,
            "checkpoint": cp.get("checkpoint_ref"), "reason": cp.get("reason")}


def reconcile(repo, needs, now: str | None = None) -> dict:
    """Cancel baton work whose need is gone; mark an expired steward presence STALE."""
    es = _es(repo)
    now = now or cl.now_utc()
    if not es.is_dir():
        return {"ok": True, "changes": []}
    need_actions = {n.get("action") for n in (needs or [])}
    changes = []
    try:
        state = bm.load_state(es)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:120], "changes": []}
    for b in state.get("batons", []):
        wid = str(b.get("work_id") or "")
        if not wid.startswith("STEWARD_ACTION:"):
            continue
        action = wid.split("STEWARD_ACTION:", 1)[1]
        stage = b.get("current_stage")
        if action in need_actions or stage not in ("OPEN", "FORK_CANDIDATE", "ACTIVE"):
            continue
        worker = None
        if stage == "ACTIVE":
            if b.get("holder") != WORKER_ID:
                continue
            worker = WORKER_ID
        res = bm.cancel(es, b["baton_id"], worker=worker, reason="need_not_reported")
        changes.append({"baton_id": b["baton_id"], "action": action,
                        "cancel": res.get("status")})
    try:
        ev = wk.evaluate(es, worker_id=WORKER_ID, now_utc=now)
        if ev.get("status") == "STALE_RECOVERY_CANDIDATE":
            marked = wk.mark_expired_stale(es, worker_id=WORKER_ID, now_utc=now,
                                           observed_main_ref="steward:reconcile")
            changes.append({"presence": marked.get("status")})
    except Exception:
        pass
    return {"ok": True, "changes": changes}
