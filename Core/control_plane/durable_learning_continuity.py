"""Fail-closed continuity contract for material architecture/security learning."""
from __future__ import annotations
from typing import Mapping, Sequence

SCHEMA = "PB_DURABLE_LEARNING_CONTINUITY_V1"
KINDS = {
    "OBSERVATION", "EVIDENCE", "INFERRED_LESSON", "INVARIANT",
    "ARCHITECTURAL_DECISION", "REGRESSION_REQUIREMENT", "UNRESOLVED_HYPOTHESIS",
}

def evaluate(*, material_learning: bool, artifacts: Sequence[Mapping]) -> dict:
    if not material_learning:
        return {"schema": SCHEMA, "status": "PASS", "continuity_required": False,
                "authority_effect": "NONE"}
    if not artifacts:
        return {"schema": SCHEMA, "status": "FAIL_CLOSED",
                "reason": "MATERIAL_LEARNING_NOT_DURABLY_MATERIALIZED",
                "authority_effect": "NONE"}
    for row in artifacts:
        if row.get("kind") not in KINDS:
            return {"schema": SCHEMA, "status": "FAIL_CLOSED",
                    "reason": "LEARNING_KIND_INVALID", "authority_effect": "NONE"}
        if not row.get("durable_ref") or not row.get("provenance_refs"):
            return {"schema": SCHEMA, "status": "FAIL_CLOSED",
                    "reason": "DURABLE_REF_AND_PROVENANCE_REQUIRED", "authority_effect": "NONE"}
        if row.get("kind") in {"INFERRED_LESSON","ARCHITECTURAL_DECISION","UNRESOLVED_HYPOTHESIS"} and not row.get("epistemic_status"):
            return {"schema": SCHEMA, "status": "FAIL_CLOSED",
                    "reason": "EPISTEMIC_STATUS_REQUIRED", "authority_effect": "NONE"}
    return {"schema": SCHEMA, "status": "PASS", "continuity_required": True,
            "artifact_count": len(artifacts), "authority_effect": "NONE"}
