"""RaRa GitHub Crawler — Repository Archaeologist / Restoration Architect extension.

Discovers, evaluates, assimilates, and synthesizes GitHub repositories into the
Fabrica Ultima estate. Operates under the same invariants as the core archaeology
fabric: read-only on observed sources, append-only ledger, human-gated mutations.

Capabilities:
- Topic/keyword search across GitHub
- Repository evaluation (license, activity, quality, morphism fit)
- Automated assimilation via Federated Repo Manager
- Pattern extraction and morphism mapping
- Continuous monitoring and re-evaluation
- Evidence-ledger integration
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

REPO = Path(__file__).resolve().parents[2]
ENGINE_STATE = REPO / "engine_state"
CRAWLER_STATE = ENGINE_STATE / "rara_crawler"
CAPABILITIES_PATH = REPO / "capabilities.json"
CRAWLER_STATE.mkdir(parents=True, exist_ok=True)

# Search configuration
DEFAULT_TOPICS = [
    "formal-verification", "rust", "python", "compiler", "type-system",
    "distributed-systems", "cryptography", "zero-knowledge", "blockchain",
    "machine-learning", "automated-theorem-proving", "program-synthesis",
    "static-analysis", "symbolic-execution", "model-checking", "verification",
    "security", "privacy", "cryptography", "zero-trust", "capability-security",
    "actor-model", "distributed-computing", "consensus", "byzantine-fault-tolerance",
    "functional-programming", "linear-types", "affine-types", "session-types",
    "dependent-types", "homotopy-type-theory", "proof-assistant", "coq", "lean",
    "agda", "isabelle", "fstar", "dafny", "why3", "frama-c", "cbmc", "k-framework"
]

MIN_STARS = 10
MIN_FORKS = 1
MAX_SIZE_KB = 500000  # 500 MB
MAX_AGE_DAYS = 90  # repos with pushes within this window are "active"

# License policy
APPROVED_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC", "Unlicense"}
REVIEW_LICENSES = {"GPL-3.0", "GPL-2.0", "LGPL-3.0", "AGPL-3.0", "MPL-2.0"}

# Load capabilities mapping
def _load_capabilities() -> dict:
    """Load capabilities mapping from capabilities.json."""
    if not CAPABILITIES_PATH.exists():
        return {"capabilities": {}, "default_weight": 0.5, "topic_weight": 1.0, "keyword_weight": 0.7}
    try:
        with open(CAPABILITIES_PATH) as f:
            return json.load(f)
    except Exception:
        return {"capabilities": {}, "default_weight": 0.5, "topic_weight": 1.0, "keyword_weight": 0.7}

CAPABILITIES_MAP = _load_capabilities()


@dataclass
class RepoCandidate:
    """A discovered repository candidate for evaluation."""
    owner: str
    repo: str
    full_name: str
    html_url: str
    clone_url: str
    description: str
    language: str
    topics: list[str]
    stargazers_count: int
    forks_count: int
    watchers_count: int
    size_kb: int
    license_spdx: str
    pushed_at: str
    created_at: str
    fork: bool
    archived: bool
    disabled: bool
    open_issues_count: int
    default_branch: str
    
    # Evaluation fields (populated during evaluation)
    license_status: str = ""  # "approved", "review", "rejected", "unknown"
    activity_score: float = 0.0
    quality_score: float = 0.0
    morphism_fit_score: float = 0.0
    overall_score: float = 0.0
    license_notes: str = ""
    evaluation_notes: list[str] = None
    status: str = "discovered"  # discovered, evaluating, admitted, rejected, watched
    discovered_at: str = ""
    evaluated_at: str = ""
    admitted_at: str = ""
    
    def __post_init__(self):
        if self.evaluation_notes is None:
            self.evaluation_notes = []


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _run_gh(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    """Run gh CLI command and return result."""
    cmd = ["gh"] + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _search_github(query: str, per_page: int = 100, sort: str = "stars", order: str = "desc") -> list[dict]:
    """Search GitHub repositories via gh API."""
    cmd = [
        "gh", "api", "-X", "GET", "/search/repositories",
        "-f", f"q={query}",
        "-f", f"per_page={per_page}",
        "-f", f"sort={sort}",
        "-f", f"order={order}"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"GitHub search failed: {result.stderr}")
    data = json.loads(result.stdout)
    return data.get("items", [])


def build_search_queries(topics: list[str], min_stars: int = MIN_STARS, 
                          min_forks: int = MIN_FORKS, max_size_kb: int = MAX_SIZE_KB,
                          pushed_within_days: int = MAX_AGE_DAYS) -> list[str]:
    """Build GitHub search queries for given topics."""
    queries = []
    base = f"stars:>={min_stars} forks:>={min_forks} size:<={max_size_kb} "
    if pushed_within_days:
        since = (datetime.now(timezone.utc) - __import__('datetime').timedelta(days=pushed_within_days)).strftime("%Y-%m-%d")
        base += f"pushed:>={since} "
    
    for topic in topics:
        queries.append(f"{base}topic:{topic}")
    
    # Also add some cross-topic queries
    queries.append(f"{base}topic:rust topic:formal-verification")
    queries.append(f"{base}topic:python topic:compiler")
    queries.append(f"{base}topic:distributed-systems topic:consensus")
    queries.append(f"{base}topic:formal-verification topic:zero-knowledge")
    
    return queries


def evaluate_candidate(repo: dict) -> RepoCandidate:
    """Evaluate a repository candidate against our criteria."""
    candidate = RepoCandidate(
        owner=repo["owner"]["login"],
        repo=repo["name"],
        full_name=repo["full_name"],
        html_url=repo["html_url"],
        clone_url=repo["clone_url"],
        description=repo.get("description") or "",
        language=repo.get("language") or "Unknown",
        topics=repo.get("topics", []),
        stargazers_count=repo.get("stargazers_count", 0),
        forks_count=repo.get("forks_count", 0),
        watchers_count=repo.get("watchers_count", 0),
        size_kb=repo.get("size", 0),
        license_spdx=repo.get("license", {}).get("spdx_id") if repo.get("license") else "None",
        pushed_at=repo.get("pushed_at", ""),
        created_at=repo.get("created_at", ""),
        fork=repo.get("fork", False),
        archived=repo.get("archived", False),
        disabled=repo.get("disabled", False),
        open_issues_count=repo.get("open_issues_count", 0),
        default_branch=repo.get("default_branch", "main"),
        discovered_at=_now_iso()
    )
    
    # License evaluation
    lic = candidate.license_spdx.upper() if candidate.license_spdx else "NONE"
    if lic in APPROVED_LICENSES:
        candidate.license_status = "approved"
        candidate.license_notes = f"License {lic} approved"
    elif lic in REVIEW_LICENSES:
        candidate.license_status = "review"
        candidate.license_notes = f"License {lic} requires legal review"
    elif lic == "NONE":
        candidate.license_status = "review"
        candidate.license_notes = "No license declared"
    else:
        candidate.license_status = "rejected"
        candidate.license_notes = f"License {lic} not in approved list"
    
    # Activity score (0-1)
    try:
        pushed = datetime.fromisoformat(candidate.pushed_at.replace('Z', '+00:00'))
        days_since_push = (datetime.now(timezone.utc) - pushed).days
        candidate.activity_score = max(0.0, 1.0 - (days_since_push / 365.0))
    except Exception:
        candidate.activity_score = 0.0
    
    # Quality score based on stars, forks, watchers, issues
    stars_norm = min(1.0, candidate.stargazers_count / 1000.0)
    forks_norm = min(1.0, candidate.forks_count / 100.0)
    watchers_norm = min(1.0, candidate.watchers_count / 500.0)
    issues_penalty = min(1.0, candidate.open_issues_count / 100.0)
    candidate.quality_score = (stars_norm * 0.4 + forks_norm * 0.3 + watchers_norm * 0.2 + (1.0 - issues_penalty) * 0.1)
    
    # Morphism fit score based on capabilities.json matching
    candidate.morphism_fit_score = _compute_morphism_fit(candidate)
    
    # Overall score (weighted)
    candidate.overall_score = (
        candidate.quality_score * 0.35 +
        candidate.activity_score * 0.25 +
        candidate.morphism_fit_score * 0.4
    )
    
    # Penalty for rejected licenses
    if candidate.license_status == "rejected":
        candidate.overall_score *= 0.1
        candidate.evaluation_notes.append("Rejected license")
    elif candidate.license_status == "review":
        candidate.overall_score *= 0.7
        candidate.evaluation_notes.append("License requires review")
    
    # Archive/disabled penalty
    if candidate.archived:
        candidate.overall_score *= 0.3
        candidate.evaluation_notes.append("Archived repository")
    if candidate.disabled:
        candidate.overall_score *= 0.1
        candidate.evaluation_notes.append("Disabled repository")
    if candidate.fork:
        candidate.overall_score *= 0.8
        candidate.evaluation_notes.append("Fork (not original)")
    
    # Determine status
    if candidate.overall_score >= 0.7 and candidate.license_status == "approved":
        candidate.status = "admitted"
    elif candidate.overall_score >= 0.5:
        candidate.status = "watched"
    else:
        candidate.status = "rejected"
    
    return candidate


def search_and_evaluate(topics: list[str] = None, max_results: int = 500) -> list[RepoCandidate]:
    """Search GitHub and evaluate candidates."""
    if topics is None:
        topics = DEFAULT_TOPICS
    
    queries = build_search_queries(topics)
    all_candidates = []
    seen = set()
    
    for query in queries:
        try:
            items = _search_github(query, per_page=100)
            for item in items:
                key = item["full_name"]
                if key in seen:
                    continue
                seen.add(key)
                candidate = evaluate_candidate(item)
                all_candidates.append(candidate)
                if len(all_candidates) >= max_results:
                    break
        except Exception as e:
            print(f"Query failed: {query} - {e}", file=sys.stderr)
        if len(all_candidates) >= max_results:
            break
    
    return all_candidates


def save_candidates(candidates: list[RepoCandidate], path: Path):
    """Save candidates to JSONL."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for c in candidates:
            f.write(json.dumps(asdict(c), default=str) + "\n")


def load_candidates(path: Path) -> list[RepoCandidate]:
    """Load candidates from JSONL."""
    candidates = []
    if not path.exists():
        return candidates
    with open(path) as f:
        for line in f:
            if line.strip():
                data = json.loads(line)
                # Convert dict back to RepoCandidate
                candidates.append(RepoCandidate(**data))
    return candidates


def _out(obj: Any):
    print(json.dumps(obj, indent=2, sort_keys=True, default=str))


def cmd_discover(args) -> int:
    """Discover repositories on GitHub matching topics."""
    topics = args.topics.split(",") if args.topics else DEFAULT_TOPICS
    max_results = args.max_results
    
    print(f"Discovering repos for topics: {topics}", file=sys.stderr)
    candidates = search_and_evaluate(topics, max_results)
    
    # Save
    out_path = Path(args.out) if args.out else CRAWLER_STATE / f"candidates_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
    save_candidates(candidates, out_path)
    
    # Summary
    status_counts = {}
    for c in candidates:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1
    
    _out({
        "discovered": len(candidates),
        "status_counts": status_counts,
        "saved_to": str(out_path)
    })
    return 0


def cmd_evaluate(args) -> int:
    """Evaluate previously discovered candidates."""
    in_path = Path(args.input)
    candidates = load_candidates(in_path)
    
    # Re-evaluate each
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
    
    # Save updated
    save_candidates(candidates, Path(args.output) if args.output else in_path)
    
    status_counts = {}
    for c in candidates:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1
    
    _out({"evaluated": len(candidates), "status_counts": status_counts})
    return 0


def cmd_admit(args) -> int:
    """Admit evaluated candidates via Federated Repo Manager."""
    in_path = Path(args.input)
    candidates = load_candidates(in_path)
    
    admitted_repos = [c for c in candidates if c.status == "admitted"]
    
    # Build dispatch events for each admitted repo
    dispatch_events = []
    for c in admitted_repos:
        dispatch_events.append({
            "event_type": "admit-windows",
            "client_payload": {
                "owner": c.owner,
                "repo": c.repo,
                "action": "clone",
                "correlation_id": f"rara-{c.owner}-{c.repo}",
                "intent": "rara_crawler"
            }
        })
    
    # If output specified, write events to file (dry-run mode)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w") as f:
            json.dump({"dispatch_events": dispatch_events}, f, indent=2)
        print(f"Wrote {len(dispatch_events)} dispatch events to {out_path}")
        _out({"admitted": len(admitted_repos), "repos": [c.full_name for c in admitted_repos], "dispatch_file": str(out_path)})
        return 0
    
    # Otherwise execute dispatches
    admitted = []
    for c in admitted_repos:
        try:
            # Discover
            subprocess.run([
                "gh", "api", "-X", "POST",
                "/repos/Footloose9/federated-repo-manager/dispatches",
                "-f", f"event_type=discover",
                "-f", f"client_payload[repo_url]={c.html_url}",
                "-f", f"client_payload[intent]=rara_crawler",
                "-f", f"client_payload[correlation_id]=rara-{c.owner}-{c.repo}"
            ], check=True, timeout=30)
            
            # Evaluate
            subprocess.run([
                "gh", "api", "-X", "POST",
                "/repos/Footloose9/federated-repo-manager/dispatches",
                "-f", f"event_type=evaluate",
                "-f", f"client_payload[owner]={c.owner}",
                "-f", f"client_payload[repo]={c.repo}",
                "-f", f"client_payload[intent]=rara_crawler",
                "-f", f"client_payload[correlation_id]=rara-{c.owner}-{c.repo}"
            ], check=True, timeout=30)
            
            # Admit (clone)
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


def cmd_monitor(args) -> int:
    """Monitor watched repositories for changes."""
    in_path = Path(args.input)
    candidates = load_candidates(in_path)
    
    watched = [c for c in candidates if c.status == "watched"]
    updated = 0
    
    for c in watched:
        # Re-fetch repo info
        try:
            result = subprocess.run(
                ["gh", "api", f"/repos/{c.owner}/{c.repo}"],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                repo = json.loads(result.stdout)
                # Check for new releases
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


def _compute_morphism_fit(candidate: RepoCandidate) -> float:
    """Compute morphism fit score based on capabilities.json mapping.
    
    Matches repo topics and keywords against Fabrica Ultima capabilities.
    Returns score 0.0-1.0.
    """
    caps = CAPABILITIES_MAP.get("capabilities", {})
    topic_weight = CAPABILITIES_MAP.get("topic_weight", 1.0)
    keyword_weight = CAPABILITIES_MAP.get("keyword_weight", 0.7)
    default_weight = CAPABILITIES_MAP.get("default_weight", 0.5)
    
    if not caps:
        return default_weight
    
    repo_topics = set(candidate.topics)
    repo_keywords = set()
    if candidate.description:
        # Extract keywords from description (simple word extraction)
        words = re.findall(r'\b[a-z]{3,}\b', candidate.description.lower())
        repo_keywords.update(w for w in words if len(w) > 3)
    
    # Add language as keyword
    if candidate.language:
        repo_keywords.add(candidate.language.lower())
    
    max_cap_score = 0.0
    total_bonus = 0.0
    matched_capabilities = 0
    
    for cap_name, cap_info in caps.items():
        cap_weight = cap_info.get("weight", 1.0)
        cap_topics = set(cap_info.get("github_topics", []))
        cap_keywords = set(cap_info.get("keywords", []))
        
        if not cap_topics and not cap_keywords:
            continue
        
        # Topic overlap score - how many of this capability's topics appear in repo
        topic_overlap = len(repo_topics & cap_topics)
        if cap_topics:
            topic_score = min(1.0, topic_overlap / len(cap_topics))
        else:
            topic_score = 0.0
        
        # Keyword overlap score
        keyword_overlap = len(repo_keywords & cap_keywords)
        if cap_keywords:
            keyword_score = min(1.0, keyword_overlap / len(cap_keywords))
        else:
            keyword_score = 0.0
        
        # Weighted combination per capability
        cap_score = (topic_score * topic_weight + keyword_score * keyword_weight) / (topic_weight + keyword_weight)
        
        # Track best match
        if cap_score > max_cap_score:
            max_cap_score = cap_score
        
        # Accumulate bonus for multiple meaningful matches
        if cap_score > 0.05:
            total_bonus += min(0.15, cap_score * 0.3)
            matched_capabilities += 1
    
    # Base score from best single capability match
    base_score = max_cap_score
    
    # Bonus for matching multiple capability areas
    if matched_capabilities > 1:
        base_score += min(0.3, total_bonus)
    
    # Ensure minimum base for any match
    if matched_capabilities > 0 and base_score < 0.3:
        base_score = 0.3
    
    return min(1.0, base_score)


def cmd_status(args) -> int:
    """Show crawler status."""
    state_files = list(CRAWLER_STATE.glob("*.jsonl"))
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
        "state_dir": str(CRAWLER_STATE)
    })
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m Core.archaeology.github_crawler")
    p.add_argument("--state-dir", default=str(CRAWLER_STATE), help="crawler state directory")
    sub = p.add_subparsers(dest="command", required=True)
    
    s = sub.add_parser("discover", help="Discover repositories on GitHub")
    s.add_argument("--topics", default=None, help="comma-separated topics")
    s.add_argument("--max-results", type=int, default=500)
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_discover)
    
    s = sub.add_parser("evaluate", help="Evaluate discovered candidates")
    s.add_argument("--input", required=True, help="input JSONL file")
    s.add_argument("--output", default=None)
    s.set_defaults(func=cmd_evaluate)
    
    s = sub.add_parser("admit", help="Admit evaluated candidates via Federated Repo Manager")
    s.add_argument("--input", required=True, help="input JSONL file")
    s.add_argument("--output", default=None, help="output JSON file for dispatch events (dry-run)")
    s.set_defaults(func=cmd_admit)
    
    s = sub.add_parser("monitor", help="Monitor watched repositories")
    s.add_argument("--input", required=True, help="input JSONL file")
    s.add_argument("--output", default=None)
    s.set_defaults(func=cmd_monitor)
    
    s = sub.add_parser("status", help="Show crawler status")
    s.set_defaults(func=cmd_status)
    
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())