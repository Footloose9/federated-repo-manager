"""Disposition planner — classification only, never application.

Vocabulary follows the Repository Archaeologist / Restoration Architect
contract and adds the estate-specific class the clean governing scope requires:
``retired_by_authority_or_policy`` (quarantined or deliberately retired
material is evidence, never restoration staging).

Every disposition is a *decision record with a basis*; nothing here applies a
patch, merges, deletes or promotes anything. Human application remains required
for every restoration candidate.
"""
from __future__ import annotations

import os
from typing import Iterable

from Core.archaeology.ledger import Ledger
from Core.archaeology.resolver import LiveReferenceIndex, basename_owner_counts

DISPOSITIONS = (
    "restoration_candidate",
    "candidate_for_human_choice",
    "requires_human_merge_resolution",
    "archive_content_equivalent",
    "archive_no_restoration",
    "retired_by_authority_or_policy",
)

POLICY_PATH_MARKERS = ("/quarantine/", "\\quarantine\\", "_retired_mirrors",
                       "/quarantine_", "/historical/", "\\historical\\")


def is_policy_retired(path: str) -> bool:
    low = str(path).replace("\\", "/").lower()
    return any(m.replace("\\", "/") in low for m in POLICY_PATH_MARKERS)


def classify_loss(candidate: dict, ledger: Ledger, *, live_roots: Iterable[str],
                  later_root_complete: bool,
                  live_index: LiveReferenceIndex | None = None,
                  name_owners: dict[str, int] | None = None) -> dict:
    """Classify one loss candidate from ``resolver.loss_candidates``."""
    sha = candidate["sha256"]
    earlier_path = candidate["earlier_path"]
    basis: dict = {"earlier_path": earlier_path, "sha256": sha,
                   "occurrences_elsewhere": candidate.get("occurrences_anywhere"),
                   "later_root_complete": bool(later_root_complete)}

    if is_policy_retired(earlier_path):
        return {"sha256": sha, "disposition": "retired_by_authority_or_policy",
                "incomplete_history": False, "basis": basis}

    if not later_root_complete:
        return {"sha256": sha, "disposition": "candidate_for_human_choice",
                "incomplete_history": True, "basis": basis}

    if candidate.get("occurrences_anywhere", 0) >= 1:
        return {"sha256": sha, "disposition": "archive_content_equivalent",
                "incomplete_history": False, "basis": basis}

    name = os.path.basename(earlier_path.replace("\\", "/"))
    owners = name_owners if name_owners is not None else basename_owner_counts(ledger)
    index = live_index if live_index is not None else LiveReferenceIndex(live_roots)
    if owners.get(name.lower(), 0) > 1:
        # The name belongs to several recorded paths; a bare mention cannot say
        # which file it means, so it is not evidence that this one was lost.
        referrers = []
        rule = "ambiguous_basename_not_evidence_v2"
    else:
        referrers = index.referrers(name, limit=5) if name else []
        rule = "live_code_unique_basename_word_boundary_v2"
    basis["live_referrers"] = referrers[:5]
    basis["live_referrer_rule"] = rule
    if referrers:
        return {"sha256": sha, "disposition": "restoration_candidate",
                "incomplete_history": False, "basis": basis,
                "human_application_required": True}
    return {"sha256": sha, "disposition": "archive_no_restoration",
            "incomplete_history": False, "basis": basis}


def record_decision(ledger: Ledger, verdict: dict, *, actor: str = "archaeology") -> int:
    return ledger.add_decision(
        verdict["sha256"], verdict["disposition"],
        basis={"incomplete_history": verdict.get("incomplete_history", False),
               **verdict.get("basis", {})}, actor=actor)
