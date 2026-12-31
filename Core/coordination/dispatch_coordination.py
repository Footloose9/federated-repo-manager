"""DISPATCH_COORDINATION — cross-session collision constraints from a coordination projection.

Provenance: adapted from the Project Brain control plane checkout
``C:/Users/iamhu/OpenClaw/project-brain-control-plane`` (HEAD 82268637),
``src/core/dispatch_coordination.py``.  Schema ``PB_DISPATCH_COORDINATION_CONSTRAINTS_V1``,
projection schema ``PB_SESSION_CLERICAL_PROJECTION_V1``, the fail-closed reasons and both
entry points (``derive_dispatch_collision_constraints`` / ``apply_coordination_constraints``)
are kept unchanged.

Fabrica Ultima builds the projection from its own scope-intent ledger (see
``Core/recomposition/scope_intents._projection``): every active intent of another actor is
an active work intent carrying its ``collision_scopes``, so the derived
``denied_collision_scopes`` are the paths a worker must not touch while another worker's
claim is live.  This adapter creates no claim, lease, assignment, authority or liveness
inference; authority_effect: NONE — coordination only.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json

SCHEMA = "PB_DISPATCH_COORDINATION_CONSTRAINTS_V1"
PROJECTION_SCHEMA = "PB_SESSION_CLERICAL_PROJECTION_V1"
FAIL_CLOSED = "FAIL_CLOSED"


def _fail(reason, **extra):
    return {
        "schema": SCHEMA,
        "status": FAIL_CLOSED,
        "reason": reason,
        **extra,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def _stable_ref(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "PB_DISPATCH_COORDINATION_STATE_V1:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def derive_dispatch_collision_constraints(coordination_projection, *, session_id):
    """Project other sessions' active work intents into denied collision scopes.

    The canonical projection remains the source of coordination truth. Terminal work is not
    treated as occupied. This adapter creates no claim, lease, assignment, authority, or
    liveness inference.
    """
    if not isinstance(coordination_projection, dict):
        return _fail("COORDINATION_PROJECTION_NOT_OBJECT")
    if coordination_projection.get("schema") != PROJECTION_SCHEMA:
        return _fail("COORDINATION_PROJECTION_SCHEMA_MISMATCH")
    if coordination_projection.get("status") != "PASS":
        return _fail("COORDINATION_PROJECTION_NOT_PASS")
    if not isinstance(session_id, str) or not session_id:
        return _fail("SESSION_ID_REQUIRED")

    active = coordination_projection.get("active_work_intents")
    terminal = coordination_projection.get("terminal_work")
    warnings = coordination_projection.get("collision_warnings")
    if not isinstance(active, list) or not isinstance(terminal, list) or not isinstance(warnings, list):
        return _fail("COORDINATION_PROJECTION_INCOMPLETE")

    denied = set()
    other_work = []
    for row in active:
        if not isinstance(row, dict):
            return _fail("ACTIVE_WORK_INTENT_NOT_OBJECT")
        owner = row.get("session_id")
        work_id = row.get("work_id")
        scopes = row.get("collision_scopes")
        if not isinstance(owner, str) or not owner or not isinstance(work_id, str) or not work_id:
            return _fail("ACTIVE_WORK_INTENT_IDENTITY_INVALID")
        if not isinstance(scopes, list) or any(not isinstance(x, str) or not x for x in scopes):
            return _fail("ACTIVE_WORK_INTENT_COLLISION_SCOPE_INVALID", work_id=work_id)
        if owner == session_id:
            continue
        normalized = sorted(set(scopes))
        denied.update(normalized)
        other_work.append({
            "session_id": owner,
            "work_id": work_id,
            "event_id": row.get("event_id"),
            "collision_scopes": normalized,
        })

    basis = {
        "feed_revision": coordination_projection.get("feed_revision"),
        "session_id": session_id,
        "active_other_work": sorted(other_work, key=lambda x: (x["session_id"], x["work_id"])),
        "terminal_work": deepcopy(terminal),
    }
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "session_id": session_id,
        "coordination_state_ref": _stable_ref(basis),
        "feed_revision": coordination_projection.get("feed_revision"),
        "denied_collision_scopes": sorted(denied),
        "active_other_work": sorted(other_work, key=lambda x: (x["session_id"], x["work_id"])),
        "terminal_work_count": len(terminal),
        "collision_warning_count": len(warnings),
        "source_projection_authoritative": False,
        "grants_authority": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def apply_coordination_constraints(check_in, coordination_projection):
    """Return a check-in whose denied scopes include current cross-session occupation."""
    if not isinstance(check_in, dict):
        return _fail("SESSION_CHECK_IN_NOT_OBJECT")
    session_id = check_in.get("session_id")
    constraints = check_in.get("constraints")
    if not isinstance(constraints, dict):
        return _fail("SESSION_CHECK_IN_CONSTRAINTS_INVALID")

    derived = derive_dispatch_collision_constraints(
        coordination_projection,
        session_id=session_id,
    )
    if derived["status"] != "PASS":
        return derived

    existing = constraints.get("denied_collision_scopes") or []
    if not isinstance(existing, list) or any(not isinstance(x, str) or not x for x in existing):
        return _fail("EXISTING_DENIED_COLLISION_SCOPES_INVALID")

    out = deepcopy(check_in)
    out["constraints"] = deepcopy(constraints)
    out["constraints"]["denied_collision_scopes"] = sorted(
        set(existing) | set(derived["denied_collision_scopes"])
    )
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "check_in": out,
        "coordination_state_ref": derived["coordination_state_ref"],
        "active_other_work": derived["active_other_work"],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
