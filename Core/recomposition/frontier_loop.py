"""FRONTIER_LOOP — one automatic frontier → baton → hive cycle step for the estate (INCR-033).

``run_once(repo, ...)`` closes the loop the steward and the hive previously needed a human to
join:

  1. ``frontier.sync(repo)`` — rebuild the estate frontier from the steward / trace-gap /
     baton snapshots;
  2. ``frontier.materialise(repo, limit=…)`` — open work batons for the top actionable
     frontier items and cancel batons whose item closed;
  3. ensure the standing hive slot presence ``hive:slot:local`` is ACTIVE in the worker
     ledger (domain ``FABRICA_ULTIMA``, capability ``IMPLEMENT``) so ``slots_from_state``
     offers one slot to the local hive planner;
  4. plan — and only execute when a real provider is available:
       * ``provider_registry`` path supplied (or ``engine_state/providers.json`` exists) →
         build the provider with ``hive_cycle.provider_from_registry`` and run
         ``hive_cycle.run_cycle`` (capsules execute, typed returns complete the batons);
       * no provider → ``run_cycle(dry_run=True)``: plan only (``PLAN_ONLY``) so no baton
         is ever "completed" by a fake echo answer.

No claim, lease or authority is created beyond the baton ledger the queue already owns;
authority_effect: NONE.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from Core.coordination import coordinator_leases as cl
from Core.coordination import hive_cycle as hc
from Core.coordination import workers as wk
from Core.recomposition import frontier as fr

ENGINE = "FRONTIER_LOOP_R001"
SCHEMA = "fabrica.frontier_loop_result.v1"
HIVE_WORKER_ID = "hive:slot:local"
HIVE_SUBJECT_ID = "SUBJ:FU_HIVE"
HIVE_DOMAIN_ID = "FABRICA_ULTIMA"
HIVE_PRESENCE_TTL_S = 6 * 3600.0
DEFAULT_PROVIDER_REGISTRY = "engine_state/providers.json"
DEFAULT_MAIN_REF = "fu-estate@local"


def _expires(now: str, ttl_s: float) -> str:
    base = datetime.fromisoformat(now.replace("Z", "+00:00"))
    return (base.astimezone(timezone.utc) + timedelta(seconds=float(ttl_s))).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def ensure_hive_slot_presence(repo, *, now: str | None = None, ttl_s: float = HIVE_PRESENCE_TTL_S) -> dict:
    """Refresh the standing local hive-slot presence (ACTIVE → unchanged; else register)."""
    es = Path(repo) / "engine_state"
    now = now or cl.now_utc()
    ev = wk.evaluate(es, worker_id=HIVE_WORKER_ID, now_utc=now)
    if ev.get("status") == "ACTIVE":
        return ev
    check_in = {
        "schema": "PB_WORKER_CHECK_IN_V1", "worker_id": HIVE_WORKER_ID,
        "session_id": "FU_HIVE_SESSION", "process_id": "pid:local-hive-slot",
        "domain_scope": [HIVE_DOMAIN_ID], "supported_capabilities": ["IMPLEMENT"],
        "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
        "constraints": {"allowed_domains": [HIVE_DOMAIN_ID], "available_providers": [],
                        "denied_collision_scopes": []},
        "authority_granted": False,
    }
    return wk.register_or_refresh(
        es, worker_check_in=check_in, subject_id=HIVE_SUBJECT_ID, domain_id=HIVE_DOMAIN_ID,
        heartbeat_at_utc=now, expires_at_utc=_expires(now, ttl_s),
        capacity_profile={"worker_id": HIVE_WORKER_ID, "max_active_batons": 1,
                          "max_mutating_batons": 1})


def run_once(repo=None, *, limit: int = 5, provider_registry=None, provider_id: str | None = None,
             main_ref: str = DEFAULT_MAIN_REF, max_executions: int | None = None,
             now: str | None = None) -> dict:
    """One automatic frontier → baton → hive plan/execute step (plan-only without a provider)."""
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    es = repo / "engine_state"
    now = now or cl.now_utc()
    out = {"schema": SCHEMA, "engine": ENGINE, "authority_effect": "NONE"}
    queued = fr.sync(repo)
    made = fr.materialise(repo, limit=limit)
    presence = ensure_hive_slot_presence(repo, now=now)
    out.update(frontier={"ok": queued.get("ok"), "item_count": queued.get("item_count"),
                         "top": queued.get("top"), "projection_digest": queued.get("projection_digest")},
               materialise={"opened": made.get("opened_count"), "skipped": made.get("skipped"),
                            "cancelled": len(made.get("cancelled") or [])},
               presence={"worker_id": HIVE_WORKER_ID, "status": presence.get("status")})
    if presence.get("status") != "ACTIVE":
        out.update(status="FAIL_CLOSED", reason="HIVE_SLOT_PRESENCE_REFUSED")
        return out
    reg = Path(provider_registry) if provider_registry else (repo / DEFAULT_PROVIDER_REGISTRY)
    provider = None
    provider_info = {"kind": "none", "note": "plan-only: no provider registry configured"}
    if Path(reg).is_file():
        built = hc.provider_from_registry(reg, provider_id=provider_id)
        if built.get("status") == "PASS":
            provider = built["provider"]
            provider_info = {"kind": "registry", "provider_id": built.get("provider_id"),
                             "provider_kind": built.get("provider_kind")}
        else:
            provider_info = {"kind": "registry_refused", "reason": built.get("reason")}
    from Core.recomposition import scope_intents
    try:
        projection = scope_intents.projection(base=repo)
    except Exception:
        projection = {"schema": "PB_SESSION_CLERICAL_PROJECTION_V1", "status": "PASS",
                      "feed_revision": None, "active_work_intents": [], "terminal_work": [],
                      "collision_warnings": []}
    cycle = hc.run_cycle(
        es, hive_id="FU_STEWARD_HIVE", cycle_id="frontier-loop",
        current_main_ref=main_ref, domain_id=HIVE_DOMAIN_ID,
        projection=projection, provider=provider, dry_run=(provider is None),
        max_executions=max_executions, now_utc=now)
    out.update(provider=provider_info,
               cycle={"status": cycle.get("status"), "capsule_count": cycle.get("capsule_count"),
                      "executed": cycle.get("executed"), "returned": cycle.get("returned"),
                      "plan_status": cycle.get("plan_status"),
                      "plan_reason": cycle.get("plan_reason"),
                      "catalog_id": cycle.get("catalog_id")})
    # Frontier events + results from executed capsules feed the ported reconciliation chain:
    # a returned FRONTIER_ITEM capsule writes a WORK_COMPLETE event, a no-follow-on
    # EVIDENCE_PUBLISHED evaluation and a frontier_results/<work>.json record, then
    # frontier_terminal_reconciliation resolves the FRONTIER_ITEM in the frontier store and
    # frontier_result_reconciliation runs over the (empty) awaiting list.
    recon = {"events_written": 0, "results_dir": "frontier_results", "terminal": None,
             "result_reconciliation": None}
    try:
        from Core.coordination import frontier_result_reconciliation as frr
        from Core.coordination import frontier_terminal_reconciliation as ftr
        from Core.coordination.sqlite_store import ProjectBrainStore
        res_dir = es / "frontier_results"
        res_dir.mkdir(parents=True, exist_ok=True)
        events_path = es / "frontier_events.jsonl"
        events = []
        if events_path.is_file():
            events = [json.loads(x) for x in events_path.read_text(encoding="utf-8").splitlines()
                      if x.strip()]
        new_events = []
        for row in cycle.get("results") or []:
            wid = str(row.get("work_id") or "")
            if not wid.startswith("FRONTIER_ITEM:") or row.get("status") != "RETURNED":
                continue
            new_events.append({
                "schema": "FU_FRONTIER_EVENT_V1",
                "event_id": cl.stable_id("FU_FRONTIER_EVENT", {"work_id": wid,
                                                               "return_id": row.get("return_id"),
                                                               "main": main_ref}),
                "event_type": "WORK_COMPLETE", "work_id": wid, "observed_main_ref": main_ref,
                "authority_effect": "NONE", "return_id": row.get("return_id"),
                "result_ref": row.get("result_ref"), "ts": now})
            new_events.append({
                "schema": "FU_FRONTIER_EVENT_V1",
                "event_id": cl.stable_id("FU_FRONTIER_EVAL", {"work_id": wid,
                                                              "return_id": row.get("return_id")}),
                "event_type": "EVIDENCE_PUBLISHED", "observed_main_ref": main_ref,
                "authority_effect": "NONE", "frontier_evaluation_complete": True,
                "follow_on_candidates": [], "related_refs": [wid], "ts": now})
            safe = wid.replace(":", "_").replace("/", "_")
            (res_dir / f"{safe}.json").write_text(json.dumps({
                "schema": "FU_FRONTIER_RESULT_V1", "work_id": wid,
                "return_id": row.get("return_id"), "result_ref": row.get("result_ref"),
                "current_main_ref": main_ref, "recorded_at_utc": now}, indent=1), encoding="utf-8")
        if new_events:
            with events_path.open("a", encoding="utf-8") as fh:
                for ev in new_events:
                    fh.write(json.dumps(ev) + "\n")
            events.extend(new_events)
        recon["events_written"] = len(new_events)
        store = ProjectBrainStore(es / fr.STORE_NAME)
        term = ftr.reconcile_terminal_frontiers(store, events=events,
                                                current_main_ref=main_ref)
        recon["terminal"] = {"status": term.get("status"),
                             "frontiers_resolved": term.get("frontiers_resolved"),
                             "skipped": len(term.get("skipped") or [])}
        rr = frr.reconcile_missing_frontier_results(
            replenishment_state={"schema": "PB_COMPLETION_REPLENISHMENT_DRIVER_V1",
                                 "awaiting_frontier_results": []},
            events=events, current_main_ref=main_ref, frontier_result_dir=res_dir)
        recon["result_reconciliation"] = {"status": rr.get("status"),
                                          "written": len(rr.get("written") or [])}
    except Exception as exc:
        recon["error"] = f"{type(exc).__name__}: {exc}"[:120]
    out["reconciliation"] = recon
    out["status"] = ("PLAN_ONLY" if provider is None else cycle.get("status"))
    if cycle.get("status") == "FAIL_CLOSED":
        out["reason"] = cycle.get("reason")
    return out
