"""Fail-closed admission boundary for candidate code and restoration effects.

This module only reads immutable quarantine evidence and decides whether one
candidate may cross the live boundary.  It grants no authority itself and
never mutates files: the witness guard still has to approve the protected
effect.  The admission check is deliberately a separate, testable layer so an
unreviewed, failed, superseded, ambiguous or tampered candidate cannot reach a
live seam.

Allowed states are the reviewed end states.  Every other state, missing
evidence, duplicate tips, invalid digests and I/O failures deny.
"""
from __future__ import annotations

from typing import Any, Mapping

from Core.control_plane.candidate_quarantine import discover_quarantine

SCHEMA = "PB_CANDIDATE_ADMISSION_V1"
ALLOWED_STATES = frozenset({"PROMOTABLE", "PROMOTED", "CONVERGED"})


class CandidateAdmissionDenied(PermissionError):
    """Raised when quarantine evidence does not admit a candidate."""

    def __init__(self, reason: str, discovery: Mapping[str, Any] | None = None):
        self.reason = reason
        self.discovery = dict(discovery or {})
        super().__init__("candidate admission denied: " + reason)


def _same_candidate(tip: Mapping[str, Any], candidate_ref: str, input_fingerprint: str) -> bool:
    provenance = tip.get("provenance", {})
    return (provenance.get("candidate_ref") == candidate_ref
            and provenance.get("input_fingerprint") == input_fingerprint)


def _bound_matches(expected: str | None, actual: Any) -> bool:
    return expected is None or actual == expected


def _deny(reason: str, discovery: Mapping[str, Any] | None = None) -> None:
    raise CandidateAdmissionDenied(reason, discovery)


def require_candidate_admission(
    *,
    evidence_dir: str,
    candidate_ref: str,
    input_fingerprint: str,
    retry_boundary: str,
    now_utc: str,
    candidate_commit: str | None = None,
    candidate_tree: str | None = None,
    unlock_evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return admission facets for one candidate or raise fail-closed.

    ``discover_quarantine`` verifies every evidence file's content-addressed
    digest, chain links and retry constraints.
    On top of that, admission requires exactly one current tip for the requested
    candidate and input, matching bound provenance, and a reviewed state.
    """
    if not all(isinstance(v, str) and v for v in
               (evidence_dir, candidate_ref, input_fingerprint, retry_boundary, now_utc)):
        _deny("admission_request_incomplete")
    for bound in (candidate_commit, candidate_tree):
        if bound is None or isinstance(bound, str):
            continue
        _deny("admission_request_invalid")

    try:
        discovery = discover_quarantine(
            evidence_dir=evidence_dir,
            candidate_ref=candidate_ref,
            input_fingerprint=input_fingerprint,
            retry_boundary=retry_boundary,
            now_utc=now_utc,
            unlock_evidence=dict(unlock_evidence) if isinstance(unlock_evidence, Mapping) else None,
        )
    except Exception as exc:  # any unreadable evidence is a denial
        _deny("candidate_evidence_error:" + type(exc).__name__)

    if not isinstance(discovery, Mapping) or discovery.get("status") != "PASS":
        _deny("candidate_evidence_invalid:" + str(
            discovery.get("reason", "unknown") if isinstance(discovery, Mapping) else "non_mapping"))

    state = discovery.get("discovery_state")
    if state != "DISCOVERED":
        _deny("candidate_evidence_" + str(state or "missing").lower(), discovery)

    tips = [t for t in discovery.get("tips", ())
            if _same_candidate(t, candidate_ref, input_fingerprint)]
    if len(tips) == 1:
        tip = tips[0]
    else:
        _deny("candidate_tip_count_invalid", discovery)
    provenance = tip.get("provenance", {})
    if provenance.get("safe_retry_boundary") != retry_boundary:
        _deny("candidate_retry_boundary_mismatch", discovery)
    if _bound_matches(candidate_commit, provenance.get("candidate_commit")):
        pass
    else:
        _deny("candidate_commit_mismatch", discovery)
    if _bound_matches(candidate_tree, provenance.get("candidate_tree")):
        pass
    else:
        _deny("candidate_tree_mismatch", discovery)

    tip_state = tip.get("state")
    if tip_state not in ALLOWED_STATES:
        _deny("candidate_state_not_promotable:" + str(tip_state), discovery)

    return {
        "schema": SCHEMA,
        "status": "ALLOWED",
        "reason": "candidate_quarantine_admitted",
        "event_ref": tip.get("event_ref"),
        "state": tip_state,
        "candidate_ref": candidate_ref,
        "candidate_commit": provenance.get("candidate_commit"),
        "candidate_tree": provenance.get("candidate_tree"),
        "input_fingerprint": input_fingerprint,
        "safe_retry_boundary": retry_boundary,
        "evidence_dir": evidence_dir,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
        "mutation_performed": False,
    }
