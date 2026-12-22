"""Restoration ladder — run one restoration candidate end to end, off to the side.

This module proves the restoration path against real bytes without ever
touching the live tree:

  plan   : resolve a candidate sha against the append-only ledger, verify the
           source bytes still hash to that sha, name a staging target.
  stage  : clone the repository at HEAD into a disposable directory
           (``git clone --shared``: objects borrowed, worktree copied) and copy
           the verified bytes in at the staging target.
  verify : hash the staged copy and run a verification command inside the
           clone (by default: byte-compile a ``.py`` candidate or stat any
           other file).
  record : write a JSON evidence record; delete the clone unless asked to keep.

No function here writes to the live repository or to the ledger. Applying a
restoration to the live tree stays unimplemented on purpose: that is the
human-approval gate, and this module is the rung immediately below it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterable, Optional

from Core.archaeology.ledger import Ledger
from Core.archaeology.planner import is_policy_retired

TARGET_PREFIX = "_restoration_staging"


def sha256_file(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_plan(ledger: Ledger, sha: str, *, source: Optional[str] = None,
               target_rel: Optional[str] = None) -> dict:
    """Resolve one candidate sha into a restoration plan. Read-only."""
    rows = ledger.occurrence_rows(sha=sha, limit=5000)
    if not rows:
        return {"ok": False, "reason": "sha_not_in_ledger", "sha256": sha}
    candidates = [source] if source else [r["path"] for r in rows]
    verified: list[dict] = []
    notes: list[str] = []
    for path in candidates:
        exists = os.path.isfile(path)
        if not exists:
            notes.append(f"absent: {path}")
            continue
        actual = sha256_file(path)
        if actual != sha:
            notes.append(f"content_mismatch: {path}")
            continue
        if is_policy_retired(path):
            notes.append(f"policy_retired: {path}")
            continue
        verified.append({"path": path, "sha256": actual,
                         "size": os.path.getsize(path)})
    if not verified:
        return {"ok": False, "reason": "no_verified_source", "sha256": sha,
                "notes": notes[:20]}
    chosen = verified[0]
    name = os.path.basename(chosen["path"].replace("\\", "/"))
    rel = target_rel or f"{TARGET_PREFIX}/{sha[:12]}_{name}"
    plan = {
        "ok": True,
        "sha256": sha,
        "source": chosen,
        "verified_sources": [v["path"] for v in verified],
        "ledger_occurrences": len(rows),
        "ledger_paths": [r["path"] for r in rows[:10]],
        "target_rel": rel,
        "notes": notes[:20],
        "executable": False,
        "human_application_required": True,
        "steps": ["plan", "stage_in_disposable_clone", "verify", "record_evidence"],
        "live_application": "not_implemented_human_gate",
    }
    return plan


def _git(repo: str | os.PathLike, *args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(Path(repo).as_posix()), *args],
                          capture_output=True, text=True, timeout=timeout)


def repo_state(repo: str | os.PathLike) -> dict:
    head = _git(repo, "rev-parse", "HEAD")
    status = _git(repo, "status", "--porcelain")
    return {"head": head.stdout.strip() if head.returncode == 0 else None,
            "status": status.stdout if status.returncode == 0 else None}


def verify_command_for(rel: str, candidate: str) -> list[str]:
    if candidate.lower().endswith(".py"):
        return [sys.executable, "-B", "-m", "py_compile", rel]
    return [sys.executable, "-B", "-c",
            "import pathlib,sys; sys.exit(0 if pathlib.Path(sys.argv[1]).is_file() else 1)",
            rel]


def run_ladder(ledger: Ledger, sha: str, *, repo: str | os.PathLike,
               source: Optional[str] = None, target_rel: Optional[str] = None,
               extra_verify: Optional[Iterable[Iterable[str]]] = None,
               clone_parent: Optional[str] = None, keep_clone: bool = False,
               evidence_path: Optional[str] = None) -> dict:
    """Run plan -> stage -> verify -> record for one candidate. Live tree untouched."""
    before = repo_state(repo)
    steps: list[dict] = []

    def step(name: str, ok: bool, **detail) -> None:
        steps.append({"step": name, "ok": bool(ok), "ts": time.time(), **detail})

    plan = build_plan(ledger, sha, source=source, target_rel=target_rel)
    step("plan", plan.get("ok", False),
         reason=plan.get("reason"), source=(plan.get("source") or {}).get("path"),
         target_rel=plan.get("target_rel"))
    if not plan.get("ok"):
        return {"ok": False, "plan": plan, "steps": steps,
                "live_repo_untouched": True}

    if shutil.which("git") is None:
        step("stage_in_disposable_clone", False, reason="git_not_found")
        return {"ok": False, "plan": plan, "steps": steps,
                "live_repo_untouched": True}

    parent = Path(clone_parent or tempfile.gettempdir())
    parent.mkdir(parents=True, exist_ok=True)
    clone_dir = Path(tempfile.mkdtemp(prefix="fabrica_restore_clone_", dir=str(parent)))
    # mkdtemp creates the directory; git clone wants a non-existent or empty target
    clone = clone_dir / "repo"
    try:
        proc = subprocess.run(
            ["git", "clone", "--quiet", "--shared", "--no-checkout",
             str(Path(repo).as_posix()), str(clone.as_posix())],
            capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            step("stage_in_disposable_clone", False, reason="clone_failed",
                 stderr=proc.stderr[-2000:])
            return {"ok": False, "plan": plan, "steps": steps,
                    "live_repo_untouched": True}
        checkout = _git(clone, "checkout", "--quiet", "HEAD")
        if checkout.returncode != 0:
            step("stage_in_disposable_clone", False, reason="checkout_failed",
                 stderr=checkout.stderr[-2000:])
            return {"ok": False, "plan": plan, "steps": steps,
                    "live_repo_untouched": True}

        target = clone / plan["target_rel"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(plan["source"]["path"], target)
        staged_sha = sha256_file(target)
        staged_ok = staged_sha == sha
        step("stage_in_disposable_clone", staged_ok,
             clone=str(clone), target_rel=plan["target_rel"],
             staged_sha256=staged_sha,
             clone_head=_git(clone, "rev-parse", "HEAD").stdout.strip())
        if not staged_ok:
            return {"ok": False, "plan": plan, "steps": steps,
                    "live_repo_untouched": True}

        cmds = [verify_command_for(plan["target_rel"], plan["source"]["path"])]
        for extra in (extra_verify or []):
            cmds.append(list(extra))
        all_ok = True
        for i, cmd in enumerate(cmds):
            run = subprocess.run(cmd, cwd=str(clone), capture_output=True,
                                 text=True, timeout=600)
            ok = run.returncode == 0
            all_ok = all_ok and ok
            step(f"verify_{i}", ok, cmd=cmd, returncode=run.returncode,
                 stdout=run.stdout[-3000:], stderr=run.stderr[-3000:])
    finally:
        if not keep_clone:
            shutil.rmtree(clone_dir, ignore_errors=True)

    after = repo_state(repo)
    untouched = before == after
    evidence = {
        "ok": bool(all_ok and untouched),
        "plan": plan,
        "steps": steps,
        "live_repo_untouched": untouched,
        "live_repo_state_before": before,
        "live_repo_state_after": after,
        "clone_kept": bool(keep_clone),
        "clone_path": str(clone) if keep_clone else None,
        "recorded_at": time.time(),
        "applied_to_live": False,
        "human_application_required": True,
    }
    if evidence_path:
        ep = Path(evidence_path)
        ep.parent.mkdir(parents=True, exist_ok=True)
        ep.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
        evidence["evidence_path"] = str(ep)
    return evidence


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Prove one restoration in a disposable clone.")
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--source", default=None)
    ap.add_argument("--target-rel", default=None)
    ap.add_argument("--evidence", default=None)
    ap.add_argument("--keep-clone", action="store_true")
    args = ap.parse_args(argv)
    ledger = Ledger(args.ledger, readonly=True)
    try:
        result = run_ladder(ledger, args.sha, repo=args.repo, source=args.source,
                            target_rel=args.target_rel, keep_clone=args.keep_clone,
                            evidence_path=args.evidence)
    finally:
        ledger.close()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
