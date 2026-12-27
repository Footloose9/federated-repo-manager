from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence

SCHEMA = "PB_CAPABILITY_CONVERGENCE_CERTIFICATE_V1"

def _stable(prefix: str, value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return prefix + ":" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {"schema": SCHEMA, "status": "FAIL_CLOSED", "reason": reason, **extra,
            "authority_granted": False, "authority_effect": "NONE",
            "mutation_performed": False, "control_plane_effect": "ANALYSIS_ONLY"}

def project_capability_convergence(*, operation_class: str, generation_ref: str,
        requirements: Sequence[str], observations: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Derive a capability-specific convergence certificate from Brain observations.

    The certificate is evidence only. It never grants delegation, custody, execution
    authority, provider eligibility, or permission to mutate state.
    """
    if not isinstance(operation_class, str) or not operation_class:
        return _fail("OPERATION_CLASS_REQUIRED")
    if not isinstance(generation_ref, str) or not generation_ref:
        return _fail("GENERATION_REF_REQUIRED")
    if not isinstance(requirements, Sequence) or isinstance(requirements, (str, bytes)):
        return _fail("REQUIREMENTS_INVALID")
    required = list(requirements)
    if not required or len(set(required)) != len(required):
        return _fail("REQUIREMENTS_EMPTY_OR_DUPLICATE")
    rows = []
    for name in sorted(required):
        obs = observations.get(name)
        reasons = []
        if not isinstance(obs, Mapping):
            reasons.append("OBSERVATION_UNAVAILABLE")
            observed_generation = None
        else:
            observed_generation = obs.get("generation_ref")
            if obs.get("status") not in {"CURRENT", "PASS", "CONVERGED", "READY", "ACTIVE"}:
                reasons.append("OBSERVATION_NOT_CURRENT")
            if observed_generation != generation_ref:
                reasons.append("GENERATION_MISMATCH")
            if obs.get("authoritative_basis") is not True:
                reasons.append("AUTHORITATIVE_BASIS_NOT_PROVEN")
            if not obs.get("evidence_refs"):
                reasons.append("EVIDENCE_REFS_REQUIRED")
        rows.append({"requirement": name, "current": not reasons,
                     "observed_generation_ref": observed_generation, "reasons": reasons,
                     "evidence_refs": sorted(set(obs.get("evidence_refs") or []))
                         if isinstance(obs, Mapping) else []})
    blockers = [row["requirement"] for row in rows if not row["current"]]
    basis = {"operation_class": operation_class, "generation_ref": generation_ref,
             "requirements": rows}
    status = "CONVERGED" if not blockers else "BLOCKED"
    return {"schema": SCHEMA, "status": status,
            "certificate_ref": _stable("PB_CAPABILITY_CONVERGENCE", basis),
            "operation_class": operation_class, "generation_ref": generation_ref,
            "requirements": rows, "blockers": blockers,
            "authority_granted": False, "authority_effect": "NONE",
            "mutation_performed": False, "control_plane_effect": "ANALYSIS_ONLY"}

def dependency_graph_health(graph: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    """Fail closed on projection dependency cycles; return deterministic topological order."""
    if not isinstance(graph, Mapping):
        return _fail("DEPENDENCY_GRAPH_INVALID")
    nodes = set(graph)
    for deps in graph.values():
        if isinstance(deps, (str, bytes)) or not isinstance(deps, Sequence):
            return _fail("DEPENDENCY_LIST_INVALID")
        nodes.update(deps)
    indegree = {n: 0 for n in nodes}
    outgoing = {n: set() for n in nodes}
    for node, deps in graph.items():
        for dep in deps:
            if dep == node:
                return _fail("DEPENDENCY_CYCLE", cycle_node=node)
            outgoing[dep].add(node)
            indegree[node] += 1
    queue = sorted(n for n, degree in indegree.items() if degree == 0)
    order = []
    while queue:
        node = queue.pop(0)
        order.append(node)
        for child in sorted(outgoing[node]):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
                queue.sort()
    if len(order) != len(nodes):
        return _fail("DEPENDENCY_CYCLE")
    return {"schema": "PB_PROJECTION_DEPENDENCY_GRAPH_HEALTH_V1", "status": "PASS",
            "dependency_order": order, "authority_granted": False,
            "authority_effect": "NONE", "mutation_performed": False,
            "control_plane_effect": "ANALYSIS_ONLY"}
