"""HIVE — Fabrica Ultima local-hive slots from the worker presence ledger (S5).

The multi-slot planner is the verbatim prototype port ``local_hive_supervisor.plan_local_hive``
(plus ``hive_capsule_executor`` / ``worker_interface``).  The planner takes worker slots as
``PB_LOCAL_HIVE_WORKER_SLOT_V1`` dicts and a coordination projection
(``PB_SESSION_CLERICAL_PROJECTION_V1``); this glue derives both from the live FU ledgers:

  * ``slots_from_state(es, now_utc)`` — one slot per ACTIVE worker presence in the
    worker-presence ledger (workers.py); kind ``REASONING_PROVIDER_NEUTRAL`` when the
    worker advertises capabilities else ``DETERMINISTIC_LOCAL``; expired/stale presence
    rows are skipped;
  * ``project_from_scope_intents(base)`` — the live intent ledger as the coordination
    projection (other actors' active claims = collision scopes, terminal work retired).

Nothing here creates a claim, lease, subprocess, model call or authority
(authority_effect NONE; control_plane_effect COORDINATION_ONLY).
"""
from __future__ import annotations

from . import coordinator_leases as cl
from . import local_hive_supervisor as lhs
from . import workers as wk

SLOT_SCHEMA = lhs.SLOT_SCHEMA
PLAN_SCHEMA = lhs.PLAN_SCHEMA


def slot_from_presence(row: dict, *, slot_kind: str | None = None,
                       privacy_locality: str = "LOCAL_FIRST") -> dict | None:
    """One PB_LOCAL_HIVE_WORKER_SLOT_V1 from a presence row; None when not slot-eligible."""
    domains = [str(d) for d in row.get("domain_scope") or [] if isinstance(d, str) and d]
    caps = [str(c) for c in row.get("supported_capabilities") or [] if isinstance(c, str) and c]
    worker_id = row.get("worker_id")
    if not worker_id or not domains or not caps:
        return None
    kind = slot_kind or ("REASONING_PROVIDER_NEUTRAL" if caps else "DETERMINISTIC_LOCAL")
    return {
        "schema": SLOT_SCHEMA,
        "slot_id": str(worker_id),
        "slot_kind": kind,
        "domain_scope": domains,
        "supported_capabilities": caps,
        "available_providers": [str(p) for p in row.get("available_providers") or []
                                if isinstance(p, str) and p],
        "denied_collision_scopes": [],
        "privacy_locality": privacy_locality,
    }


def slots_from_state(es_or_repo, *, now_utc: str | None = None,
                     max_slots: int | None = None) -> list:
    """Slots for every ACTIVE worker presence (expired/stale presence excluded)."""
    now = now_utc or cl.now_utc()
    state = wk.load_state(es_or_repo)
    out: list = []
    for row in sorted(state.get("workers") or [], key=lambda r: str(r.get("worker_id") or "")):
        ev = wk.evaluate(es_or_repo, worker_id=str(row.get("worker_id") or ""), now_utc=now)
        if ev.get("status") != "ACTIVE":
            continue
        slot = slot_from_presence(row)
        if slot is None:
            continue
        out.append(slot)
        if max_slots is not None and len(out) >= max_slots:
            break
    return out


def project_from_scope_intents(base=None) -> dict:
    """Live scope-intent ledger as PB_SESSION_CLERICAL_PROJECTION_V1 (for the planner)."""
    from Core.recomposition import scope_intents
    return scope_intents.projection(base)


def plan(**kwargs) -> dict:
    """Pass-through to the ported planner ``local_hive_supervisor.plan_local_hive``."""
    return lhs.plan_local_hive(**kwargs)


def plan_from_estate(es_or_repo, *, hive_id: str, cycle_id: str, current_main_ref: str,
                     worker_slots=None, domain_id: str = "FABRICA_ULTIMA",
                     granted_capabilities=(), priorities: dict | None = None,
                     projection: dict | None = None, max_active_slots: int | None = None) -> dict:
    """One local-hive plan from the live estate: baton-ledger catalog + presence slots +
    scope-intent projection, run through the ported ``plan_local_hive``."""
    from . import estate_catalog as ec
    slots = list(worker_slots) if worker_slots is not None else slots_from_state(es_or_repo)
    catalog = ec.build_catalog(es_or_repo, current_main_ref=current_main_ref, domain_id=domain_id,
                               priorities=priorities, granted_capabilities=granted_capabilities)
    proj = projection if projection is not None else project_from_scope_intents()
    out = lhs.plan_local_hive(hive_id=hive_id, cycle_id=cycle_id, catalog=catalog,
                              current_main_ref=current_main_ref, worker_slots=slots,
                              coordination_projection=proj, max_active_slots=max_active_slots)
    if isinstance(out, dict):
        out.setdefault("catalog_id", catalog["catalog_id"])
    return out
