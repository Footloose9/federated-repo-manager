"""LEASE_RECONCILE — one read-only view over the coordinated lease registries (S6).

Fabrica Ultima now has three coordination lease surfaces:

  * ``driver_leases`` — the S1 kernel ledger (``engine_state/coordination_lease_state.json``)
    holding the runtime writer locks (weave refresh, suite, steward);
  * ``scope_leases`` — the S2 path-scope claim ledger
    (``engine_state/scope_lease_state.json``);
  * the prototype store-backed LEASE objects in a ``ProjectBrainStore`` SQLite database
    (used by the ported ``worker_return`` / ``local_hive_service`` flow).

``reconcile()`` reads all three without writing, reports active/stale counts and lists any
unreconciled (stale) entries so a caller can reconcile them explicitly.  authority_effect:
NONE — coordination only.
"""
from __future__ import annotations

from pathlib import Path

from . import coordinator_leases as cl
from . import driver_leases as dl
from . import scope_leases as sl

ENGINE = "LEASE_RECONCILE_R001"
SCHEMA = "FU_LEASE_RECONCILE_V1"


def _store_leases(store_db) -> dict:
    out = {"present": False, "db": str(store_db), "counts": {}, "object_ids": []}
    if not store_db or not Path(store_db).is_file():
        return out
    try:
        from .sqlite_store import ProjectBrainStore
        store = ProjectBrainStore(Path(store_db))
        rows = store.list_objects(object_types=["LEASE"])
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"[:160]
        return out
    counts: dict = {}
    for row in rows:
        st = str(row.get("lease_status") or row.get("state") or "UNKNOWN")
        counts[st] = counts.get(st, 0) + 1
    out.update(present=True, counts=counts, object_ids=[r.get("object_id") for r in rows])
    return out


def reconcile(es_or_repo, store_db=None, now: str | None = None) -> dict:
    """Unified read-only lease report over driver / scope / store-backed lease surfaces."""
    now_text = now or cl.now_utc()
    es = dl._state_dir(es_or_repo)
    drv = dl.status(es, now=now_text)
    scope = sl.status(es, now=now_text)
    store = _store_leases(store_db)
    unreconciled = []
    for row in drv.get("stale") or []:
        unreconciled.append({"surface": "driver_leases", "lease_id": row.get("lease_id"),
                             "scope_id": row.get("scope_id")})
    for row in scope.get("stale") or []:
        unreconciled.append({"surface": "scope_leases", "lease_id": row.get("lease_id"),
                             "scope_id": row.get("scope_id")})
    return {
        "schema": SCHEMA, "engine": ENGINE, "at_utc": now_text,
        "driver_leases": {"ledger": drv.get("ledger"), "state_version": drv.get("state_version"),
                          "active": [x.get("lease_id") for x in drv.get("active") or []],
                          "stale": [x.get("lease_id") for x in drv.get("stale") or []]},
        "scope_leases": {"ledger": scope.get("ledger"), "state_version": scope.get("state_version"),
                         "active": [x.get("lease_id") for x in scope.get("active") or []],
                         "stale": [x.get("lease_id") for x in scope.get("stale") or []],
                         "active_paths": [x.get("scope_id") for x in scope.get("active") or []]},
        "store_leases": store,
        "unreconciled": unreconciled,
        "ok": not unreconciled and not store.get("error"),
        "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY",
    }


def status(es_or_repo, store_db=None, now: str | None = None) -> dict:
    rep = reconcile(es_or_repo, store_db=store_db, now=now)
    return {"engine": ENGINE, "schema": SCHEMA, "ok": rep["ok"],
            "unreconciled": rep["unreconciled"],
            "driver_active": len(rep["driver_leases"]["active"]),
            "scope_active": len(rep["scope_leases"]["active"]),
            "store_lease_counts": rep["store_leases"].get("counts") or {},
            "authority_effect": "NONE"}
