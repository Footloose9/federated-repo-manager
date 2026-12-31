"""FRONTIER — Fabrica Ultima estate frontier built with the ported Project Brain chain (S7).

Turns the estate's live actionable queue into the S7 frontier chain's objects and persists
them through the prototype's durable store path:

  * **GOAL** — one root convergence goal (`goals.goal_object`): "Fabrica Ultima estate
    converged", success criteria = steward needs cleared + trace-gap gaps cleared, provenance
    = the estate snapshots it is derived from;
  * **FRONTIER_ITEMs** (`knowledge_frontier.frontier_object`):
      - steward needs (`engine_state/steward.json` → `needs`): ``RISK_SIGNAL`` when the need
        evidence reports failing tests, else ``BLOCKED_DEPENDENCY``;
      - trace-gap gaps (`engine_state/trace_gap.json` → `gaps`): ``INFORMATION_GAP``;
      - non-PASS godmode criteria (`trace_gap.json` → `verification`): ``UNVERIFIED_CLAIM``;
      - OPEN / FORK_CANDIDATE batons (baton ledger): ``LATENT_OPPORTUNITY`` (ready work);
  * persists GOAL + items into the FU ``ProjectBrainStore`` (``engine_state/frontier_store.db``)
    via the ported ``frontier_persistence.persist_goal`` / ``persist_frontier_item``, reads
    the durable projection back with ``load_frontier_projection``, and ranks the current
    items by the ported ``knowledge_frontier.classify_value`` value band and the scheduler's
    priority-tuple order (``knowledge_frontier`` / ``frontier_scheduler`` semantics);
  * writes ``engine_state/frontier_state.json`` (schema ``fabrica.frontier_state.v1``) — the
    CLI / HUD read model.  The store keeps superseded items as history; ``ranked`` is the
    current frontier only and ``store_history_count`` reports the difference.

Deterministic ids ``FRONTIER:FU:<source>:<key>``; value vectors are fixed per-kind presets
with all 13 ``VALUE_DIMENSIONS`` present in 0..1.  authority_effect: NONE — a frontier item
is a question, gap or ready work; nothing here claims, leases or executes.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import coordinator_leases as cl
from Core.coordination import frontier_persistence as fp
from Core.coordination import goals as g_mod
from Core.coordination import knowledge_frontier as kf
from Core.coordination.sqlite_store import ProjectBrainStore

ENGINE = "FU_FRONTIER_R001"
SCHEMA = "fabrica.frontier_state.v1"
STATE_NAME = "frontier_state.json"
STORE_NAME = "frontier_store.db"
SUBJECT_ID = "SUBJ:FU_ESTATE"
DOMAIN_ID = "fu-estate"
GOAL_ID = "GOAL:FU_ESTATE_CONVERGENCE"
FRESH_S = 86400.0
AUTHORITY = "NONE"

_BASE_VECTOR = {d: 0.0 for d in kf.VALUE_DIMENSIONS}
_PRESETS = {
    "RISK_SIGNAL": dict(goal_relevance=1.0, dependency_leverage=0.7, decision_impact=0.8,
                        time_sensitivity=0.8, uncertainty_reduction=0.5, evidence_reliability=0.5,
                        reversibility=0.7, privacy_security_cost=0.05,
                        acquisition_computational_cost=0.2),
    "BLOCKED_DEPENDENCY": dict(goal_relevance=1.0, dependency_leverage=0.8, decision_impact=0.7,
                               time_sensitivity=0.6, uncertainty_reduction=0.5,
                               evidence_reliability=0.8, reversibility=0.8, uniqueness=0.4,
                               privacy_security_cost=0.02,
                               acquisition_computational_cost=0.1),
    "INFORMATION_GAP": dict(goal_relevance=0.9, dependency_leverage=0.6, decision_impact=0.6,
                            uncertainty_reduction=0.8, evidence_reliability=0.4,
                            time_sensitivity=0.4, reversibility=0.9, privacy_security_cost=0.02,
                            acquisition_computational_cost=0.1),
    "UNVERIFIED_CLAIM": dict(goal_relevance=0.9, dependency_leverage=0.5, decision_impact=0.7,
                             uncertainty_reduction=0.7, evidence_reliability=0.3,
                             time_sensitivity=0.5, reversibility=0.8,
                             privacy_security_cost=0.02,
                             acquisition_computational_cost=0.15),
    "LATENT_OPPORTUNITY": dict(goal_relevance=0.8, dependency_leverage=0.5, decision_impact=0.5,
                               time_sensitivity=0.3, cross_domain_unlock_value=0.6,
                               uncertainty_reduction=0.4, evidence_reliability=0.7,
                               reversibility=0.9, privacy_security_cost=0.02,
                               acquisition_computational_cost=0.2),
}


def _utc(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(),
                                  timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _value_vector(kind: str) -> dict:
    v = dict(_BASE_VECTOR)
    v.update(_PRESETS.get(kind, {}))
    return v


_EFFECT_BY_KIND = {
    "RISK_SIGNAL": "repo.test",
    "UNVERIFIED_CLAIM": "repo.test",
    "INFORMATION_GAP": "repo.read",
    "BLOCKED_DEPENDENCY": "repo.write_reversible",
    "LATENT_OPPORTUNITY": "repo.write_reversible",
}


def fu_authority_decision(row: dict) -> dict:
    """The FU grant producer for frontier scheduling (Core/recomposition/authority.py).

    A frontier item is an item of the estate's own reversible self-maintenance, so the
    recorded-form self-grant for the mapped effect is the decision: ALLOW when
    ``authority.self_grant(effect, item)`` succeeds under the owner's standing authorization
    (``ledger.append_*``, ``repo.read``, ``repo.write_reversible``, ``repo.test`` …),
    REVIEW_REQUIRED when the mapped effect is protected (never self-granted), DENY when no
    mapping exists or the grant raises anything else.  No authority is created: the grant is
    a deterministic, revocable record of already-standing owner authorization.
    """
    kind = str(row.get("frontier_kind") or "")
    oid = str(row.get("object_id") or "")
    effect = _EFFECT_BY_KIND.get(kind)
    if effect is None:
        return {"decision": "DENY", "effect": None, "item": oid,
                "reason": "NO_SELF_GRANTABLE_EFFECT_MAPPING"}
    try:
        from Core.recomposition import authority as fu_auth
        grant = fu_auth.self_grant(effect, oid)
    except Exception as exc:
        # OwnerGrantRequired (protected effect) → the human gate decides; anything else denies.
        name = type(exc).__name__
        decision = "REVIEW_REQUIRED" if name == "OwnerGrantRequired" else "DENY"
        return {"decision": decision, "effect": effect, "item": oid, "reason": name}
    return {"decision": "ALLOW", "effect": effect, "item": oid,
            "grant_id": grant.get("grant_id"), "base": grant.get("base"),
            "kind": "delegated_self_grant", "widens_scope": False}


def _priority_key(item: dict) -> tuple:
    """Same ordering as knowledge_frontier.scheduler_frontier_candidate's priority tuple."""
    vv = item.get("value_vector") or {}
    band = kf.classify_value(vv)
    band_rank = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}.get(band.get("value_band"), 0)

    def n(name):
        val = vv.get(name)
        return 0.0 if val is None else float(val)
    return (band_rank, n("time_sensitivity"), n("dependency_leverage"), n("goal_relevance"),
            n("decision_impact"), n("conflict_resolution_value"),
            n("cross_domain_unlock_value"), -n("privacy_security_cost"),
            -n("acquisition_computational_cost"), n("reversibility"))


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _short(obj, limit: int = 140) -> str:
    try:
        text = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        text = str(obj)
    return text[:limit]


def read_inputs(repo) -> dict:
    """The FU snapshots the frontier is derived from (read-only)."""
    es = Path(repo) / "engine_state"
    steward = _read_json(es / "steward.json")
    trace = _read_json(es / "trace_gap.json")
    try:
        bstat = bm.status(es)
    except Exception:
        bstat = {}
    return {"steward": steward, "trace": trace, "batons": bstat}


def build_goal() -> dict | None:
    res = g_mod.goal_object(
        object_id=GOAL_ID, subject_id=SUBJECT_ID, domain_id=DOMAIN_ID,
        objective="Fabrica Ultima estate converged: steward needs cleared, trace-gap gaps "
                  "cleared, godmode criteria PASS",
        goal_kind="CORE_CONSTITUTIONAL_INVARIANT",
        provenance=["engine_state/steward.json", "engine_state/trace_gap.json",
                    "engine_state/baton_state.json"],
        success_criteria=["steward.needs_after == []", "trace_gap.gaps == []",
                          "godmode tally all PASS"],
        privacy_class="PROJECT_PRIVATE", epistemic_class="DECISION")
    return res.get("object") if res.get("status") == "PASS" else None


def build_items(inputs: dict) -> list:
    """Frontier items from steward needs, trace gaps, non-PASS criteria and ready batons."""
    items: list = []
    steward = inputs.get("steward") or {}
    trace = inputs.get("trace") or {}
    for need in steward.get("needs") or []:
        action = str(need.get("action") or "")
        if not action:
            continue
        ev = need.get("evidence") or {}
        kind = "RISK_SIGNAL" if ("tests_failing" in ev or ev.get("returncode")) else "BLOCKED_DEPENDENCY"
        obj = kf.frontier_object(
            object_id=f"FRONTIER:FU:NEED:{action}", subject_id=SUBJECT_ID, domain_id=DOMAIN_ID,
            frontier_kind=kind,
            statement=f"steward repair need '{action}' outstanding: {_short(ev)}",
            provenance=[f"engine_state/steward.json#needs.{action}"],
            privacy_class="PROJECT_PRIVATE", epistemic_class="OBSERVATION",
            value_vector=_value_vector(kind), goal_refs=[GOAL_ID])
        if obj.get("status") == "PASS":
            obj["object"]["work_quantum"] = f"FRONTIER_ITEM:{obj['object']['object_id']}"
            items.append(obj["object"])
    for gap in trace.get("gaps") or []:
        gid = str(gap.get("id") or "")
        if not gid:
            continue
        kind = "INFORMATION_GAP"
        statement = (f"trace gap {gid} ({gap.get('kind')}): "
                     f"{gap.get('predicted_criterion') or gap.get('predicted_effect') or gap.get('source') or ''}")[:200]
        obj = kf.frontier_object(
            object_id=f"FRONTIER:FU:GAP:{gid}", subject_id=SUBJECT_ID, domain_id=DOMAIN_ID,
            frontier_kind=kind, statement=statement,
            provenance=["engine_state/trace_gap.json#gaps"],
            privacy_class="PROJECT_PRIVATE", epistemic_class="OBSERVATION",
            value_vector=_value_vector(kind), goal_refs=[GOAL_ID])
        if obj.get("status") == "PASS":
            obj["object"]["work_quantum"] = f"FRONTIER_ITEM:{obj['object']['object_id']}"
            items.append(obj["object"])
    for name, status in sorted((trace.get("verification") or {}).items()):
        if status == "PASS":
            continue
        kind = "UNVERIFIED_CLAIM"
        obj = kf.frontier_object(
            object_id=f"FRONTIER:FU:CRITERION:{name}", subject_id=SUBJECT_ID, domain_id=DOMAIN_ID,
            frontier_kind=kind,
            statement=f"godmode criterion '{name}' is {status} in the trace-gap snapshot",
            provenance=["engine_state/trace_gap.json#verification"],
            privacy_class="PROJECT_PRIVATE", epistemic_class="OBSERVATION",
            value_vector=_value_vector(kind), goal_refs=[GOAL_ID])
        if obj.get("status") == "PASS":
            obj["object"]["work_quantum"] = f"FRONTIER_ITEM:{obj['object']['object_id']}"
            items.append(obj["object"])
    for baton in (inputs.get("batons") or {}).get("batons") or []:
        if baton.get("current_stage") not in ("OPEN", "FORK_CANDIDATE"):
            continue
        bid = str(baton.get("baton_id") or "")
        if not bid:
            continue
        kind = "LATENT_OPPORTUNITY"
        obj = kf.frontier_object(
            object_id=f"FRONTIER:FU:BATON:{bid}", subject_id=SUBJECT_ID, domain_id=DOMAIN_ID,
            frontier_kind=kind,
            statement=f"ready baton {baton.get('work_id')}: {baton.get('objective')}"[:200],
            provenance=["engine_state/baton_state.json"],
            privacy_class="PROJECT_PRIVATE", epistemic_class="OBSERVATION",
            value_vector=_value_vector(kind), goal_refs=[GOAL_ID])
        if obj.get("status") == "PASS":
            obj["object"]["work_quantum"] = f"FRONTIER_ITEM:{obj['object']['object_id']}"
            items.append(obj["object"])
    return items


def sync(repo=None) -> dict:
    """Derive, persist and rank the FU estate frontier; writes engine_state/frontier_state.json."""
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    es = repo / "engine_state"
    es.mkdir(parents=True, exist_ok=True)
    inputs = read_inputs(repo)
    goal = build_goal()
    if goal is None:
        return {"engine": ENGINE, "ok": False, "reason": "GOAL_BUILD_FAILED", "authority_effect": AUTHORITY}
    items = build_items(inputs)
    store = ProjectBrainStore(es / STORE_NAME)
    store.initialize()
    fp.persist_goal(store, goal)
    for item in items:
        fp.persist_frontier_item(store, item)
    proj = fp.load_frontier_projection(store, subject_id=SUBJECT_ID, domain_id=DOMAIN_ID)
    persisted = proj.get("objects") or []
    # the ported authority-scoped durable projection: reports which domains currently hold
    # RETRIEVE authority over the durable frontier (the estate read model below does not
    # depend on it, but the frontier chain's custody-gated view is exercised here).
    durable = {"authority": [], "visible_frontier_items": None}
    try:
        from Core.coordination.frontier_projection import resolve_durable_frontier_projections
        dp = resolve_durable_frontier_projections(
            store, actor_id="FU_FRONTIER", subject_id=SUBJECT_ID, domains=[DOMAIN_ID],
            request_id="FU_FRONTIER_SYNC")
        durable["authority"] = [
            [d.get("domain_id"), d.get("decision"), d.get("reason_code")]
            for d in (dp.get("authority_projection") or {}).get("domains") or []]
        durable["visible_frontier_items"] = sum(
            len(d.get("object_refs") or [])
            for d in (dp.get("frontier_projection") or {}).get("domains") or [])
        durable["note"] = ("durable projection is gated by current RETRIEVE authority; the "
                          "estate read model above uses the direct store projection")
    except Exception as exc:
        durable["error"] = f"{type(exc).__name__}: {exc}"[:120]
    by_id = {o.get("object_id"): o for o in persisted}
    current_ids = [it["object_id"] for it in items]
    missing = [i for i in current_ids if i not in by_id]
    ranked = sorted((by_id[i] for i in current_ids if i in by_id), key=_priority_key, reverse=True)
    ranked_view = [{
        "object_id": it["object_id"], "frontier_kind": it.get("frontier_kind"),
        "statement": it.get("statement"),
        "value_band": (kf.classify_value(it.get("value_vector")) or {}).get("value_band"),
        "goal_refs": list(it.get("goal_refs") or []),
        "provenance": list(it.get("provenance") or []),
    } for it in ranked]
    counts: dict = {}
    for it in ranked:
        k = it.get("frontier_kind") or "UNKNOWN"
        counts[k] = counts.get(k, 0) + 1
    # S7 scheduler pass over the top items through the ported frontier_scheduler: goal
    # relevance re-evaluation, dependency propagation, readiness, authority/value band and
    # worker discovery (FU presence registry).  authority_decision is DENY because the estate
    # has no frontier authority grants yet — an honest NOT_AUTHORIZED / HIGH_VALUE_BUT_NOT_
    # AUTHORIZED verdict, never an invented ALLOW.
    scheduler: dict = {"status": "SKIPPED", "items": []}
    try:
        from Core.coordination import frontier_scheduler as fs
        from Core.coordination import workers as wkm
        goal_state = {"objects": {goal["object_id"]: goal}}
        try:
            reg = wkm.registry(es, now_utc=_utc())
            workers_list = reg.get("workers") or []
        except Exception:
            workers_list = []
        sched_items = []
        for row in ranked[:5]:
            item = by_id.get(row["object_id"])
            if item is None:
                continue
            dec = fu_authority_decision(item)
            res = fs.propagate_new_knowledge(
                item=item, goal_state=goal_state, dependencies=[], satisfied_refs=[],
                authority_refs=[], authority_decision=dec["decision"], workers=workers_list,
                required_capability=None)
            sched_items.append({
                "object_id": item["object_id"], "status": res.get("status"),
                "reason": res.get("reason"),
                "authority_decision": dec["decision"], "effect": dec.get("effect"),
                "grant_id": dec.get("grant_id"),
                "value_band": (res.get("candidate") or {}).get("value_band"),
                "eligible_worker_ids": res.get("eligible_worker_ids") or [],
                "stages": [t.get("stage") for t in res.get("causal_trace") or []],
            })
        scheduler = {"status": "PASS",
                     "authority_source": "Core.recomposition.authority.self_grant",
                     "worker_count": len(workers_list), "items": sched_items,
                     "note": "decision comes from the FU authority self-grant for the mapped "
                             "reversible effect; protected effects stay REVIEW_REQUIRED"}
    except Exception as exc:
        scheduler = {"status": "ERROR", "error": f"{type(exc).__name__}: {exc}"[:120],
                     "items": []}
    state = {
        "schema": SCHEMA, "engine": ENGINE, "measured_at_utc": _utc(), "measured_epoch": time.time(),
        "goal": {"object_id": goal["object_id"], "objective": goal["objective"],
                 "success_criteria": goal["success_criteria"]},
        "store": STORE_NAME, "store_object_count": len(persisted),
        "store_history_count": max(0, len(persisted) - len(ranked)),
        "item_count": len(ranked), "counts": counts, "ranked": ranked_view,
        "top": [r["object_id"] for r in ranked_view[:5]],
        "missing_in_store": missing,
        "projection_digest": cl.stable_id("FU_FRONTIER_PROJECTION", {
            "goal": GOAL_ID,
            "items": [(r["object_id"], r["frontier_kind"], r["statement"]) for r in ranked_view]}),
        "durable_projection": durable,
        "scheduler": scheduler,
        "authority_effect": AUTHORITY,
    }
    path = es / STATE_NAME
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=False), encoding="utf-8")
    os.replace(tmp, path)
    return {"schema": SCHEMA, "engine": ENGINE, "ok": True, "state_path": str(path),
            "measured_at_utc": state["measured_at_utc"], "goal_id": GOAL_ID,
            "item_count": len(ranked), "counts": counts, "top": ranked_view[:5],
            "scheduler": {"status": scheduler.get("status"),
                          "items": [(i["object_id"], i.get("status")) for i in scheduler.get("items") or []]},
            "store_object_count": len(persisted),
            "store_history_count": state["store_history_count"],
            "missing_in_store": missing, "projection_digest": state["projection_digest"],
            "authority_effect": AUTHORITY}


def status(repo=None) -> dict:
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    path = repo / "engine_state" / STATE_NAME
    out = {"engine": ENGINE, "schema": SCHEMA, "present": False, "fresh": False,
           "authority_effect": AUTHORITY}
    if not path.is_file():
        return out
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"[:120]
        return out
    age = time.time() - float(st.get("measured_epoch") or 0)
    out.update(present=True, measured_at_utc=st.get("measured_at_utc"), age_s=round(age, 1),
               fresh=age <= FRESH_S, goal_id=(st.get("goal") or {}).get("object_id"),
               item_count=st.get("item_count"), counts=st.get("counts"),
               top=st.get("top"), projection_digest=st.get("projection_digest"),
               store_object_count=st.get("store_object_count"),
               store_history_count=st.get("store_history_count"),
               scheduler_status=(st.get("scheduler") or {}).get("status"),
               scheduler_verdicts={i.get("object_id"): i.get("status")
                                   for i in (st.get("scheduler") or {}).get("items") or []})
    return out


# ---------------------------------------------------------------------------- batons

_MATERIALISE_KINDS = ("RISK_SIGNAL", "BLOCKED_DEPENDENCY", "INFORMATION_GAP", "UNVERIFIED_CLAIM")


def _item_key(object_id: str) -> str:
    return str(object_id).replace("FRONTIER:FU:", "").replace(":", "-")


def materialise(repo=None, *, limit: int = 5, main_ref: str = "fu-estate@local") -> dict:
    """Turn the top current frontier items into work batons; cancel batons whose item closed.

    One baton per open item (``work_id = FRONTIER_ITEM:<object_id>``) unless the item is
    already covered: a steward need covered by a ``STEWARD_ACTION:<action>`` baton (any
    stage except CANCELLED), an existing ``FRONTIER_ITEM:<object_id>`` baton, or a
    ``LATENT_OPPORTUNITY`` item (it is already a ready baton).  ``limit`` bounds the new
    batons opened per call, in ranked order.  Batons whose item is no longer in the current
    frontier and that are OPEN/FORK_CANDIDATE/ACTIVE (held by the frontier materialiser
    worker ``frontier:fu``) are cancelled with reason ``frontier_item_closed``.
    """
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    es = repo / "engine_state"
    st = _read_json(es / STATE_NAME)
    ranked = st.get("ranked") or []
    current_ids = {r.get("object_id") for r in ranked}
    state = bm.load_state(es)
    all_batons = state.get("batons", [])
    by_work = {}
    steward_actions = set()
    for b in all_batons:
        wid = str(b.get("work_id") or "")
        by_work.setdefault(wid, []).append(b)
        if wid.startswith("STEWARD_ACTION:"):
            if b.get("current_stage") != "CANCELLED":
                steward_actions.add(wid.split("STEWARD_ACTION:", 1)[1])
    opened, skipped, cancelled = [], 0, []
    for row in ranked:
        oid = str(row.get("object_id") or "")
        kind = row.get("frontier_kind")
        if kind == "LATENT_OPPORTUNITY":
            skipped += 1
            continue
        if kind not in _MATERIALISE_KINDS:
            skipped += 1
            continue
        if oid.startswith("FRONTIER:FU:NEED:"):
            action = oid.split("FRONTIER:FU:NEED:", 1)[1]
            if action in steward_actions or any(
                    b.get("current_stage") != "CANCELLED" for b in by_work.get(f"STEWARD_ACTION:{action}", [])):
                skipped += 1
                continue
        wid = f"FRONTIER_ITEM:{oid}"
        existing = [b for b in by_work.get(wid, []) if b.get("current_stage") != "CANCELLED"]
        if existing:
            skipped += 1
            continue
        if len(opened) >= max(0, int(limit)):
            continue
        res = bm.open_baton(
            es, work_id=wid, objective=str(row.get("statement") or oid)[:200],
            collision_scopes=[f"frontier:{_item_key(oid)}"], required_capabilities=["IMPLEMENT"],
            bounded_context_refs=[f"CTX:{oid}"],
            completion_criteria=[f"frontier item no longer open: {oid}"],
            source_refs=["engine_state/frontier_state.json"])
        if res.get("status") == "BATON_OPEN":
            opened.append(res["baton"]["baton_id"])
    # reconcile: cancel frontier-materialised batons whose item is gone, and record the
    # closure as a frontier event so the ported terminal result reconciliation resolves the
    # FRONTIER_ITEM in the frontier store (closure is the proof; an LLM answer is not).
    closed_events = []
    ts = _utc()
    for b in all_batons:
        wid = str(b.get("work_id") or "")
        if not wid.startswith("FRONTIER_ITEM:"):
            continue
        oid = wid.split("FRONTIER_ITEM:", 1)[1]
        if b.get("current_stage") not in ("OPEN", "FORK_CANDIDATE"):
            continue
        if oid in current_ids:
            # item still open: only a duplicate covered by the steward's own action baton closes
            if oid.startswith("FRONTIER:FU:NEED:"):
                action = oid.split("FRONTIER:FU:NEED:", 1)[1]
                if action in steward_actions:
                    r = bm.cancel(es, b["baton_id"], reason="covered_by_steward_action")
                    if r.get("status") == "BATON_CANCELLED":
                        cancelled.append(b["baton_id"])
            continue
        # item left the frontier snapshot → closed; record the closure event
        r = bm.cancel(es, b["baton_id"], reason="frontier_item_closed")
        if r.get("status") == "BATON_CANCELLED":
            cancelled.append(b["baton_id"])
            closed_events.append((wid, b["baton_id"]))
    terminal, result_recon, events_written = None, None, 0
    if closed_events:
        try:
            from Core.coordination import frontier_result_reconciliation as frr
            from Core.coordination import frontier_terminal_reconciliation as ftr
            from Core.coordination.sqlite_store import ProjectBrainStore
            events_path = es / "frontier_events.jsonl"
            events = []
            if events_path.is_file():
                events = [json.loads(x) for x in events_path.read_text(encoding="utf-8").splitlines()
                          if x.strip()]
            new_events = []
            for wid, bid in closed_events:
                new_events.append({
                    "schema": "FU_FRONTIER_EVENT_V1",
                    "event_id": cl.stable_id("FU_FRONTIER_EVENT", {"work_id": wid, "baton": bid}),
                    "event_type": "WORK_COMPLETE", "work_id": wid,
                    "observed_main_ref": main_ref, "authority_effect": "NONE",
                    "baton_id": bid, "ts": ts})
                new_events.append({
                    "schema": "FU_FRONTIER_EVENT_V1",
                    "event_id": cl.stable_id("FU_FRONTIER_EVAL", {"work_id": wid, "baton": bid}),
                    "event_type": "EVIDENCE_PUBLISHED", "observed_main_ref": main_ref,
                    "authority_effect": "NONE", "frontier_evaluation_complete": True,
                    "follow_on_candidates": [], "related_refs": [wid], "ts": ts})
            with events_path.open("a", encoding="utf-8") as fh:
                for ev in new_events:
                    fh.write(json.dumps(ev) + "\n")
            events.extend(new_events)
            events_written = len(new_events)
            store = ProjectBrainStore(es / STORE_NAME)
            store.initialize()
            term = ftr.reconcile_terminal_frontiers(store, events=events,
                                                    current_main_ref=main_ref)
            terminal = {"status": term.get("status"),
                        "frontiers_resolved": term.get("frontiers_resolved"),
                        "skipped": len(term.get("skipped") or [])}
            res_dir = es / "frontier_results"
            res_dir.mkdir(parents=True, exist_ok=True)
            rr = frr.reconcile_missing_frontier_results(
                replenishment_state={"schema": "PB_COMPLETION_REPLENISHMENT_DRIVER_V1",
                                     "awaiting_frontier_results": []},
                events=events, current_main_ref=main_ref, frontier_result_dir=res_dir)
            result_recon = {"status": rr.get("status"), "written": len(rr.get("written") or [])}
        except Exception as exc:
            terminal = {"status": "ERROR", "error": f"{type(exc).__name__}: {exc}"[:160]}
    return {"engine": ENGINE, "ok": True, "opened": opened, "opened_count": len(opened),
            "skipped": skipped, "cancelled": cancelled, "item_count": len(current_ids),
            "events_written": events_written, "terminal": terminal,
            "result_reconciliation": result_recon,
            "authority_effect": AUTHORITY}
