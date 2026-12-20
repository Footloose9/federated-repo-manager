"""Operational owner-local adapter for the existing Root causal fabric.

This adapter composes the existing causal reconciliation and Root Foreman
selection modules around one verified R030 PB observation. It creates no
queue, scheduler, lease, Store, runtime selector, or authority edge.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from root_causal_capability_reconciliation_r001 import reconcile_capability_evidence
from root_foreman_selection_r001 import select_next_root_work


SCHEMA = "BG_ROOT_CAUSAL_INTELLIGENCE_OPERATIONAL_INTEGRATION_R001"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def _capability(key: str, implementation: str, features: list[str], evidence: list[str]) -> dict[str, Any]:
    return {
        "capability_key": key,
        "implementation_id": implementation,
        "features": features,
        "evidence_ids": evidence,
    }


def _local_source_lineage() -> list[dict[str, Any]]:
    """Pin the existing local consumers composed by this adapter."""
    root = Path(__file__).resolve().parent
    paths = [
        root / "root_causal_capability_reconciliation_r001.py",
        root / "root_foreman_selection_r001.py",
        root / "root_owned_work_discovery_r001.py",
    ]
    return [
        {
            "path": str(path),
            "sha256": sha256(path),
            "role": role,
        }
        for path, role in zip(
            paths,
            ("causal_reconciler", "root_work_selector", "source_bound_discovery"),
        )
    ]


def build_case(r030_path: Path, watcher_path: Path) -> dict[str, Any]:
    r030 = load_json(r030_path)
    watcher = load_json(watcher_path)
    r030_sha = sha256(r030_path)
    watcher_sha = sha256(watcher_path)

    if r030.get("schema") != "ROOT_PROJECT_CHECKPOINT_GLOBAL_SOVEREIGN_CONVERGENCE_R030":
        raise ValueError("R030_SCHEMA_MISMATCH")
    if watcher.get("schema") != "PB_RUNTIME_COORDINATION_WATCH_STATE_V1":
        raise ValueError("WATCHER_SCHEMA_MISMATCH")
    if r030.get("root_observation", {}).get("cryptographic_root_native_currentness") != "NOT_ESTABLISHED":
        raise ValueError("ROOT_CURRENTNESS_BOUNDARY_CHANGED")

    source_records = [
        {"evidence_id": "R030", "path": r030_path, "sha256": r030_sha},
        {"evidence_id": "R030_WATCHER", "path": watcher_path, "sha256": watcher_sha},
    ]
    capabilities = [
        _capability(
            "pb_runtime_observation",
            "PB_RUNTIME_COORDINATION_WATCH_STATE_V1",
            ["live_event_prefix_read", "store_hash_binding", "cold_binding_check"],
            ["R030", "R030_WATCHER"],
        ),
        _capability(
            "pb_claim_lifecycle",
            "HF_TASK_CLAIM_STATE_V1_local_controller",
            ["schema_validation", "state_version_baseline", "owner_binding"],
            ["R030"],
        ),
        _capability(
            "pb_scheduler_observation",
            "current_nonempty_scheduler_observation",
            ["read_only_recompute", "scheduler_source_binding", "fail_closed_hash_check"],
            ["R030"],
        ),
        _capability(
            "pb_runtime_successor",
            "runtime_epoch_successor",
            ["candidate_materialization", "explicit_apply_decision", "rollback_basis"],
            ["R030"],
        ),
        _capability(
            "fresh_pb_currentness_producer",
            "UNOBSERVED_OWNER_AUTHORITATIVE_PRODUCER",
            ["same_generation_store_claim_scheduler_attachment"],
            ["R030"],
        ),
        _capability(
            "cross_source_atomicity",
            "current_source_state_bundle",
            ["sqlite_snapshot", "external_claim_json", "bounded_stable_read_window"],
            ["R030"],
        ),
    ]
    relations = [
        {
            "relation_id": "watcher_rebaseline_to_attachment_observation",
            "source": "pb_runtime_observation",
            "target": "pb_runtime_observation",
            "supporting_evidence_ids": ["R030", "R030_WATCHER"],
            "verified_mechanism": False,
        },
        {
            "relation_id": "stale_attachment_to_missing_currentness_producer",
            "source": "pb_runtime_observation",
            "target": "fresh_pb_currentness_producer",
            "supporting_evidence_ids": ["R030"],
            "verified_mechanism": False,
        },
        {
            "relation_id": "source_bundle_to_cross_source_atomicity_gap",
            "source": "cross_source_atomicity",
            "target": "fresh_pb_currentness_producer",
            "supporting_evidence_ids": ["R030"],
            "verified_mechanism": False,
        },
        {
            "relation_id": "pb_runtime_to_root_authority",
            "source": "pb_runtime_observation",
            "target": "fresh_pb_currentness_producer",
            "counterevidence_ids": ["R030"],
        },
    ]
    dependencies = {
        "fresh_pb_currentness_producer": [],
        "pb_runtime_observation": ["fresh_pb_currentness_producer"],
        "cross_source_atomicity": ["fresh_pb_currentness_producer"],
    }
    equivalence = [
        {
            "candidate": "fresh_pb_currentness_producer",
            "coverage": "UNOBSERVED",
            "existing_implementations": [
                "current_state_runtime_attachment",
                "current_source_state_bundle",
                "current_nonempty_scheduler_observation",
                "runtime_epoch_successor",
            ],
            "gap": [
                "no observed producer binds fresh Store, claim, scheduler, generation, namespace and PR122 receipt together"
            ],
        }
    ]
    causal = reconcile_capability_evidence(
        source_records=source_records,
        capabilities=capabilities,
        relations=relations,
        dependencies=dependencies,
        equivalence=equivalence,
    )
    if causal.get("status") != "PASS":
        raise ValueError(f"CAUSAL_RECONCILIATION_FAILED:{causal.get('reason')}")

    root_cause = next(
        row for row in causal["relations"]
        if row["relation_id"] == "stale_attachment_to_missing_currentness_producer"
    )
    work_key = hashlib.sha256(
        json.dumps(
            {
                "relation": root_cause["relation_id"],
                "source_ref": r030_sha,
                "target": root_cause["target"],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest().upper()
    candidate = {
        "candidate_id": f"ROOT-WORK-{work_key[:20]}",
        "title": "R030 causal diagnostic: currentness producer suture",
        "action": "Trace and verify the claim producer, generation selector, scheduler invalidation, and PR122 receipt relationship without runtime activation.",
        "goal": "Resolve the upstream PB currentness dependency or falsify the missing-producer hypothesis.",
        "problem": "The current Epoch-024 attachment is internally hash-consistent but stale and not bound to a fresh authenticated producer.",
        "dependencies": "R0",
        "acceptance": "A durable source-bound receipt identifies the producer and all same-generation bindings, or records the exact missing dependency with independent falsification evidence.",
        "authority_gate": "Read-only diagnostic only; no selector, claim, lease, scheduler, service, Store or external effect.",
        "rollback": "Remove only the derived operational receipt and preserve all predecessor sources.",
        "source_kind": "R030_CAUSAL_DOGFOOD",
        "provenance": [
            {"path": str(r030_path), "sha256": r030_sha, "record_id": "R030"},
            {"path": str(watcher_path), "sha256": watcher_sha, "record_id": "R030_WATCHER"},
        ],
        "eligibility": {
            "discoverable": True,
            "bounded_engineering_eligible": True,
            "protected_effect_eligible": False,
            "dispatch_authorized": False,
            "dispatch_refusal": "ROOT_NATIVE_AUTHORITY_NOT_ESTABLISHED",
        },
    }
    discovery = {
        "schema": "BG_ROOT_OWNED_WORK_DISCOVERY_R001",
        "status": "PASS",
        "source_count": 2,
        "rejected_source_count": 0,
        "accepted_sources": source_records,
        "rejected_sources": [],
        "candidate_count": 1,
        "candidates": [candidate],
        "authority_boundary": {
            "root_currentness": "NOT_ESTABLISHED",
            "protected_effects_authorized": False,
            "dispatch_authorized": False,
            "project_brain_runtime_invoked": False,
            "openclaw_invoked": False,
            "scheduler_created": False,
        },
    }
    return {
        "causal": causal,
        "discovery": discovery,
        "candidate": candidate,
        "root_cause_relation": root_cause,
        "source_hashes": {"R030": r030_sha, "R030_WATCHER": watcher_sha},
        "source_lineage": _local_source_lineage(),
    }


def run(
    r030_path: Path,
    watcher_path: Path,
    *,
    existing_worker_id: str | None = None,
) -> dict[str, Any]:
    case = build_case(r030_path, watcher_path)
    initial = select_next_root_work(
        case["discovery"],
        completed_workstreams={"R0", "R1", "R2"},
    )
    if initial.get("status") != "PASS" or initial.get("selected") is None:
        raise ValueError("CAUSAL_WORK_SELECTION_FAILED")
    candidate_id = initial["selected"]["candidate_id"]
    re_evaluation = select_next_root_work(
        case["discovery"],
        completed_workstreams={"R0", "R1", "R2"},
        active_owners={candidate_id: existing_worker_id} if existing_worker_id else {},
    )
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "activation_scope": "OWNER_LOCAL_READ_ONLY_OPERATIONAL_SELECTION",
        "system_observation": {
            "input": "R030 watcher rebaseline and currentness checkpoint",
            "trace_gap": "SOURCE_BOUND",
            "cause_effect": "SOURCE_BOUND_HYPOTHESIS",
            "root_blocker": case["root_cause_relation"]["classification"],
            "dependency_analysis": case["causal"]["dependencies"],
        },
        "root_cause_relation": case["root_cause_relation"],
        "causal_result_digest": case["causal"]["result_digest"],
        "source_verification": case["causal"]["source_verification"],
        "source_lineage": case["source_lineage"],
        "initial_work_selection": initial,
        "delegation": {
            "existing_worker_id": existing_worker_id,
            "dispatch_scope": "READ_ONLY_CAUSAL_DIAGNOSTIC",
            "dispatch_authorized": False,
            "status": "DEFERRED_TO_EXISTING_ACTIVE_ASSIGNMENT" if existing_worker_id else "NOT_DISPATCHED",
        },
        "downstream_re_evaluation": re_evaluation,
        "acceptance": {
            "observation_entered_trace_gap": "OPERATIONAL",
            "source_bound_causal_classification": "OPERATIONAL",
            "upstream_candidate_and_impact": "OPERATIONAL",
            "incremental_selection": "OPERATIONAL",
            "existing_worker_assignment": "QUALIFIED_ONLY",
            "implementation_or_diagnostic_execution": "BLOCKED_PENDING_WORKER_RECEIPT",
            "independent_verification": "PENDING",
            "graph_update": "QUALIFIED_ONLY",
            "durable_receipt": "OPERATIONAL",
            "cold_worker_recovery": "PENDING",
        },
        "authority_boundary": {
            "root_native_currentness": "NOT_ESTABLISHED",
            "authority_effect": "NONE",
            "control_plane_effect": "READ_ONLY",
            "project_brain_runtime_invoked": False,
            "protected_store_mutation": False,
            "selector_changed": False,
            "scheduler_created": False,
        },
        "rollback": "Remove only this derived receipt; preserve R030, watcher state, PB runtime, Root Store, claims, scheduler, and all predecessor sources.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--r030", required=True)
    parser.add_argument("--watcher", required=True)
    parser.add_argument("--existing-worker-id")
    parser.add_argument("--output")
    args = parser.parse_args()
    result = run(Path(args.r030).resolve(), Path(args.watcher).resolve(), existing_worker_id=args.existing_worker_id)
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
