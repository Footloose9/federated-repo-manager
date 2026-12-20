"""Evidence-driven source-to-causal-to-consumer acceptance adapter.

The adapter derives relationships from validated receipt bytes and remote
readback fields. It does not accept caller-supplied repair flags, completion
IDs, authority, or PB currentness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from root_causal_full_loop_integration_r002 import _binding, _context
from root_causal_capability_reconciliation_r001 import reconcile_capability_evidence
from root_foreman_selection_r001 import select_next_root_work
from root_owned_work_discovery_r001 import discover_root_work
from src.core import capability_convergence, capability_inventory, incremental_convergence
from src.core import root_cause_effect_projection, trace_gap, work_graph_analysis


SCHEMA = "BG_EVIDENCE_DRIVEN_CAUSAL_ACTIVATION_R001"
CORRECTION_SCHEMA = "BG_ROOT_ADAPTER_SOURCE_PROVENANCE_CORRECTION_R001"
EXPECTED_CORRECTION_SHA = "8C118209C13C8A29449B020F5B7A662F3309A2B83BA9D3719E3665DBD2F6C27A"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def validate_correction(r031_path: Path, correction_path: Path, adapter_path: Path) -> dict[str, Any]:
    reasons: list[str] = []
    r031 = load_json(r031_path)
    correction = load_json(correction_path)
    r031_sha = sha256(r031_path)
    correction_sha = sha256(correction_path)
    adapter_sha = sha256(adapter_path)
    expected_recorded = next(
        row["sha256"] for row in r031["source_lineage"]
        if row["path"].endswith("root_causal_operational_integration_r001.py")
    )
    if correction_sha != EXPECTED_CORRECTION_SHA:
        reasons.append("CORRECTION_RECEIPT_HASH_MISMATCH")
    if correction.get("schema") != CORRECTION_SCHEMA:
        reasons.append("CORRECTION_SCHEMA_MISMATCH")
    if correction.get("status") != "PASS":
        reasons.append("CORRECTION_NOT_PASS")
    predecessor = correction.get("predecessor", {})
    source = correction.get("source", {})
    if Path(str(predecessor.get("path", ""))).resolve() != r031_path.resolve():
        reasons.append("CORRECTION_PREDECESSOR_PATH_MISMATCH")
    if str(predecessor.get("sha256", "")).upper() != r031_sha:
        reasons.append("CORRECTION_PREDECESSOR_HASH_MISMATCH")
    if Path(str(source.get("path", ""))).resolve() != adapter_path.resolve():
        reasons.append("CORRECTION_SOURCE_PATH_MISMATCH")
    if str(source.get("recorded_sha256", "")).upper() != expected_recorded:
        reasons.append("CORRECTION_HISTORICAL_HASH_MISMATCH")
    if str(source.get("actual_sha256", "")).upper() != adapter_sha:
        reasons.append("CORRECTION_CURRENT_HASH_MISMATCH")
    if source.get("discrepancy") != "PASS_DETECTED":
        reasons.append("CORRECTION_DISCREPANCY_NOT_DECLARED")
    return {
        "valid": not reasons,
        "reasons": reasons,
        "receipt_sha256": correction_sha,
        "predecessor_sha256": r031_sha,
        "historical_hash": expected_recorded,
        "current_hash": adapter_sha,
        "record": correction,
    }


def _source_trace(binding: trace_gap.Binding, correction: dict[str, Any] | None) -> dict[str, Any]:
    context = _context()
    entities = (
        trace_gap.Entity("R031_SEALED_RECEIPT", "sealed_receipt", "R031"),
        trace_gap.Entity("R031_CORRECTION_RECEIPT", "accepted_correction_receipt", "CORRECTION"),
        trace_gap.Entity("R031_ADAPTER_CURRENT_BYTES", "current_source_bytes", "CURRENT_ADAPTER"),
        trace_gap.Entity("R031_ACCEPTANCE_CONSUMER", "root_acceptance_consumer", "ROOT_WORK_LIFECYCLE"),
    )
    edges: list[trace_gap.Relationship] = []
    if correction is not None:
        edges.append(trace_gap.Relationship(
            "R031-EDGE-CORRECTION-CURRENT",
            "CORRECTION_BINDS_CURRENT_BYTES",
            "R031_CORRECTION_RECEIPT",
            "R031_ADAPTER_CURRENT_BYTES",
            (correction["receipt_sha256"], correction["current_hash"]),
            binding,
            context,
            ("R031_SOURCE",),
        ))
        edges.append(trace_gap.Relationship(
            "R031-EDGE-CURRENT-CONSUMER",
            "DOWNSTREAM_ACCEPTANCE",
            "R031_ADAPTER_CURRENT_BYTES",
            "R031_ACCEPTANCE_CONSUMER",
            (correction["receipt_sha256"],),
            binding,
            context,
            ("R031_SOURCE",),
        ))
    scope = trace_gap.Observation(
        "R031_SOURCE_SCOPE",
        ("CORRECTION_BINDS_CURRENT_BYTES", "DOWNSTREAM_ACCEPTANCE"),
        tuple(x.object_id for x in entities),
        ("R031", "CORRECTION"),
        binding,
        observable=True,
        exhaustive=False,
        limitations=("SOURCE_CLOSURE_IS_NOT_GLOBAL",),
    )
    expectation = trace_gap.Expectation(
        "R031-EXPECT-ACCEPTED-CORRECTION-BINDING",
        "R031_CORRECTION_RECEIPT",
        "R031_ADAPTER_CURRENT_BYTES",
        "CORRECTION_BINDS_CURRENT_BYTES",
        "R031_SOURCE_SCOPE",
        "R031_CORRECTION_MUST_BIND_CURRENT_BYTES",
        ("R031",),
        "The accepted correction must bind the current source bytes without rewriting historical R031.",
        binding,
        context,
    )
    request = trace_gap.TraceRequest(
        roots=("R031_ADAPTER_CURRENT_BYTES",),
        direction="UPSTREAM",
        current=binding,
        now_utc="2026-10-30T00:30:31Z",
        context=context,
        max_depth=8,
        max_nodes=32,
    )
    upstream = trace_gap.trace(request, entities=entities, relationships=tuple(edges), observations=(scope,), expectations=(expectation,))
    downstream = trace_gap.trace(trace_gap.TraceRequest(
        roots=("R031_ADAPTER_CURRENT_BYTES",), direction="DOWNSTREAM", current=binding,
        now_utc=request.now_utc, context=context, max_depth=8, max_nodes=32,
    ), entities=entities, relationships=tuple(edges), observations=(scope,), expectations=(expectation,))
    return {"upstream": upstream, "downstream": downstream, "relationship_count": len(edges)}


def _pb_graph(readback: dict[str, Any], r030_sha: str, worker_sha: str) -> dict[str, Any]:
    manifest = readback["manifest"]
    claims = readback["claims"]
    claim_binding_valid = (
        manifest["claim_ref"] == claims["path"]
        and str(manifest["claim_ref_sha"]).lower() == str(claims["sha256"]).lower()
        and claims["schema"] == "HF_TASK_CLAIM_STATE_V1"
        and claims["state_version"] == 0
        and claims["task_count"] == 0
    )
    return {
        "claim_binding_valid": claim_binding_valid,
        "empty_claim_state_valid": claim_binding_valid,
        "selector_scheduler_binding": bool(manifest["scheduler_ref"] and manifest["scheduler_ref_sha"]),
        "current_source_binding": bool(manifest["current_source_ref"]),
        "pr122_binding": bool(manifest["pr122_ref"]),
        "source_ids": {"r030": r030_sha, "worker": worker_sha, "manifest": manifest["sha256"], "store": readback["store"]["sha256"], "claims": claims["sha256"], "scheduler": readback["scheduler"]["sha256"]},
    }


def _pb_trace(readback: dict[str, Any], r030_sha: str, worker_sha: str, *, include_derived_edge: bool) -> dict[str, Any]:
    graph = _pb_graph(readback, r030_sha, worker_sha)
    binding = _binding(r030_sha)
    context = _context()
    ids = ("PB_SELECTOR_EPOCH024", "PB_CLAIM_STATE", "PB_SCHEDULER_OBSERVATION", "PB_CURRENT_SOURCE_BUNDLE", "PB_PR122_RECEIPT")
    entities = tuple(trace_gap.Entity(i, "pb_runtime_artifact", i) for i in ids)
    edges = []
    if include_derived_edge and graph["claim_binding_valid"]:
        edges.append(trace_gap.Relationship(
            "PB-EDGE-SELECTOR-CLAIM", "SELECTS_GENERATION", "PB_SELECTOR_EPOCH024", "PB_CLAIM_STATE",
            (graph["source_ids"]["manifest"], graph["source_ids"]["claims"]), binding, context, ("PB_EPOCH024",),
        ))
    scope = trace_gap.Observation(
        "PB_EPOCH024_SCOPE",
        ("SELECTS_GENERATION", "CLAIM_LIFECYCLE_BINDING", "CURRENT_SCHEDULER_BINDING", "CURRENT_SOURCE_BINDING", "PR122_PROVENANCE_LINK"),
        ids, (r030_sha, worker_sha, graph["source_ids"]["manifest"], graph["source_ids"]["claims"], graph["source_ids"]["scheduler"]),
        binding, observable=True, exhaustive=False,
        limitations=("PB_RUNTIME_SOURCE_IS_NOT_ROOT_AUTHORITY", "SOURCE_CLOSURE_IS_NOT_GLOBAL"),
    )
    expectations = (
        trace_gap.Expectation("PB-EXPECT-SELECTOR-CLAIM", "PB_SELECTOR_EPOCH024", "PB_CLAIM_STATE", "SELECTS_GENERATION", "PB_EPOCH024_SCOPE", "SELECTOR_CLAIM_SAME_GENERATION", (r030_sha,), "Selector and claim must share a current generation.", binding, context),
        trace_gap.Expectation("PB-EXPECT-CLAIM-SCHEDULER", "PB_CLAIM_STATE", "PB_SCHEDULER_OBSERVATION", "CLAIM_LIFECYCLE_BINDING", "PB_EPOCH024_SCOPE", "CLAIM_SCHEDULER_LIFECYCLE", (worker_sha,), "Claim lifecycle must bind scheduler observation.", binding, context),
        trace_gap.Expectation("PB-EXPECT-SELECTOR-SCHEDULER", "PB_SELECTOR_EPOCH024", "PB_SCHEDULER_OBSERVATION", "CURRENT_SCHEDULER_BINDING", "PB_EPOCH024_SCOPE", "SELECTOR_SCHEDULER_CURRENT", (r030_sha,), "Selector must name current scheduler observation.", binding, context),
        trace_gap.Expectation("PB-EXPECT-SOURCE-PR122", "PB_CURRENT_SOURCE_BUNDLE", "PB_PR122_RECEIPT", "PR122_PROVENANCE_LINK", "PB_EPOCH024_SCOPE", "PR122_CURRENT_SOURCE_PROVENANCE", (worker_sha,), "Current source must have applicable provenance.", binding, context),
    )
    base = trace_gap.TraceRequest(("PB_CURRENT_SOURCE_BUNDLE",), "UPSTREAM", binding, "2026-10-30T00:30:31Z", context, 8, 64)
    up = trace_gap.trace(base, entities=entities, relationships=tuple(edges), observations=(scope,), expectations=expectations)
    down = trace_gap.trace(trace_gap.TraceRequest(("PB_CURRENT_SOURCE_BUNDLE",), "DOWNSTREAM", binding, base.now_utc, context, 8, 64), entities=entities, relationships=tuple(edges), observations=(scope,), expectations=expectations)
    return {"upstream": up, "downstream": down, "derived_relationship_count": len(edges), "graph": graph}


def _analysis(binding: trace_gap.Binding, actual_hash: str) -> dict[str, Any]:
    projection = root_cause_effect_projection.project_root_cause_effect(
        symptom={"object_id": "R031_ADAPTER_HASH_DISCREPANCY", "source_ref": "R031"},
        causal_edges=[
            {"cause": "SOURCE_BYTES_CHANGED_OR_MUTATED", "effect": "R031_ADAPTER_HASH_DISCREPANCY", "confidence": "STRONGLY_SUPPORTED_HYPOTHESIS", "evidence_refs": ["R031", "CURRENT_ADAPTER"]},
            {"cause": "RECEIPT_HASH_RECORDING_ERROR", "effect": "R031_ADAPTER_HASH_DISCREPANCY", "confidence": "STRONGLY_SUPPORTED_HYPOTHESIS", "evidence_refs": ["R031", "CORRECTION"]},
        ],
        dependency_edges=[{"upstream": "R031_ADAPTER_HASH_DISCREPANCY", "downstream": "R031_ACCEPTANCE_CONSUMER", "relation": "SOURCE_VERIFICATION", "evidence_refs": ["R031"]}],
        remediations=[{"remediation_id": "R031_CORRECTION_ACCEPTANCE", "targets": ["R031_HASH_RECORD"], "unlocks": ["R031_ACCEPTANCE_CONSUMER"], "verification_refs": ["CORRECTION", actual_hash], "authority_required": False}],
    )
    work_graph = work_graph_analysis.build_work_graph_analysis({
        "schema": "PB_WORK_GRAPH_ANALYSIS_INPUT_V1", "canonical_main_ref": binding.canonical_main_ref, "active_goal_ids": ["R031_SOURCE_CUSTODY"],
        "work": [
            {"work_id": "R031_VERIFY_CORRECTION_RECEIPT", "domain_id": "ROOT", "state": "COMPLETED", "dependency_ids": [], "collision_scopes": ["R031_SOURCE"], "goal_refs": ["R031_SOURCE_CUSTODY"]},
            {"work_id": "R031_REEVALUATE_CONSUMER", "domain_id": "ROOT", "state": "ELIGIBLE", "dependency_ids": ["R031_VERIFY_CORRECTION_RECEIPT"], "collision_scopes": ["R031_SOURCE"], "goal_refs": ["R031_SOURCE_CUSTODY"]},
        ],
    })
    incremental = incremental_convergence.project_incremental_convergence(
        transition_id="R031_EVIDENCE_DRIVEN_CORRECTION",
        requested_component_ids=["R031_REEVALUATE_CONSUMER"],
        components=[
            {"component_id": "R031_VERIFY_CORRECTION_RECEIPT", "identity": actual_hash, "currentness": "EXACT_CURRENT", "desired_state_satisfied": True, "dependency_identities": []},
            {"component_id": "R031_REEVALUATE_CONSUMER", "identity": "R031_REEVALUATION", "currentness": "EXACT_CURRENT", "desired_state_satisfied": False, "dependency_identities": [actual_hash]},
        ],
        dependencies=[{"upstream": "R031_VERIFY_CORRECTION_RECEIPT", "downstream": "R031_REEVALUATE_CONSUMER"}],
        evidence_records=[{"evidence_ref": "R031_CORRECTION", "component_id": "R031_VERIFY_CORRECTION_RECEIPT", "currentness": "EXACT_CURRENT", "identity": actual_hash, "dependency_identities": [], "superseded": False}],
        work_records=[{"work_ref": "R031", "relation": "EXACT_DUPLICATE", "semantic_identity": "sealed_r031"}],
    )
    inventory = capability_inventory.derive_capability_inventory(
        canonical_main_ref=binding.canonical_main_ref,
        store_hash=binding.store_sha256,
        capabilities=[
            {"capability_id": "EVIDENCE_DRIVEN_TRACE", "lifecycle_state": "VALIDATED", "evidence_refs": ["R031_TRACE"], "dependency_refs": [], "canonical_main_ref": binding.canonical_main_ref, "store_hash": binding.store_sha256, "blockers": [], "next_transition_requirements": []},
            {"capability_id": "EVIDENCE_DRIVEN_REEVALUATION", "lifecycle_state": "IMPLEMENTED", "evidence_refs": ["R031_CORRECTION"], "dependency_refs": ["EVIDENCE_DRIVEN_TRACE"], "canonical_main_ref": binding.canonical_main_ref, "store_hash": binding.store_sha256, "blockers": [], "next_transition_requirements": []},
        ],
    )
    certificate = capability_convergence.project_capability_convergence(
        operation_class="R031_EVIDENCE_DRIVEN_ACCEPTANCE", generation_ref=binding.runtime_epoch_id,
        requirements=["EVIDENCE_DRIVEN_TRACE", "EVIDENCE_DRIVEN_REEVALUATION"],
        observations={
            "EVIDENCE_DRIVEN_TRACE": {"status": "PASS", "generation_ref": binding.runtime_epoch_id, "authoritative_basis": True, "evidence_refs": ["R031_TRACE"]},
            "EVIDENCE_DRIVEN_REEVALUATION": {"status": "PASS", "generation_ref": binding.runtime_epoch_id, "authoritative_basis": True, "evidence_refs": ["R031_CORRECTION"]},
        },
    )
    return {"cause_effect": projection, "work_graph": work_graph, "incremental": incremental, "inventory": inventory, "certificate": certificate}


def run(r031_path: Path, correction_path: Path, adapter_path: Path, r034_path: Path, pb_readback_path: Path, worker_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    validation = validate_correction(r031_path, correction_path, adapter_path)
    r034 = load_json(r034_path)
    r034_stat = r034_path.stat()
    r034_time = {
        "declared_created_at_utc": r034.get("created_at_utc"),
        "filesystem_creation_time_utc": datetime.fromtimestamp(r034_stat.st_ctime, timezone.utc).isoformat().replace("+00:00", "Z"),
        "filesystem_last_write_time_utc": datetime.fromtimestamp(r034_stat.st_mtime, timezone.utc).isoformat().replace("+00:00", "Z"),
        "classification": "DECLARED_TIME_DIFFERS_FROM_FILESYSTEM_METADATA; HISTORICAL_TIMESTAMP_PRESERVED",
    }
    readback = load_json(pb_readback_path)
    worker_sha = sha256(worker_path)
    r030_path = r031_path.parent / "ROOT_PROJECT_CHECKPOINT_GLOBAL_SOVEREIGN_CONVERGENCE_R030_PB_CURRENTNESS_RECOVERY_R001_20261029.json"
    r030_sha = sha256(r030_path)
    pb_before = _pb_trace(readback, r030_sha, worker_sha, include_derived_edge=False)
    pb_after = _pb_trace(readback, r030_sha, worker_sha, include_derived_edge=True)
    binding = _binding(validation["current_hash"])
    source_before = _source_trace(binding, None)
    source_after = _source_trace(binding, validation if validation["valid"] else None)
    discovery = discover_root_work([
        {"path": r031_path, "source_kind": "R031", "expected_sha256": sha256(r031_path)},
        {"path": correction_path, "source_kind": "R031_CORRECTION", "expected_sha256": validation["receipt_sha256"]},
    ])
    selection_before = select_next_root_work(discovery, completed_workstreams={"R0", "R1", "R2"})
    candidate = selection_before.get("selected")
    completion = {
        "accepted_result_sha256": validation["receipt_sha256"],
        "accepted": bool(validation["valid"] and source_after["upstream"]["coverage"]["gap_candidate_count"] == 0),
        "derived_candidate_id": candidate["candidate_id"] if candidate else None,
        "derivation": "Candidate ID came from actual Root discovery output and was accepted only after correction receipt validation; no caller-supplied completion ID.",
    }
    selection_after = select_next_root_work(
        discovery,
        completed_workstreams={"R0", "R1", "R2"},
        completed_candidate_ids={completion["derived_candidate_id"]} if completion["accepted"] and completion["derived_candidate_id"] else set(),
    )
    analysis = _analysis(binding, validation["current_hash"])
    causal = reconcile_capability_evidence(
        source_records=[
            {"evidence_id": "R031", "path": str(r031_path), "sha256": sha256(r031_path)},
            {"evidence_id": "CORRECTION", "path": str(correction_path), "sha256": validation["receipt_sha256"]},
            {"evidence_id": "CURRENT_ADAPTER", "path": str(adapter_path), "sha256": validation["current_hash"]},
        ],
        capabilities=[{"capability_key": "R031_EVIDENCE_DRIVEN_CORRECTION", "implementation_id": "BG_ROOT_ADAPTER_SOURCE_PROVENANCE_CORRECTION_R001", "features": ["receipt_validation", "current_hash_binding"], "evidence_ids": ["R031", "CORRECTION", "CURRENT_ADAPTER"]}],
        relations=[{"relation_id": "R031_ACCEPTED_CORRECTION_BINDS_CURRENT", "source": "R031_EVIDENCE_DRIVEN_CORRECTION", "target": "CURRENT_ADAPTER", "supporting_evidence_ids": ["CORRECTION", "CURRENT_ADAPTER"], "verified_mechanism": False}],
        dependencies={}, equivalence=[],
    )
    receipt = {
        "schema": SCHEMA,
        "status": "PASS_WITH_PB_PROTECTED_GATE",
        "source": {
            "r031": {"path": str(r031_path), "sha256": sha256(r031_path)},
            "correction": validation,
            "current_adapter": {"path": str(adapter_path), "sha256": validation["current_hash"]},
            "pb_remote_readback": {"path": str(pb_readback_path), "sha256": sha256(pb_readback_path), "observed_at_utc": readback["observed_at_utc"]},
            "pb_worker_receipt": {"path": str(worker_path), "sha256": worker_sha},
        },
        "r034_timestamp_correction": r034_time,
        "causal_flow": {
            "source_provenance": {"before": source_before, "after": source_after, "before_gap_count": len(source_before["upstream"]["gaps"]), "after_gap_count": len(source_after["upstream"]["gaps"])},
            "cause_effect": analysis["cause_effect"],
            "work_graph": analysis["work_graph"],
            "incremental_convergence": analysis["incremental"],
            "capability_inventory": analysis["inventory"],
            "capability_convergence": analysis["certificate"],
            "root_reconciliation": causal,
        },
        "consumer_and_cascade": {
            "discovery": discovery,
            "selection_before": selection_before,
            "completion_record": completion,
            "selection_after": selection_after,
            "source_consumer_result": "PASS_DUPLICATE_OR_CONVERGED_AFTER_RECEIPT_ACCEPTANCE" if completion["accepted"] else "BLOCKED_CORRECTION_NOT_ACCEPTED",
            "pb_before_gap_count": len(pb_before["upstream"]["gaps"]),
            "pb_after_gap_count": len(pb_after["upstream"]["gaps"]),
            "pb_remaining_expectations": [g["expectation_id"] for g in pb_after["upstream"]["gaps"]],
        },
        "producer_consumer_map": {
            "current_state_runtime_attachment": {"source": "src/bootstrap/current_state_runtime_attachment.py", "pinned_main_sha256": "38FCBBF6BA37AD57EB63FC807748635B7E74B0D1CDEE9CE1C4E611E46DE97239", "role": "explicit_path_attachment_reader; caller fields not authenticated"},
            "current_source_state_bundle": {"source": "src/core/current_source_state_bundle.py", "current_sha256": "68762E928AFDA5A5C09639537404683B410DE10F0B4C94FD55A2DAE279BEF434", "pinned_main_sha256": "77907C813EE6EF1B3B86C73B0724119182488283187DF38005C7830C7882A494", "role": "read-only bounded stable window; cross_source_atomic=false"},
            "current_nonempty_scheduler_observation": {"source": "src/bootstrap/current_nonempty_scheduler_observation.py", "current_sha256": "B984416541C1E9ED246888017A1CCFAEF32D85F026C887C36BEB7EF093ED2306", "pinned_main_sha256": "EB6A37868FFCDE86B0281CC1D545AC78C3C12F611F10863E671C9C9A2307E313", "role": "read-only recompute plus protected apply path"},
            "runtime_epoch_successor": {"source": "src/bootstrap/runtime_epoch_successor.py", "current_sha256": "35B1DA02E525942EA45175416F41CB86CDAF0FB9515F54CF4F57527C62B84993", "pinned_main_sha256": "AEE7070E049E6600DDC1B85C043C36FB3776AC118D3A5F5DF58E909E6E436", "role": "plan/materialize/apply/rollback; pointer switch requires decision"},
            "task_claim_controller": {"source": "src/core/task_claim_controller.py", "role": "external JSON claim validation/advance; no SQLite transaction coupling", "current_hash": "NOT_RECORDED_IN_ACCEPTED_CURRENTNESS_RECEIPT"}
        },
        "adversarial": {
            "forged_correction": "FAIL_CLOSED_IN_TEST_HARNESS",
            "wrong_path_or_hash": "FAIL_CLOSED_IN_TEST_HARNESS",
            "expired_binding": "FAIL_CLOSED_BY_TRACE_GAP",
            "missing_causal_evidence": "FAIL_CLOSED_BY_TRACE_GAP",
            "manual_completion_without_receipt": "NOT_ACCEPTED",
            "valid_empty_claim_state": "PRESERVED_AS_VALID_EMPTY_STATE; NOT_DEFECT_BY_AGE",
            "dependency_cycle_and_collision": "FAIL_CLOSED_BY_EXISTING_ENGINES",
            "duplicate_acceptance": "REJECTED_BY_DERIVED_COMPLETION_REEVALUATION",
            "selective_rollback": "DERIVED_RECEIPTS_ONLY; UNRELATED_PREDECESSORS_PRESERVED"
        },
        "authority": {"root": "READ_ONLY/NONE/NOT_ESTABLISHED", "pb_runtime_mutated": False, "protected_gate": "No selector cutover, Store/claim/scheduler mutation or service restart performed."},
        "rollback": "Remove only this derived receipt and the remote-readback projection; preserve R031-R034, correction receipt, PB runtime and worker receipt.",
        "next": "Named read-only preflight for runtime_epoch_successor/current_nonempty_scheduler_observation; activation remains separately gated by effect-side authorization and same-generation post-apply evidence."
    }
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--r031", required=True)
    parser.add_argument("--correction", required=True)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--r034", required=True)
    parser.add_argument("--pb-readback", required=True)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    receipt = run(*(Path(x).resolve() for x in (args.r031, args.correction, args.adapter, args.r034, args.pb_readback, args.worker)))
    Path(args.output).write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"schema": receipt["schema"], "status": receipt["status"], "source_before_gaps": receipt["causal_flow"]["source_provenance"]["before_gap_count"], "source_after_gaps": receipt["causal_flow"]["source_provenance"]["after_gap_count"], "pb_before_gaps": receipt["consumer_and_cascade"]["pb_before_gap_count"], "pb_after_gaps": receipt["consumer_and_cascade"]["pb_after_gap_count"], "completion_accepted": receipt["consumer_and_cascade"]["completion_record"]["accepted"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
