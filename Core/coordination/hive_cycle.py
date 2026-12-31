"""HIVE_CYCLE — run one local-hive cycle on the FU estate (S6 item 5, first wiring).

The chain wired here: baton ledger (ready work) → estate catalog → presence slots → ported
``plan_local_hive`` → ported ``execute_hive_capsule`` over a provider → FU typed worker
return (``worker_returns.record_worker_return``) → baton COMPLETE.

Worker identity: the planner builds a capsule with worker_id
``PB_WORKER:HIVE:<hive_id>:<slot_id>``.  For the cycle to own the baton and record the
return, ``run_cycle`` registers a derived hive-slot presence for that worker_id in the
worker-presence ledger (deterministic check-in built from the capsule: domain, supported
capabilities, available providers, collision scopes; TTL = ``presence_ttl_s``), activates
the source baton for it, executes the capsule, and records the typed return with the
capsule execution result as ``result_ref`` plus its answer SHA-256 as evidence.

Bounded context: the default materializer turns the capsule's ``context_refs`` into
PROJECT_PRIVATE context items whose content is the ref string itself — it never invents
estate file content; a caller may pass a real ``context_materializer``.

Statuses: PASS when every planned capsule was executed and its return recorded; PARTIAL
when some capsule failed validation/execution/return; FAIL_CLOSED on a plan failure.
authority_effect: NONE — execution results only, no authority granted.
"""
from __future__ import annotations

import shlex
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import batons as bm
from . import coordinator_leases as cl
from . import estate_catalog as ec
from . import hive as hv
from . import worker_returns as wr
from . import workers as wk
from .hive_capsule_executor import execute_hive_capsule

ENGINE = "HIVE_CYCLE_R001"
SCHEMA = "FABRICA_HIVE_CYCLE_RESULT_V1"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_context_materializer(capsule: dict) -> list:
    """Bounded context items = the capsule's context refs (content is the ref itself)."""
    env = capsule.get("context_envelope") or {}
    domain = env.get("domain_id")
    return [{"domain_id": domain, "privacy_class": "PROJECT_PRIVATE",
             "source_ids": [ref], "content": str(ref)}
            for ref in env.get("context_refs") or []]


def _register_hive_presence(es, capsule: dict, *, subject_id: str, ttl_s: float, now: str):
    env = capsule.get("context_envelope") or {}
    worker_id = capsule["worker_id"]
    domain = str(env.get("domain_id") or "")
    check_in = {
        "schema": "PB_WORKER_CHECK_IN_V1",
        "worker_id": worker_id,
        "session_id": capsule.get("session_id") or f"PB_SESSION:HIVE:{capsule.get('cycle_id')}",
        "process_id": capsule.get("process_id") or f"PB_PROCESS:HIVE:{capsule.get('cycle_id')}",
        "domain_scope": [domain],
        "supported_capabilities": list(capsule.get("supported_capabilities") or ["IMPLEMENT"]),
        "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
        "constraints": {
            "allowed_domains": [domain],
            "available_providers": list(capsule.get("available_providers") or []),
            "denied_collision_scopes": [],
            "privacy_locality": "LOCAL_FIRST",
        },
        "authority_granted": False,
    }
    base = datetime.fromisoformat(now.replace("Z", "+00:00"))
    expires = _iso(base + timedelta(seconds=float(ttl_s)))
    return wk.register_or_refresh(
        es, worker_check_in=check_in, subject_id=subject_id, domain_id=domain,
        heartbeat_at_utc=now, expires_at_utc=expires,
        capacity_profile={"worker_id": worker_id, "max_active_batons": 1,
                          "max_mutating_batons": 1})


def run_cycle(es_or_repo, *, hive_id: str, cycle_id: str, current_main_ref: str,
              provider=None, subject_id: str = "SUBJ:FU_ESTATE",
              domain_id: str = "FABRICA_ULTIMA", granted_capabilities=(),
              priorities: dict | None = None, projection: dict | None = None,
              max_active_slots: int | None = None, dry_run: bool = False,
              presence_ttl_s: float = 300.0, context_materializer=None,
              max_executions: int | None = None, now_utc: str | None = None) -> dict:
    """Plan (and unless dry_run, execute + record returns for) one local-hive cycle."""
    now = now_utc or cl.now_utc()
    plan = hv.plan_from_estate(
        es_or_repo, hive_id=hive_id, cycle_id=cycle_id, current_main_ref=current_main_ref,
        domain_id=domain_id, granted_capabilities=granted_capabilities, priorities=priorities,
        projection=projection, max_active_slots=max_active_slots)
    out = {"schema": SCHEMA, "engine": ENGINE, "hive_id": hive_id, "cycle_id": cycle_id,
           "plan_status": plan.get("status"), "plan_reason": plan.get("reason"),
           "capsule_count": plan.get("capsule_count"),
           "capsule_ids": [c.get("capsule_id") for c in plan.get("capsules") or []],
           "catalog_id": plan.get("catalog_id"), "dry_run": bool(dry_run),
           "executed": 0, "returned": 0, "results": [],
           "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}
    if plan.get("status") != "PASS":
        out["status"] = "FAIL_CLOSED"
        return out
    if dry_run:
        out["status"] = "PLAN_ONLY"
        return out
    if provider is None:
        out["status"] = "FAIL_CLOSED"
        out["reason"] = "PROVIDER_REQUIRED"
        return out
    materializer = context_materializer or default_context_materializer
    es = bm._state_dir(es_or_repo)
    catalog = ec.build_catalog(es, current_main_ref=current_main_ref, domain_id=domain_id,
                               priorities=priorities, granted_capabilities=granted_capabilities)
    by_work = {r["work_id"]: r for r in catalog["work_records"]}
    capsules = plan.get("capsules") or []
    if max_executions is not None:
        capsules = capsules[:max(0, int(max_executions))]
    failed = 0
    for capsule in capsules:
        rec = by_work.get(capsule.get("work_id")) or {}
        baton_id = rec.get("source_baton_id")
        row = {"work_id": capsule.get("work_id"), "baton_id": baton_id,
               "capsule_id": capsule.get("capsule_id"), "worker_id": capsule.get("worker_id")}
        if not baton_id:
            row["status"] = "NO_SOURCE_BATON"
            failed += 1
            out["results"].append(row)
            continue
        pres = _register_hive_presence(es, capsule, subject_id=subject_id,
                                       ttl_s=presence_ttl_s, now=now)
        if pres.get("status") != "ACTIVE":
            row["status"] = "PRESENCE_REFUSED"
            row["reason"] = pres.get("reason")
            failed += 1
            out["results"].append(row)
            continue
        baton = bm.get(es, baton_id)
        if baton.get("current_stage") in ("OPEN", "FORK_CANDIDATE"):
            act = bm.activate(es, baton_id, worker=capsule["worker_id"])
            if act.get("status") != "BATON_ACTIVE":
                row["status"] = "ACTIVATION_REFUSED"
                row["reason"] = act.get("reason")
                failed += 1
                out["results"].append(row)
                continue
        elif not (baton.get("current_stage") == "ACTIVE"
                  and baton.get("holder") == capsule["worker_id"]):
            row["status"] = "BATON_NOT_AVAILABLE"
            row["baton_stage"] = baton.get("current_stage")
            failed += 1
            out["results"].append(row)
            continue
        try:
            exec_res = execute_hive_capsule(provider=provider, capsule=capsule,
                                            subject_id=subject_id,
                                            context_items=materializer(capsule))
        except Exception as exc:
            row["status"] = "EXECUTION_EXCEPTION"
            row["error"] = f"{type(exc).__name__}: {exc}"[:160]
            failed += 1
            out["results"].append(row)
            continue
        if exec_res.get("status") != "READY_FOR_VALIDATION":
            row["status"] = "EXECUTION_REFUSED"
            row["reason"] = exec_res.get("reason")
            failed += 1
            out["results"].append(row)
            continue
        out["executed"] += 1
        result_ref = f"capsule:{exec_res['execution_result_id']}"
        evidence = [exec_res["execution_result_id"]]
        if exec_res.get("answer_sha256"):
            evidence.append(f"answer_sha256:{exec_res['answer_sha256']}")
        ret = wr.record_worker_return(
            es, baton_id=baton_id, worker=capsule["worker_id"], result_ref=result_ref,
            evidence_refs=evidence, now_utc=now,
            summary=str(exec_res.get("answer") or "")[:200])
        row.update(execution_result_id=exec_res["execution_result_id"],
                   return_status=ret.get("status"), return_id=ret.get("return_id"),
                   result_ref=result_ref)
        if ret.get("status") == "RETURN_RECORDED":
            out["returned"] += 1
            row["status"] = "RETURNED"
        else:
            row["status"] = "RETURN_REFUSED"
            row["reason"] = ret.get("reason")
            failed += 1
        out["results"].append(row)
    out["status"] = "PASS" if (failed == 0 and len(out["results"]) == len(capsules)) else "PARTIAL"
    return out


def provider_from_registry(registry_path, *, provider_id: str | None = None,
                           command_resolver=None, secret_resolver=None,
                           policy=None) -> dict:
    """Build a JsonStdioProvider from the ported provider connection registry (S6).

    Uses the verbatim ``_select_provider_entry`` / ``_build_stdio_provider`` from the
    ported ``configured_hive_provider``.  Default ``command_resolver`` splits the entry's
    ``endpoint_ref`` with shlex (so endpoint_ref is the adapter command line).  Secrets are
    resolved only inside the adapter boundary (never returned here).
    """
    from . import configured_hive_provider as chp
    from . import provider_connection_manager as pcm
    try:
        registry = pcm.load_registry(Path(registry_path))
    except Exception as exc:
        return {"status": "FAIL_CLOSED", "reason": "PROVIDER_REGISTRY_UNREADABLE",
                "error": type(exc).__name__}
    sel = chp._select_provider_entry(registry, provider_id=provider_id)
    if sel.get("status") != "PASS":
        return sel
    pol = policy or chp.ProviderExecutionPolicy()
    resolver = command_resolver or (lambda ref: shlex.split(ref))
    built = chp._build_stdio_provider(sel["entry"], policy=pol, command_resolver=resolver,
                                      secret_resolver=secret_resolver)
    if built.get("status") != "PASS":
        return built
    return {"status": "PASS", "provider": built["provider"],
            "provider_id": built.get("provider_id"), "provider_kind": built.get("provider_kind"),
            "authority_effect": "NONE"}
