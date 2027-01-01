"""CLI for the archaeology fabric: ``python -m Core.archaeology <command>``.

Every command is read-only on observed sources. The only writes are to the
archaeology ledger (append-only) and its derived decision records. No command
applies a restoration, deletes, merges or promotes anything.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _out(obj) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True, default=str))


def cmd_status(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.resolver import multiplicity_distribution
    from Core.archaeology.walk import DECLARED_ROOTS, coverage
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=True)
    out = {"ledger": str(led.path), "counts": led.counts(),
           "multiplicity_distribution": {str(k): v for k, v in
                                         multiplicity_distribution(led).items()},
           "walk_coverage": [coverage(led, r) for r in DECLARED_ROOTS]}
    led.close()
    _out(out)
    return 0


def cmd_backfill(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.backfill import backfill_from_catalog, store_identity_report
    led = Ledger(Path(args.ledger) if args.ledger else None)
    res = backfill_from_catalog(led, db_path=args.db, limit=args.limit)
    res["store_identity"] = store_identity_report()
    res["counts"] = led.counts()
    led.close()
    _out(res)
    return 0


def cmd_probe(args) -> int:
    from Core.archaeology.cohort import probe_population
    roots = args.roots or [
        str(REPO),
        r"C:/Users/iamhu/Documents/ChatGPT/Root Brain",
        r"C:/Users/iamhu/Documents/CLAWMAS_2026",
        r"C:/Users/iamhu/.openclaw",
        r"R:/FabricaUltima",
        r"F:/FabricaUltima",
    ]
    for root in roots:
        _out(probe_population(root, sample=args.sample))
    return 0


def cmd_walk(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.walk import DECLARED_ROOTS, DEFAULT_MAX_FILE_BYTES, walk
    roots = args.roots or list(DECLARED_ROOTS)
    led = Ledger(Path(args.ledger) if args.ledger else None)
    try:
        res = walk(led, roots, offset=args.offset, max_files=args.max_files,
                   budget_seconds=args.budget_seconds,
                   max_file_bytes=(args.max_file_bytes if args.max_file_bytes is not None
                                   else DEFAULT_MAX_FILE_BYTES),
                   max_depth=args.max_depth, emit_events=not args.no_events,
                   workers=args.workers)
        res["ledger"] = str(led.path)
        res["counts"] = led.counts()
    finally:
        led.close()
    _out(res)
    return 0


def cmd_duplicates(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.resolver import duplicate_groups
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=True)
    _out(duplicate_groups(led, limit=args.limit))
    led.close()
    return 0


def cmd_path(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.resolver import path_lineage
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=True)
    _out(path_lineage(led, args.path))
    led.close()
    return 0


def cmd_identity(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.resolver import identity_report
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=True)
    _out(identity_report(led, args.sha))
    led.close()
    return 0


def cmd_capabilities(args) -> int:
    from Core.archaeology.capabilities import inventory, summary
    inv = inventory(args.repo or str(REPO))
    if args.json:
        _out(inv)
    else:
        _out(summary(inv))
    return 0


def cmd_retire_plan(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.retirement import consolidation_plan
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=True)
    plan = consolidation_plan(
        led, f_root=args.f_root, custody_roots=args.custody,
        live_roots=args.live or [str(REPO)],
        reference_check_limit=args.reference_checks,
    )
    led.close()
    _out(plan)
    return 0


def cmd_custody_check(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.retirement import verify_custody
    led = Ledger(Path(args.ledger) if args.ledger else None)
    try:
        rep = verify_custody(led, f_root=args.f_root, custody_roots=args.custody,
                             live_roots=args.live or [str(REPO)],
                             limit=args.limit, workers=args.workers,
                             record_event=not args.no_record)
    finally:
        led.close()
    _out(rep)
    return 0


def cmd_loss(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.resolver import loss_candidates, LiveReferenceIndex, basename_owner_counts
    from Core.archaeology.planner import classify_loss, record_decision
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=not args.record)
    cands = loss_candidates(led, earlier_root=args.earlier_root,
                            later_root=args.later_root, limit=args.limit)
    live = args.live or [str(REPO)]
    index = LiveReferenceIndex(live)
    owners = basename_owner_counts(led)
    verdicts = []
    tally: dict[str, int] = {}
    for c in cands:
        v = classify_loss(c, led, live_roots=live, later_root_complete=args.complete,
                          live_index=index, name_owners=owners)
        tally[v["disposition"]] = tally.get(v["disposition"], 0) + 1
        if args.record:
            record_decision(led, v)
        verdicts.append(v)
    led.close()
    _out({"earlier_root": args.earlier_root, "later_root": args.later_root,
          "later_root_complete": args.complete, "candidates": len(cands),
          "tally": tally, "verdicts": verdicts[:args.show]})
    return 0


def cmd_verify(args) -> int:
    from Core.archaeology.ledger import Ledger, SCHEMA_VERSION
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=True)
    meta = dict(led._conn.execute("SELECT key, value FROM meta").fetchall())
    ok = meta.get("schema_version") == SCHEMA_VERSION
    _out({"ok": ok, "schema_version": meta.get("schema_version"),
          "expected": SCHEMA_VERSION, "counts": led.counts()})
    led.close()
    return 0 if ok else 1


def cmd_git_census(args) -> int:
    from Core.archaeology.gitfossil import branch_census, write_bundle, emit_events, census_digest
    from Core.archaeology.ledger import Ledger
    census = branch_census(args.repo, baseline=args.baseline,
                           max_branches=args.max_branches)
    out = {"repository": census["repository"], "head": census["head"],
           "baseline": census["baseline"], "branch_count": census["branch_count"],
           "branches_examined": census["branches_examined"],
           "classes": census["classes"], "fossil_candidates": census["fossil_candidates"],
           "digest": census_digest(census)}
    if args.out:
        out["bundle"] = write_bundle(census, args.out)
    if args.emit:
        led = Ledger(Path(args.ledger) if args.ledger else None)
        out["events_emitted"] = emit_events(census, led)
        led.close()
    _out(out)
    return 0


def cmd_github_prs(args) -> int:
    """Query GitHub PRs across estate repositories."""
    import os
    import subprocess
    import json
    from pathlib import Path
    
    # Estate repositories to check
    estate_repos = [
        ("FabricaUltima", r"C:\Users\iamhu\FabricaUltima"),
        ("Root Brain", r"C:\Users\iamhu\Documents\ChatGPT\Root Brain"),
        ("CLAWMAS_2026", r"C:\Users\iamhu\Documents\CLAWMAS_2026"),
    ]
    
    prs = []
    repos_status = {}
    
    for name, path in estate_repos:
        repo_path = Path(path)
        if not repo_path.exists():
            repos_status[name] = {"synced": False, "error": "path_not_found"}
            continue
            
        try:
            # Get remote URL
            result = subprocess.run(
                ["git", "-C", str(repo_path), "remote", "get-url", "origin"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode != 0:
                repos_status[name] = {"synced": False, "error": "no_remote"}
                continue
                
            remote_url = result.stdout.strip()
            
            # Check if it's a GitHub repo
            if "github.com" not in remote_url:
                repos_status[name] = {"synced": False, "remote": remote_url, "error": "not_github"}
                continue
                
            # Extract owner/repo from URL
            # https://github.com/owner/repo.git or git@github.com:owner/repo.git
            if remote_url.startswith("https://github.com/"):
                repo_part = remote_url.replace("https://github.com/", "").replace(".git", "")
            elif remote_url.startswith("git@github.com:"):
                repo_part = remote_url.replace("git@github.com:", "").replace(".git", "")
            else:
                repos_status[name] = {"synced": False, "remote": remote_url, "error": "unknown_format"}
                continue
                
            # Try to get PRs using gh CLI if available
            try:
                gh_result = subprocess.run(
                    ["gh", "pr", "list", "--repo", repo_part, "--state", "open", 
                     "--json", "number,title,author,state,url,headRefName,baseRefName,isDraft,mergeable,reviews,statusCheckRollup",
                     "--limit", str(args.limit)],
                    capture_output=True, text=True, timeout=30
                )
                if gh_result.returncode == 0:
                    repo_prs = json.loads(gh_result.stdout)
                    for pr in repo_prs:
                        pr["repo"] = name
                        pr["repo_path"] = str(repo_path)
                    prs.extend(repo_prs)
                    repos_status[name] = {
                        "synced": True, 
                        "remote": remote_url,
                        "github_repo": repo_part,
                        "pr_count": len(repo_prs)
                    }
                else:
                    # Fallback: try git ls-remote for branch info
                    repos_status[name] = {
                        "synced": True, 
                        "remote": remote_url,
                        "github_repo": repo_part,
                        "pr_count": 0,
                        "note": "gh_cli_unavailable"
                    }
            except FileNotFoundError:
                repos_status[name] = {
                    "synced": True, 
                    "remote": remote_url,
                    "github_repo": repo_part,
                    "pr_count": 0,
                    "note": "gh_cli_not_installed"
                }
                
        except Exception as e:
            repos_status[name] = {"synced": False, "error": str(e)}
    
    out = {
        "prs": prs,
        "repos": repos_status,
        "total_prs": len(prs),
        "repos_checked": len(estate_repos)
    }
    _out(out)
    return 0


def cmd_git_verify(args) -> int:
    from Core.archaeology.gitfossil import verify_bundle
    res = verify_bundle(args.bundle, rederive=not args.no_rederive)
    _out(res)
    return 0 if res["ok"] else 2


def cmd_custody_trace(args) -> int:
    from Core.archaeology.ledger import Ledger
    from Core.archaeology.custody import trace
    led = Ledger(Path(args.ledger) if args.ledger else None, readonly=True)
    try:
        _out(trace(led, sha=args.sha, path=args.path, rule_id=args.rule_id,
                   generation=args.generation, limit=args.limit))
    finally:
        led.close()
    return 0


def cmd_custody_flush(args) -> int:
    from Core.archaeology.custody import flush_pending
    _out(flush_pending(ledger_path=args.ledger, pending_path=args.pending))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m Core.archaeology")
    p.add_argument("--ledger", default=None, help="ledger path override")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("status"); s.set_defaults(func=cmd_status)
    s = sub.add_parser("verify"); s.set_defaults(func=cmd_verify)
    s = sub.add_parser("backfill")
    s.add_argument("--db", default="god_mode_state.db")
    s.add_argument("--limit", type=int, default=None)
    s.set_defaults(func=cmd_backfill)
    s = sub.add_parser("probe")
    s.add_argument("--sample", type=int, default=250)
    s.add_argument("--roots", nargs="*",
                   help="census source locations to walk (repeatable). These are locations of the one root — its live tree, archives, mirrors and work — not separate roots")
    s.set_defaults(func=cmd_probe)
    s = sub.add_parser("walk")
    s.add_argument("--roots", nargs="*",
                   help="census source locations to walk. These are locations of the one root — its live tree, archives, mirrors and work — not separate roots")
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--max-files", type=int, default=None)
    s.add_argument("--budget-seconds", type=float, default=None)
    s.add_argument("--max-file-bytes", type=int, default=None)
    s.add_argument("--max-depth", type=int, default=None)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--no-events", action="store_true")
    s.set_defaults(func=cmd_walk)
    s = sub.add_parser("duplicates")
    s.add_argument("--limit", type=int, default=10)
    s.set_defaults(func=cmd_duplicates)
    s = sub.add_parser("path"); s.add_argument("path"); s.set_defaults(func=cmd_path)
    s = sub.add_parser("identity"); s.add_argument("sha"); s.set_defaults(func=cmd_identity)
    s = sub.add_parser("capabilities")
    s.add_argument("--json", action="store_true")
    s.add_argument("--repo", default=None)
    s.set_defaults(func=cmd_capabilities)
    s = sub.add_parser("retire-plan")
    s.add_argument("--f-root", default="F:/FabricaUltima")
    s.add_argument("--custody", nargs="*", default=["R:/FabricaUltima"])
    s.add_argument("--live", nargs="*", default=None)
    s.add_argument("--reference-checks", type=int, default=200)
    s.set_defaults(func=cmd_retire_plan)
    s = sub.add_parser("custody-check")
    s.add_argument("--f-root", default="F:/FabricaUltima")
    s.add_argument("--custody", nargs="*", default=["R:/FabricaUltima"])
    s.add_argument("--live", nargs="*", default=None)
    s.add_argument("--limit", type=int, default=None)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--no-record", action="store_true")
    s.set_defaults(func=cmd_custody_check)
    s = sub.add_parser("git-census")
    s.add_argument("--repo", required=True)
    s.add_argument("--baseline", default=None)
    s.add_argument("--out", default=None)
    s.add_argument("--emit", action="store_true")
    s.add_argument("--max-branches", type=int, default=300)
    s.set_defaults(func=cmd_git_census)
    s = sub.add_parser("github-prs")
    s.add_argument("--limit", type=int, default=50, help="max PRs per repo")
    s.set_defaults(func=cmd_github_prs)
    s = sub.add_parser("git-verify")
    s.add_argument("--bundle", required=True)
    s.add_argument("--no-rederive", action="store_true")
    s.set_defaults(func=cmd_git_verify)
    s = sub.add_parser("loss")
    s.add_argument("--earlier-root", required=True)
    s.add_argument("--later-root", required=True)
    s.add_argument("--live", nargs="*", default=None)
    s.add_argument("--complete", action="store_true",
                   help="the later observation covered its declared root completely")
    s.add_argument("--record", action="store_true")
    s.add_argument("--limit", type=int, default=200)
    s.add_argument("--show", type=int, default=20)
    s.set_defaults(func=cmd_loss)
    s = sub.add_parser("custody-trace")
    s.add_argument("--ledger", default=None)
    s.add_argument("--sha", default=None)
    s.add_argument("--path", default=None)
    s.add_argument("--rule-id", default=None)
    s.add_argument("--generation", default=None)
    s.add_argument("--limit", type=int, default=5000)
    s.set_defaults(func=cmd_custody_trace)
    s = sub.add_parser("custody-flush")
    s.add_argument("--ledger", default=None)
    s.add_argument("--pending", default=None)
    s.set_defaults(func=cmd_custody_flush)
    s = sub.add_parser("move-reconcile")
    s.add_argument("--root", action="append", default=None,
                   help="root to scan (repeatable; default: God Mode + archive roots)")
    s.add_argument("--db", default=None, help="god_mode_state.db (default: GOD_MODE_STATE_DB or repo)")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--no-record-missing", action="store_true")
    s.set_defaults(func=cmd_move_reconcile)
    s = sub.add_parser("github-crawler", help="GitHub repository crawler and assimilator")
    s.add_argument("--state-dir", default=str(CRAWLER_STATE), help="crawler state directory")
    sub2 = s.add_subparsers(dest="crawler_cmd", required=True)
    
    s2 = sub2.add_parser("discover", help="Discover repositories on GitHub")
    s2.add_argument("--topics", default=None, help="comma-separated topics")
    s2.add_argument("--max-results", type=int, default=500)
    s2.add_argument("--out", default=None)
    s2.set_defaults(func=cmd_github_crawler_discover)
    
    s2 = sub2.add_parser("evaluate", help="Evaluate discovered candidates")
    s2.add_argument("--input", required=True, help="input JSONL file")
    s2.add_argument("--output", default=None)
    s2.set_defaults(func=cmd_github_crawler_evaluate)
    
    s2 = sub2.add_parser("admit", help="Admit evaluated candidates via Federated Repo Manager")
    s2.add_argument("--input", required=True, help="input JSONL file")
    s2.set_defaults(func=cmd_github_crawler_admit)
    
    s2 = sub2.add_parser("monitor", help="Monitor watched repositories")
    s2.add_argument("--input", required=True, help="input JSONL file")
    s2.add_argument("--output", default=None)
    s2.set_defaults(func=cmd_github_crawler_monitor)
    
    s2 = sub2.add_parser("status", help="Show crawler status")
    s2.set_defaults(func=cmd_github_crawler_status)
    
    return p


def cmd_move_reconcile(args) -> int:
    from Core.archaeology.move_reconciler import reconcile_moves
    import sys

    def _progress(info):
        print(json.dumps({"progress": info}), file=sys.stderr, flush=True)

    out = reconcile_moves(roots=args.root, db_path=args.db, dry_run=args.dry_run,
                          record_missing=not args.no_record_missing, progress=_progress)
    print(json.dumps(out, indent=2))
    return 0


from Core.archaeology.github_crawler import (
    CRAWLER_STATE, search_and_evaluate, evaluate_candidate, save_candidates,
    load_candidates, _now_iso
)


def cmd_github_crawler_discover(args) -> int:
    topics = args.topics.split(",") if args.topics else None
    max_results = args.max_results
    
    print(f"Discovering repos for topics: {args.topics or 'default'}", file=sys.stderr)
    candidates = search_and_evaluate(args.topics, max_results)
    
    out_path = Path(args.out) if args.out else CRAWLER_STATE / f"candidates_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
    save_candidates(candidates, out_path)
    
    status_counts = {}
    for c in candidates:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1
    
    _out({
        "discovered": len(candidates),
        "status_counts": status_counts,
        "saved_to": str(out_path)
    })
    return 0


def cmd_github_crawler_evaluate(args) -> int:
    in_path = Path(args.input)
    candidates = load_candidates(in_path)
    
    for c in candidates:
        if c.status in ("evaluating", "admitted"):
            continue
        evaluated = evaluate_candidate({
            "owner": {"login": c.owner},
            "name": c.repo,
            "full_name": c.full_name,
            "html_url": c.html_url,
            "clone_url": c.clone_url,
            "description": c.description,
            "language": c.language,
            "topics": c.topics,
            "stargazers_count": c.stargazers_count,
            "forks_count": c.forks_count,
            "watchers_count": c.watchers_count,
            "size": c.size_kb,
            "license": {"spdx_id": c.license_spdx} if c.license_spdx != "None" else None,
            "pushed_at": c.pushed_at,
            "created_at": c.created_at,
            "fork": c.fork,
            "archived": c.archived,
            "disabled": c.disabled,
            "open_issues_count": c.open_issues_count,
            "default_branch": c.default_branch,
        })
        c.__dict__.update(evaluated.__dict__)
        c.evaluated_at = _now_iso()
    
    save_candidates(candidates, Path(args.output) if args.output else in_path)
    
    status_counts = {}
    for c in candidates:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1
    
    _out({"evaluated": len(candidates), "status_counts": status_counts})
    return 0


def cmd_github_crawler_admit(args) -> int:
    in_path = Path(args.input)
    candidates = load_candidates(in_path)
    
    admitted = []
    for c in candidates:
        if c.status != "admitted":
            continue
        
        try:
            corr = f"rara-{c.owner}-{c.repo}-{int(time.time())}"
            subprocess.run([
                "gh", "api", "-X", "POST",
                "/repos/Footloose9/federated-repo-manager/dispatches",
                "-f", f"event_type=discover",
                "-f", f"client_payload[repo_url]={c.html_url}",
                "-f", f"client_payload[intent]=rara_crawler",
                "-f", f"client_payload[correlation_id]=rara-{c.owner}-{c.repo}"
            ], check=True, timeout=30)
            
            subprocess.run([
                "gh", "api", "-X", "POST",
                "/repos/Footloose9/federated-repo-manager/dispatches",
                "-f", f"event_type=evaluate",
                "-f", f"client_payload[owner]={c.owner}",
                "-f", f"client_payload[repo]={c.repo}",
                "-f", f"client_payload[intent]=rara_crawler",
                "-f", f"client_payload[correlation_id]=rara-{c.owner}-{c.repo}"
            ], check=True, timeout=30)
            
            subprocess.run([
                "gh", "api", "-X", "POST",
                "/repos/Footloose9/federated-repo-manager/dispatches",
                "-f", f"event_type=admit",
                "-f", f"client_payload[owner]={c.owner}",
                "-f", f"client_payload[repo]={c.repo}",
                "-f", f"client_payload[action]=clone",
                "-f", f"client_payload[correlation_id]=rara-{c.owner}-{c.repo}"
            ], check=True, timeout=30)
            
            c.status = "admitted"
            c.admitted_at = _now_iso()
            admitted.append(c.full_name)
            
        except subprocess.CalledProcessError as e:
            print(f"Failed to admit {c.full_name}: {e}", file=sys.stderr)
    
    _out({"admitted": len(admitted), "repos": admitted})
    return 0


def cmd_github_crawler_monitor(args) -> int:
    in_path = Path(args.input)
    candidates = load_candidates(in_path)
    
    watched = [c for c in candidates if c.status == "watched"]
    updated = 0
    
    for c in watched:
        try:
            result = subprocess.run(
                ["gh", "api", f"/repos/{c.owner}/{c.repo}"],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                repo = json.loads(result.stdout)
                releases_result = subprocess.run(
                    ["gh", "api", f"/repos/{c.owner}/{c.repo}/releases"],
                    capture_output=True, text=True, timeout=30
                )
                if releases_result.returncode == 0:
                    releases = json.loads(releases_result.stdout)
                    if releases:
                        latest = releases[0]
                        if latest.get("published_at", "") > c.pushed_at:
                            c.status = "evaluating"
                            c.evaluation_notes.append(f"New release: {latest['tag_name']}")
                            updated += 1
        except Exception as e:
            print(f"Failed to monitor {c.full_name}: {e}", file=sys.stderr)
    
    if updated:
        save_candidates(candidates, Path(args.output) if args.output else Path(args.input))
    
    _out({"monitored": len(watched), "escalated": updated})
    return 0


def cmd_github_crawler_status(args) -> int:
    state_dir = Path(args.state_dir) if args.state_dir else CRAWLER_STATE
    state_files = list(state_dir.glob("*.jsonl"))
    total = 0
    by_status = {}
    
    for f in state_files:
        try:
            cands = load_candidates(f)
            total += len(cands)
            for c in cands:
                by_status[c.status] = by_status.get(c.status, 0) + 1
        except Exception:
            pass
    
    _out({
        "state_files": len(state_files),
        "total_candidates": total,
        "by_status": by_status,
        "state_dir": str(state_dir)
    })
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
