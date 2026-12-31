"""ASSIMILATION_LEDGER — reachable-vs-ported debt of the prototype-brain recovery (INCR-030).

Measures read-only from a live scan:

  * the coordination package — every module in ``Core/coordination``, and which of them are
    reachable from FU code by following ``Core.coordination`` imports from FU files (outside
    ``Core/coordination`` and ``Tests``) into the package's relative imports;
  * the Project Brain prototype inventory — every module under the checkout
    ``C:/Users/iamhu/OpenClaw/project-brain-control-plane/src/**`` with its line count,
    first docstring line, cluster, whether a same-named module exists in
    ``Core/coordination`` (aliases ``check_in``→``worker_check_in``,
    ``interface``→``worker_interface``), whether it is reachable, and whether all its
    ``src.*`` dependencies are already ported (``portable_now``);
  * the debt numbers: coordination reachable / unreachable, prototype ported / unported /
    reachable / portable_now.

``run()`` writes ``engine_state/pb_assimilation_ledger.json``; ``status()`` reads it back
(present, age, fresh, debt).  Rule from INCR-029 (F1): every new port names its FU entry
point — this ledger makes "ported but unreachable" visible so the debt cannot silently
grow.  authority_effect: NONE; read-only except the ledger write in ``run()``.
"""
from __future__ import annotations

import ast
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ENGINE = "ASSIMILATION_LEDGER_R001"
SCHEMA = "fu_pb_assimilation_ledger_v1"
LEDGER_NAME = "pb_assimilation_ledger.json"
FRESH_S = 86400.0
PROTO_ROOT = Path(os.environ.get("FU_PB_PROTO_ROOT") or
                  r"C:/Users/iamhu/OpenClaw/project-brain-control-plane")
ALIASES = {"check_in": "worker_check_in", "interface": "worker_interface"}
AUTHORITY = "NONE"

CLUSTERS = [
    ("frontier_goal_scheduler",
     r"^(goals|goal_closure|frontier_|control$|knowledge_frontier|current_nonempty_scheduler|"
     r"current_scheduler|dependencies|strategic_review|root_maintenance_frontier|"
     r"milestone_frontier|project_milestone|project_subtree_seed|self_hosted_platform|"
     r"self_hosted_ready|work_landscape|work_graph|work_taxonomy|work_priority|"
     r"stratified_work|ready_work_|managed_project|portfolio_self|"
     r"portal_conformance_work|portal_human_experience_work|human_query|"
     r"candidate_integration_work|goal_closure_work|current_source|"
     r"current_state_runtime|local_runtime_currentness|ready_work)"),
    ("baton_dispatch_task",
     r"^(baton_|dispatch_|task_|coordinator_lease|milestone_frontier_materialization|"
     r"local_validation_job|evidence_custody|worker_reselection|worker_continuity|"
     r"worker_role|role_adaptive|root_first|service_owned|universal_worker|"
     r"worker_presence|worker_return|ready_dispatch|work_field|portfolio_dispatch|"
     r"completion_replenishment|work_replenishment|foreman_|work_intent|"
     r"local_coordination|worker_capacity)"),
    ("hive_execution_runtime",
     r"^(local_hive|persistent_hive|hive_|configured_hive|provider_connection|json_stdio|"
     r"windows_host|runtime_coordination_watcher|runtime_watcher|runtime_epoch|"
     r"runtime_successor|runtime_retrieve|current_state_runtime|session_clerical|"
     r"session_continuation|session_intent|runtime_manifest|local_coordination_client|"
     r"local_provider_recovery)"),
    ("memory_epistemic_awareness",
     r"^(memory_|worker_focus_memory|adaptive_memory|epistemic_|metacognitive|"
     r"awareness_|anonymous_reply|privacy_shell|bounded_context|local_text|corrections|"
     r"forgetting|bounded$|vault$|backup$|encrypted_store$|sqlcipher|metadata_protection|"
     r"crypto_provider|key_|os_wrapping|telemetry$|rollback_floor|agentic_|capsules$)"),
    ("autonomy_validation",
     r"^(autonomous_|local_autonomy|local_evidence|native_candidate|"
     r"implementation_reconciliation|intake_oracle|oracle_handoff|capability_acquisition|"
     r"developer_mvp|m3_|m5_|reference_core|skill_conformance|validators$|state_cursor|"
     r"trace_context|retry_cancellation|worker_sdk)"),
    ("human_gates_support",
     r"^(deferred_human|human_gate|human_query|historical_human|human_product|"
     r"diagnostics_support|health_operator|support_operations|local_worktree_activity|"
     r"soho_|website_factory|hyperfabric)"),
    ("product_portal_commercial",
     r"^(local_alpha|local_developer_portal|local_portal_contract|operator_actions|"
     r"permission_denials|blueprint_control_center|portal_|product_profiles|"
     r"project_domain|commercial_|community_|free_community|private_beta|network_bridge|"
     r"cross_brain|candidate_activation|candidate_status|candidate_promotion|"
     r"distribution_ip|managed_brain|authority_epoch|authority_lease|gate2_|"
     r"production_readiness|merge_automation_policy)"),
]


# INCR-033: modules ported only to close a dependency (bootstrap / specialist / product
# glue) are declared reference — ported, tested, but not an active FU integration debt.
REFERENCE_MODULES = {
    "bounded": "export bounding helper pinned by S7 closure; no FU estate consumer",
    "bounded_context": "retrieval bounded context pinned by S7 closure; no FU estate consumer",
    "control": "Project Brain bootstrap/specialist control; FU uses its own control plane",
    "domain_module": "PB specialist registry contract; no FU specialist registry consumer",
    "projection": "PB security projection helper pinned by control; no FU estate consumer",
    "frontier_specialist_bridge": "PB bootstrap specialist bridge pinned by event processor",
    "frontier_event_processor": "PB exchange-promotion event pipeline; the FU estate produces "
                                "no exchange promotion events (retired as reference, INCR-035)",
    # INCR-036: the ProjectBrainStore-backed world is declared reference — its capabilities are
    # served on the FU estate by the ledger-native modules; these stay ported and tested here
    # (runnable when a store-backed flow is ever adopted) but are not active FU integration debt.
    "local_hive_service": "store-backed durable hive service; FU estate loop is frontier_loop + hive_cycle + hive",
    "local_hive_execution_loop": "store-backed capsule loop with presence sidecar; superseded by hive_cycle",
    "persistent_hive_execution": "store-backed persistent hive execution; superseded by hive_cycle + frontier_loop",
    "local_coordination_bridge": "store-backed coordination bridge (SQLite); FU coordinates through JSON-ledger Core.coordination",
    "worker_presence_sidecar": "SQLite presence sidecar; FU presence ledger is Core.coordination.workers",
    "worker_presence_enforcement": "store-backed presence enforcement; FU presence is evaluated by workers.evaluate/registry",
    "universal_worker_presence": "store-backed universal presence projection; superseded by workers.py + hive slots",
    "worker_presence": "prototype store worker presence; FU canon is Core.coordination.workers",
    "session_clerical_projection": "store-backed session projection; FU projection is scope_intents.projection",
    "runtime_epoch_attachment_projection": "PB runtime-epoch manifest attachment; FU has its own continuation/witness anchoring",
    "windows_host_resources": "PB host resource observation; no FU estate consumer (hive_cycle uses no host budget)",
    "work_intent_presence_binding": "store-backed intent->presence binding; FU binds batons/claims through batons.py + scope_leases",
    "task_claims": "store-backed task claims; FU work claims are scope_leases (WORK_ITEM leases)",
    "task_lease_frontier": "store-backed task lease frontier; FU lease surfaces are driver_leases + scope_leases + lease_reconcile",
    "worker_return": "store-backed typed return custody (TASK/LEASE store); FU canon is worker_returns on the baton ledger",
    "frontier_authority": "PB store authority helper (scoped capability strings); FU authority is Core.recomposition.authority.self_grant",
    "frontier_evaluation_result": "PB frontier evaluation answer parser for store events; no FU event source",
    "hive_catalog_source_guard": "store-bundle source-currentness guard; FU frontier/catalog are derived from live estate snapshots",
    "current_source_state_bundle": "PB current-source SQLite bundle; no FU store-bundle consumer",
    "ready_work_source": "PB store Ready-Work materialisation; FU ready work is estate_catalog from the baton ledger",
    "work_replenishment": "store-backed completion replenishment; superseded by frontier_loop re-sync + materialise",
    "completion_replenishment_driver": "store-backed replenishment driver; superseded by frontier_loop",
    "portfolio_intent_liveness": "store-backed portfolio intent liveness; FU intent liveness is scope_intents + lease_reconcile",
    "work_field": "PB honeycomb work-field projection; no FU estate consumer",
}


def _utc(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(),
                                  timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cluster(stem: str) -> str:
    for name, pat in CLUSTERS:
        if re.search(pat, stem):
            return name
    return "other"


def _coord_imports(text: str, port: set) -> set:
    out = set()
    for m in re.finditer(r"from Core\.coordination(?:\.(\w+))? import ([^\n(]+)", text):
        if m.group(1):
            out.add(m.group(1))
        else:
            bracket = text.find("(", m.start())
            span = m.group(2)
            out |= {x.strip().split(" as ")[0] for x in span.replace("(", "").split(",") if x.strip()}
    out |= set(re.findall(r"import Core\.coordination\.(\w+)", text))
    return {x for x in out if x in port}


def _coord_relative_deps(name: str, coord_dir: Path, port: set) -> set:
    f = coord_dir / f"{name}.py"
    if not f.is_file():
        return set()
    t = f.read_text(encoding="utf-8", errors="ignore")
    out = set()
    for m in re.finditer(r"^\s*from \.(\w+) import", t, flags=re.M):
        out.add(m.group(1))
    for m in re.finditer(r"^\s*from \. import (.+)$", t, flags=re.M):
        out |= {x.strip().split(" as ")[0] for x in m.group(1).split(",") if x.strip()}
    return {x for x in out if x in port}


def coordination_graph(repo) -> dict:
    """Coordination package modules + reachability from FU entry points."""
    repo = Path(repo)
    coord_dir = repo / "Core" / "coordination"
    port = {p.stem for p in coord_dir.glob("*.py") if p.name != "__init__.py"} if coord_dir.is_dir() else set()
    importers: dict = {}
    seed: set = set()
    search_roots = [repo / "Core", repo / "engine_state", repo / "Scripts", repo / "Faculties"]
    files = []
    for root in search_roots:
        if root.is_dir():
            files.extend(p for p in root.rglob("*.py") if "coordination" not in p.parts)
    files.extend(repo.glob("*.py"))
    for f in files:
        try:
            t = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "Core.coordination" not in t:
            continue
        im = _coord_imports(t, port)
        if im:
            importers[f.relative_to(repo).as_posix()] = sorted(im)
            seed |= im
    seen = set(seed)
    stack = list(seed)
    while stack:
        n = stack.pop()
        for d in _coord_relative_deps(n, coord_dir, port):
            if d not in seen:
                seen.add(d)
                stack.append(d)
    return {"modules": sorted(port), "reachable": sorted(seen),
            "unreachable": sorted(port - seen), "importers": dict(sorted(importers.items())),
            "module_count": len(port), "reachable_count": len(seen),
            "unreachable_count": len(port - seen)}


def _prototype_deps(src: str, proto_root: Path) -> set:
    out = set()
    for m in re.finditer(r"^(\s*)from (src(?:\.[A-Za-z_]\w*)+) import", src, flags=re.M):
        parts = m.group(2).split(".")[1:]
        f = proto_root.joinpath("src", *parts).with_suffix(".py")
        if f.is_file():
            out.add(f.stem)
        else:
            pkg = proto_root.joinpath("src", *parts)
            if pkg.is_dir():
                out.add("PKG:" + m.group(2))
            else:
                out.add("MISSING:" + m.group(2))
    return out


def prototype_inventory(proto_root=None, coord_dir=None) -> dict:
    """Prototype module inventory with ported / reachable / portable_now flags."""
    proto_root = Path(proto_root) if proto_root else PROTO_ROOT
    coord_dir = Path(coord_dir) if coord_dir else Path("Core/coordination")
    port = {p.stem for p in coord_dir.glob("*.py") if p.name != "__init__.py"} if coord_dir.is_dir() else set()
    base: dict = {"present": False, "root": str(proto_root), "totals": {}, "clusters": {}, "modules": {}}
    src_root = proto_root / "src"
    if not src_root.is_dir():
        return base
    tests = {}
    tests_root = proto_root / "tests"
    if tests_root.is_dir():
        for t in tests_root.rglob("test_*.py"):
            tests[t.stem[len("test_"):]] = t.relative_to(proto_root).as_posix()
    tests_dir = Path(coord_dir).parent.parent / "Tests"
    modules: dict = {}
    dep_cache: dict = {}
    for m in sorted(src_root.rglob("*.py")):
        if m.name == "__init__.py":
            continue
        stem = m.stem
        text = m.read_text(encoding="utf-8-sig", errors="ignore")
        doc = ""
        try:
            d = ast.get_docstring(ast.parse(text))
            doc = (d or "").splitlines()[0][:160] if d else ""
        except Exception:
            pass
        fu_name = ALIASES.get(stem, stem)
        ports_ok = fu_name in port
        deps = _prototype_deps(text, proto_root)
        dep_cache[stem] = deps
        modules[stem] = {
            "path": m.relative_to(proto_root).as_posix(),
            "lines": len(text.splitlines()),
            "doc": doc,
            "cluster": _cluster(stem),
            "ported": ports_ok,
            "fu_module": fu_name if ports_ok else None,
            "prototype_test": tests.get(stem),
            "deps": sorted(x for x in deps if not str(x).startswith("PKG:")),
            "deps_pkg_only": sorted(x for x in deps if str(x).startswith("PKG:")),
        }
    for stem, rec in modules.items():
        rec["portable_now"] = bool(
            not rec["ported"] and not rec["deps_pkg_only"]
            and all((d in port or ALIASES.get(d, d) in port or d == stem) for d in rec["deps"]))
    summ = defaultdict(lambda: {"total": 0, "ported": 0, "portable_now": 0})
    for rec in modules.values():
        c = summ[rec["cluster"]]
        c["total"] += 1
        c["ported"] += int(rec["ported"])
        c["portable_now"] += int(rec["portable_now"])
    totals = {
        "modules": len(modules),
        "ported": sum(1 for r in modules.values() if r["ported"]),
        "unported": sum(1 for r in modules.values() if not r["ported"]),
        "portable_now": sum(1 for r in modules.values() if r["portable_now"]),
    }
    base.update(present=True, totals=totals, clusters=dict(sorted(summ.items())),
                modules=dict(sorted(modules.items())))
    if tests_dir.is_dir():
        base["tests_with_prototype_test"] = sum(
            1 for r in modules.values() if r["prototype_test"]
            and (tests_dir / f"test_{r['prototype_test'].split('test_')[-1]}").exists())
    return base


def build(repo=None, proto_root=None) -> dict:
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    coord = coordination_graph(repo)
    proto = prototype_inventory(proto_root=proto_root, coord_dir=repo / "Core" / "coordination")
    reachable_names = set(coord["reachable"])
    for rec in proto.get("modules", {}).values():
        rec["reachable_from_fu"] = bool(rec.get("fu_module") and rec["fu_module"] in reachable_names)
    unreachable_ref = sorted(m for m in coord["unreachable"] if m in REFERENCE_MODULES)
    unreachable_active = sorted(m for m in coord["unreachable"] if m not in REFERENCE_MODULES)
    debt = {
        "coordination_modules": coord["module_count"],
        "coordination_reachable": coord["reachable_count"],
        "coordination_unreachable": coord["unreachable_count"],
        "coordination_unreachable_reference": len(unreachable_ref),
        "coordination_unreachable_active": len(unreachable_active),
        "coordination_unreachable_active_modules": unreachable_active,
        "coordination_reference_modules": {m: REFERENCE_MODULES[m] for m in unreachable_ref},
        "reachable_ratio": round(coord["reachable_count"] / coord["module_count"], 4)
        if coord["module_count"] else 0.0,
        "prototype_present": proto.get("present", False),
        "prototype_modules": proto.get("totals", {}).get("modules", 0),
        "prototype_ported": proto.get("totals", {}).get("ported", 0),
        "prototype_unported": proto.get("totals", {}).get("unported", 0),
        "prototype_portable_now": proto.get("totals", {}).get("portable_now", 0),
        "prototype_reachable_from_fu": sum(
            1 for r in proto.get("modules", {}).values() if r.get("reachable_from_fu")),
    }
    return {
        "schema": SCHEMA, "engine": ENGINE, "measured_at_utc": _utc(), "measured_epoch": time.time(),
        "authority_effect": AUTHORITY,
        "rule": "every new port names its FU entry point; ported-but-unreachable is debt",
        "coordination": coord, "prototype": proto, "debt": debt,
    }


def run(repo=None, proto_root=None) -> dict:
    """Scan and write engine_state/pb_assimilation_ledger.json (read-only elsewhere)."""
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    led = build(repo=repo, proto_root=proto_root)
    es = repo / "engine_state"
    es.mkdir(parents=True, exist_ok=True)
    path = es / LEDGER_NAME
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(led, indent=1, sort_keys=False), encoding="utf-8")
    os.replace(tmp, path)
    return {"schema": SCHEMA, "engine": ENGINE, "ok": True, "path": str(path),
            "measured_at_utc": led["measured_at_utc"], "debt": led["debt"],
            "unreachable": led["coordination"]["unreachable"],
            "authority_effect": AUTHORITY}


def status(repo=None) -> dict:
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    path = repo / "engine_state" / LEDGER_NAME
    out = {"engine": ENGINE, "schema": SCHEMA, "present": False, "fresh": False,
           "authority_effect": AUTHORITY}
    if not path.is_file():
        return out
    try:
        led = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"[:120]
        return out
    age = time.time() - float(led.get("measured_epoch") or 0)
    out.update(present=True, measured_at_utc=led.get("measured_at_utc"),
               age_s=round(age, 1), fresh=age <= FRESH_S, debt=led.get("debt"),
               unreachable=(led.get("coordination") or {}).get("unreachable"),
               reachable=(led.get("coordination") or {}).get("reachable"))
    return out
