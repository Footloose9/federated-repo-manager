# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/frontier_evaluation_result.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

import json
from typing import Any, Mapping

SCHEMA = "PB_FRONTIER_EVALUATION_RESULT_V1"


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "frontier_evaluation_complete": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }


def _decode_json(answer: str) -> Mapping[str, Any] | None:
    if not isinstance(answer, str) or not answer.strip():
        return None
    text = answer.strip()
    fence = chr(96) * 3
    if text.startswith(fence) and text.endswith(fence):
        lines = text.splitlines()
        if len(lines) >= 3:
            first = lines[0].strip().lower()
            text = "\n".join(lines[1:-1]).strip()
            if first not in {fence, fence + "json"}:
                return None
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, Mapping) else None


def validate_frontier_evaluation_result(
    *,
    value: Mapping[str, Any],
    work_id: str,
    allowed_provenance_refs: list[str],
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return _fail("RESULT_NOT_OBJECT")
    if value.get("schema") != SCHEMA:
        return _fail("RESULT_SCHEMA_MISMATCH")
    if value.get("status") != "PASS":
        return _fail("RESULT_STATUS_NOT_PASS")
    if value.get("work_id") != work_id:
        return _fail("RESULT_WORK_ID_MISMATCH")
    if value.get("frontier_evaluation_complete") is not True:
        return _fail("FRONTIER_EVALUATION_NOT_COMPLETE")
    if value.get("authority_granted") is not False:
        return _fail("RESULT_AUTHORITY_INVALID")

    material_delta = value.get("material_delta")
    if not isinstance(material_delta, bool):
        return _fail("MATERIAL_DELTA_BOOLEAN_REQUIRED")

    candidates = value.get("follow_on_candidates")
    if not isinstance(candidates, list):
        return _fail("FOLLOW_ON_CANDIDATES_ARRAY_REQUIRED")
    if not material_delta and candidates:
        return _fail("NO_DELTA_CANNOT_EMIT_FOLLOW_ON_CANDIDATES")
    if any(not isinstance(row, Mapping) for row in candidates):
        return _fail("FOLLOW_ON_CANDIDATE_NOT_OBJECT")

    allowed_refs = set(allowed_provenance_refs)
    for index, row in enumerate(candidates):
        candidate_provenance = row.get("provenance_refs")
        candidate_context = row.get("context_refs")
        candidate_authority = row.get("authority_refs") or []
        if not isinstance(candidate_provenance, list) or not candidate_provenance:
            return _fail("FOLLOW_ON_PROVENANCE_REQUIRED", candidate_index=index)
        if not isinstance(candidate_context, list) or not candidate_context:
            return _fail("FOLLOW_ON_CONTEXT_REQUIRED", candidate_index=index)
        for field_name, refs in (
            ("provenance_refs", candidate_provenance),
            ("context_refs", candidate_context),
            ("authority_refs", candidate_authority),
        ):
            if not isinstance(refs, list) or any(
                not isinstance(ref, str) or not ref for ref in refs
            ):
                return _fail(
                    "FOLLOW_ON_REFERENCE_LIST_INVALID",
                    candidate_index=index,
                    field=field_name,
                )
            unknown_refs = set(refs) - allowed_refs
            if unknown_refs:
                return _fail(
                    "FOLLOW_ON_REFERENCE_OUTSIDE_CAPSULE",
                    candidate_index=index,
                    field=field_name,
                    unknown_refs=sorted(unknown_refs),
                )
        if row.get("authority_state") == "ALLOW" and not candidate_authority:
            return _fail(
                "FOLLOW_ON_ALLOW_REQUIRES_AUTHORITY_REFS",
                candidate_index=index,
            )

    provenance = value.get("provenance_refs")
    if not isinstance(provenance, list) or any(
        not isinstance(ref, str) or not ref for ref in provenance
    ):
        return _fail("PROVENANCE_REFS_INVALID")
    unknown = set(provenance) - set(allowed_provenance_refs)
    if unknown:
        return _fail("PROVENANCE_OUTSIDE_CAPSULE", unknown_refs=sorted(unknown))

    summary = value.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        return _fail("SUMMARY_REQUIRED")

    return {
        "schema": SCHEMA,
        "status": "PASS",
        "work_id": work_id,
        "frontier_evaluation_complete": True,
        "material_delta": material_delta,
        "follow_on_candidates": [dict(row) for row in candidates],
        "summary": summary.strip(),
        "provenance_refs": sorted(set(provenance)),
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }


def parse_frontier_evaluation_answer(
    *,
    answer: str,
    work_id: str,
    allowed_provenance_refs: list[str],
) -> dict[str, Any]:
    value = _decode_json(answer)
    if value is None:
        return _fail("ANSWER_NOT_JSON_OBJECT")
    return validate_frontier_evaluation_result(
        value=value,
        work_id=work_id,
        allowed_provenance_refs=allowed_provenance_refs,
    )
