"""COORDINATION_LEASES — Fabrica Ultima port of the Project Brain coordinator lease kernel.

Provenance: adapted from the Project Brain control plane checkout at
``C:/Users/iamhu/OpenClaw/project-brain-control-plane`` (HEAD 82268637, 2026-10-04),
``src/core/coordinator_lease_controller.py``.  The state schema
(``HF_COORDINATOR_LEASE_STATE_V1``), lease classes (``MASTER_WRITER`` / ``WORK_ITEM`` /
``REVIEW``), transition rules and refusal reasons are kept; the prototype's CLI printing
and ``SystemExit`` become a :class:`LeaseError` plus returned result dicts so the kernel
runs in-process under the caller's own ledger lock.

Lease classes:
  MASTER_WRITER — one holder for the whole estate (a second acquire answers
                  ``READ_RECONCILE_ONLY``: the caller may read while another master writes);
  WORK_ITEM     — exclusive per ``scope_id`` (one holder per work scope);
  REVIEW        — exclusive per ``scope_id`` (one reviewer per scope).

``STALE_LEASE != FREE_WORK_UNTIL_RECONCILED``: an expired lease stays on the ledger as an
ACTIVE/expired record until an explicit RECOVER_STALE acquire marks it STALE and issues a
successor (see ``lease_liveness``).  authority_effect: NONE — coordination only;
SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone

SCHEMA = "HF_COORDINATOR_LEASE_STATE_V1"
ACTIVE = "ACTIVE"
LEASE_CLASSES = {"MASTER_WRITER", "WORK_ITEM", "REVIEW"}
REQUIRED = ("lease_id", "scope_id", "holder_role", "holder_instance_id",
            "baseline_exchange_head", "acquired_at_utc", "heartbeat_at_utc",
            "expires_at_utc", "authority_ceiling")


class LeaseError(ValueError):
    """Fail-closed refusal; ``reason`` keeps the prototype's reason string."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def stable_id(prefix: str, value) -> str:
    """Deterministic id (ported from the prototype's task_lease_frontier helper)."""
    return prefix + ":" + hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def parse_time(s) -> datetime:
    if not isinstance(s, str) or not s:
        raise LeaseError("invalid timestamp")
    try:
        text = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            raise LeaseError("timestamp must be timezone-aware")
        return dt.astimezone(timezone.utc)
    except LeaseError:
        raise
    except Exception:
        raise LeaseError("invalid timestamp")


def new_state(utc: str | None = None) -> dict:
    return {"schema": SCHEMA, "state_version": 0, "leases": [], "updated_at_utc": utc or now_utc()}


def validate_state(state) -> None:
    if not isinstance(state, dict):
        raise LeaseError("lease state must be an object")
    if state.get("schema") != SCHEMA:
        raise LeaseError("lease state schema mismatch")
    if not isinstance(state.get("state_version"), int) or state["state_version"] < 0:
        raise LeaseError("invalid state_version")
    if not isinstance(state.get("leases"), list):
        raise LeaseError("leases must be array")


BLOCKING = (ACTIVE, "STALE")


def active_conflicts(state, lease_class: str, scope_id: str, exclude: str | None = None) -> list:
    """Leases that block a request of (lease_class, scope_id).

    Same class/scope rule as the prototype, extended with the invariant
    STALE_LEASE != FREE_WORK_UNTIL_RECONCILED: a STALE lease keeps blocking its scope until
    an explicit RECOVER_STALE acquire supersedes it (never silently free work).
    ``exclude`` is one lease id or a collection of ids to skip.
    """
    if exclude is None:
        excluded = ()
    elif isinstance(exclude, str):
        excluded = (exclude,)
    else:
        excluded = tuple(exclude)
    out = []
    for lease in state["leases"]:
        if lease.get("state") not in BLOCKING or lease.get("lease_id") in excluded:
            continue
        if lease_class == "MASTER_WRITER" and lease.get("lease_class") == "MASTER_WRITER":
            out.append(lease)
        elif lease_class == "WORK_ITEM" and lease.get("lease_class") == "WORK_ITEM" \
                and lease.get("scope_id") == scope_id:
            out.append(lease)
        elif lease_class == "REVIEW" and lease.get("lease_class") == "REVIEW" \
                and lease.get("scope_id") == scope_id:
            out.append(lease)
    return out


def require_baseline(req: dict, state: dict, head: str | None) -> None:
    if req.get("expected_state_version") != state["state_version"]:
        raise LeaseError("state version mismatch")
    if head is not None and req.get("baseline_exchange_head") != head:
        raise LeaseError("exchange baseline mismatch")


def find_lease(state: dict, lease_id: str) -> dict:
    for lease in state["leases"]:
        if lease.get("lease_id") == lease_id:
            return lease
    raise LeaseError("lease not found")


def build_request(*, lease_class: str, scope_id: str, holder_role: str,
                  holder_instance_id: str, ttl_s: float = 600.0,
                  lease_id: str | None = None, now: str | None = None,
                  expected_state_version: int = 0, head: str = "FU_ESTATE",
                  authority_ceiling: str = "COORDINATION_ONLY",
                  predecessor_lease_id: str | None = None) -> dict:
    """Build an ACQUIRE request for a lease with the prototype's required fields."""
    at = now or now_utc()
    acquired = parse_time(at)
    expires = acquired.timestamp() + max(1.0, float(ttl_s))
    exp_iso = datetime.fromtimestamp(expires, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "action": "ACQUIRE", "lease_class": lease_class, "scope_id": scope_id,
        "lease_id": lease_id or stable_id("LEASE", {
            "scope_id": scope_id, "holder_role": holder_role,
            "holder_instance_id": holder_instance_id, "acquired_at_utc": at,
            "expected_state_version": expected_state_version}),
        "holder_role": holder_role, "holder_instance_id": holder_instance_id,
        "baseline_exchange_head": head,
        "acquired_at_utc": at, "heartbeat_at_utc": at, "expires_at_utc": exp_iso,
        "authority_ceiling": authority_ceiling,
        "expected_state_version": expected_state_version,
        "predecessor_lease_id": predecessor_lease_id,
    }


def _emit(status: str, state: dict, result: dict) -> dict:
    state["leases"] = sorted(state["leases"], key=lambda x: x.get("lease_id", ""))
    return {"status": status, "state": state, "state_version": state["state_version"],
            "result": result}


def acquire(state: dict, req: dict, head: str | None = None, *, exclude: str | None = None) -> dict:
    """ACQUIRE a lease.  Returns {status, state, result}; raises LeaseError on refusal.

    ``exclude`` is used by ``recover`` to skip the predecessor it is superseding.
    """
    state = deepcopy(state)
    validate_state(state)
    require_baseline(req, state, head)
    lease_class = req.get("lease_class")
    if lease_class not in LEASE_CLASSES:
        raise LeaseError("invalid lease class")
    for k in REQUIRED:
        if k not in req:
            raise LeaseError("missing " + k)
    if any(item.get("lease_id") == req["lease_id"] for item in state["leases"]):
        raise LeaseError("lease_id already exists")
    acquired = parse_time(req["acquired_at_utc"])
    heartbeat = parse_time(req["heartbeat_at_utc"])
    expires = parse_time(req["expires_at_utc"])
    if heartbeat < acquired or expires <= heartbeat:
        raise LeaseError("invalid lease time ordering")
    conflicts = active_conflicts(state, lease_class, req["scope_id"], exclude=exclude)
    if conflicts:
        status = "READ_RECONCILE_ONLY" if lease_class == "MASTER_WRITER" else "CONFLICT"
        return {"status": status, "state": state, "state_version": state["state_version"],
                "result": {"conflicting_lease_ids": [x["lease_id"] for x in conflicts]}}
    lease = {k: deepcopy(req[k]) for k in REQUIRED}
    lease["lease_class"] = lease_class
    lease["state"] = ACTIVE
    lease["predecessor_lease_id"] = req.get("predecessor_lease_id")
    state["leases"].append(lease)
    state["state_version"] += 1
    state["updated_at_utc"] = req["acquired_at_utc"]
    return _emit(ACTIVE, state, lease)


def heartbeat(state: dict, req: dict, head: str | None = None) -> dict:
    state = deepcopy(state)
    validate_state(state)
    require_baseline(req, state, head)
    lease = find_lease(state, req.get("lease_id"))
    if lease.get("state") != ACTIVE:
        raise LeaseError("lease not active")
    if lease.get("holder_instance_id") != req.get("holder_instance_id"):
        raise LeaseError("holder mismatch")
    now = parse_time(req.get("heartbeat_at_utc"))
    expires = parse_time(req.get("expires_at_utc"))
    if now >= parse_time(lease["expires_at_utc"]):
        raise LeaseError("lease already expired")
    if expires <= now:
        raise LeaseError("heartbeat expiry must be future")
    if "authority_ceiling" in req and req["authority_ceiling"] != lease.get("authority_ceiling"):
        raise LeaseError("authority ceiling mutation prohibited")
    lease["heartbeat_at_utc"] = req["heartbeat_at_utc"]
    lease["expires_at_utc"] = req["expires_at_utc"]
    state["state_version"] += 1
    state["updated_at_utc"] = req["heartbeat_at_utc"]
    return _emit(ACTIVE, state, lease)


def release(state: dict, req: dict, head: str | None = None) -> dict:
    state = deepcopy(state)
    validate_state(state)
    require_baseline(req, state, head)
    lease = find_lease(state, req.get("lease_id"))
    if lease.get("state") != ACTIVE:
        raise LeaseError("lease not active")
    if lease.get("holder_instance_id") != req.get("holder_instance_id"):
        raise LeaseError("holder mismatch")
    when = req.get("released_at_utc")
    parse_time(when)
    lease["state"] = "RELEASED"
    lease["released_at_utc"] = when
    state["state_version"] += 1
    state["updated_at_utc"] = when
    return _emit("RELEASED", state, lease)


def recover(state: dict, req: dict, head: str | None = None, *, dead_holder: bool = False,
            supersede=None) -> dict:
    """RECOVER_STALE: mark the predecessor STALE and acquire its successor in one step.

    The prototype requires the predecessor to be ACTIVE and expired.  The FU adaptation
    also accepts a predecessor already marked STALE (by ``lease_liveness``) and, with
    ``dead_holder=True``, an unexpired ACTIVE lease whose holder process is gone — the
    explicit, recorded reconciliation for a crashed driver (never a silent free).
    ``supersede`` names further blocking leases on the same scope that this successor
    also supersedes (several crashed holders can pile up); each must satisfy the same
    rules.  ``exclude``-style skipping of all of them happens inside the acquire.
    """
    state = deepcopy(state)
    validate_state(state)
    require_baseline(req, state, head)
    ids = [req.get("predecessor_lease_id")]
    for extra in (supersede or []):
        if extra not in ids:
            ids.append(extra)
    now = parse_time(req.get("acquired_at_utc"))
    olds = []
    for lid in ids:
        old = find_lease(state, lid)
        if old.get("state") not in (ACTIVE, "STALE"):
            raise LeaseError("predecessor lease not active")
        if old.get("state") == ACTIVE and now < parse_time(old["expires_at_utc"]) and not dead_holder:
            raise LeaseError("predecessor lease not expired")
        olds.append(old)
    for old in olds:
        if old["state"] == ACTIVE:
            old["state"] = "STALE"
            old["stale_at_utc"] = req.get("acquired_at_utc")
            old["stale_reason"] = "HOLDER_DEAD" if dead_holder else "LEASE_EXPIRED"
    req = deepcopy(req)
    req["predecessor_lease_id"] = olds[0]["lease_id"]
    state["state_version"] += 1
    req["expected_state_version"] = state["state_version"]
    return acquire(state, req, head, exclude={o["lease_id"] for o in olds})


# ---------------------------------------------------------------------------- query helpers

def active_leases(state: dict, lease_class: str | None = None, scope_id: str | None = None) -> list:
    out = []
    for lease in state.get("leases") or []:
        if lease.get("state") != ACTIVE:
            continue
        if lease_class and lease.get("lease_class") != lease_class:
            continue
        if scope_id is not None and lease.get("scope_id") != scope_id:
            continue
        out.append(lease)
    return out
