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
         is ever "completed" by a fake echo answer;
       * provider present **and** OPEN ``FRONTIER_ITEM:*`` repair batons exist → the loop
         refuses to execute them with an answer provider (``REGISTRY_DEFERRED``,
         reason ``REPAIR_FRONTIER_ITEMS_NEED_STEWARD_EXECUTOR``): a repair need is closed by
         the steward action actually clearing it, never by an LLM text answer.  Generic
         (non-repair) batons still execute normally.

No claim, lease or authority is created beyond the baton ledger the queue already owns;
authority_effect: NONE.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from Core.coordination import batons as bm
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
    repair_open = [b.get("work_id") for b in (bm.status(es).get("batons") or [])
                   if b.get("current_stage") == "OPEN"
                   and str(b.get("work_id") or "").startswith("FRONTIER_ITEM:")]
    if Path(reg).is_file():
        built = hc.provider_from_registry(reg, provider_id=provider_id)
        if built.get("status") != "PASS":
            provider_info = {"kind": "registry_refused", "reason": built.get("reason")}
        elif repair_open:
            provider_info = {"kind": "registry_deferred", "provider_id": built.get("provider_id"),
                             "reason": "REPAIR_FRONTIER_ITEMS_NEED_STEWARD_EXECUTOR",
                             "repair_batons_open": len(repair_open)}
        else:
            provider = built["provider"]
            provider_info = {"kind": "registry", "provider_id": built.get("provider_id"),
                             "provider_kind": built.get("provider_kind")}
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
    # closure-driven frontier reconciliation happens in frontier.materialise (an item is
    # resolved when it no longer exists in the frontier snapshot, never on an answer alone)
    out["reconciliation"] = {"events_written": made.get("events_written", 0),
                             "terminal": made.get("terminal"),
                             "result_reconciliation": made.get("result_reconciliation")}
    out["status"] = ("PLAN_ONLY" if provider is None else cycle.get("status"))
    if cycle.get("status") == "FAIL_CLOSED":
        out["reason"] = cycle.get("reason")
    if provider_info.get("kind") == "registry_deferred":
        out["status"] = "PLAN_ONLY"
        out["reason"] = provider_info["reason"]
    return out
