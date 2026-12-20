"""Deterministic Root-owned candidate selection without dispatch authority.

The selector is a local Foreman-class coordination component, not a scheduler,
lease service, Project Brain bridge, or protected Root dispatcher.  It consumes
the R006C discovery receipt, classifies dependencies and collisions, and
returns one reproducible bounded-engineering selection when one exists.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable


_PROTECTED = re.compile(
    r"\b(sign|signing|publish|publication|wallet|trading|credential|customer|protected|issuer|witness|admission|financial)\b",
    re.IGNORECASE,
)
_DEVICE_OR_HUMAN = re.compile(
    r"\b(usb|ble|bluetooth|physical|mobile data|co-location|co-locat|device)\b",
    re.IGNORECASE,
)
_RANGE = re.compile(r"\bR(\d+)(?:-R(\d+))?\b", re.IGNORECASE)


def _dependency_tokens(value: str) -> set[str]:
    tokens: set[str] = set()
    for start, end in _RANGE.findall(value or ""):
        first = int(start)
        last = int(end or start)
        if last < first:
            first, last = last, first
        tokens.update(f"R{number}" for number in range(first, last + 1))
    return tokens


def _score(candidate: dict[str, Any], dependency_state: str) -> int:
    text = " ".join(
        str(candidate.get(field, ""))
        for field in ("title", "action", "goal", "acceptance")
    ).lower()
    score = 0
    if "evidence spine" in text or "census" in text:
        score += 40
    if any(word in text for word in ("work", "eligibility", "reconcile", "recovery")):
        score += 20
    if "root" in text:
        score += 10
    if dependency_state == "SATISFIED":
        score += 20
    elif dependency_state == "SOURCE_AVAILABLE":
        score += 5
    score -= len(candidate.get("provenance", []))
    return score


def select_next_root_work(
    discovery: dict[str, Any],
    *,
    completed_workstreams: Iterable[str] = ("R0",),
    completed_candidate_ids: Iterable[str] = (),
    active_owners: dict[str, str] | None = None,
    available_workstreams: Iterable[str] = ("R0", "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"),
) -> dict[str, Any]:
    """Classify candidates and select one deterministic engineering item."""

    active_owners = active_owners or {}
    completed_workstreams = set(completed_workstreams)
    completed_candidate_ids = set(completed_candidate_ids)
    available_workstreams = set(available_workstreams)

    if discovery.get("status") == "BLOCKED" or not discovery.get("candidates"):
        return {
            "schema": "BG_ROOT_FOREMAN_SELECTION_R001",
            "status": "BLOCKED",
            "reason": "NO_CURRENT_ROOT_DISCOVERY_CANDIDATES",
            "classifications": [],
            "selected": None,
            "authority_boundary": {
                "dispatch_authorized": False,
                "protected_effects_authorized": False,
                "project_brain_runtime_invoked": False,
                "openclaw_invoked": False,
                "scheduler_created": False,
            },
        }

    classifications: list[dict[str, Any]] = []
    eligible: list[dict[str, Any]] = []
    for candidate in discovery["candidates"]:
        candidate_id = candidate["candidate_id"]
        combined = " ".join(
            str(candidate.get(field, ""))
            for field in ("title", "action", "goal", "dependencies", "authority_gate", "acceptance")
        )
        dependencies = _dependency_tokens(str(candidate.get("dependencies", "")))
        unsatisfied = dependencies - completed_workstreams
        unavailable = dependencies - available_workstreams
        if dependencies and not unsatisfied:
            dependency_state = "SATISFIED"
        elif dependencies and not unavailable:
            dependency_state = "SOURCE_AVAILABLE"
        elif dependencies:
            dependency_state = "UNAVAILABLE"
        else:
            dependency_state = "NONE"

        if candidate_id in completed_candidate_ids:
            classification = "DUPLICATE_OR_CONVERGED"
            reason = "CANDIDATE_ALREADY_ACCEPTED"
        elif candidate.get("title", "").startswith("R0:") and "R0" in completed_workstreams:
            classification = "DUPLICATE_OR_CONVERGED"
            reason = "ROOT_READBACK_ALREADY_COMPLETED_THIS_WAVE"
        elif candidate_id in active_owners:
            classification = "BLOCKED"
            reason = f"COLLISION_ACTIVE_OWNER:{active_owners[candidate_id]}"
        elif _PROTECTED.search(combined):
            classification = "BLOCKED"
            reason = "PROTECTED_EFFECT_OR_QUALIFICATION_GATE"
        elif _DEVICE_OR_HUMAN.search(combined):
            classification = "BLOCKED"
            reason = "DEVICE_OR_HUMAN_GATE"
        elif dependency_state == "UNAVAILABLE":
            classification = "BLOCKED"
            reason = "DEPENDENCY_UNAVAILABLE"
        elif dependency_state == "SOURCE_AVAILABLE":
            classification = "DISCOVERED"
            reason = "DEPENDENCY_NOT_ACCEPTED_AS_COMPLETED"
        elif not candidate["eligibility"].get("bounded_engineering_eligible", False):
            classification = "DISCOVERED"
            reason = "SOURCE_BOUND_BUT_NOT_ENGINEERING_ELIGIBLE"
        else:
            classification = "ENGINEERING_ELIGIBLE"
            reason = "SOURCE_CURRENT_AND_BOUNDED_ENGINEERING_SCOPE"

        row = {
            "candidate_id": candidate_id,
            "classification": classification,
            "reason": reason,
            "dependency_tokens": sorted(dependencies),
            "dependency_state": dependency_state,
            "provenance_count": candidate.get("provenance_count", len(candidate.get("provenance", []))),
            "score": _score(candidate, dependency_state) if classification == "ENGINEERING_ELIGIBLE" else None,
        }
        classifications.append(row)
        if classification == "ENGINEERING_ELIGIBLE":
            eligible.append({"candidate": candidate, "classification": row})

    eligible.sort(key=lambda row: (-row["classification"]["score"], row["candidate"]["candidate_id"]))
    selected = None
    if eligible:
        chosen = eligible[0]
        selected = {
            "candidate_id": chosen["candidate"]["candidate_id"],
            "classification": "ENGINEERING_ELIGIBLE",
            "score": chosen["classification"]["score"],
            "ownership": "ROOT_EXECUTIVE_ENGINEERING",
            "operation_scope": "BOUNDED_REVERSIBLE_SOURCE_BOUND_ENGINEERING",
            "resource_estimate": {
                "ram_kb_upper_bound": 256,
                "cpu_seconds_upper_bound": 2,
                "network": False,
                "external_cost": False,
            },
            "dispatch_authorized": False,
            "dispatch_refusal": "ROOT_NATIVE_AUTHORITY_NOT_ESTABLISHED",
            "verification_required": True,
            "successor_reselection_required": True,
        }

    digest_payload = {
        "candidate_ids": [row["candidate_id"] for row in classifications],
        "classifications": classifications,
        "selected": selected,
        "completed_workstreams": sorted(completed_workstreams),
        "available_workstreams": sorted(available_workstreams),
    }
    selection_digest = hashlib.sha256(
        json.dumps(digest_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest().upper()
    return {
        "schema": "BG_ROOT_FOREMAN_SELECTION_R001",
        "status": "PASS" if selected else "BLOCKED",
        "selection_digest": selection_digest,
        "candidate_count": len(classifications),
        "engineering_eligible_count": sum(1 for row in classifications if row["classification"] == "ENGINEERING_ELIGIBLE"),
        "classifications": classifications,
        "selected": selected,
        "authority_boundary": {
            "dispatch_authorized": False,
            "protected_effects_authorized": False,
            "project_brain_runtime_invoked": False,
            "openclaw_invoked": False,
            "scheduler_created": False,
            "root_native_currentness": "NOT_ESTABLISHED",
        },
        "rollback": "Remove only this derived selection receipt and selector module; preserve discovery sources, predecessor receipts and unrelated accepted increments.",
    }
