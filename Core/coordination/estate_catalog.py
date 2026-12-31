"""ESTATE_CATALOG — materialise a PB_PORTFOLIO_READY_WORK_CATALOG_V1 from the FU baton ledger (S6).

The ported portfolio broker (``portfolio_dispatch_broker.offer_portfolio_work``) and local
hive planner (``local_hive_supervisor.plan_local_hive``) work over a Ready Work catalog plus
a coordination projection.  This builder turns the FU baton ledger (``batons.py``) into that
catalog: every ``OPEN`` or ``FORK_CANDIDATE`` baton is one ready work unit; ``ACTIVE``,
``RELEASED_FOR_HANDOFF``, ``COMPLETE`` and ``CANCELLED`` batons are not offered (a
half-done handed-off baton is another session's work, not fresh ready work).

It never invents authority: a record's ``authority_state`` is ``ALLOW`` only when every
``authority_prerequisites`` entry of the baton is present in the caller-supplied
``granted_capabilities`` (e.g. from a frontier authority decision); otherwise ``DENY`` and
the record is not dispatchable.  Priority comes from ``priorities`` (work_id -> number,
default 0).  Everything else is read from the baton.
"""
from __future__ import annotations

from . import batons as bm
from . import coordinator_leases as cl

CATALOG_SCHEMA = "PB_PORTFOLIO_READY_WORK_CATALOG_V1"
READY_STAGES = ("OPEN", "FORK_CANDIDATE")


def work_record_from_baton(baton: dict, *, domain_id: str = "FABRICA_ULTIMA",
                           priority: float = 0, granted_capabilities=()) -> dict:
    """One catalog work record read from a PB_WORK_BATON_V1."""
    caps = [str(c) for c in baton.get("required_capabilities") or [] if c]
    prereqs = [str(p) for p in baton.get("authority_prerequisites") or [] if p]
    granted = set(granted_capabilities or ())
    authorized = all(p in granted for p in prereqs)
    deps = [str(d) for d in baton.get("dependency_refs") or [] if d]
    ready = baton.get("current_stage") in READY_STAGES and not deps
    wid = str(baton.get("work_id") or baton.get("baton_id") or "")
    return {
        "work_id": wid,
        "domain_id": str(domain_id),
        "readiness": "READY" if ready else "BLOCKED",
        "dependency_state": "SATISFIED" if not deps else "UNSATISFIED",
        "authority_state": "ALLOW" if authorized else "DENY",
        "authority_refs": [f"BATON_AUTH:{p}" for p in prereqs if p in granted],
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": caps or ["IMPLEMENT"],
        "context_refs": [str(c) for c in baton.get("bounded_context_refs") or [] if c],
        "completion_criteria": ([str(c) for c in baton.get("completion_criteria") or [] if c]
                                or ["baton completed with a typed worker return"]),
        "checkpoint_requirement": {"kind": "BATON_CHECKPOINT", "required": True},
        "selection_vector": {"dimensions": ["priority"], "values": [priority]},
        "privacy_locality": "LOCAL_FIRST",
        "provider_runtime_constraints": {"required_providers": []},
        "collision_scope": [str(s) for s in baton.get("collision_scopes") or [] if s],
        "temporary_role": "GLOBAL_PORTFOLIO_WORKER",
        "service_function": "IMPLEMENTATION",
        "work_quantum": wid,
        "provenance_refs": [str(baton.get("baton_id"))],
        "source_baton_id": str(baton.get("baton_id")),
        "baton_state_version": int(baton.get("work_state_version") or 0),
    }


def build_catalog(es_or_repo, *, current_main_ref: str, domain_id: str = "FABRICA_ULTIMA",
                  priorities: dict | None = None, granted_capabilities=(),
                  stages=READY_STAGES) -> dict:
    """Catalog of ready work from the baton ledger; observed main = ``current_main_ref``."""
    if not isinstance(current_main_ref, str) or not current_main_ref:
        raise ValueError("current_main_ref is required")
    prio = dict(priorities or {})
    state = bm.load_state(bm._state_dir(es_or_repo))
    records = []
    for baton in state.get("batons", []):
        if baton.get("current_stage") not in stages:
            continue
        wid = str(baton.get("work_id") or baton.get("baton_id") or "")
        records.append(work_record_from_baton(baton, domain_id=domain_id,
                                              priority=prio.get(wid, 0),
                                              granted_capabilities=granted_capabilities))
    records.sort(key=lambda r: (-float((r["selection_vector"]["values"] or [0])[0]),
                                r["work_id"]))
    source_ref = cl.stable_id("BATON_LEDGER_CATALOG_SOURCE", {
        "state_version": state.get("state_version"),
        "batons": [r["source_baton_id"] for r in records]})
    return {
        "schema": CATALOG_SCHEMA,
        "status": "ACTIVE_CURRENT_PROJECTION",
        "catalog_id": cl.stable_id("PB_READY_CATALOG", {"main": current_main_ref,
                                                         "records": records}),
        "observed_main_ref": current_main_ref,
        "source_state_ref": source_ref,
        "work_records": records,
    }
