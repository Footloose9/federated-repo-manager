"""SCOPE_LEASES — lease-backed file-scope claims on the coordinator lease kernel (S2).

The advisory scope-intent ledger (``Core/recomposition/scope_intents.py``) records who is
editing which path and reports overlap; it was never a lease.  This module puts the same
scopes on the S1 lease kernel: each claimed path becomes a ``WORK_ITEM`` lease in its own
ledger (``engine_state/scope_lease_state.json``, schema
``HF_COORDINATOR_LEASE_STATE_V1``; lock ``scope_lease_state.lock``) with
``holder_role="scope_claim"`` and ``holder_instance_id="actor:<actor>"``.

Rules:
* path overlap is prefix-by-path-component (same rule as ``scope_intents.scopes_overlap``);
* acquiring a path over another actor's ACTIVE or STALE lease answers ``CONFLICT`` — the
  caller (``scope_intents.claim``) records which paths were granted and which collided;
* an EXPIRED lease is superseded by an explicit RECOVER acquire (predecessor marked STALE
  with ``LEASE_EXPIRED``) — never silently free;
* release closes the lease for that actor/path; expiry is evaluated with ``lease_liveness``.

authority_effect: NONE — coordination only; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import coordinator_leases as cl
from . import driver_leases as dl
from . import lease_liveness as ll

ENGINE = "SCOPE_LEASES_R001"
STATE_NAME = "scope_lease_state.json"
LOCK_NAME = "scope_lease_state.lock"
HEAD = "FU_ESTATE"


def _state_dir(es_or_repo) -> Path:
    return dl._state_dir(es_or_repo)


def _overlap(a: str, b: str) -> bool:
    """Prefix-by-path-component overlap of two normalised (lower-case, /) paths."""
    if not a or not b:
        return False
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def load_state(es_or_repo) -> dict:
    path = _state_dir(es_or_repo) / STATE_NAME
    if not path.is_file():
        return cl.new_state()
    state = json.loads(path.read_text(encoding="utf-8"))
    cl.validate_state(state)
    return state


def save_state(es_or_repo, state: dict) -> None:
    path = _state_dir(es_or_repo) / STATE_NAME
    cl.validate_state(state)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _holder(actor: str) -> str:
    return f"actor:{actor}"


def acquire(es_or_repo, *, actor: str, path: str, ttl_s: float = 3600.0,
            lease_id: str | None = None, now: str | None = None,
            head: str = HEAD) -> dict:
    """Lease one normalised path for ``actor``; recovers an expired overlapping lease.

    Same-actor claims may overlap (the intent ledger has always allowed a worker to claim a
    folder and then a file inside it) — only ANOTHER actor's live/STALE overlapping lease is
    a CONFLICT.  An exact same-path live lease of the same actor is reused idempotently.
    """
    es = _state_dir(es_or_repo)
    path = str(path or "").strip().strip("/").lower()
    actor = str(actor or "").strip()
    if not actor or not path:
        return {"status": "FAIL_CLOSED", "reason": "actor and path are required"}
    now_text = now or cl.now_utc()
    try:
        with dl._LedgerLock(es, name=LOCK_NAME):
            state = load_state(es)
            blocking = [x for x in state["leases"]
                        if x.get("state") in cl.BLOCKING
                        and _overlap(str(x.get("scope_id") or ""), path)]
            for x in blocking:
                if (x.get("scope_id") == path and x.get("holder_instance_id") == _holder(actor)
                        and x.get("state") == cl.ACTIVE):
                    return {"status": cl.ACTIVE, "lease_id": x["lease_id"], "scope_id": path,
                            "lease": x, "reused": True, "state_version": state["state_version"]}
            foreign = [x for x in blocking if x.get("holder_instance_id") != _holder(actor)]
            own_stale = [x for x in blocking
                         if x.get("holder_instance_id") == _holder(actor) and x.get("state") == "STALE"]
            # Explicit recovery: an expired overlapping lease is superseded (predecessor → STALE)
            state_now = state
            last_rec = None
            for old in list(foreign) + list(own_stale):
                exp = cl.parse_time(old["expires_at_utc"])
                if cl.parse_time(now_text) < exp:
                    continue  # still live: a genuine conflict (or own stale not yet reconcilable)
                req = _req(state_now, actor=actor, path=path, ttl_s=ttl_s, now_text=now_text,
                           lease_id=lease_id, head=head, predecessor=old["lease_id"])
                try:
                    rec = cl.recover(state_now, req, head, dead_holder=False)
                except cl.LeaseError:
                    continue
                if rec["status"] == cl.ACTIVE:
                    state_now = rec["state"]
                    last_rec = (req, rec)
            # every overlapping foreign lease must be superseded before we may take the path
            remaining = [x.get("lease_id") for x in foreign
                         if cl.find_lease(state_now, x["lease_id"])["state"] == cl.ACTIVE]
            if remaining:
                return {"status": "CONFLICT", "scope_id": path,
                        "conflicting_lease_ids": remaining,
                        "conflicting_holders": [cl.find_lease(state_now, i).get("holder_instance_id")
                                                for i in remaining]}
            if last_rec is not None:
                req, rec = last_rec
                save_state(es, state_now)
                return {"status": cl.ACTIVE, "lease_id": req["lease_id"], "scope_id": path,
                        "lease": rec["result"], "recovered_from": req.get("predecessor_lease_id"),
                        "state_version": state_now["state_version"]}
            req = _req(state_now, actor=actor, path=path, ttl_s=ttl_s, now_text=now_text,
                       lease_id=lease_id, head=head, predecessor=None)
            res = cl.acquire(state_now, req, head)
            if res["status"] == cl.ACTIVE:
                save_state(es, res["state"])
                return {"status": cl.ACTIVE, "lease_id": req["lease_id"], "scope_id": path,
                        "lease": res["result"], "state_version": res["state_version"]}
            return {"status": res["status"], "scope_id": path,
                    "conflicting_lease_ids": list((res.get("result") or {}).get("conflicting_lease_ids") or [])}
    except cl.LeaseError as exc:
        return {"status": "FAIL_CLOSED", "reason": exc.reason}


def _req(state: dict, *, actor: str, path: str, ttl_s: float, now_text: str,
         lease_id: str | None, head: str, predecessor: str | None) -> dict:
    return cl.build_request(
        lease_class="WORK_ITEM", scope_id=path, holder_role="scope_claim",
        holder_instance_id=_holder(actor), ttl_s=ttl_s, lease_id=lease_id, now=now_text,
        expected_state_version=state["state_version"], head=head,
        predecessor_lease_id=predecessor)


def release(es_or_repo, *, actor: str, path: str, lease_id: str | None = None,
            now: str | None = None, head: str = HEAD) -> dict:
    """Release the actor's ACTIVE lease on ``path`` (optionally only ``lease_id``)."""
    es = _state_dir(es_or_repo)
    path = str(path or "").strip().strip("/").lower()
    now_text = now or cl.now_utc()
    try:
        with dl._LedgerLock(es, name=LOCK_NAME):
            state = load_state(es)
            mine = [x for x in state["leases"]
                    if x.get("state") == cl.ACTIVE and x.get("scope_id") == path
                    and x.get("holder_instance_id") == _holder(actor)
                    and (lease_id is None or x.get("lease_id") == lease_id)]
            if not mine:
                return {"status": "NO_LEASE", "scope_id": path}
            released = []
            for lease in mine:
                req = {"expected_state_version": state["state_version"],
                       "lease_id": lease["lease_id"],
                       "holder_instance_id": _holder(actor),
                       "baseline_exchange_head": head, "released_at_utc": now_text}
                res = cl.release(state, req, head)
                state = res["state"]
                released.append(lease["lease_id"])
            save_state(es, state)
            return {"status": "RELEASED", "scope_id": path, "released": released,
                    "state_version": state["state_version"]}
    except cl.LeaseError as exc:
        return {"status": "FAIL_CLOSED", "reason": exc.reason}


def status(es_or_repo, now: str | None = None) -> dict:
    es = _state_dir(es_or_repo)
    path = es / STATE_NAME
    state = load_state(es)
    evals = ll.evaluate_state(state, now or cl.now_utc())
    return {
        "engine": ENGINE, "ledger": str(path.name), "present": path.is_file(),
        "state_version": state.get("state_version"), "updated_at_utc": state.get("updated_at_utc"),
        "active": [e for e in evals if e.get("status") == "HEALTHY"],
        "stale": [e for e in evals if e.get("status") == "STALE_RECOVERY_CANDIDATE"],
        "leases": state["leases"], "authority_effect": "NONE",
    }
