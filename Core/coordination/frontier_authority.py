# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/security/frontier_authority.py
# Only import paths (if any) are changed to the FU coordination package (S6 assimilation).
"""Frontier-version-scoped authority helpers.

A semantic capability such as IMPLEMENT may be satisfied by either:
- an explicit generic active grant for that exact capability; or
- an explicit active grant whose capability is deterministically scoped to the
  exact current frontier identity and state version.

The scoped form is least-privilege and automatically ceases to qualify when the
frontier state version changes.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

SCOPED_PREFIX = "FRONTIER_CAPABILITY_V1"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def frontier_scoped_capability(
    *,
    subject_id: str,
    domain_id: str,
    frontier_id: str,
    frontier_state_version: int,
    semantic_capability: str,
) -> str:
    if not all((subject_id, domain_id, frontier_id, semantic_capability)):
        raise ValueError("frontier_scoped_capability_identity_required")
    if (
        isinstance(frontier_state_version, bool)
        or not isinstance(frontier_state_version, int)
        or frontier_state_version < 1
    ):
        raise ValueError("frontier_state_version_invalid")
    basis = {
        "subject_id": subject_id,
        "domain_id": domain_id,
        "frontier_id": frontier_id,
        "frontier_state_version": frontier_state_version,
        "semantic_capability": semantic_capability,
    }
    digest = hashlib.sha256(_canonical_json(basis).encode("utf-8")).hexdigest()
    return f"{SCOPED_PREFIX}:{semantic_capability}:{digest}"


def evaluate_frontier_capability(
    *,
    frontier: dict[str, Any],
    semantic_capability: str,
    authority_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    frontier_id = frontier.get("object_id")
    subject_id = frontier.get("subject_id")
    domain_id = frontier.get("domain_id")
    state_version = frontier.get("state_version")
    if state_version is None:
        state_version = frontier.get("_state_version")

    if not isinstance(frontier_id, str) or not frontier_id:
        return {"status": "FAIL_CLOSED", "reason": "FRONTIER_ID_REQUIRED"}
    if not isinstance(subject_id, str) or not subject_id:
        return {"status": "FAIL_CLOSED", "reason": "FRONTIER_SUBJECT_ID_REQUIRED"}
    if not isinstance(domain_id, str) or not domain_id:
        return {"status": "FAIL_CLOSED", "reason": "FRONTIER_DOMAIN_ID_REQUIRED"}
    if (
        isinstance(state_version, bool)
        or not isinstance(state_version, int)
        or state_version < 1
    ):
        return {"status": "FAIL_CLOSED", "reason": "FRONTIER_STATE_VERSION_REQUIRED"}
    if not isinstance(semantic_capability, str) or not semantic_capability:
        return {"status": "FAIL_CLOSED", "reason": "SEMANTIC_CAPABILITY_REQUIRED"}

    scoped = frontier_scoped_capability(
        subject_id=subject_id,
        domain_id=domain_id,
        frontier_id=frontier_id,
        frontier_state_version=state_version,
        semantic_capability=semantic_capability,
    )
    generic_refs = sorted(
        row["grant_id"]
        for row in authority_rows
        if row.get("subject_id") == subject_id
        and row.get("domain_id") == domain_id
        and row.get("capability") == semantic_capability
        and row.get("status") == "ACTIVE"
    )
    scoped_refs = sorted(
        row["grant_id"]
        for row in authority_rows
        if row.get("subject_id") == subject_id
        and row.get("domain_id") == domain_id
        and row.get("capability") == scoped
        and row.get("status") == "ACTIVE"
    )

    refs = sorted(set(generic_refs + scoped_refs))
    if scoped_refs:
        reason_code = "ACTIVE_EXPLICIT_FRONTIER_SCOPED_GRANT"
        authority_scope = "FRONTIER_VERSION_SCOPED"
    elif generic_refs:
        reason_code = "ACTIVE_EXPLICIT_GENERIC_GRANT"
        authority_scope = "DOMAIN_CAPABILITY"
    else:
        reason_code = "MISSING_ACTIVE_EXPLICIT_GRANT"
        authority_scope = "NONE"

    return {
        "status": "PASS",
        "decision": "ALLOW" if refs else "DENY",
        "semantic_capability": semantic_capability,
        "bounded_capability": scoped,
        "authority_scope": authority_scope,
        "reason_code": reason_code,
        "grant_refs": refs,
        "generic_grant_refs": generic_refs,
        "scoped_grant_refs": scoped_refs,
        "frontier_id": frontier_id,
        "frontier_state_version": state_version,
    }
