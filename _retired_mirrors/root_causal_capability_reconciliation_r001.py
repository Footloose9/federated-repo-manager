"""Deterministic, source-bound Root causal/capability reconciliation.

This is a bounded analysis/proposal component.  It does not create a graph
store, scheduler, lease, registry, dispatch path, or protected effect.  It
reuses exact source hashes, preserves duplicate features, and fails closed on
missing/stale evidence or dependency cycles.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Iterable


LABELS = (
    "PROVEN",
    "STRONGLY_SUPPORTED_HYPOTHESIS",
    "CORRELATION",
    "CONTRADICTORY",
    "UNKNOWN",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _verify_sources(source_records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    verified: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for record in source_records:
        evidence_id = str(record["evidence_id"])
        if evidence_id in seen_ids:
            return {"status": "BLOCKED", "reason": "DUPLICATE_EVIDENCE_ID", "evidence_id": evidence_id}
        seen_ids.add(evidence_id)
        path = Path(record["path"]).resolve()
        if not path.is_file():
            return {"status": "BLOCKED", "reason": "SOURCE_MISSING", "evidence_id": evidence_id, "path": str(path)}
        actual = _sha256(path)
        expected = str(record["sha256"]).upper()
        if actual != expected:
            return {
                "status": "BLOCKED",
                "reason": "SOURCE_HASH_MISMATCH",
                "evidence_id": evidence_id,
                "path": str(path),
                "expected_sha256": expected,
                "actual_sha256": actual,
            }
        verified.append(
            {
                "evidence_id": evidence_id,
                "path": str(path),
                "sha256": actual,
                "bytes": path.stat().st_size,
            }
        )
    return {"status": "PASS", "sources": verified, "verified_evidence_ids": sorted(seen_ids)}


MECHANISM_PROOF_SCHEMA = "BG_ROOT_MECHANISM_PROOF_R001"
MECHANISM_PROOF_CRITERIA = frozenset(
    {"SOURCE_BOUND_TEST_RECEIPT", "SOURCE_BOUND_DETERMINISTIC_OBSERVATION"}
)


def _normalise_ids(value: Any) -> tuple[list[str], list[str]]:
    if value is None:
        return [], []
    if not isinstance(value, (list, tuple, set)):
        return [], ["EVIDENCE_ID_LIST_REQUIRED"]
    if any(not isinstance(item, str) or not item for item in value):
        return [], ["EVIDENCE_ID_STRING_REQUIRED"]
    values = sorted(set(value))
    return values, []


def _classify_relation(
    relation: dict[str, Any],
    *,
    endpoint_ids: set[str],
    verified_evidence_ids: set[str],
) -> tuple[str, dict[str, Any]]:
    source = relation.get("source")
    target = relation.get("target")
    endpoint_errors = []
    if not isinstance(source, str) or not source:
        endpoint_errors.append("SOURCE_ENDPOINT_REQUIRED")
    elif source not in endpoint_ids:
        endpoint_errors.append("SOURCE_ENDPOINT_UNREGISTERED")
    if not isinstance(target, str) or not target:
        endpoint_errors.append("TARGET_ENDPOINT_REQUIRED")
    elif target not in endpoint_ids:
        endpoint_errors.append("TARGET_ENDPOINT_UNREGISTERED")

    evidence_fields = (
        "supporting_evidence_ids",
        "counterevidence_ids",
        "contradiction_ids",
        "correlation_evidence_ids",
    )
    evidence: dict[str, list[str]] = {}
    evidence_errors: list[str] = []
    missing_evidence: list[str] = []
    for field in evidence_fields:
        values, errors = _normalise_ids(relation.get(field, ()))
        evidence[field] = values
        evidence_errors.extend(f"{field}:{error}" for error in errors)
        missing_evidence.extend(
            f"{field}:{item}"
            for item in values
            if item not in verified_evidence_ids
        )

    proof = relation.get("mechanism_proof")
    proof_errors: list[str] = []
    proof_ids: list[str] = []
    if relation.get("verified_mechanism") is True:
        if not isinstance(proof, dict):
            proof_errors.append("MECHANISM_PROOF_RECEIPT_REQUIRED")
        else:
            if proof.get("schema") != MECHANISM_PROOF_SCHEMA:
                proof_errors.append("MECHANISM_PROOF_SCHEMA_REQUIRED")
            if proof.get("status") != "PASS":
                proof_errors.append("MECHANISM_PROOF_PASS_REQUIRED")
            if proof.get("criterion") not in MECHANISM_PROOF_CRITERIA:
                proof_errors.append("MECHANISM_PROOF_CRITERION_REQUIRED")
            proof_ids, errors = _normalise_ids(proof.get("evidence_ids"))
            proof_errors.extend(f"mechanism_proof:{error}" for error in errors)
            missing_evidence.extend(
                f"mechanism_proof:{item}"
                for item in proof_ids
                if item not in verified_evidence_ids
            )
            if not proof_ids:
                proof_errors.append("MECHANISM_PROOF_EVIDENCE_REQUIRED")

    contradiction = bool(evidence["counterevidence_ids"] or evidence["contradiction_ids"])
    supporting = bool(evidence["supporting_evidence_ids"])
    correlation = bool(evidence["correlation_evidence_ids"])
    endpoints_valid = not endpoint_errors
    evidence_valid = not evidence_errors and not missing_evidence
    mechanism_valid = (
        relation.get("verified_mechanism") is True
        and not proof_errors
        and bool(proof_ids)
        and set(proof_ids).issubset(verified_evidence_ids)
    )

    if contradiction:
        classification = "CONTRADICTORY"
    elif not endpoints_valid or not evidence_valid:
        classification = "UNKNOWN"
    elif supporting and mechanism_valid:
        classification = "PROVEN"
    elif supporting:
        classification = "STRONGLY_SUPPORTED_HYPOTHESIS"
    elif correlation:
        classification = "CORRELATION"
    else:
        classification = "UNKNOWN"
    validation = {
        "endpoint_status": "PASS" if endpoints_valid else "UNKNOWN",
        "endpoint_errors": endpoint_errors,
        "evidence_status": "PASS" if evidence_valid else "UNKNOWN",
        "evidence_errors": evidence_errors,
        "missing_evidence": sorted(set(missing_evidence)),
        "mechanism_proof_status": "PASS" if mechanism_valid else "NOT_ESTABLISHED",
        "mechanism_proof_errors": proof_errors,
        "mechanism_proof_evidence_ids": proof_ids,
    }
    return classification, validation


def _dependency_cycles(dependencies: dict[str, Iterable[str]]) -> list[list[str]]:
    nodes = set(dependencies)
    for values in dependencies.values():
        nodes.update(values)
    edges = {node: set(dependencies.get(node, ())) for node in nodes}
    indegree = {node: 0 for node in nodes}
    for values in edges.values():
        for value in values:
            indegree[value] += 1
    queue = deque(sorted(node for node, degree in indegree.items() if degree == 0))
    visited: list[str] = []
    while queue:
        node = queue.popleft()
        visited.append(node)
        for target in sorted(edges[node]):
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    if len(visited) == len(nodes):
        return []
    remaining = sorted(node for node, degree in indegree.items() if degree > 0)
    return [remaining]


def reconcile_capability_evidence(
    *,
    source_records: Iterable[dict[str, Any]],
    capabilities: Iterable[dict[str, Any]],
    relations: Iterable[dict[str, Any]],
    dependencies: dict[str, Iterable[str]],
    equivalence: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    source_result = _verify_sources(source_records)
    if source_result["status"] != "PASS":
        return {
            "schema": "BG_ROOT_CAUSAL_CAPABILITY_RECONCILIATION_R001",
            "status": "BLOCKED",
            "reason": source_result["reason"],
            "source_verification": source_result,
            "authority_boundary": _authority_boundary(),
        }

    verified_evidence_ids = set(source_result["verified_evidence_ids"])
    merged: dict[str, dict[str, Any]] = {}
    duplicate_groups: dict[str, list[str]] = defaultdict(list)
    for item in capabilities:
        key = item.get("capability_key")
        implementation_id = item.get("implementation_id")
        if not isinstance(key, str) or not key:
            return {
                "schema": "BG_ROOT_CAUSAL_CAPABILITY_RECONCILIATION_R001",
                "status": "BLOCKED",
                "reason": "CAPABILITY_KEY_REQUIRED",
                "source_verification": source_result,
                "authority_boundary": _authority_boundary(),
            }
        if not isinstance(implementation_id, str) or not implementation_id:
            return {
                "schema": "BG_ROOT_CAUSAL_CAPABILITY_RECONCILIATION_R001",
                "status": "BLOCKED",
                "reason": "IMPLEMENTATION_ID_REQUIRED",
                "source_verification": source_result,
                "authority_boundary": _authority_boundary(),
            }
        capability_evidence_ids, capability_evidence_errors = _normalise_ids(item.get("evidence_ids", ()))
        missing_capability_evidence = sorted(
            evidence_id
            for evidence_id in capability_evidence_ids
            if evidence_id not in verified_evidence_ids
        )
        if capability_evidence_errors or missing_capability_evidence:
            return {
                "schema": "BG_ROOT_CAUSAL_CAPABILITY_RECONCILIATION_R001",
                "status": "BLOCKED",
                "reason": "CAPABILITY_EVIDENCE_UNVERIFIED",
                "source_verification": source_result,
                "capability_validation": {
                    "capability_key": key,
                    "errors": capability_evidence_errors,
                    "missing_evidence": missing_capability_evidence,
                },
                "authority_boundary": _authority_boundary(),
            }
        duplicate_groups[key].append(implementation_id)
        row = merged.setdefault(
            key,
            {
                "capability_key": key,
                "implementations": [],
                "features": [],
                "evidence_ids": [],
                "status": "PARTIAL",
            },
        )
        row["implementations"].append(implementation_id)
        row["features"].extend(str(feature) for feature in item.get("features", ()))
        row["evidence_ids"].extend(str(evidence_id) for evidence_id in item.get("evidence_ids", ()))

    for row in merged.values():
        row["implementations"] = sorted(set(row["implementations"]))
        row["features"] = sorted(set(row["features"]))
        row["evidence_ids"] = sorted(set(row["evidence_ids"]))

    endpoint_ids = set(merged)
    classified_relations = []
    for relation in relations:
        row = dict(relation)
        classification, validation = _classify_relation(
            relation,
            endpoint_ids=endpoint_ids,
            verified_evidence_ids=verified_evidence_ids,
        )
        row["classification"] = classification
        row["supporting_evidence_ids"], _ = _normalise_ids(relation.get("supporting_evidence_ids", ()))
        row["counterevidence_ids"], _ = _normalise_ids(relation.get("counterevidence_ids", ()))
        row["contradiction_ids"], _ = _normalise_ids(relation.get("contradiction_ids", ()))
        row["correlation_evidence_ids"], _ = _normalise_ids(relation.get("correlation_evidence_ids", ()))
        row["validation"] = validation
        classified_relations.append(row)
    classified_relations.sort(key=lambda row: str(row.get("relation_id", "")))

    cycles = _dependency_cycles(dependencies)
    dependency_status = "FAIL_CLOSED" if cycles else "ACYCLIC"
    duplicate_summary = {
        key: sorted(set(values))
        for key, values in sorted(duplicate_groups.items())
        if len(set(values)) > 1
    }
    result = {
        "schema": "BG_ROOT_CAUSAL_CAPABILITY_RECONCILIATION_R001",
        "status": "PASS",
        "source_verification": source_result,
        "capabilities": [merged[key] for key in sorted(merged)],
        "duplicate_groups": duplicate_summary,
        "relations": classified_relations,
        "dependencies": {
            "status": dependency_status,
            "cycles": cycles,
            "edges": {key: sorted(set(values)) for key, values in sorted(dependencies.items())},
        },
        "equivalence": sorted((dict(item) for item in equivalence), key=lambda item: str(item.get("candidate", ""))),
        "remediation_rule": "Only PROVEN relations may drive a remediation proposal; all other labels remain non-authoritative evidence.",
        "authority_boundary": _authority_boundary(),
    }
    result["result_digest"] = hashlib.sha256(_canonical(result).encode("utf-8")).hexdigest().upper()
    return result


def _authority_boundary() -> dict[str, Any]:
    return {
        "root_native_currentness": "NOT_ESTABLISHED",
        "authority_effect": "NONE",
        "dispatch_authorized": False,
        "project_brain_runtime_invoked": False,
        "openclaw_invoked": False,
        "scheduler_created": False,
        "protected_effects_authorized": False,
        "protected_store_mutation": False,
    }
