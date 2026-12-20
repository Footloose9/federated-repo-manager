"""Risk-tiered assurance projection for the existing Root-local consumer.

This is a reporting/admission adapter over existing receipts and R054 release
evidence.  It is deliberately not a second authority or permission engine.
Tier 4 remains governed by the existing M001 issuer/Witness/registrar path.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


SCHEMA = "BG_ROOT_R055_RISK_TIERED_ASSURANCE_V1"
R054_CHECKPOINT = Path(__file__).resolve().parents[1] / "evidence" / "R054_CONNECTED_HOST_RELEASE_ADMISSION_CHECKPOINT.json"
R054_SHA256 = "0D35DCF995425B3363C27423A756EE47DF8270068C29DF23EAE82623CBE23C5E"


class AssuranceRefused(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise AssuranceRefused(reason)


def _r054() -> dict[str, Any]:
    _require(R054_CHECKPOINT.is_file() and not R054_CHECKPOINT.is_symlink(), "R055_ASSURANCE_EVIDENCE_UNAVAILABLE")
    _require(_sha256(R054_CHECKPOINT) == R054_SHA256, "R055_ASSURANCE_EVIDENCE_DRIFT")
    try:
        value = json.loads(R054_CHECKPOINT.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise AssuranceRefused("R055_ASSURANCE_EVIDENCE_INVALID") from exc
    _require(value.get("schema") == "BG_ROOT_R054_CONNECTED_HOST_RELEASE_ADMISSION_V1", "R055_ASSURANCE_EVIDENCE_SCHEMA")
    return value


def build_report() -> dict[str, Any]:
    evidence = _r054()
    ladder = evidence["acceptance_ladder"]
    return {
        "schema": SCHEMA,
        "classification": "OWNER_LOCAL_SCOPED_ASSURANCE_NOT_ROOT_NATIVE_AUTHORITY",
        "evidence": {
            "source": "R054_CONNECTED_HOST_RELEASE_ADMISSION_CHECKPOINT",
            "source_sha256": R054_SHA256,
            "source_integrity": "PASS",
            "root_authority": evidence["fresh_native_checkin"]["root_authority"],
            "root_cryptographic_currentness": evidence["fresh_native_checkin"]["root_cryptographic_currentness"],
            "live_selected": ladder["LIVE_SELECTED"],
            "connected_host": ladder["CONNECTED_HOST"],
        },
        "tiers": [
            {
                "tier": 0,
                "name": "OBSERVATION_AND_VERIFICATION",
                "status": "AVAILABLE",
                "scope": ["read-only status", "integrity checks", "evidence analysis", "projections"],
                "requires_hardware_witness": False,
            },
            {
                "tier": 1,
                "name": "REVERSIBLE_OWNER_LOCAL_ENGINEERING",
                "status": "AVAILABLE",
                "scope": ["isolated source edits", "tests", "disposable workspaces", "cold verification"],
                "requires_hardware_witness": False,
            },
            {
                "tier": 2,
                "name": "BOUNDED_OPERATIONAL_EXECUTION",
                "status": "OWNER_LOCAL_CANDIDATE",
                "scope": ["source-bound disposable workspace effect", "durable owner-local receipt", "learning projection", "rollback/recovery"],
                "requires_hardware_witness": False,
                "native_acceptance": False,
                "effect_owner": "TEST_ONLY_NOT_NATIVE_OWNER_LOCAL_EXECUTOR",
            },
            {
                "tier": 3,
                "name": "CONTROLLED_PRODUCTION_CHANGE",
                "status": "RELEASE_OWNER_GATE_REQUIRED",
                "scope": ["production tunnel/profile/task transition", "connected-host successor admission"],
                "requires_hardware_witness": False,
                "native_acceptance": False,
                "blocker": "R054_CONNECTED_HOST_RELEASE_OWNER_AND_TRUSTED_RUNTIME_CONTEXT",
            },
            {
                "tier": 4,
                "name": "PROTECTED_SOVEREIGN_TRUST_TRANSITION",
                "status": "NOT_ESTABLISHED",
                "scope": ["M001 authority", "issuer/delegation", "Witness", "registrar", "rollback-resistant currentness"],
                "requires_hardware_witness": True,
                "native_acceptance": False,
                "blocker": "QUALIFIED_M001_ISSUER_WITNESS_REGISTRAR_CHAIN",
            },
        ],
        "currentness_claims": {
            "source_integrity_verification": "PASS_R054_EVIDENCE_PIN",
            "authentic_historical_signatures": "EVIDENCE_ONLY",
            "verified_local_state_and_continuity": "PASS_OWNER_LOCAL_AND_DISPOSABLE_RECOVERY",
            "authenticated_operational_signer_custody": "NOT_ESTABLISHED",
            "authorized_bounded_execution": "OWNER_LOCAL_CANDIDATE_ONLY",
            "cryptographically_authenticated_accepted_state": "NOT_ESTABLISHED",
            "independent_rollback_resistant_currentness": "NOT_ESTABLISHED",
            "surviving_hardware_witness_recovery": "NOT_ESTABLISHED",
        },
        "protected_boundaries": {
            "root_native_authority": False,
            "root_m001_mutation": False,
            "pb_store_mutation": False,
            "production_release_mutation": False,
            "hardware_witness_requirement_reduced": False,
        },
    }


def admit_tier(tier: int, effect_scope: str) -> dict[str, Any]:
    _require(isinstance(tier, int) and tier in range(5), "R055_ASSURANCE_TIER_INVALID")
    _require(isinstance(effect_scope, str) and effect_scope.strip(), "R055_ASSURANCE_SCOPE_REQUIRED")
    report = build_report()
    current = next(item for item in report["tiers"] if item["tier"] == tier)
    _require(current["status"] in ("AVAILABLE", "OWNER_LOCAL_CANDIDATE"), "R055_ASSURANCE_TIER_NOT_ADMITTED")
    return {
        "schema": SCHEMA,
        "tier": tier,
        "tier_name": current["name"],
        "effect_scope": effect_scope,
        "status": "OWNER_LOCAL_SCOPED_ADMISSION",
        "native_acceptance": False,
        "authority_effect": "NONE",
        "report": report,
    }
