"""CLI for the recomposition loop.

    python -B -m Core.recomposition status
    python -B -m Core.recomposition anchors
    python -B -m Core.recomposition authority
    python -B -m Core.recomposition run --max 25 [--sha <sha> ...]
    python -B -m Core.recomposition step [--sha <sha>]
    python -B -m Core.recomposition grants
    python -B -m Core.recomposition request-grant --subject <subject> --effect <protected effect> --rationale <text> [--scope <text>]
    python -B -m Core.recomposition lexicon --action list|show|links|verify|translate|seed|propagate [--term T] [--text S] [--lexicon PATH]
    python -B -m Core.recomposition godmode
    python -B -m Core.recomposition witness --action status|anchor [--state PATH] [--note TEXT]
    python -B -m Core.recomposition consume --action status|step|run [--max N] [--store PATH]
    python -B -m Core.recomposition local-bridge --action status|ask [--model M] [--term T] [--question Q]
    python -B -m Core.recomposition local-bridge --action check --bundle B --bundle-sha256 H --exchange-sha256 R
    python -B -m Core.recomposition local-bridge --action verify --bundle B --bundle-sha256 H [--provider P] [--model M]
    python -B -m Core.recomposition scm-sync --action status|sync
    python -B -m Core.recomposition github-estate --action inventory|mirror|status [--only NAMES] [--dest PATH]
    python -B -m Core.recomposition github-intake --action status|run [--repo NAMES] [--force]
    python -B -m Core.recomposition reclaim --action plan --root PATH [--max N]
    python -B -m Core.recomposition reclaim --action approve --plan PATH --note TEXT   (OWNER ONLY)
    python -B -m Core.recomposition reclaim --action execute --plan PATH --grant ID   (OWNER GRANT REQUIRED)
    python -B -m Core.recomposition reclaim --action status

Reading subcommands open the ledger read-only. Only ``run``, ``step`` and
``request-grant`` append, and only to the ``decision`` table. The ``lexicon``
subcommand reads the append-only lexicon store read-only except for ``seed``
and ``propagate``, which append revisions there and touch nothing else.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from Core.archaeology.ledger import Ledger
from Core.recomposition import (anchors, answer_check, authority, brains, cloak, consume, deception, deception_pull, estate_census, estate_disposition, github_digest, github_estate, github_intake, godmode, lexicon,
                                local_bridge, loop, math_bridge, one_root, physics_bridge, proof, reclaim, scope_intents, self_challenge, steward, trace_gap, scm_sync, suite, tessera, weave, weave_views)


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -B -m Core.recomposition")
    ap.add_argument("--ledger", default=None, help="ledger path (default: engine_state ledger)")
    ap.add_argument("--lexicon", default=None, help="lexicon store path (default: engine_state/lexicon.jsonl)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("anchors")
    sub.add_parser("authority")
    sub.add_parser("grants")
    p_run = sub.add_parser("run")
    p_run.add_argument("--max", type=int, default=25)
    p_run.add_argument("--sha", action="append", dest="shas", default=None)
    p_step = sub.add_parser("step")
    p_step.add_argument("--sha", default=None)
    p_req = sub.add_parser("request-grant")
    p_req.add_argument("--subject", required=True)
    p_req.add_argument("--effect", required=True)
    p_req.add_argument("--rationale", required=True)
    p_req.add_argument("--scope", default="")
    p_lex = sub.add_parser("lexicon")
    p_lex.add_argument("--action", required=True,
                       choices=["list", "show", "links", "verify", "translate",
                                "from-human", "seed", "propagate"])
    p_lex.add_argument("--term", default=None)
    p_lex.add_argument("--text", default=None)
    sub.add_parser("godmode")
    p_wit = sub.add_parser("witness")
    p_wit.add_argument("--action", choices=("status", "anchor", "export"), default="status")
    p_wit.add_argument("--state", default=None)
    p_wit.add_argument("--note", default="")
    p_wit.add_argument("--key", default=None,
                       help="Ed25519 private key file (OpenSSH or PEM); signs the anchor")
    p_wit.add_argument("--out", default=None, help="export destination for --action export")
    p_wit.add_argument("--rebaseline", default=None, metavar="REASON",
                       help="owner-ratified acceptance of shrinking counts; reason is signed into the record")
    cp = sub.add_parser("consume")
    cp.add_argument("--action", choices=("status", "step", "run"), default="status")
    cp.add_argument("--max", type=int, default=1000)
    cp.add_argument("--store", default=None)
    lb = sub.add_parser("local-bridge")
    lb.add_argument("--action", choices=("status", "ask", "check", "verify"), default="status")
    lb.add_argument("--provider", choices=local_bridge.PROVIDERS, default="ollama")
    lb.add_argument("--url", default=None,
                    help="loopback endpoint (default: Ollama 11434 or resident llama-server 18080)")
    lb.add_argument("--model", default=None)
    lb.add_argument("--term", action="append", default=None)
    lb.add_argument("--question", default=None)
    lb.add_argument("--timeout", type=float, default=180.0)
    lb.add_argument("--bundle", default=None, help="pinned fact bundle JSON (answer check/verify)")
    lb.add_argument("--bundle-sha256", default=None, help="exact SHA-256 pin of the bundle file")
    lb.add_argument("--exchange-sha256", default=None, help="response_sha256 of a recorded exchange")
    sp2 = sub.add_parser("scm-sync")
    sp2.add_argument("--action", choices=("status", "sync"), default="status")
    ge = sub.add_parser("github-estate")
    ge.add_argument("--action", choices=("status", "inventory", "mirror"), default="status")
    ge.add_argument("--only", default=None, help="comma-separated repository names for mirror")
    ge.add_argument("--dest", default=None, help="mirror root (default R:/GitHub_Estate)")
    gi = sub.add_parser("github-intake")
    gi.add_argument("--action", choices=("status", "run"), default="status")
    gi.add_argument("--repo", default=None, help="comma-separated mirror names")
    gi.add_argument("--force", action="store_true", help="rescan unchanged mirrors")
    gd = sub.add_parser("github-digest")
    gd.add_argument("--action", choices=("status", "run"), default="status")
    gd.add_argument("--repo", action="append", dest="repo_filter", default=[])
    su = sub.add_parser("suite")
    su.add_argument("--action", choices=("status", "run"), default="status")
    su.add_argument("--pattern", default="test_*.py")
    ec = sub.add_parser("estate-census")
    ec.add_argument("--action", choices=("status", "scan"), default="status")
    ec.add_argument("--root", action="append", dest="roots", default=None,
                    help="top-level parent to scan (repeatable; default F:/, R:/, home)")
    ec.add_argument("--store", default=None)
    ec.add_argument("--out", default=None)
    ec.add_argument("--md", default=None)
    mt = sub.add_parser("material", help="raw-material catalogue and proposal-only organization manifest (read-only)")
    mt.add_argument("--action", choices=("status", "run"), default="status")
    pe = sub.add_parser("proof-engine")
    pe.add_argument("--action", choices=("status", "run"), default="status")
    mb = sub.add_parser("math-bridge")
    mb.add_argument("--action", choices=("status", "run"), default="status")
    pb = sub.add_parser("physics-bridge")
    pb.add_argument("--action", choices=("status", "run"), default="status")
    tg = sub.add_parser("trace-gap")
    tg.add_argument("--action", choices=("status", "run"), default="status")
    sc = sub.add_parser("self-challenge")
    sc.add_argument("--action", choices=("status", "run"), default="status")
    sc.add_argument("--local", action="store_true",
                    help="include up to LOCAL_MAX_MODELS resident local models as comparative participants (hypothesis only)")
    sc.add_argument("--local-model", action="append", default=None,
                    help="explicit local model name (repeatable); requires --local semantics")
    sc.add_argument("--local-url", default=None,
                    help="loopback bridge base URL for the local-model route (default: local_bridge.DEFAULT_URL)")
    sc.add_argument("--local-provider", default=None, choices=["ollama", "llama_cpp"],
                    help="resident local provider; default auto-detects from the URL listing")
    sc.add_argument("--local-route", action="append", default=None, metavar="URL[,PROVIDER[,MODEL]]",
                    help="explicit local endpoint route (repeatable); each route resolves through its "
                         "own model listing and its identity is the provider digest")
    stw = sub.add_parser("steward")
    stw.add_argument("--action", choices=("status", "step", "run"), default="status")
    stw.add_argument("--max-steps", type=int, default=None)
    rc = sub.add_parser("reclaim")
    rc.add_argument("--action", choices=("status", "plan", "approve", "execute"), default="status")
    rc.add_argument("--root", default=None)
    rc.add_argument("--plan", default=None)
    rc.add_argument("--note", default="")
    rc.add_argument("--grant", type=int, default=0)
    rc.add_argument("--max", type=int, default=200)
    wv = sub.add_parser("weave")
    wv.add_argument("--action", choices=("status", "run"), default="status")
    wv.add_argument("--no-scene", action="store_true", help="refresh weave data/live layers only; leave the .blend as is")
    wv.add_argument("--render", action="store_true", help="also re-render estate_weave_overview.png / estate_weave_top.png")
    wv.add_argument("--force", action="store_true", help="rebuild even when the canonical source digest is unchanged")
    wv.add_argument("--views", action="store_true", help="print the canonical view registry (human views, zoom ladder, machine wall tiles) and its freshness against the weave runtime")
    orr = sub.add_parser("one-root")
    orr.add_argument("--action", choices=("status", "run", "verify"), default="status")
    brp = sub.add_parser("brains")
    brp.add_argument("--action", choices=("status", "run", "verify"), default="status")
    p_sc = sub.add_parser("scope", help="advisory scope intents: claim a path scope before editing, release after")
    p_sc.add_argument("--action", choices=("status", "claim", "release", "check", "constraints"), default="status")
    p_sc.add_argument("--actor", default="", help="who claims the scope (e.g. hermes:<session>, codex:<worker>)")
    p_sc.add_argument("--scope", action="append", default=None, help="repo-relative path or folder prefix; repeatable or comma separated")
    p_sc.add_argument("--purpose", default="", help="short reason recorded with the intent")
    p_sc.add_argument("--ttl-minutes", type=int, default=60)
    p_sc.add_argument("--id", dest="intent_id", default="", help="intent id for --action release")
    p_sc.add_argument("--token", default="", help="release token returned by --action claim")
    p_bt = sub.add_parser("baton", help="work batons (S3): open/activate/checkpoint/release/resume/complete/decompose/join")
    p_bt.add_argument("--action", choices=("status", "show", "open", "activate", "checkpoint",
                                           "release", "resume", "complete", "cancel", "decompose", "join"),
                      default="status")
    p_bt.add_argument("--baton-id", default="")
    p_bt.add_argument("--worker", default="")
    p_bt.add_argument("--work-id", default="")
    p_bt.add_argument("--objective", default="")
    p_bt.add_argument("--scope", action="append", default=None, help="collision scope; repeatable")
    p_bt.add_argument("--capability", action="append", default=None)
    p_bt.add_argument("--criteria", action="append", default=None)
    p_bt.add_argument("--context", action="append", default=None)
    p_bt.add_argument("--note", default="")
    p_bt.add_argument("--result-ref", default="")
    p_bt.add_argument("--checkpoint-file", default="", help="JSON payload for --action checkpoint")
    p_bt.add_argument("--specs-file", default="", help="JSON child specs for --action decompose")
    p_fr = sub.add_parser("frontier", help="FU estate frontier on the ported PB frontier chain (S7): status|run")
    p_fr.add_argument("--action", choices=("status", "run", "materialise"), default="status")
    p_fr.add_argument("--limit", type=int, default=5)
    p_as = sub.add_parser("assimilation", help="prototype-brain assimilation ledger: reachable-vs-ported debt (INCR-030)")
    p_as.add_argument("--action", choices=("status", "run"), default="status")
    p_as.add_argument("--proto-root", default="", help="override the Project Brain checkout path")
    p_hv = sub.add_parser("hive", help="local hive (S5/S6): worker slots from presence; plan from JSON or from the live estate")
    p_hv.add_argument("--action", choices=("slots", "plan", "plan-estate", "run-cycle"), default="slots")
    p_hv.add_argument("--input", default="", help="JSON file with plan_local_hive keyword arguments")
    p_hv.add_argument("--main-ref", default="", help="current_main_ref for plan-estate (catalog observed main)")
    p_hv.add_argument("--hive-id", default="FU_LOCAL_HIVE")
    p_hv.add_argument("--cycle-id", default="")
    p_hv.add_argument("--domain", default="FABRICA_ULTIMA")
    p_hv.add_argument("--grant", action="append", default=None, help="granted authority prerequisite; repeatable")
    p_hv.add_argument("--max-slots", type=int, default=None)
    p_hv.add_argument("--provider", default="echo", choices=("echo", "registry"),
                      help="run-cycle provider: echo (deterministic) or registry (provider connection registry)")
    p_hv.add_argument("--registry", default="", help="registry JSON path for --provider registry")
    p_hv.add_argument("--provider-id", default="", help="registry provider_id (default: the single enabled one)")
    p_hv.add_argument("--dry-run", action="store_true")
    p_ed = sub.add_parser("estate-disposition", help="record one disposition for every estate census item (mirror/cache/restricted/knowledge/...)")
    p_ed.add_argument("--action", choices=("status", "run"), default="status")
    p_dec = sub.add_parser("deception", help="digest the Pi 5 Trapman loopback pilot's events (clue graph, waste, invariants)")
    p_dec.add_argument("--action", choices=("status", "run"), default="status")
    p_ts = sub.add_parser("tessera", help="Tessera clue-category obligations, facet profile and reversible adaptation ledger")
    p_ts.add_argument("--action", choices=("status", "run", "adapt"), default="status")
    p_ck = sub.add_parser("cloak", help="deception-first ingress adjudicator: default-deceive admissions")
    p_ck.add_argument("--action", choices=("status", "selftest", "list", "issue", "revoke"), default="status")
    p_ck.add_argument("--label", default="owner")
    p_ck.add_argument("--scope", default="ingress:local")
    p_ck.add_argument("--ttl-seconds", type=float, default=86400)
    p_ck.add_argument("--id", default="")
    p_dp = sub.add_parser("deception-pull", help="read-only pull of the Pi pilot events: re-digest + visitor alert")
    p_dp.add_argument("--action", choices=("status", "run", "alerts"), default="status")
    args = ap.parse_args(argv)

    if args.cmd == "github-digest":
        if args.action == "status":
            _print(github_digest.status(repo=repo))
            return 0
        s = github_digest.run(only=args.repo_filter or None)
        _print({"kind": "github_digest_run", "files": s["files"],
                "dispositions": s["dispositions"], "files_with_any_term": s["files_with_any_term"],
                "digest": s["digest"]})
        return 0
    if args.cmd == "weave":
        if getattr(args, "views", False):
            _print(weave_views.describe())
            return 0
        if args.action == "status":
            _print(weave.status())
            return 0
        res = weave.refresh(scene=not args.no_scene, render=args.render, force=args.force,
                            wait_s=60.0)
        _print(res)
        # A failed refresh (e.g. blender_scene error) must be a visible failure: callers
        # (steward / cycle_check) treat rc as ok and would otherwise retry an invisible loop.
        return 0 if res.get("ok") else 1
    if args.cmd == "estate-disposition":
        if args.action == "run":
            doc = estate_disposition.run()
            if doc.get("ok"):
                _print({k: doc.get(k) for k in ("engine", "schema", "ok", "generated_utc",
                                                "totals", "counts", "coverage", "digest")})
            else:
                _print(doc)
            return 0 if doc.get("ok") else 1
        _print(estate_disposition.status())
        return 0
    if args.cmd == "material":
        from Core.recomposition import material as mt_mod
        res = mt_mod.run(loop.REPO) if args.action == "run" else mt_mod.status(loop.REPO)
        _print(res)
        return 0 if res.get("ok") else 1
    if args.cmd == "deception":
        if args.action == "run":
            doc = deception.run()
            if doc.get("ok"):
                _print({k: doc.get(k) for k in ("engine", "schema", "ok", "generated_utc", "digest",
                                                "engagement", "clue_graph", "waste", "invariants_passed",
                                                "invariants_total")})
            else:
                _print(doc)
            return 0 if doc.get("ok") else 1
        _print(deception.status())
        return 0
    if args.cmd == "tessera":
        if args.action == "run":
            td = tessera.run()
            if td.get("ok"):
                _print({k: td.get(k) for k in ("engine", "schema", "ok", "generated_utc", "digest",
                                                "clue_category", "obligations_passed", "obligations_total")})
            else:
                _print(td)
            return 0 if td.get("ok") else 1
        if args.action == "adapt":
            _print(tessera.adaptation())
            return 0
        _print(tessera.status())
        return 0
    if args.cmd == "cloak":
        if args.action == "selftest":
            d = cloak.selftest()
            _print({k: d.get(k) for k in ("engine", "ok", "checks", "passed", "digest", "generated_utc")})
            return 0 if d.get("ok") else 1
        if args.action == "issue":
            _print(cloak.issue(label=args.label, scope=args.scope, ttl_s=args.ttl_seconds))
            return 0
        if args.action == "revoke":
            _print(cloak.revoke(admission_id=args.id))
            return 0
        if args.action == "list":
            st = cloak.load_admissions() or {"admissions": []}
            _print({"admissions": [{k: a.get(k) for k in ("id", "label", "scope", "created_utc", "expires_utc",
                                                          "revoked", "revoked_utc", "approved_by")}
                                    for a in st.get("admissions", [])]})
            return 0
        _print(cloak.status())
        return 0
    if args.cmd == "deception-pull":
        if args.action == "run":
            d = deception_pull.pull()
            _print({k: d.get(k) for k in ("engine", "ok", "stage", "ts_utc", "changed", "sha256_after",
                                           "bytes", "lines", "before", "after", "alert", "deception", "tessera")})
            return 0 if d.get("ok") else 1
        if args.action == "alerts":
            _print({"alerts": deception_pull.alerts()})
            return 0
        _print(deception_pull.status())
        return 0
    if args.cmd == "frontier":
        from Core.recomposition import frontier as fr
        if args.action == "run":
            res = fr.sync(loop.REPO)
        elif args.action == "materialise":
            queued = fr.sync(loop.REPO)
            made = fr.materialise(loop.REPO, limit=args.limit)
            res = {"sync": {"ok": queued.get("ok"), "item_count": queued.get("item_count"),
                            "top": queued.get("top"), "projection_digest": queued.get("projection_digest")},
                   "materialise": made}
        else:
            res = fr.status(loop.REPO)
        _print(res)
        return 0 if res.get("ok", True) else 1
    if args.cmd == "assimilation":
        from Core.recomposition import assimilation_ledger as al
        if args.action == "run":
            res = al.run(loop.REPO, proto_root=(args.proto_root or None))
        else:
            res = al.status(loop.REPO)
        _print(res)
        return 0
    if args.cmd == "hive":
        from Core.coordination import hive, local_hive_supervisor as lhs
        es = Path(loop.REPO) / "engine_state"
        if args.action == "slots":
            slots = hive.slots_from_state(es)
            _print({"engine": "HIVE_R001", "slots": slots, "count": len(slots),
                    "authority_effect": "NONE"})
            return 0
        if args.action == "run-cycle":
            if not args.main_ref:
                _print({"status": "FAIL_CLOSED", "reason": "MAIN_REF_REQUIRED"})
                return 1
            from Core.coordination import hive_cycle
            from Core.coordination.worker_interface import EchoProvider
            import time as _time
            provider = EchoProvider()
            if args.provider == "registry":
                if not args.registry:
                    _print({"status": "FAIL_CLOSED", "reason": "REGISTRY_PATH_REQUIRED"})
                    return 1
                built = hive_cycle.provider_from_registry(
                    args.registry, provider_id=args.provider_id or None)
                if built.get("status") != "PASS":
                    _print(built)
                    return 1
                provider = built["provider"]
            res = hive_cycle.run_cycle(
                es, hive_id=args.hive_id,
                cycle_id=args.cycle_id or _time.strftime("cycle-%Y%m%dT%H%M%SZ", _time.gmtime()),
                current_main_ref=args.main_ref, domain_id=args.domain,
                granted_capabilities=args.grant or [], max_active_slots=args.max_slots,
                provider=provider, dry_run=args.dry_run)
            _print(res)
            return 1 if res.get("status") == "FAIL_CLOSED" else 0
        if args.action == "plan-estate":
            if not args.main_ref:
                _print({"status": "FAIL_CLOSED", "reason": "MAIN_REF_REQUIRED"})
                return 1
            import time as _time
            res = hive.plan_from_estate(
                es, hive_id=args.hive_id,
                cycle_id=args.cycle_id or _time.strftime("cycle-%Y%m%dT%H%M%SZ", _time.gmtime()),
                current_main_ref=args.main_ref, domain_id=args.domain,
                granted_capabilities=args.grant or [], max_active_slots=args.max_slots)
            _print(res)
            return 1 if res.get("status") == "FAIL_CLOSED" else 0
        if not args.input:
            _print({"status": "FAIL_CLOSED", "reason": "INPUT_FILE_REQUIRED"})
            return 1
        kw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        res = lhs.plan_local_hive(**kw)
        _print(res)
        return 1 if res.get("status") == "FAIL_CLOSED" else 0
    if args.cmd == "baton":
        from Core.coordination import batons as bm
        es = Path(loop.REPO) / "engine_state"
        act = args.action
        res: dict = {}
        if act == "status":
            res = bm.status(es)
        elif act == "show":
            res = bm.get(es, args.baton_id)
        elif act == "open":
            res = bm.open_baton(es, work_id=args.work_id, objective=args.objective,
                                collision_scopes=args.scope or [],
                                required_capabilities=args.capability or [],
                                bounded_context_refs=args.context or ["CTX:ESTATE"],
                                completion_criteria=args.criteria or ["increment verified"])
        elif act == "activate":
            res = bm.activate(es, args.baton_id, worker=args.worker)
        elif act == "checkpoint":
            payload = {"note": args.note}
            if args.checkpoint_file:
                payload = json.loads(Path(args.checkpoint_file).read_text(encoding="utf-8"))
            res = bm.checkpoint(es, args.baton_id, worker=args.worker, checkpoint_data=payload,
                                note=args.note)
        elif act == "release":
            res = bm.release_for_handoff(es, args.baton_id, worker=args.worker, note=args.note)
        elif act == "resume":
            res = bm.resume(es, args.baton_id, worker=args.worker, note=args.note)
        elif act == "complete":
            res = bm.complete(es, args.baton_id, worker=args.worker, result_ref=args.result_ref)
        elif act == "cancel":
            res = bm.cancel(es, args.baton_id, worker=args.worker or None, reason=args.note)
        elif act == "decompose":
            specs = json.loads(Path(args.specs_file).read_text(encoding="utf-8")) if args.specs_file else []
            res = bm.decompose(es, args.baton_id, specs)
        else:  # join
            res = bm.join(es, args.baton_id)
        _print(res)
        return 1 if res.get("status") == "FAIL_CLOSED" else 0
    if args.cmd == "scope":
        if args.action == "claim":
            _print(scope_intents.claim(args.actor, args.scope, purpose=args.purpose,
                                       ttl_minutes=args.ttl_minutes))
        elif args.action == "release":
            _print(scope_intents.release(args.intent_id, args.token))
        elif args.action == "check":
            _print(scope_intents.check(args.scope, actor=args.actor))
        elif args.action == "constraints":
            _print(scope_intents.constraints(args.actor))
        else:
            _print(scope_intents.status())
        return 0
    if args.cmd == "one-root":
        if args.action == "status":
            _print(one_root.status())
            return 0
        if args.action == "verify":
            _print(one_root.verify())
            return 0
        res = one_root.run()
        _print(res)
        return 0 if res.get("ok") else 1
    if args.cmd == "brains":
        if args.action == "status":
            _print(brains.status())
            return 0
        if args.action == "verify":
            _print(brains.verify())
            return 0
        res = brains.run()
        _print(res)
        return 0 if res.get("ok") else 1
    if args.cmd == "trace-gap":
        if args.action == "status":
            _print(trace_gap.status())
            return 0
        res = trace_gap.run()
        _print(res)
        return 0 if res.get("ok") else 1
    if args.cmd == "self-challenge":
        has_modifier = bool(args.local_url or args.local_provider or args.local_model or args.local_route)
        has_selector = bool(args.local or args.local_model or args.local_route)
        if args.action != "run" and (args.local or has_modifier):
            ap.error("self-challenge local flags require --action run")
        if has_modifier and not has_selector:
            ap.error("--local-url/--local-provider require --local, --local-model or --local-route")
        if args.local_route:
            if args.local_url or args.local_provider:
                ap.error("--local-route cannot be combined with --local-url/--local-provider")
            if args.local_model:
                ap.error("--local-route cannot be combined with --local-model; name the model in the route spec")
        if args.action == "status":
            _print(self_challenge.status())
            return 0
        try:
            if args.local_route:
                endpoints = [self_challenge.parse_local_route(s) for s in args.local_route]
                res = self_challenge.run(local_models=[], local_endpoints=endpoints)
            elif args.local or args.local_model:
                res = self_challenge.run(local_models=args.local_model if args.local_model else [],
                                         url=args.local_url, local_provider=args.local_provider)
            else:
                res = self_challenge.run()
        except ValueError as exc:
            _print({"kind": "self_challenge_error", "error": type(exc).__name__, "detail": str(exc)})
            return 2
        _print(res)
        # A failed challenge run must not look like success to the steward (rc is its ok).
        return 0 if res.get("ok") else 1
    if args.cmd == "steward":
        _print(steward.status() if args.action == "status" else (steward.step() if args.action == "step" else steward.run(max_steps=args.max_steps)))
        return 0
    if args.cmd == "physics-bridge":
        if args.action == "status":
            _print(physics_bridge.status())
            return 0
        s = physics_bridge.run()
        _print({"kind": "physics_bridge_run", "engine": s.get("engine"), "laws_total": s.get("laws_total"),
                "laws_passed": s.get("laws_passed"), "concepts_bound": s.get("concepts_bound"),
                "concepts_unmapped": s.get("concepts_unmapped"), "valid": s.get("valid"),
                "lexicon_sha": s.get("lexicon_sha"), "digest": s.get("digest")})
        # rc is the steward's ok: a run whose laws failed is a failure, not a quiet success.
        return 0 if s.get("valid") else 1
    if args.cmd == "math-bridge":
        if args.action == "status":
            _print(math_bridge.status())
            return 0
        s = math_bridge.run()
        _print({"kind": "math_bridge_run", "engine": s.get("engine"), "objects": s.get("objects"),
                "morphisms": s.get("morphisms"), "well_typed": s.get("well_typed"),
                "identity_laws": s.get("identity_laws"), "associativity": s.get("associativity"),
                "triples_checked": s.get("triples_checked"), "composites": s.get("composites"),
                "valid": s.get("valid"), "digest": s.get("digest")})
        return 0 if s.get("valid") else 1
    if args.cmd == "proof-engine":
        if args.action == "status":
            _print(proof.status())
            return 0
        s = proof.run()
        _print({"kind": "proof_engine_run", "engine": s.get("engine"), "definitions": s.get("definitions"),
                "edges": s.get("edges"), "counts": s.get("counts"), "digest": s.get("digest")})
        # Present snapshot with no invalidated verdict is the proof run's notion of ok.
        counts = s.get("counts") or {}
        return 0 if s.get("present") and not counts.get("INVALIDATED") else 1
    if args.cmd == "suite":
        if args.action == "status":
            _print(suite.status())
            return 0
        st = suite.run(pattern=args.pattern)
        out = {"kind": "suite_run", "ok": st.get("ok"), "tests": st.get("tests"),
               "returncode": st.get("returncode"), "ts": st.get("ts")}
        if st.get("skipped"):
            # busy single-flight lock: another run holds it and will write the stamp
            out.update({"skipped": True, "stage": st.get("stage")})
            _print(out)
            return 0
        _print(out)
        return 0 if st.get("ok") else 1
    if args.cmd == "estate-census":
        if args.action == "status":
            _print(estate_census.status())
            return 0
        rep = estate_census.scan(
            parents=args.roots, store_path=args.store or estate_census.DEFAULT_STORE,
            out_path=args.out or estate_census.DEFAULT_OUT,
            md_path=args.md or estate_census.DEFAULT_MD)
        _print({"kind": "estate_census_scan", "generated_utc": rep["generated_utc"],
                "complete": rep["complete"], "incomplete_reasons": rep["incomplete_reasons"],
                "totals": rep["totals"], "seconds": rep["seconds"]})
        return 0 if rep["complete"] else 1
    if args.cmd == "github-intake":
        if args.action == "status":
            _print(github_intake.status())
            return 0
        only = [x.strip() for x in args.repo.split(",") if x.strip()] if args.repo else None
        res = github_intake.run(only=only, force=args.force)
        _print({"kind": "github_intake_run", "totals": res["totals"],
                "repositories": [{"repo": r["repo"], "files": r["files"], "bytes": r["bytes"],
                                  "new_files": r["new_to_estate"]["files"]} for r in res["repositories"]],
                "cross_repo_same_bytes": res["cross_repo_same_bytes"]["count"],
                "skipped": res["skipped"]})
        return 0
    if args.cmd == "reclaim":
        if args.action == "status":
            _print(reclaim.status())
            return 0
        if args.action == "plan":
            if not args.root:
                ap.error("reclaim plan requires --root")
            _print(reclaim.plan(args.root, args.ledger, max_items=args.max))
            return 0
        if args.action == "approve":
            _print(reclaim.record_owner_grant(args.plan, args.note, args.ledger))
            return 0
        if not args.grant:
            ap.error("reclaim execute requires --grant DECISION_ID from the owner's approval")
        res = reclaim.execute(args.plan, args.grant, ledger_path=args.ledger)
        _print(res)
        return 0 if res["ok"] else 1

    if args.cmd == "github-estate":
        repo = Path(loop.REPO)
        if args.action == "inventory":
            _print(github_estate.inventory(repo))
        elif args.action == "mirror":
            only = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else None
            _print(github_estate.mirror(repo, dest=args.dest, only=only))
        else:
            _print(github_estate.status(repo))
        return 0

    if args.cmd == "scm-sync":
        repo = Path(loop.REPO)
        if args.action == "sync":
            res = scm_sync.sync(repo)
            _print(res)
            return 0 if res.get("ok") else 1
        _print(scm_sync.status(repo))
        return 0
    if args.cmd == "local-bridge":
        provider = args.provider
        url = args.url or (local_bridge.RESIDENT_URL if provider == "llama_cpp"
                           else local_bridge.DEFAULT_URL)
        model = args.model or (local_bridge.RESIDENT_MODEL if provider == "llama_cpp"
                               else local_bridge.DEFAULT_MODEL)
        if args.action == "status":
            _print(local_bridge.status(url=url, provider=provider))
            return 0
        if args.action in ("check", "verify"):
            if not args.bundle or not args.bundle_sha256:
                _print({"error": "bundle and bundle-sha256 are required"})
                return 2
            try:
                if args.action == "check":
                    if not args.exchange_sha256:
                        _print({"error": "exchange-sha256 is required for check"})
                        return 2
                    out = answer_check.check_exchange(
                        Path(loop.REPO), bundle_path=args.bundle,
                        bundle_sha256=args.bundle_sha256,
                        exchange_sha256=args.exchange_sha256)
                else:
                    out = answer_check.verify_bundle(
                        Path(loop.REPO), args.bundle, args.bundle_sha256,
                        model=model, url=url, provider=provider, timeout=args.timeout)
            except (answer_check.BundleError, LookupError, ValueError) as exc:
                _print({"error": type(exc).__name__, "detail": str(exc)})
                return 2
            _print(out)
            return 0 if out.get("outcome") == "ACCEPT" else 3
        rec = local_bridge.exchange(Path(loop.REPO), model=model, terms=args.term,
                                    question=args.question, timeout=args.timeout,
                                    url=url, provider=provider)
        _print({k: rec[k] for k in ("provider", "endpoint", "model", "model_digest",
                                    "provider_done", "terms", "prompt_sha256",
                                    "response_sha256", "error", "elapsed_s", "epistemic_state",
                                    "authority_effect")})
        print("--- response ---")
        print(rec["response_text"] or "")
        return 0

    if args.cmd == "consume":
        store_path = Path(args.store) if args.store else consume.STORE
        if args.action == "status":
            if not store_path.is_file():
                _print({"store": str(store_path), "rows": 0, "note": "consumption has not started"})
                return 0
            _print(consume.status(Path(loop.REPO), consume.Store(store_path, create=False)))
            return 0
        st = consume.Store(store_path, create=True)
        if args.action == "step":
            rec = consume.step(Path(loop.REPO), st)
            _print({"processed": 1 if rec else 0, "record": rec})
            return 0
        _print(consume.run(Path(loop.REPO), st, args.max))
        return 0

    if args.cmd == "godmode":
        _print(godmode.evaluate())
        return 0

    if args.cmd == "witness":
        from Core.recomposition import witness
        if args.action == "anchor":
            try:
                rec = witness.record_anchor(state_path=args.state, note=args.note,
                                            key_path=args.key, rebaseline=args.rebaseline)
            except Exception as exc:
                # Refusals (regression, unsigned-after-signed, key missing) are failures,
                # not a quiet success for the steward that invoked the anchor.
                _print({"kind": "witness_anchor_error", "error": type(exc).__name__,
                        "detail": str(exc)[:300]})
                return 1
            _print(rec)
            return 0
        if args.action == "export":
            _print(witness.export_anchor(state_path=args.state, out_path=args.out))
        else:
            _print(witness.anchor_status(state_path=args.state))
        return 0

    if args.cmd == "lexicon":
        write = args.action in ("seed", "propagate")
        store = lexicon.Store(args.lexicon, create=write)
        if args.action == "seed":
            _print(lexicon.seed(store))
            return 0
        if args.action == "propagate":
            _print(lexicon.propagate(store))
            return 0
        if args.action == "list":
            _print({"definitions": [
                {"term": t, "state": r["state"], "revision": r["revision"],
                 "fingerprint": r["fingerprint"]}
                for t, r in sorted(store.definitions.items())],
                "edges": len(store.edges)})
            return 0
        if args.action == "show":
            _print(lexicon.to_human(store, args.term or ""))
            return 0
        if args.action == "links":
            _print({"edges": lexicon.edges_of(store, args.term)})
            return 0
        if args.action == "translate":
            _print(lexicon.to_machine(store, args.term or ""))
            return 0
        if args.action == "from-human":
            _print(lexicon.from_human(store, args.text or ""))
            return 0
        if args.action == "verify":
            rep = lexicon.verify(store)
            _print(rep)
            return 0 if rep["ok"] else 1
        return 2

    if args.cmd == "anchors":
        _print({"verify": anchors.verify(), "summary": anchors.summary()})
        return 0
    if args.cmd == "authority":
        _print(authority.protected_summary())
        return 0
    if args.cmd == "status":
        led = Ledger(args.ledger, readonly=True)
        _print(loop.status(led))
        return 0
    if args.cmd == "grants":
        led = Ledger(args.ledger, readonly=True)
        _print({"open": authority.open_grant_requests(led)})
        return 0
    if args.cmd == "request-grant":
        led = Ledger(args.ledger)
        did = authority.request_owner_grant(
            led, subject=args.subject, effect=args.effect,
            rationale=args.rationale, requested_scope=args.scope,
        )
        _print({"decision_id": did, "status": "open"})
        return 0
    if args.cmd in ("run", "step"):
        led = Ledger(args.ledger)
        shas = args.shas if args.cmd == "run" else ([args.sha] if args.sha else None)
        if args.cmd == "run":
            ctx = loop.LoopContext(tracked=loop.tracked_files())
            _print(loop.run(led, max_pieces=args.max, shas=shas, ctx=ctx))
            return 0
        pending = shas or loop.pending_pieces(led)[:1]
        if not pending:
            _print({"processed": 0, "pending_after": 0})
            return 0
        ctx = loop.LoopContext(tracked=loop.tracked_files())
        rec = loop.record_piece(led, pending[0], ctx)
        rec["pending_after"] = len(loop.pending_pieces(led))
        _print(rec)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
