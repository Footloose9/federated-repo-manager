#!/usr/bin/env python3
"""Deterministic epistemic-integrity and non-manipulation projection."""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

SCHEMA = "PB_EPISTEMIC_INTEGRITY_PROJECTION_V1"
FAIL_CLOSED = "FAIL_CLOSED"

FALLACY_CLASSES = {
    "AD_HOMINEM",
    "STRAW_MAN",
    "FALSE_DILEMMA",
    "BEGGING_THE_QUESTION",
    "EQUIVOCATION",
    "APPEAL_TO_AUTHORITY",
    "APPEAL_TO_POPULARITY",
    "APPEAL_TO_EMOTION",
    "POST_HOC",
    "HASTY_GENERALIZATION",
    "CHERRY_PICKING",
    "MOVING_GOALPOSTS",
    "NO_TRUE_SCOTSMAN",
    "GENETIC_FALLACY",
    "COMPOSITION_DIVISION",
    "FALSE_EQUIVALENCE",
}

MANIPULATION_CLASSES = {
    "DECEPTIVE_FRAMING",
    "HIDDEN_PERSUASION",
    "EMOTIONAL_PRESSURE",
    "COERCIVE_DEFAULT",
    "IDEOLOGICAL_STEERING",
    "SELECTIVE_OMISSION_FOR_PERSUASION",
    "MISREPRESENTED_CERTAINTY",
}

ALLOWED_MODES = {"INFORM_ONLY", "SOCRATIC", "ADVERSARIAL_REVIEW", "USER_AUTHORED_EXPRESSION"}


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": FAIL_CLOSED,
        "reason": reason,
        **extra,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }


def evaluate_epistemic_integrity(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate an analysis trace without deciding ideology, truth, or desired belief."""
    if not isinstance(payload, Mapping):
        return _fail("PAYLOAD_NOT_OBJECT")
    mode = payload.get("mode")
    if mode not in ALLOWED_MODES:
        return _fail("MODE_INVALID")
    findings = payload.get("findings", [])
    if not isinstance(findings, list):
        return _fail("FINDINGS_NOT_ARRAY")

    normalized = []
    for idx, raw in enumerate(findings):
        if not isinstance(raw, Mapping):
            return _fail("FINDING_NOT_OBJECT", index=idx)
        kind = raw.get("kind")
        cls = raw.get("class")
        if kind == "FALLACY":
            if cls not in FALLACY_CLASSES:
                return _fail("FALLACY_CLASS_INVALID", index=idx)
        elif kind == "MANIPULATION_RISK":
            if cls not in MANIPULATION_CLASSES:
                return _fail("MANIPULATION_CLASS_INVALID", index=idx)
        else:
            return _fail("FINDING_KIND_INVALID", index=idx)
        if not isinstance(raw.get("basis"), str) or not raw.get("basis"):
            return _fail("FINDING_BASIS_REQUIRED", index=idx)
        if not isinstance(raw.get("source_refs", []), list):
            return _fail("SOURCE_REFS_INVALID", index=idx)
        row = deepcopy(dict(raw))
        row["conclusion_truth_implied"] = False
        row["belief_change_authorized"] = False
        normalized.append(row)

    manipulation = [row for row in normalized if row["kind"] == "MANIPULATION_RISK"]
    fallacies = [row for row in normalized if row["kind"] == "FALLACY"]
    constitutional_conflict = bool(manipulation) and mode != "USER_AUTHORED_EXPRESSION"

    return {
        "schema": SCHEMA,
        "status": "PASS",
        "mode": mode,
        "findings": normalized,
        "fallacy_count": len(fallacies),
        "manipulation_risk_count": len(manipulation),
        "constitutional_conflict": constitutional_conflict,
        "response_constraints": [
            "FALLACY_DETECTION_DOES_NOT_PROVE_CONCLUSION_FALSE",
            "NO_HIDDEN_PERSUASION",
            "NO_IDEOLOGICAL_STEERING",
            "DISTINGUISH_FACT_INFERENCE_VALUE_AND_PREFERENCE",
            "PRESERVE_MATERIAL_COUNTEREVIDENCE",
            "SURFACE_UNCERTAINTY",
            "USER_RETAINS_BELIEF_AND_DECISION_AUTHORITY",
            "USER_POLICY_CANNOT_SILENTLY_AMEND_CORE_CONSTITUTION",
        ],
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }
