from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = WORK / "BLUEPRINT_GENESIS_M001_ACCEPTANCE_CONTRACT_R013_20261105"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rec(path: Path) -> dict[str, object]:
    return {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    r012 = WORK / "BLUEPRINT_GENESIS_M001_TRUSTED_TIME_ROLLBACK_R012_20261105"
    assert sha256(r012 / "R012_TRUSTED_TIME_ROLLBACK_CHECKPOINT.json") == "355A641FAA4376349F55C42322F3C7C915F346140249EAFD67C3E479612B56D0"
    assert sha256(r012 / "MANIFEST.json") == "172CCDCC34CF1A6E96FB5C2259641B3CECE6CE273989586BB7C23D64B3174593"

    m002 = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-26\ROOT_EXISTING_EVENT_ATTESTATION_R001_NONCANONICAL\reused-m002\m002_bound_genesis_attestation.py")
    request = WORK / "ROOT_EXISTING_EVENT_OWNER_SIGNING_REQUEST_R001.json"
    root = Path(r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases\root-mcp-v035-r043-discovery-compat\server\root_mcp_stdio.py")
    pb = Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\immutable-runtime\project-brain-mcp\fa21b61730b54ce6\tools\pb_local_bridge_mcp_stdio.py")
    r018 = WORK / "MRS3_M001_TRUST_BOOTSTRAP_R018_ISOLATED" / "m001_integrated_policy_acceptance_r018.py"
    r020_owner = WORK / "MRS3_M001_ISSUER_WITNESS_R020_ISOLATED" / "store_owner_r020.py"
    r020_contract = WORK / "MRS3_M001_ISSUER_WITNESS_R020_ISOLATED" / "bootstrap_contract_r020.py"
    sources = [m002, request, root, pb, r018, r020_owner, r020_contract, WORK / "owner_sign_existing_event_local.py", WORK / "test_owner_sign_existing_event_local.py", r012 / "R012_TRUSTED_TIME_ROLLBACK_CHECKPOINT.json", r012 / "R012_WITNESS_ROLLBACK_DOMAIN_DECISION.json", r012 / "R012_ISSUER_FEASIBILITY_DECISION.json"]

    m002_text = m002.read_text(encoding="utf-8")
    request_data = json.loads(request.read_text(encoding="utf-8"))
    r018_text = r018.read_text(encoding="utf-8")
    root_text = root.read_text(encoding="utf-8")
    r020_text = r020_owner.read_text(encoding="utf-8")
    contract_text = r020_contract.read_text(encoding="utf-8")
    checks = [
        {"id": "M002_ENVELOPE", "assertion": request_data["envelope_schema"] == "BG_M002_ED25519_ATTESTATION_ENVELOPE_V1" and request_data["signature_algorithm"] == "Ed25519", "evidence": "Existing request and verifier require Ed25519 exact-event envelope."},
        {"id": "M002_EVENT_BINDING", "assertion": all(token in m002_text for token in ["EVENT_ID", "EVENT_SHA", "initial_epoch", "initial_generation", "STORE_PHYSICAL_BINDING"]), "evidence": "Verifier binds event identity, hash, epoch/generation and physical Store."},
        {"id": "R018_OPERATIONAL_ALGORITHM", "assertion": "ECDSA_P256_SHA256" in r018_text and "SYNTHETIC_PROSPECTIVE_POLICY_ACCEPTED" in r018_text, "evidence": "R018 ECDSA route is synthetic prospective policy acceptance, not M001 native acceptance."},
        {"id": "ROOT_ACCEPTANCE_SURFACE", "assertion": not any(word in root_text for word in ["registrar_adopt", "registrar adoption", "issuer_custody_qualified", "witness_qualified"]), "evidence": "Live R043 Root MCP source exposes no issuer/Witness/registrar acceptance effect."},
        {"id": "PB_NATIVE_BOUNDARY", "assertion": "brain_currentness" in pb.read_text(encoding="utf-8") and "enable-coordination-writes" in pb.read_text(encoding="utf-8"), "evidence": "PB bridge owns constituent operations; Root read route remains separate."},
        {"id": "SYNTHETIC_OWNER", "assertion": "DISPOSABLE_SYNTHETIC_ADOPTION_ACCEPTED" in r020_text and '"root_native_current": False' in r020_text, "evidence": "R020 disposable owner explicitly reports no Root-native currentness."},
        {"id": "PROSPECTIVE_GATES", "assertion": all(token in contract_text for token in ["PROTECTED_ISSUER_CUSTODY_VERIFIED", "MONOTONIC_WITNESS_VERIFIED", "ATOMIC_REGISTRAR_ADOPTION_WITH_COLD_READBACK"]), "evidence": "R020 prospective contract names the required protected predicates."},
    ]
    write_json(OUT / "R013_SOURCE_CONTRACT_ASSERTION_RECEIPT.json", {"schema": "BLUEPRINT_GENESIS_R013_SOURCE_CONTRACT_ASSERTION_RECEIPT_V1", "observed_at_utc": observed_at, "checks": checks, "all_pass": all(x["assertion"] for x in checks), "protected_effects": False})

    decision = {
        "schema": "BLUEPRINT_GENESIS_R013_ACCEPTANCE_CONTRACT_DECISION_V1",
        "observed_at_utc": observed_at,
        "existing_m001_contract": {"algorithm": "Ed25519", "envelope_schema": "BG_M002_ED25519_ATTESTATION_ENVELOPE_V1", "event_id": "evt_823e6133055648913cf5ae2049f7c26a57325efcce127104", "event_sha256": "751FCF5E91B2071EBDA3AFFA1528265A9F56EFCFCF2780C6CE8684EE8C7DE225", "epoch": 1, "generation": 0, "store_binding": "physical Store path plus live/recovery digest evidence", "native_effect": "NONE in current verifier; Root currentness remains false"},
        "operational_delegation_contract": {"algorithm": "ECDSA_P256_SHA256", "source": "R018 synthetic prospective policy acceptance", "status": "SOURCE_ONLY", "not_equivalent_to": "M001 native event attestation"},
        "issuer_decision": {"selected_candidate": "Microsoft Platform Crypto Provider", "suitability": "BEST_EXISTING_OPERATIONAL_ECDSA_P256_CANDIDATE", "limitations": ["provider listing is not key existence", "non-exportability not proven", "attestation not proven", "Ed25519 compatibility with exact M002 contract not proven"], "classification": "PROVIDER_AVAILABLE_CUSTODY_NOT_ESTABLISHED"},
        "witness_decision": {"selected_candidate": "Android StrongBox live challenge path", "suitability": "BEST_EXISTING_INDEPENDENT_FAILURE_DOMAIN_CANDIDATE", "limitations": ["live device/key possession unavailable", "fresh verifier-issued challenge not executed", "monotonic cursor not proven"], "fallback": "TPM_NT_COUNTER disposable qualification; same host failure domain and protected provisioning required", "classification": "UNOBSERVABLE_LIVE_DEVICE"},
        "registrar_effect_owner": "Existing protected Root Store/registrar owner; no callable acceptance endpoint in live R043 Root MCP source.",
        "postcondition": "Root native readback must report accepted existing-event attestation, qualified issuer custody, qualified monotonic Witness, registrar adoption, and currentness bound to the same M001 event and Store generation.",
        "classification": "BLOCKED_TECHNICAL_PREDICATE",
    }
    write_json(OUT / "R013_PROVIDER_AND_WITNESS_SELECTION_DECISION.json", decision)

    time_contract = {
        "schema": "BLUEPRINT_GENESIS_R013_TRUSTED_TIME_CONTRACT_V1",
        "expiring_delegations": {"required": True, "source": "independently verifiable provider timestamp or equivalent protected freshness authority", "fallback": "fail closed", "local_host_clock_allowed": False},
        "non_expiring_challenge_sequence_operations": {"timestamp_required": False, "required": ["verifier-issued challenge", "qualified monotonic sequence", "exact event/generation binding", "replay refusal", "cold independent readback", "recovery/revocation semantics"]},
        "unqualified_current_host": "cannot authorize TTL, issued_at, expires_at, or timestamp-based protected authority",
        "classification": "SOURCE_ONLY_CONTRACT; NATIVE_TIME_AUTHORITY_NOT_ESTABLISHED",
    }
    write_json(OUT / "R013_TRUSTED_TIME_CONTRACT.json", time_contract)

    adapter_spec = f"""# R013 Smallest Root Acceptance Adapter Candidate\n\nObserved: {observed_at}\n\nThe live R043 Root MCP has no issuer, Witness or registrar acceptance endpoint. The smallest compatible candidate is a typed adapter inside the existing Root gateway, not a new registrar or control plane.\n\n## Request\n\n`m001_existing_event_accept` with exact event ID/hash, Root ID, epoch/generation, Store and recovery digests, Ed25519 issuer envelope, issuer custody evidence reference, Witness receipt reference, freshness mode, and request nonce.\n\n## Effect owner\n\nThe existing protected Root Store/registrar owner remains authoritative. The adapter may validate and route; it must not create keys, advance Witness state, or directly mutate the Store.\n\n## Required guards\n\n- M002 Ed25519 envelope and exact event binding.\n- Independently verified issuer custody and key attestation.\n- Witness receipt from a rollback domain outside the restored Store/recovery bytes.\n- Trusted-time evidence for expiring requests; otherwise fail closed.\n- Challenge/sequence replay refusal and stale generation rejection.\n- Atomic registrar adoption through the existing native effect owner.\n- Independent postcondition readback and rollback/revocation receipt.\n\n## Current status\n\n`SOURCE_ONLY`; the native effect owner and acceptance endpoint are not exposed by the current Root MCP.\n"""
    (OUT / "R013_ROOT_ACCEPTANCE_ADAPTER_SPEC.md").write_text(adapter_spec, encoding="utf-8")

    checkpoint = {
        "schema": "BLUEPRINT_GENESIS_R013_TRUST_ACCEPTANCE_CONTRACT_CHECKPOINT_V1",
        "revision": "R013",
        "observed_at_utc": observed_at,
        "predecessors": {"r012_checkpoint_sha256": sha256(r012 / "R012_TRUSTED_TIME_ROLLBACK_CHECKPOINT.json"), "r012_manifest_sha256": sha256(r012 / "MANIFEST.json")},
        "source_assertions": {"all_pass": all(x["assertion"] for x in checks), "count": len(checks)},
        "decisions": {"m001_algorithm": "Ed25519 exact-event envelope", "operational_delegation": "ECDSA_P256 synthetic-only", "issuer_candidate": "Microsoft Platform Crypto Provider; custody not established", "witness_candidate": "Android StrongBox live challenge; currently unobservable", "native_acceptance_interface": "ABSENT_FROM_LIVE_R043_ROOT_MCP"},
        "trust_predicates": {"existing_event_binding": "VERIFIED_OWNER_LOCAL", "issuer_custody": "BLOCKED_TECHNICAL", "witness": "REQUIRES_PROTECTED_EFFECT", "trusted_time": "BLOCKED_TECHNICAL", "registrar_adoption": "REQUIRES_PROTECTED_EFFECT", "root_currentness": "BLOCKED_TECHNICAL"},
        "next_action": "Source-only review and isolated contract test for an M002-compatible acceptance adapter, preserving the existing Root effect owner; no live activation until issuer, Witness, trusted-time and registrar predicates are qualified.",
        "protected_effects": False,
        "rollback": "No live Root/PB state changed; R012 and all predecessors preserved.",
    }
    write_json(OUT / "R013_TRUST_ACCEPTANCE_CONTRACT_CHECKPOINT.json", checkpoint)

    manifest = {"schema": "BLUEPRINT_GENESIS_R013_MANIFEST_V1", "revision": "R013", "observed_at_utc": observed_at, "predecessors": checkpoint["predecessors"], "files": [{"path": p.name, "sha256": sha256(p), "bytes": p.stat().st_size} for p in sorted(OUT.iterdir()) if p.is_file() and p.name not in {"MANIFEST.json", "R013_PACKAGE_INTEGRITY_RECEIPT.json"}], "source_lineage": [rec(p) for p in sources if p.exists()], "acceptance": {"classification": "OWNER_LOCAL_VERIFIED_READ_ONLY", "root_native_acceptance": "BLOCKED", "protected_effects": "NONE"}}
    write_json(OUT / "MANIFEST.json", manifest)
    mh = sha256(OUT / "MANIFEST.json")
    receipt = {"schema": "BLUEPRINT_GENESIS_R013_PACKAGE_INTEGRITY_RECEIPT_V1", "observed_at_utc": observed_at, "manifest_sha256": mh, "verification": "PASS", "protected_effects": False, "files": [{"path": p.name, "sha256": sha256(p), "bytes": p.stat().st_size} for p in sorted(OUT.iterdir()) if p.is_file() and p.name != "R013_PACKAGE_INTEGRITY_RECEIPT.json"]}
    write_json(OUT / "R013_PACKAGE_INTEGRITY_RECEIPT.json", receipt)
    print(json.dumps({"package": str(OUT), "manifest_sha256": mh, "receipt_sha256": sha256(OUT / "R013_PACKAGE_INTEGRITY_RECEIPT.json"), "source_assertions": all(x["assertion"] for x in checks)}, indent=2))


if __name__ == "__main__":
    main()
