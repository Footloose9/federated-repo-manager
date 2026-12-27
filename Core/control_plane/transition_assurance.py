"""Evidence-only transition closure. No I/O, authority, gates or activation."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence

from Core.control_plane.trace_gap import _time as parse_utc
from Core.control_plane.capability_convergence import project_capability_convergence
from Core.control_plane.state_synthesis import dependency_order, affected_projections, StateSynthesisError
from Core.control_plane.root_cause_effect_projection import project_root_cause_effect
from Core.control_plane.durable_learning_continuity import evaluate as learning_continuity

SCHEMA = "PB_TRANSITION_ASSURANCE_V1"
STATES = {"STAGED", "QUARANTINED", "VALIDATED", "CANARY_PASSED", "PROMOTABLE",
          "PROMOTED", "CONVERGED", "QUARANTINED_FAILED", "CANARY_FAILED",
          "REBASE_REQUIRED", "COLLISION_ACTIVE", "SEMANTICALLY_SUPERSEDED",
          "REJECTED", "AMBIGUOUS"}
CURRENT = {"EXACT_CURRENT", "MATERIALLY_CURRENT"}
ROLLBACK_SCOPES = {"COMPONENT", "DEPENDENCY_CLOSURE", "SERVICE_GENERATION", "RUNTIME_OR_EPOCH"}


def _ref(value, prefix="PB_TRANSITION_ASSURANCE"):
    return prefix + ":" + hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _fail(reason):
    return {"schema": SCHEMA, "status": "FAIL_CLOSED", "reason": reason,
            "authority_granted": False, "authority_effect": "NONE",
            "control_plane_effect": "ANALYSIS_ONLY", "mutation_performed": False}


def _strings(value):
    return (isinstance(value, (list, tuple)) and bool(value)
            and all(isinstance(x, str) and x for x in value)
            and len(set(value)) == len(value))


def _fresh(proof, now_utc):
    try:
        return parse_utc(proof['observed_at_utc']) <= parse_utc(now_utc) < parse_utc(proof['expires_at_utc'])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _certificate(operation, subject, generation, requirements, checks, context):
    """Adapt operation-specific facts to the existing capability certificate."""
    if not _strings(requirements) or not isinstance(checks, Mapping) or not isinstance(context.get("binding_refs", {}), Mapping):
        return {"status": "BLOCKED", "blockers": ["REQUIREMENT_CLOSURE_MISSING"]}
    observations = {}
    for name in requirements:
        proof = checks.get(name)
        if not isinstance(proof, Mapping):
            continue
        bound = (proof.get("subject_id") == subject and proof.get("operation_class") == operation
                 and proof.get("generation_ref") == generation
                 and isinstance(proof.get("binding_refs"), Mapping)
                 and all(proof["binding_refs"].get(k) == v for k, v in context.get("binding_refs", {}).items())
                 and proof.get("runtime_epoch_id") == context.get("runtime_epoch_id")
                 and proof.get("canonical_main_ref") == context.get("canonical_main_ref")
                 and proof.get("currentness") in CURRENT and _fresh(proof, context.get("now_utc")) and _strings(proof.get("evidence_refs")))
        observations[name] = {**proof, "authoritative_basis": bound and proof.get("authoritative_basis") is True,
                              "status": "PASS" if proof.get("passed") is True else "FAIL"}
    return project_capability_convergence(operation_class=operation, generation_ref=generation,
                                         requirements=requirements, observations=observations)


def compatibility_generation(*, components, runtime_epoch_id):
    return _ref({"runtime_epoch_id": runtime_epoch_id, "generations": sorted(
        [(r["component_id"], r.get("active_generation"), r.get("target_generation")) for r in components], key=lambda x: x[0])},
        "PB_MIXED_GENERATION_BASIS")


def evaluate_transition(*, transition_id: str, components: Sequence[Mapping[str, Any]],
                        dependencies: Sequence[Mapping[str, Any]] = (), human_gate_required: bool = False,
                        operation_context: Mapping[str, Any] | None = None,
                        compatibility: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Only bound, current preflight AND probe evidence makes closure promotable.

    The caller derives the operation requirements/graph from canonical contracts.
    closure_verified is an externally evidenced assertion, never inferred here.
    Historical boolean-only callers retain diagnostics but cannot become ready.
    """
    if not isinstance(transition_id, str) or not transition_id:
        return _fail("TRANSITION_ID_REQUIRED")
    if not isinstance(components, (list, tuple)) or not components:
        return _fail("COMPONENT_CLOSURE_EMPTY")
    if operation_context is not None and not isinstance(operation_context, Mapping):
        return _fail("OPERATION_CONTEXT_INVALID")
    if not _strings([c.get("component_id") for c in components if isinstance(c, Mapping)]) or any(not isinstance(c, Mapping) for c in components):
        return _fail("COMPONENT_ID_INVALID")
    context = dict(operation_context or {})
    closure_ready = (all(isinstance(context.get(k), str) and context[k]
                         for k in ("operation_class", "runtime_epoch_id", "canonical_main_ref"))
                     and context.get("closure_verified") is True
                     and context.get("currentness") in CURRENT
                     and context.get("collision_free") is True
                     and _fresh(context, context.get("now_utc"))
                     and _strings(context.get("evidence_refs"))
                     and isinstance(context.get("binding_refs"), Mapping) and bool(context["binding_refs"])
                     and all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in context["binding_refs"].items())
                     and _strings(context.get("required_components"))
                     and set(context["required_components"]) == {c.get("component_id") for c in components if isinstance(c, Mapping)})
    rows, graph, failed = {}, {}, set()
    for component in components:
        if not isinstance(component, Mapping):
            return _fail("COMPONENT_INVALID")
        cid = component.get("component_id")
        if not isinstance(cid, str) or not cid or cid in rows:
            return _fail("COMPONENT_ID_INVALID")
        if not isinstance(component.get("state", "STAGED"), str) or component.get("state", "STAGED") not in STATES:
            return _fail("LIFECYCLE_STATE_INVALID")
        target = component.get("target_generation")
        if any(component.get(k) is not None and not isinstance(component[k], str) for k in ("active_generation", "target_generation")):
            return _fail("GENERATION_ID_INVALID")
        checks = component.get("checks") or {}
        if not isinstance(checks, Mapping) or any(not isinstance(k, str) or not k for k in checks):
            return _fail("CHECKS_INVALID")
        bad = sorted(k for k, v in checks.items()
                     if v is False or (isinstance(v, Mapping) and v.get("passed") is False))
        bindings = component.get("binding_refs", {})
        if not isinstance(bindings, Mapping) or not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in bindings.items()):
            return _fail("COMPONENT_BINDINGS_INVALID")
        shared = context.get("binding_refs", {})
        if not isinstance(shared, Mapping):
            shared = {}
        if any(k in shared and shared[k] != v for k, v in bindings.items()):
            return _fail("OPERATION_BINDING_CONFLICT")
        component_context = {**context, "binding_refs": {**shared, **bindings}}
        validation = _certificate(context.get("operation_class", "UNBOUND"), cid, target or "UNBOUND",
                                  component.get("required_checks"), checks, component_context)
        probe = component.get("probe")
        probe_valid = (isinstance(probe, Mapping) and probe.get("passed") is True
                       and probe.get("subject_id") == cid and probe.get("generation_ref") == target
                       and probe.get("operation_class") == context.get("operation_class")
                       and probe.get("runtime_epoch_id") == context.get("runtime_epoch_id")
                       and probe.get("canonical_main_ref") == context.get("canonical_main_ref")
                       and probe.get("currentness") in CURRENT and _strings(probe.get("evidence_refs"))
                       and probe.get("authoritative_basis") is True and _fresh(probe, context.get("now_utc"))
                       and isinstance(probe.get("binding_refs"), Mapping)
                       and all(probe["binding_refs"].get(k) == v for k, v in component_context["binding_refs"].items()))
        state = component.get("state", "STAGED")
        reasons = list(validation.get("blockers", []))
        if not closure_ready:
            reasons.append("OPERATION_CLOSURE_NOT_CURRENT_OR_COLLISION_FREE")
        if not isinstance(target, str) or not target:
            reasons.append("TARGET_GENERATION_MISSING")
        if bad:
            state = "QUARANTINED_FAILED"
        elif isinstance(probe, Mapping) and probe.get("passed") is False:
            state = "CANARY_FAILED"
            bad = ["CANARY_PROBE"]
        elif state in {"REBASE_REQUIRED", "COLLISION_ACTIVE", "SEMANTICALLY_SUPERSEDED", "REJECTED", "AMBIGUOUS", "QUARANTINED_FAILED", "CANARY_FAILED"}:
            reasons.append(state)
        elif reasons:
            state = "QUARANTINED"
        elif not probe_valid:
            state = "VALIDATED"
            reasons.append("CURRENT_BOUND_PROBE_REQUIRED")
        else:
            state = "PROMOTABLE"
            if component.get("active_generation") == target:
                state = "CONVERGED" if component.get("postcondition_verified") is True else "PROMOTED"
                post = _certificate(context.get("operation_class"), cid, target,
                                    component.get("postcondition_checks"), component.get("postconditions", {}), component_context)
                if state == "CONVERGED" and post.get("status") != "CONVERGED":
                    state = "PROMOTED"
                    reasons.append("POSTCONDITION_CLOSURE_UNPROVEN")
        if bad:
            failed.add(cid)
            reasons.extend(bad)
        graph[cid] = set()
        rows[cid] = {**dict(component), "state": state, "failed_checks": bad,
                     "blockers": sorted(set(reasons)), "validation": validation}
    normalized = set()
    for edge in dependencies:
        if not isinstance(edge, Mapping):
            return _fail("DEPENDENCY_INVALID")
        a, b = edge.get("upstream"), edge.get("downstream")
        if not isinstance(a, str) or not isinstance(b, str) or a not in rows or b not in rows:
            return _fail("DEPENDENCY_UNKNOWN_COMPONENT")
        graph[b].add(a)
        normalized.add((a, b))
    graph = {k: sorted(v) for k, v in graph.items()}
    try:
        order = dependency_order(graph)
        blocked = {k for k, v in rows.items() if v["blockers"] or v["state"] not in {"PROMOTABLE", "PROMOTED", "CONVERGED"}}
        affected = failed | set(affected_projections(graph, failed))
        blocked |= set(affected_projections(graph, blocked))
    except StateSynthesisError:
        return _fail("DEPENDENCY_CYCLE")
    for cid in blocked:
        if not rows[cid]["blockers"]:
            rows[cid]["blockers"] = ["UPSTREAM_DEPENDENCY_BLOCKED"]
            rows[cid]["state"] = "DEPENDENCY_BLOCKED"
    mixed = len({r.get("active_generation") for r in rows.values() if r.get("active_generation")}) > 1
    if compatibility is not None and not isinstance(compatibility, Mapping):
        return _fail("COMPATIBILITY_INVALID")
    comp = dict(compatibility or {})
    mixed_state = "NOT_MIXED"
    if mixed:
        expected_generation = compatibility_generation(components=components, runtime_epoch_id=context.get("runtime_epoch_id"))
        cert = _certificate(context.get("operation_class", "UNBOUND"), transition_id,
                            expected_generation, comp.get("required_checks"), comp.get("checks", {}), context)
        mixed_state = "MIXED_GENERATION_SAFE" if cert.get("status") == "CONVERGED" and closure_ready else "MIXED_GENERATION_UNSAFE"
        optional = comp.get("optional_checks", {})
        if mixed_state == "MIXED_GENERATION_SAFE" and optional:
            degraded = _certificate(context.get("operation_class"), transition_id, expected_generation,
                                    sorted(optional), optional, context)
            if degraded.get("status") != "CONVERGED":
                mixed_state = "MIXED_GENERATION_DEGRADED"
    rollback = sorted(cid for cid in affected if isinstance(rows[cid].get("target_generation"), str)
                      and rows[cid]["target_generation"] and rows[cid].get("active_generation") == rows[cid]["target_generation"])
    scope = "NO_PRODUCTION_ROLLBACK"
    rollback_blockers = []
    if rollback:
        scope = "COMPONENT_ROLLBACK" if len(rollback) == 1 and rollback[0] in failed else "DEPENDENT_COMPONENT_ROLLBACK"
        for cid in failed:
            invariant = rows[cid].get("violated_invariant", {})
            if not isinstance(invariant, Mapping):
                return _fail("VIOLATED_INVARIANT_INVALID")
            declared = invariant.get("scope", "DEPENDENCY_CLOSURE")
            if declared not in ROLLBACK_SCOPES:
                rollback_blockers.append("INVARIANT_SCOPE_INVALID:" + cid)
            if declared == "DEPENDENCY_CLOSURE" and len(rollback) > 1:
                if scope not in {"SERVICE_GENERATION_ROLLBACK", "RUNTIME_OR_EPOCH_ROLLBACK"}:
                    scope = "DEPENDENCY_CLOSURE_ROLLBACK"
            if declared in {"SERVICE_GENERATION", "RUNTIME_OR_EPOCH"}:
                coverage = invariant.get("affected_components")
                if not _strings(coverage) or not set(rollback) <= set(coverage) <= set(rows) or not _strings(invariant.get("evidence_refs")):
                    rollback_blockers.append("INVARIANT_SCOPE_UNPROVEN:" + cid)
                else:
                    rollback = sorted(set(rollback) | {x for x in coverage if rows[x].get("active_generation") == rows[x].get("target_generation") and rows[x].get("target_generation")})
                    if scope != "RUNTIME_OR_EPOCH_ROLLBACK":
                        scope = "RUNTIME_OR_EPOCH_ROLLBACK" if declared == "RUNTIME_OR_EPOCH" else "SERVICE_GENERATION_ROLLBACK"
        for cid in rollback:
            predecessor = rows[cid].get("rollback_proof", {})
            if (not isinstance(predecessor, Mapping) or predecessor.get("predecessor_ref") != rows[cid].get("rollback_ref")
                    or not rows[cid].get("rollback_ref") or predecessor.get("available") is not True
                    or predecessor.get("known_good") is not True or predecessor.get("compatible") is not True
                    or predecessor.get("subject_id") != cid or predecessor.get("currentness") not in CURRENT
                    or not _strings(predecessor.get("evidence_refs")) or not _fresh(predecessor, context.get("now_utc"))):
                rollback_blockers.append("KNOWN_GOOD_PREDECESSOR_REQUIRED:" + cid)
    ready = not blocked and closure_ready and mixed_state not in {"MIXED_GENERATION_UNSAFE", "MIXED_GENERATION_DEGRADED"}
    basis = {"transition_id": transition_id, "operation_context": context, "components": [rows[k] for k in sorted(rows)],
             "dependencies": [{"upstream": a, "downstream": b} for a, b in sorted(normalized)],
             "compatibility": comp, "mixed_generation_state": mixed_state, "rollback_scope": rollback,
             "rollback_kind": scope, "rollback_blockers": sorted(set(rollback_blockers))}
    return {"schema": SCHEMA, "status": "READY_FOR_HUMAN_GATE" if ready and human_gate_required else ("PROMOTABLE" if ready else "QUARANTINED"),
            "assurance_ref": _ref(basis), **basis, "dependency_order": order,
            "quarantined_components": sorted(failed), "promotable_components": sorted(k for k in rows if k not in blocked and ready),
            "rollback_plan_validated": not rollback_blockers,
            "whole_epoch_rollback_required": scope == "RUNTIME_OR_EPOCH_ROLLBACK" and not rollback_blockers,
            "look_ahead": {"human_gate_required": human_gate_required, "non_human_blockers": sorted(blocked),
                           "compatibility_blocker": mixed_state if mixed_state.endswith(("UNSAFE", "DEGRADED")) else None,
                           "gate_presentable": ready},
            "authority_granted": False, "authority_effect": "NONE", "control_plane_effect": "ANALYSIS_ONLY", "mutation_performed": False}


def project_failure_learning(*, incident: Mapping[str, Any], causal_edges: Sequence[Mapping[str, Any]],
                             prevention: Mapping[str, Any]) -> dict[str, Any]:
    """Compose existing causal and durable-learning contracts. Never install a rule."""
    required = ("object_id", "candidate_ref", "input_fingerprint", "failure_signature", "attempt_ref",
                "durable_ref", "known_good_predecessor", "safe_retry_boundary", "unlock_condition")
    if not all(isinstance(incident.get(k), str) and incident[k] for k in required) or not _strings(incident.get("evidence_refs")):
        return _fail("FAILURE_RECEIPT_INCOMPLETE")
    causal = project_root_cause_effect(symptom=incident, causal_edges=causal_edges)
    if causal.get("status") != "PASS":
        return _fail("CAUSAL_CLASSIFICATION_INVALID")
    proven = bool(causal["root_causes"]) and all(_strings(e["evidence_refs"]) for e in causal["causal_edges"] if e["confidence"] == "PROVEN")
    complete = all(isinstance(prevention.get(k), str) and prevention[k] for k in
                   ("violated_invariant", "missing_precondition", "rule_ref", "preflight_requirement", "regression_fixture_ref", "validation_ref"))
    validation = prevention.get("validation", {})
    validated = (isinstance(validation, Mapping) and validation.get("passed") is True
                 and validation.get("candidate_ref") == incident["candidate_ref"]
                 and validation.get("input_fingerprint") == incident["input_fingerprint"]
                 and validation.get("regression_fixture_ref") == prevention.get("regression_fixture_ref")
                 and validation.get("rule_ref") == prevention.get("rule_ref")
                 and validation.get("currentness") in CURRENT and _strings(validation.get("evidence_refs"))
                 and _fresh(validation, prevention.get("now_utc")))
    continuity = learning_continuity(material_learning=True, artifacts=[{
        "kind": "INFERRED_LESSON", "durable_ref": incident["durable_ref"],
        "provenance_refs": incident["evidence_refs"], "epistemic_status": "PROVEN" if proven else "UNKNOWN"}])
    basis = {"incident": dict(incident), "causal": causal, "prevention": dict(prevention)}
    return {"schema": SCHEMA, "status": "PASS", **basis, "learning_ref": _ref(basis, "PB_TRANSITION_FAILURE_LEARNING"),
            "prevention_candidate_validated": proven and complete and validated and continuity["status"] == "PASS",
            "durability_verified": False, "rule_installed": False,
            "authority_effect": "NONE", "mutation_performed": False}


def evaluate_failed_retry(*, receipt: Mapping[str, Any], candidate_ref: str, input_fingerprint: str,
                          retry_boundary: str, now_utc: str | None = None, unlock_evidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Suppress an identical known failed attempt only within its exact boundary."""
    incident = receipt.get("incident", {})
    if receipt.get("status") != "PASS" or not incident.get("durable_ref"):
        return _fail("FAILURE_RECEIPT_UNAVAILABLE")
    basis = {k: receipt.get(k) for k in ("incident", "causal", "prevention")}
    if receipt.get("learning_ref") != _ref(basis, "PB_TRANSITION_FAILURE_LEARNING"):
        return _fail("FAILURE_RECEIPT_HASH_MISMATCH")
    same = (candidate_ref == incident.get("candidate_ref") and input_fingerprint == incident.get("input_fingerprint")
            and retry_boundary == incident.get("safe_retry_boundary"))
    unlock = unlock_evidence or {}
    unlocked = (unlock.get("condition") == incident.get("unlock_condition") and unlock.get("passed") is True
                and unlock.get("currentness") in CURRENT and _strings(unlock.get("evidence_refs"))
                and _fresh(unlock, now_utc) and unlock.get("candidate_ref") == candidate_ref and unlock.get("retry_boundary") == retry_boundary)
    return {"schema": SCHEMA, "status": "PASS", "retry_state": "SUPPRESS_IDENTICAL_FAILED_ATTEMPT" if same and not unlocked else "REVALIDATION_REQUIRED",
            "receipt_ref": receipt.get("learning_ref"), "authority_effect": "NONE", "mutation_performed": False}
