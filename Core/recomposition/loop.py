"""One piece at a time: classify a content hash, record the verdict, take the next.

A piece is one distinct content hash recorded in the archaeology ledger. For
each piece the loop answers, from recorded facts only:

  1. does the active runtime already carry these bytes?      -> active_in_runtime
  2. does living code name it while it is absent?            -> live_code_dependency_missing
  3. is it quarantined / historically retired by policy?     -> retired_by_policy
  4. does it sit unversioned inside the live repo?           -> unversioned_live_copy
  5. otherwise it is held in custody elsewhere, inert         -> archived_elsewhere_no_live_use

The verdict is appended once to the ledger's append-only ``decision`` table
with its basis and the delegated self-grant that authorized it. Nothing is
deleted, moved, overwritten, restored or executed. Re-running skips pieces
that already have a recomposition decision, so the loop resumes where it
stopped and its output is deterministic for a given ledger state.

Effects beyond recording a classification (apply a restoration, move custody
bytes, delete anything, execute legacy code) are protected effects: see
``Core/recomposition/authority.py``. The loop never reaches them.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from typing import Iterable, Optional

from Core.archaeology.ledger import Ledger
from Core.archaeology.planner import is_policy_retired
from Core.archaeology.resolver import (
    LiveReferenceIndex,
    basename_owner_counts,
    is_record_surface,
)
from Core.recomposition import anchors, authority

REPO = "C:/Users/iamhu/FabricaUltima"
ACTOR = authority.ACTOR
RULE_TAG = "recomposition_v1"

DISPOSITIONS = (
    "active_in_runtime",
    "live_code_dependency_missing",
    "retired_by_policy",
    "unversioned_live_copy",
    "archived_elsewhere_no_live_use",
)

NEXT_ACTION = {
    "active_in_runtime": "none_already_active",
    "live_code_dependency_missing": "stage_disposable_clone",
    "retired_by_policy": "none_archived_by_policy",
    "unversioned_live_copy": "flag_unversioned",
    "archived_elsewhere_no_live_use": "none_kept_in_custody",
}

VERDICT = {
    "active_in_runtime": "already_active",
    "live_code_dependency_missing": "lift_candidate",
    "retired_by_policy": "archive_inert",
    "unversioned_live_copy": "keep_observed",
    "archived_elsewhere_no_live_use": "archive_inert",
}


def _norm(path: str) -> str:
    return str(path).replace("\\", "/")


def tracked_files(repo: str = REPO) -> set:
    """Lower-case repo-relative paths currently tracked by git."""
    proc = subprocess.run(
        ["git", "-C", repo, "ls-files", "-z"], capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0:
        raise RuntimeError("git ls-files failed: " + proc.stderr.decode("utf-8", "replace")[:200])
    return {p.lower() for p in proc.stdout.decode("utf-8", "replace").split("\0") if p}


def _in_repo_relative(path: str, repo: str) -> Optional[str]:
    low = _norm(path).lower()
    prefix = _norm(repo).lower().rstrip("/") + "/"
    if low.startswith(prefix):
        return low[len(prefix):]
    return None


@dataclass
class LoopContext:
    repo: str = REPO
    tracked: set = field(default_factory=set)
    name_owners: Optional[dict] = None
    index: Optional[LiveReferenceIndex] = None
    ref_root: Optional[Iterable[str]] = None

    def owners(self, ledger: Ledger) -> dict:
        if self.name_owners is None:
            self.name_owners = basename_owner_counts(ledger)
        return self.name_owners

    def live_index(self) -> LiveReferenceIndex:
        if self.index is None:
            roots = list(self.ref_root) if self.ref_root is not None else [self.repo]
            self.index = LiveReferenceIndex(roots)
        return self.index


def piece_facts(ledger: Ledger, sha: str) -> dict:
    rows = ledger._conn.execute(
        "SELECT path, root, volume, size, outcome FROM occurrence "
        "WHERE content_sha256 = ? ORDER BY path ASC",
        (sha,),
    ).fetchall()
    occ = [dict(r) for r in rows]
    sizes = [o["size"] for o in occ if o.get("size") is not None]
    return {
        "sha256": sha,
        "size": max(sizes) if sizes else None,
        "occurrences": occ,
        "roots": sorted({o.get("root") or "" for o in occ}),
    }


def classify(facts: dict, ctx: LoopContext, ledger: Ledger) -> dict:
    """Pure classification of one piece from recorded facts. No writes."""
    occ = facts["occurrences"]

    active = []
    unversioned = []
    tracked_missing = []
    for o in occ:
        path = _norm(o["path"])
        rel = _in_repo_relative(path, ctx.repo)
        if rel is None or is_policy_retired(path):
            continue
        if rel in ctx.tracked:
            if os.path.isfile(path):
                active.append(path)
            else:
                tracked_missing.append(path)
        else:
            unversioned.append(path)

    basis: dict = {
        "rule": RULE_TAG,
        "sha256": facts["sha256"],
        "size": facts.get("size"),
        "occurrence_count": len(occ),
        "roots": facts.get("roots", []),
        "paths": [o["path"] for o in occ][:5],
        "classification_only": True,
    }

    if active:
        basis["tracked_active_paths"] = sorted(active)[:5]
        disposition = "active_in_runtime"
    elif unversioned:
        basis["unversioned_paths"] = sorted(unversioned)[:5]
        disposition = "unversioned_live_copy"
    elif all(is_policy_retired(o["path"]) or o.get("outcome") == "catalog:retired" for o in occ):
        disposition = "retired_by_policy"
    else:
        # Does living code name a basename whose bytes are elsewhere on disk?
        external_present = sorted({_norm(o["path"]) for o in occ
                                   if _in_repo_relative(_norm(o["path"]), ctx.repo) is None
                                   and os.path.isfile(_norm(o["path"]))})
        refs: list[str] = []
        named: list[str] = []
        owners = ctx.owners(ledger)
        index = None
        for o in occ[:64]:
            path = _norm(o["path"])
            base = os.path.basename(path).lower()
            if len(base) < 6 or owners.get(base, 1) > 1 or is_policy_retired(path):
                continue
            if index is None:
                index = ctx.live_index()
            if index.is_discriminating(base):
                found = index.referrers(base)
                if found:
                    named.append(base)
                    for r in found:
                        if r not in refs:
                            refs.append(r)
        basis["tracked_missing_paths"] = sorted(tracked_missing)[:5]
        if refs and external_present:
            basis["external_active_paths"] = external_present[:5]
            basis["referrer_basenames"] = sorted(set(named))[:5]
            basis["referrers"] = refs[:5]
            disposition = "active_in_runtime"
        elif refs:
            basis["referrer_basenames"] = sorted(set(named))[:5]
            basis["referrers"] = refs[:5]
            disposition = "live_code_dependency_missing"
        elif tracked_missing:
            disposition = "unversioned_live_copy"
            basis["unversioned_paths"] = sorted(tracked_missing)[:5]
        else:
            disposition = "archived_elsewhere_no_live_use"

    return {
        "disposition": disposition,
        "verdict": VERDICT[disposition],
        "next_action": NEXT_ACTION[disposition],
        "basis": basis,
    }


def record_piece(ledger: Ledger, sha: str, ctx: LoopContext, *, facts: Optional[dict] = None,
                 revision: Optional[str] = None) -> dict:
    """Classify one piece and append its decision. Returns the written record."""
    subject = f"sha256:{sha}"
    facts = facts or piece_facts(ledger, sha)
    result = classify(facts, ctx, ledger)
    grants = [
        authority.self_grant("recomposition.classify", subject),
        authority.self_grant("ledger.append_decision", subject),
    ]
    basis = dict(result["basis"])
    if revision:
        basis["revision"] = revision
    basis["disposition"] = result["disposition"]
    basis["verdict"] = result["verdict"]
    basis["next_action"] = result["next_action"]
    basis["applied_effect"] = "none"
    basis["grants"] = grants
    basis["anchors"] = {
        "governing": "SPARTAN_300_AGENTS.md",
        "truth_statements_sha256": anchors.OWNER_STATEMENTS_SHA256,
        "standing_authorization": authority.STANDING_AUTHORIZATION,
    }
    decision_id = ledger.add_decision(subject, result["disposition"], basis=basis, actor=ACTOR)
    return {
        "decision_id": decision_id,
        "subject": subject,
        "disposition": result["disposition"],
        "verdict": result["verdict"],
        "next_action": result["next_action"],
    }


def decided_subjects(ledger: Ledger) -> set:
    rows = ledger._conn.execute(
        "SELECT DISTINCT subject FROM decision WHERE actor = ?", (ACTOR,)
    ).fetchall()
    return {r[0] for r in rows}


def all_pieces(ledger: Ledger) -> list:
    rows = ledger._conn.execute(
        "SELECT content_sha256 FROM occurrence GROUP BY content_sha256 ORDER BY content_sha256 ASC"
    ).fetchall()
    return [r[0] for r in rows]


def pending_pieces(ledger: Ledger) -> list:
    done = decided_subjects(ledger)
    return [sha for sha in all_pieces(ledger) if f"sha256:{sha}" not in done]


def run(
    ledger: Ledger,
    *,
    max_pieces: int = 25,
    shas: Optional[Iterable[str]] = None,
    repo: str = REPO,
    ctx: Optional[LoopContext] = None,
) -> dict:
    """Classify up to ``max_pieces`` undecided pieces, oldest hash first."""
    if ctx is None:
        ctx = LoopContext(repo=repo, tracked=tracked_files(repo))
    done = decided_subjects(ledger)
    if shas is not None:
        todo = [s for s in shas if f"sha256:{s}" not in done]
    else:
        todo = [s for s in pending_pieces(ledger) if f"sha256:{s}" not in done]
    todo = todo[:max_pieces]
    tally: dict = {}
    records = []
    for sha in todo:
        rec = record_piece(ledger, sha, ctx)
        records.append(rec)
        tally[rec["disposition"]] = tally.get(rec["disposition"], 0) + 1
    return {
        "processed": len(records),
        "tally": tally,
        "pending_after": len(pending_pieces(ledger)),
        "sample": records[:3],
    }


def status(ledger: Ledger) -> dict:
    tally = {d: 0 for d in DISPOSITIONS}
    for r in ledger._conn.execute(
        "SELECT disposition, COUNT(*) FROM decision d WHERE actor = ? AND id = "
        "(SELECT MAX(id) FROM decision WHERE subject = d.subject) GROUP BY disposition",
        (ACTOR,),
    ).fetchall():
        tally[r[0]] = tally.get(r[0], 0) + int(r[1])
    done = decided_subjects(ledger)
    total = ledger._conn.execute("SELECT COUNT(DISTINCT content_sha256) FROM occurrence").fetchone()[0]
    last = ledger._conn.execute(
        "SELECT id, subject, disposition, ts FROM decision WHERE actor = ? ORDER BY id DESC LIMIT 1",
        (ACTOR,),
    ).fetchone()
    superseded = ledger._conn.execute(
        "SELECT COUNT(*) FROM decision a WHERE actor = ? AND EXISTS "
        "(SELECT 1 FROM decision b WHERE b.subject = a.subject AND b.id > a.id)",
        (ACTOR,),
    ).fetchone()[0]
    return {
        "pieces_total": int(total),
        "pieces_decided": len(done),
        "pieces_pending": max(0, int(total) - len(done)),
        "tally": tally,
        "superseded_decisions": int(superseded),
        "open_grant_requests": len(authority.open_grant_requests(ledger)),
        "last_decision": dict(last) if last else None,
        "anchors_verified": all(r["ok"] for r in anchors.verify()),
        "standing_authorization": authority.STANDING_AUTHORIZATION,
    }

