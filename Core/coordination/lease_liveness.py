"""LEASE_LIVENESS — heartbeat/expiry/stale evaluation for the coordinator lease ledger.

Provenance: adapted from the Project Brain control plane checkout
``C:/Users/iamhu/OpenClaw/project-brain-control-plane`` (HEAD 82268637),
``src/core/lease_liveness.py``.  That module works on the brain store objects
(``lease_status`` / ``specialist_id``); Fabrica Ultima's coordinator ledger
(``coordinator_leases`` / ``HF_COORDINATOR_LEASE_STATE_V1``) carries the same liveness
fields (``state``, ``heartbeat_at_utc``, ``expires_at_utc``), so the same rules apply:

  LEASE_LIVENESS != EXECUTION_AUTHORITY
  LEASE_STALE != TASK_TERMINAL
  STALE_LEASE != FREE_WORK_UNTIL_RECONCILED

``evaluate`` is read-only (``mutation_performed: False``).  ``mark_expired_stale`` is the
explicit reconciliation step that flips expired ACTIVE leases to STALE with a recorded
reason; it never deletes a lease and never by itself hands the scope to anyone — that is
``coordinator_leases.recover`` (which the driver layer calls with ``dead_holder`` when the
holder pid is gone).
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone

from . import coordinator_leases as cl

SCHEMA = "PB_BRAIN_NATIVE_LEASE_LIVENESS_V1"


def _fail(reason: str, **extra) -> dict:
    return {"schema": SCHEMA, "status": "FAIL_CLOSED", "reason": reason, **extra,
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}


def _parse(value):
    try:
        return cl.parse_time(value)
    except cl.LeaseError:
        return None


def evaluate(lease: dict, now_utc: str | None = None) -> dict:
    """Evaluate one coordinator lease against ``now_utc`` (read-only)."""
    now = _parse(now_utc or cl.now_utc())
    if now is None:
        return _fail("LEASE_TIMESTAMP_INVALID", lease_id=lease.get("lease_id"))
    if lease.get("state") != cl.ACTIVE:
        return {
            "schema": SCHEMA, "status": "INACTIVE",
            "lease_id": lease.get("lease_id"), "lease_state": lease.get("state"),
            "stale_recovery_candidate": False, "mutation_performed": False,
            "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
        }
    heartbeat = lease.get("heartbeat_at_utc") or lease.get("acquired_at_utc")
    expires = lease.get("expires_at_utc")
    if not expires:
        return _fail("LEASE_EXPIRY_UNBOUND", lease_id=lease.get("lease_id"),
                     heartbeat_at_utc=heartbeat)
    exp = _parse(expires)
    hb = _parse(heartbeat) if heartbeat else None
    if exp is None:
        return _fail("LEASE_TIMESTAMP_INVALID", lease_id=lease.get("lease_id"))
    stale = now >= exp
    return {
        "schema": SCHEMA,
        "status": "STALE_RECOVERY_CANDIDATE" if stale else "HEALTHY",
        "lease_id": lease.get("lease_id"),
        "lease_class": lease.get("lease_class"),
        "scope_id": lease.get("scope_id"),
        "holder_role": lease.get("holder_role"),
        "holder_instance_id": lease.get("holder_instance_id"),
        "heartbeat_at_utc": heartbeat,
        "expires_at_utc": expires,
        "heartbeat_age_bounded": hb is not None,
        "stale_recovery_candidate": stale,
        "mutation_performed": False,
        "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
    }


def evaluate_state(state: dict, now_utc: str | None = None) -> list:
    """Liveness for every lease on the ledger (read-only)."""
    now = now_utc or cl.now_utc()
    return [evaluate(lease, now) for lease in state.get("leases") or []]


def mark_expired_stale(state: dict, now_utc: str | None = None) -> dict:
    """Explicit reconciliation: expired ACTIVE leases become STALE (recorded, not freed).

    Returns {"state": <new state>, "marked": [lease ids]}.  STALE leases stay on the ledger
    and keep blocking the scope until a RECOVER_STALE acquire supersedes them.
    """
    state = deepcopy(state)
    cl.validate_state(state)
    now_text = now_utc or cl.now_utc()
    now = _parse(now_text)
    if now is None:
        raise cl.LeaseError("invalid timestamp")
    marked = []
    changed = False
    for lease in state["leases"]:
        if lease.get("state") != cl.ACTIVE:
            continue
        exp = _parse(lease.get("expires_at_utc"))
        if exp is not None and now >= exp:
            lease["state"] = "STALE"
            lease["stale_at_utc"] = now_text
            lease["stale_reason"] = "LEASE_EXPIRED"
            marked.append(lease.get("lease_id"))
            changed = True
    if changed:
        state["state_version"] += 1
        state["updated_at_utc"] = now_text
    return {"state": state, "marked": marked,
            "schema": SCHEMA, "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY"}


def iso_after(utc: str, seconds: float) -> str:
    """``utc`` plus ``seconds`` as a canonical Z timestamp (for heartbeat renewals)."""
    base = cl.parse_time(utc)
    return datetime.fromtimestamp(base.timestamp() + float(seconds), timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
