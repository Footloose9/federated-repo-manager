"""BATON_DECOMPOSITION — deterministic coordination-only fork/join decomposition of one
Work Baton into child Batons (S3).

Provenance: copied verbatim from the Project Brain control plane checkout
``C:/Users/iamhu/OpenClaw/project-brain-control-plane`` (HEAD 82268637),
``src/core/baton_decomposition.py`` — schema names (``PB_BATON_DECOMPOSITION_PLAN_V1``,
``PB_WORK_BATON_V1``, ``PB_BATON_JOIN_BARRIER_V1``, ``PB_BATON_JOIN_EVALUATION_V1``),
validation order and fail-closed reasons unchanged.  No claim, lease, assignment or
authority is created here; a JOIN_READY means the parent may revalidate and resume
synthesis, never that the parent Baton is complete.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any

SCHEMA = "PB_BATON_DECOMPOSITION_PLAN_V1"
BATON_SCHEMA = "PB_WORK_BATON_V1"
JOIN_SCHEMA = "PB_BATON_JOIN_BARRIER_V1"
FAIL_CLOSED = "FAIL_CLOSED"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable_id(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": FAIL_CLOSED,
        "reason": reason,
        **extra,
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def _string_list(value: Any, *, nonempty: bool = False) -> list[str] | None:
    if not isinstance(value, list):
        return None
    if nonempty and not value:
        return None
    if any(not isinstance(item, str) or not item for item in value):
        return None
    return sorted(set(value))


def _validate_parent(parent: Any) -> str | None:
    if not isinstance(parent, dict) or parent.get("schema") != BATON_SCHEMA:
        return "PARENT_BATON_REQUIRED"
    required = (
        "baton_id",
        "work_id",
        "work_state_version",
        "source_refs",
        "collision_scopes",
        "required_capabilities",
        "authority_prerequisites",
        "bounded_context_refs",
        "completion_criteria",
        "evidence_requirement",
        "checkpoint_requirement",
        "offer_grants_authority",
    )
    missing = [key for key in required if key not in parent]
    if missing:
        return "PARENT_BATON_INCOMPLETE"
    if parent.get("offer_grants_authority") is not False:
        return "PARENT_AUTHORITY_EFFECT_INVALID"
    if parent.get("authority_effect", "NONE") != "NONE":
        return "PARENT_AUTHORITY_EFFECT_INVALID"
    if parent.get("control_plane_effect", "COORDINATION_ONLY") != "COORDINATION_ONLY":
        return "PARENT_CONTROL_PLANE_EFFECT_INVALID"
    if _string_list(parent.get("collision_scopes")) is None:
        return "PARENT_COLLISION_SCOPES_INVALID"
    if _string_list(parent.get("required_capabilities")) is None:
        return "PARENT_CAPABILITIES_INVALID"
    if _string_list(parent.get("authority_prerequisites")) is None:
        return "PARENT_AUTHORITY_PREREQUISITES_INVALID"
    if _string_list(parent.get("bounded_context_refs"), nonempty=True) is None:
        return "PARENT_CONTEXT_REFS_INVALID"
    return None


def _acyclic(child_keys: set[str], edges: dict[str, list[str]]) -> bool:
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> bool:
        if node in visited:
            return True
        if node in visiting:
            return False
        visiting.add(node)
        for dep in edges.get(node, []):
            if dep not in child_keys or not visit(dep):
                return False
        visiting.remove(node)
        visited.add(node)
        return True

    return all(visit(node) for node in sorted(child_keys))


def plan_baton_decomposition(
    parent_baton: dict[str, Any],
    child_specs: list[dict[str, Any]],
    *,
    join_condition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Plan a side-effect-free fork/join decomposition.

    This function never creates a task, claim, lease, assignment, worker activation,
    or authority grant. It emits child Baton candidates plus one explicit join barrier.
    """
    parent_error = _validate_parent(parent_baton)
    if parent_error:
        return _fail(parent_error)

    if not isinstance(child_specs, list) or len(child_specs) < 2:
        return _fail("AT_LEAST_TWO_CHILD_SPECS_REQUIRED")
    if any(not isinstance(spec, dict) for spec in child_specs):
        return _fail("CHILD_SPEC_INVALID")

    parent_caps = set(parent_baton["required_capabilities"])
    parent_auth = set(parent_baton["authority_prerequisites"])
    parent_context = set(parent_baton["bounded_context_refs"])
    parent_collision = set(parent_baton["collision_scopes"])

    normalized: list[dict[str, Any]] = []
    keys: set[str] = set()
    occupied_child_scopes: dict[str, str] = {}

    for spec in child_specs:
        key = spec.get("child_key")
        if not isinstance(key, str) or not key:
            return _fail("CHILD_KEY_REQUIRED")
        if key in keys:
            return _fail("DUPLICATE_CHILD_KEY", child_key=key)
        keys.add(key)

        objective = spec.get("objective")
        if not isinstance(objective, str) or not objective:
            return _fail("CHILD_OBJECTIVE_REQUIRED", child_key=key)

        scopes = _string_list(spec.get("collision_scopes"), nonempty=True)
        parent_scope_refs = _string_list(spec.get("parent_collision_scope_refs"), nonempty=True)
        capabilities = _string_list(spec.get("required_capabilities"))
        authority = _string_list(spec.get("authority_prerequisites"))
        context = _string_list(spec.get("bounded_context_refs"), nonempty=True)
        depends = _string_list(spec.get("depends_on_children"))
        completion = _string_list(spec.get("completion_criteria"), nonempty=True)
        if None in (scopes, parent_scope_refs, capabilities, authority, context, depends, completion):
            return _fail("CHILD_LIST_FIELD_INVALID", child_key=key)

        if not set(parent_scope_refs).issubset(parent_collision):
            return _fail("CHILD_PARENT_COLLISION_SCOPE_NOT_IN_PARENT", child_key=key)
        for scope in scopes:
            previous = occupied_child_scopes.get(scope)
            if previous is not None:
                return _fail(
                    "CHILD_COLLISION_SCOPE_OVERLAP",
                    child_key=key,
                    overlapping_scope=scope,
                    overlaps_with_child=previous,
                )
            occupied_child_scopes[scope] = key

        if not set(capabilities).issubset(parent_caps):
            return _fail("CHILD_CAPABILITY_WIDENS_PARENT", child_key=key)
        if not set(authority).issubset(parent_auth):
            return _fail("CHILD_AUTHORITY_PREREQUISITE_WIDENS_PARENT", child_key=key)
        if not set(context).issubset(parent_context):
            return _fail("CHILD_CONTEXT_ESCAPES_PARENT", child_key=key)

        normalized.append(
            {
                "child_key": key,
                "objective": objective,
                "collision_scopes": scopes,
                "parent_collision_scope_refs": parent_scope_refs,
                "required_capabilities": capabilities,
                "authority_prerequisites": authority,
                "bounded_context_refs": context,
                "depends_on_children": depends,
                "completion_criteria": completion,
                "temporary_role_expectation": spec.get("temporary_role_expectation"),
                "evidence_requirement": deepcopy(
                    spec.get("evidence_requirement", parent_baton["evidence_requirement"])
                ),
                "checkpoint_requirement": deepcopy(
                    spec.get("checkpoint_requirement", parent_baton["checkpoint_requirement"])
                ),
            }
        )

    edges = {spec["child_key"]: spec["depends_on_children"] for spec in normalized}
    referenced = {dep for deps in edges.values() for dep in deps}
    unknown = sorted(referenced - keys)
    if unknown:
        return _fail("UNKNOWN_CHILD_DEPENDENCY", unknown_child_keys=unknown)
    if not _acyclic(keys, edges):
        return _fail("CHILD_DEPENDENCY_CYCLE")

    if join_condition is None:
        join_condition = {"mode": "ALL_CHILDREN_COMPLETE", "required_child_keys": sorted(keys)}
    if not isinstance(join_condition, dict):
        return _fail("JOIN_CONDITION_INVALID")
    if join_condition.get("mode") != "ALL_CHILDREN_COMPLETE":
        return _fail("JOIN_MODE_UNSUPPORTED")
    required_join_keys = _string_list(join_condition.get("required_child_keys"), nonempty=True)
    if required_join_keys is None or set(required_join_keys) != keys:
        return _fail("JOIN_MUST_REQUIRE_ALL_CHILDREN")

    decomposition_basis = {
        "parent_baton_id": parent_baton["baton_id"],
        "parent_work_id": parent_baton["work_id"],
        "parent_work_state_version": parent_baton["work_state_version"],
        "children": normalized,
        "join_condition": {
            "mode": "ALL_CHILDREN_COMPLETE",
            "required_child_keys": sorted(keys),
        },
    }
    decomposition_id = _stable_id("PB_BATON_DECOMPOSITION", decomposition_basis)
    join_id = _stable_id(
        "PB_BATON_JOIN",
        {
            "decomposition_id": decomposition_id,
            "parent_baton_id": parent_baton["baton_id"],
            "required_child_keys": sorted(keys),
        },
    )

    child_batons: list[dict[str, Any]] = []
    key_to_baton_id: dict[str, str] = {}
    for spec in sorted(normalized, key=lambda item: item["child_key"]):
        child_basis = {
            "decomposition_id": decomposition_id,
            "parent_baton_id": parent_baton["baton_id"],
            "child_key": spec["child_key"],
            "parent_work_state_version": parent_baton["work_state_version"],
        }
        child_id = _stable_id("PB_WORK_BATON", child_basis)
        key_to_baton_id[spec["child_key"]] = child_id
        child_batons.append(
            {
                "schema": BATON_SCHEMA,
                "baton_id": child_id,
                "work_id": f"{parent_baton['work_id']}::CHILD::{spec['child_key']}",
                "work_state_version": parent_baton["work_state_version"],
                "current_stage": "FORK_CANDIDATE",
                "source_refs": sorted(
                    set(parent_baton.get("source_refs", []))
                    | {parent_baton["baton_id"], decomposition_id}
                ),
                "dependency_refs": list(parent_baton.get("dependency_refs", [])),
                "collision_scopes": spec["collision_scopes"],
                "occupation_state": "FREE",
                "required_capabilities": spec["required_capabilities"],
                "authority_prerequisites": spec["authority_prerequisites"],
                "bounded_context_refs": spec["bounded_context_refs"],
                "completion_criteria": spec["completion_criteria"],
                "evidence_requirement": spec["evidence_requirement"],
                "checkpoint_requirement": spec["checkpoint_requirement"],
                "prior_baton_refs": [parent_baton["baton_id"]],
                "revalidation_triggers": list(parent_baton.get("revalidation_triggers", [])),
                "fork_join": {
                    "role": "CHILD",
                    "decomposition_id": decomposition_id,
                    "parent_baton_id": parent_baton["baton_id"],
                    "child_key": spec["child_key"],
                    "depends_on_child_keys": spec["depends_on_children"],
                    "join_id": join_id,
                    "parent_collision_scope_refs": spec["parent_collision_scope_refs"],
                },
                "temporary_role_expectation": spec["temporary_role_expectation"],
                "offer_grants_authority": False,
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
        )

    join_barrier = {
        "schema": JOIN_SCHEMA,
        "join_id": join_id,
        "decomposition_id": decomposition_id,
        "parent_baton_id": parent_baton["baton_id"],
        "parent_work_id": parent_baton["work_id"],
        "mode": "ALL_CHILDREN_COMPLETE",
        "required_child_keys": sorted(keys),
        "required_child_baton_ids": [key_to_baton_id[key] for key in sorted(keys)],
        "join_condition_verified": False,
        "parent_completion_implied": False,
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }

    return {
        "schema": SCHEMA,
        "status": "DECOMPOSITION_CANDIDATE",
        "candidate_only": True,
        "decomposition_id": decomposition_id,
        "parent_baton_id": parent_baton["baton_id"],
        "child_count": len(child_batons),
        "child_batons": child_batons,
        "join_barrier": join_barrier,
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def evaluate_baton_join(
    join_barrier: dict[str, Any],
    child_returns: list[dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate whether an explicit fork/join barrier is satisfied.

    A JOIN_READY result means the parent may revalidate and resume synthesis.
    It never means the parent Baton is complete.
    """
    if not isinstance(join_barrier, dict) or join_barrier.get("schema") != JOIN_SCHEMA:
        return _fail("JOIN_BARRIER_REQUIRED")
    if join_barrier.get("mode") != "ALL_CHILDREN_COMPLETE":
        return _fail("JOIN_MODE_UNSUPPORTED")
    required_ids = _string_list(join_barrier.get("required_child_baton_ids"), nonempty=True)
    required_keys = _string_list(join_barrier.get("required_child_keys"), nonempty=True)
    if required_ids is None or required_keys is None or len(required_ids) != len(required_keys):
        return _fail("JOIN_BARRIER_INVALID")
    if join_barrier.get("authority_effect") != "NONE":
        return _fail("JOIN_AUTHORITY_EFFECT_INVALID")
    if join_barrier.get("control_plane_effect") != "COORDINATION_ONLY":
        return _fail("JOIN_CONTROL_PLANE_EFFECT_INVALID")

    if not isinstance(child_returns, list):
        return _fail("CHILD_RETURNS_INVALID")

    by_id: dict[str, dict[str, Any]] = {}
    for item in child_returns:
        if not isinstance(item, dict):
            return _fail("CHILD_RETURN_INVALID")
        baton_id = item.get("baton_id")
        if not isinstance(baton_id, str) or not baton_id:
            return _fail("CHILD_RETURN_BATON_ID_REQUIRED")
        if baton_id in by_id:
            return _fail("DUPLICATE_CHILD_RETURN", baton_id=baton_id)
        if baton_id not in required_ids:
            return _fail("UNEXPECTED_CHILD_RETURN", baton_id=baton_id)
        if item.get("join_id") != join_barrier.get("join_id"):
            return _fail("CHILD_RETURN_JOIN_ID_MISMATCH", baton_id=baton_id)
        by_id[baton_id] = item

    missing = sorted(set(required_ids) - set(by_id))
    incomplete: list[str] = []
    artifact_refs: set[str] = set()
    evidence_refs: set[str] = set()
    checkpoint_refs: set[str] = set()

    for baton_id in required_ids:
        item = by_id.get(baton_id)
        if item is None:
            continue
        state = item.get("return_state")
        if not isinstance(state, dict) or state.get("status") != "COMPLETE":
            incomplete.append(baton_id)
            continue
        for ref in state.get("artifact_refs", []):
            if not isinstance(ref, str) or not ref:
                return _fail("CHILD_RETURN_ARTIFACT_REF_INVALID", baton_id=baton_id)
            artifact_refs.add(ref)
        for ref in state.get("evidence_refs", []):
            if not isinstance(ref, str) or not ref:
                return _fail("CHILD_RETURN_EVIDENCE_REF_INVALID", baton_id=baton_id)
            evidence_refs.add(ref)
        checkpoint = state.get("last_safe_checkpoint_ref")
        if checkpoint is not None:
            if not isinstance(checkpoint, str) or not checkpoint:
                return _fail("CHILD_RETURN_CHECKPOINT_REF_INVALID", baton_id=baton_id)
            checkpoint_refs.add(checkpoint)

    status = "JOIN_READY" if not missing and not incomplete else "JOIN_PENDING"
    return {
        "schema": "PB_BATON_JOIN_EVALUATION_V1",
        "status": status,
        "join_id": join_barrier["join_id"],
        "decomposition_id": join_barrier["decomposition_id"],
        "parent_baton_id": join_barrier["parent_baton_id"],
        "required_child_baton_ids": required_ids,
        "completed_child_baton_ids": sorted(
            baton_id
            for baton_id, item in by_id.items()
            if isinstance(item.get("return_state"), dict)
            and item["return_state"].get("status") == "COMPLETE"
        ),
        "missing_child_baton_ids": missing,
        "incomplete_child_baton_ids": sorted(incomplete),
        "artifact_refs": sorted(artifact_refs),
        "evidence_refs": sorted(evidence_refs),
        "checkpoint_refs": sorted(checkpoint_refs),
        "join_condition_verified": status == "JOIN_READY",
        "parent_completion_implied": False,
        "parent_revalidation_required": status == "JOIN_READY",
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
