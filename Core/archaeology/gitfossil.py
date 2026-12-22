"""Repository archaeologist, recomposed: deterministic read-only git census.

Method recovered from the Repository Archaeologist / Restoration Architect
reference portfolio and rewritten clean:
  * no code from the examined repository is executed (git plumbing only)
  * no merge, delete, reset, prune or checkout in the examined repository
  * reports are written outside the examined repository, atomically, never
    overwriting an existing bundle
  * a bundle is not trusted until its report digest re-derives from the live
    repository (``verify_bundle(..., rederive=True)``)

It is one extractor feeding the archaeology ledger; it decides nothing about
restoration. Disposition stays with the planner and needs a human step.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Optional

SCHEMA = "archaeology_git_census_v1"
BUNDLE_SCHEMA = "archaeology_git_bundle_v1"
ENGINE = "fabrica-ultima-core-archaeology-gitfossil/1"

INVARIANTS = {
    "source_repository_mutated": False,
    "auto_merge_in_source": False,
    "auto_delete_in_source": False,
    "human_application_required": True,
    "executes_examined_code": False,
}


class CensusError(RuntimeError):
    pass


def _git(repo: str | Path, *args: str, timeout: float = 30.0) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=True, timeout=timeout)


def _rev(repo: str | Path, spec: str) -> Optional[str]:
    p = _git(repo, "rev-parse", "--verify", "--quiet", spec)
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else None


def _is_ancestor(repo: str | Path, a: str, b: str) -> bool:
    return _git(repo, "merge-base", "--is-ancestor", a, b).returncode == 0


def _inside(child: str | Path, parent: str | Path) -> bool:
    c = os.path.normcase(os.path.abspath(str(child)))
    p = os.path.normcase(os.path.abspath(str(parent)))
    return c == p or c.startswith(p + os.sep)


def branch_census(repo: str | Path, *, baseline: Optional[str] = None,
                  max_branches: int = 300) -> dict:
    """Deterministic census of local branches against a baseline commit."""
    repo = Path(repo)
    if (repo / ".git").exists() is False and not (repo / "HEAD").exists():
        if not (repo / ".git").exists():
            p = _git(repo, "rev-parse", "--git-dir")
            if p.returncode != 0:
                raise CensusError(f"not a git repository: {repo}")
    head = _rev(repo, "HEAD")
    if not head:
        raise CensusError("repository has no HEAD commit")
    base = _rev(repo, (baseline or "HEAD") + "^{commit}")
    if not base:
        raise CensusError(f"baseline not found: {baseline or 'HEAD'}")
    base_tree = _rev(repo, f"{base}^{{tree}}")
    refs = _git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.split()
    names = sorted(r for r in refs if r)
    truncated = len(names) > max_branches
    branches = []
    classes: dict[str, int] = {}
    for name in names[:max_branches]:
        tip = _rev(repo, f"refs/heads/{name}^{{commit}}")
        if not tip:
            continue
        tree = _rev(repo, f"{tip}^{{tree}}")
        lr = _git(repo, "rev-list", "--left-right", "--count", f"{base}...{tip}").stdout.split()
        ahead = int(lr[1]) if len(lr) == 2 else None
        behind = int(lr[0]) if len(lr) == 2 else None
        tip_is_base = tip == base
        if tip_is_base:
            klass = "baseline_tip"
        elif tree == base_tree:
            klass = "tree_identical_to_baseline"
        elif _is_ancestor(repo, tip, base):
            klass = "merged_ancestor"
        elif ahead is not None and ahead > 0 and behind == 0:
            klass = "fast_forward_ahead"
        elif _is_ancestor(repo, base, tip):
            klass = "ahead_of_baseline"
        else:
            klass = "diverged_unmerged"
        changed = _git(repo, "diff", "--name-status", f"{base}...{tip}").stdout
        diff_files = [ln.split("\t", 1)[-1] for ln in changed.splitlines() if ln.strip()][:40]
        commit_date = _git(repo, "log", "-1", "--format=%cI", tip).stdout.strip() or None
        branches.append({
            "branch": name, "tip": tip, "tree": tree, "class": klass,
            "ahead": ahead, "behind": behind,
            "tip_is_baseline_commit": tip_is_base,
            "tip_tree_equals_baseline_tree": tree == base_tree,
            "diff_file_count": len(diff_files), "diff_files_sample": diff_files[:10],
            "tip_commit_date": commit_date,
            "has_fossil_candidate": klass in ("fast_forward_ahead", "diverged_unmerged",
                                              "ahead_of_baseline"),
        })
        classes[klass] = classes.get(klass, 0) + 1
    return {
        "schema": SCHEMA, "engine": ENGINE,
        "repository": str(repo), "observed_at": time.time(),
        "head": head, "baseline": base, "baseline_tree": base_tree,
        "branch_count": len(names), "branches_examined": len(branches),
        "branches_truncated": truncated, "classes": classes,
        "fossil_candidates": sum(1 for b in branches if b["has_fossil_candidate"]),
        "branches": branches,
    }


def census_digest(census: dict) -> str:
    """Digest over the decision-relevant fields, not the observation clock."""
    core = {k: v for k, v in census.items() if k != "observed_at"}
    blob = json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def write_bundle(census: dict, out_dir: str | Path) -> dict:
    """Write report + manifest outside the examined repository. Never overwrites."""
    out = Path(out_dir)
    if _inside(out, census["repository"]):
        raise CensusError("refusing to write a bundle inside the examined repository")
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "report.json"
    manifest_path = out / "manifest.json"
    if report_path.exists() or manifest_path.exists():
        raise CensusError("bundle already exists; refusing to overwrite")
    report_bytes = json.dumps(census, indent=2, sort_keys=True).encode("utf-8")
    digest = census_digest(census)
    manifest = {
        "schema": BUNDLE_SCHEMA, "engine": ENGINE,
        "created_at": time.time(),
        "repository": census["repository"],
        "head": census["head"], "baseline": census["baseline"],
        "report_digest": digest,
        "report_sha256": hashlib.sha256(report_bytes).hexdigest(),
        "invariants": dict(INVARIANTS),
        "trial_state": "not_applicable_read_only_census",
    }
    with open(report_path, "xb") as fh:
        fh.write(report_bytes)
    with open(manifest_path, "xb") as fh:
        fh.write(json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"))
    return {"bundle": str(out), "report_digest": digest,
            "report_sha256": manifest["report_sha256"]}


def verify_bundle(bundle_dir: str | Path, *, rederive: bool = True) -> dict:
    """Verify a bundle against its manifest and, optionally, the live repository."""
    b = Path(bundle_dir)
    reasons: list[str] = []
    try:
        manifest = json.loads((b / "manifest.json").read_text(encoding="utf-8"))
        report_bytes = (b / "report.json").read_bytes()
        report = json.loads(report_bytes.decode("utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "reasons": [f"unreadable bundle: {e}"]}
    if manifest.get("schema") != BUNDLE_SCHEMA:
        reasons.append("manifest schema mismatch")
    if hashlib.sha256(report_bytes).hexdigest() != manifest.get("report_sha256"):
        reasons.append("report bytes differ from manifest report_sha256")
    if census_digest(report) != manifest.get("report_digest"):
        reasons.append("report content differs from manifest report_digest")
    inv = manifest.get("invariants") or {}
    for k, v in INVARIANTS.items():
        if inv.get(k) is not v:
            reasons.append(f"invariant violated or missing: {k}")
    if rederive:
        try:
            live = branch_census(report["repository"], baseline=report["baseline"],
                                 max_branches=report["branches_examined"])
        except (CensusError, subprocess.SubprocessError, OSError) as e:
            reasons.append(f"re-derivation failed: {e}")
        else:
            if live["head"] != report["head"]:
                reasons.append("repository head moved since the bundle was written")
            if census_digest(live) != manifest.get("report_digest"):
                reasons.append("report content differs from live re-derivation")
    return {"ok": not reasons, "reasons": reasons,
            "report_digest": manifest.get("report_digest")}


def emit_events(census: dict, ledger, *, actor: str = "gitfossil") -> int:
    """Append one event per fossil-candidate branch. Subject = repo@tip."""
    n = 0
    for br in census["branches"]:
        ledger.add_event(
            "git.branch_observed", f"{census['repository']}@{br['tip']}", actor=actor,
            detail={"branch": br["branch"], "class": br["class"],
                    "ahead": br["ahead"], "behind": br["behind"],
                    "diff_file_count": br["diff_file_count"],
                    "fossil_candidate": br["has_fossil_candidate"],
                    "baseline": census["baseline"],
                    "report_digest": census_digest(census)},
        )
        n += 1
    return n
