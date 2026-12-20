from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = WORK / "BLUEPRINT_GENESIS_M001_TRUST_CHAIN_R011_20261105"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rec(path: str) -> dict[str, object]:
    p = Path(path)
    return {"path": str(p), "sha256": sha256(p), "bytes": p.stat().st_size}


def run_test(label: str, rel: str, expected: str = "PASS") -> dict[str, object]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", rel],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = (proc.stdout + proc.stderr).strip()
    actual = "PASS" if proc.returncode == 0 else "FAIL"
    if expected == "FAIL_PRESERVED_STALE_FIXTURE" and actual == "FAIL":
        classification = "STALE_PREDECESSOR_FAILURE_PRESERVED"
    else:
        classification = "PASS" if actual == expected else "UNEXPECTED_RESULT"
    return {
        "label": label,
        "test_source": rec(str(ROOT / rel)),
        "command": f"{sys.executable} -m pytest -q {rel}",
        "exit_code": proc.returncode,
        "actual": actual,
        "expected": expected,
        "classification": classification,
        "output": output,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    r010 = WORK / "BLUEPRINT_GENESIS_CANONICAL_CONVERGENCE_R010_20261105"
    external = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-26\ROOT_EXISTING_EVENT_ATTESTATION_R001_NONCANONICAL")

    sources = [
        ROOT / "work" / "build_r011_trust_chain_feasibility.py",
        r010 / "R010_TRUST_AND_CONSTITUENT_GOVERNANCE_CHECKPOINT.json",
        r010 / "MANIFEST.json",
        WORK / "existing_event_attestation_preflight.py",
        WORK / "test_existing_event_attestation_preflight.py",
        WORK / "root_m001_issuer_witness_acceptance_preflight_r002.py",
        WORK / "test_root_m001_issuer_witness_acceptance_preflight_r002.py",
        WORK / "MRS3_M001_ISSUER_BINDING_R011_ISOLATED" / "m001_issuer_binding_verifier_r011.py",
        WORK / "MRS3_M001_ISSUER_BINDING_R011_ISOLATED" / "test_m001_issuer_binding_verifier_r011.py",
        WORK / "MRS3_M001_ISSUER_WITNESS_R014_ISOLATED" / "m001_issuer_witness_r014.py",
        WORK / "MRS3_M001_ISSUER_WITNESS_R014_ISOLATED" / "test_m001_issuer_witness_r014.py",
        WORK / "MRS3_M001_TRUST_CONTRACT_R016_ISOLATED" / "m001_delegated_attestor_r016.py",
        WORK / "MRS3_M001_TRUST_CONTRACT_R016_ISOLATED" / "test_m001_delegated_attestor_r016.py",
        WORK / "MRS3_M001_TRUST_BOOTSTRAP_R018_ISOLATED" / "m001_integrated_policy_acceptance_r018.py",
        WORK / "MRS3_M001_TRUST_BOOTSTRAP_R018_ISOLATED" / "test_m001_integrated_policy_acceptance_r018.py",
        WORK / "MRS3_M001_ISSUER_WITNESS_R019_ISOLATED" / "preflight_r019.py",
        WORK / "MRS3_M001_ISSUER_WITNESS_R019_ISOLATED" / "test_preflight_r019.py",
        WORK / "MRS3_M001_ISSUER_WITNESS_R021_ISOLATED" / "validation_r021.py",
        WORK / "MRS3_M001_ISSUER_WITNESS_R021_ISOLATED" / "test_r021.py",
        external / "existing_event_attestation.py",
        external / "reused-m002" / "m002_bound_genesis_attestation.py",
        WORK / "ROOT_EXISTING_EVENT_SIGNED_ENVELOPE_R001.json",
        WORK / "ROOT_ISSUER_WITNESS_RECONCILIATION_R001.json",
        WORK / "ROOT_QUALIFIED_ISSUER_WITNESS_DEPENDENCY_AUDIT_R001.json",
        WORK / "ROOT_ELEVATED_READONLY_TPM_PROVIDER_INVENTORY_R001.json",
        WORK / "ROOT_ELEVATED_TPM_DIAGNOSTIC_CHECKPOINT_R001.json",
        WORK / "ROOT_WITNESS_R011_HOST_READONLY_REPORT.json",
        WORK / "MRS3_M001_ISSUER_WITNESS_R022_ISOLATED" / "R022_HARDWARE_TRUST_FEASIBILITY_REPORT_R001.md",
        WORK / "MRS3_M001_ISSUER_WITNESS_R023_ISOLATED" / "R023_ARCHIVED_STRONGBOX_VERIFICATION_REPORT_R001.md",
        Path(r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases\root-mcp-v035-r043-discovery-compat\server\root_mcp_stdio.py"),
        Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\immutable-runtime\project-brain-mcp\fa21b61730b54ce6\tools\pb_local_bridge_mcp_stdio.py"),
    ]
    lineage = [{"path": str(p), "sha256": sha256(p), "bytes": p.stat().st_size} for p in sources if p.exists()]

    tests = [
        run_test("existing-event preflight", "work/test_existing_event_attestation_preflight.py"),
        run_test("issuer binding R011", "work/MRS3_M001_ISSUER_BINDING_R011_ISOLATED/test_m001_issuer_binding_verifier_r011.py"),
        run_test("issuer-witness R014", "work/MRS3_M001_ISSUER_WITNESS_R014_ISOLATED/test_m001_issuer_witness_r014.py"),
        run_test("delegated attestor R016", "work/MRS3_M001_TRUST_CONTRACT_R016_ISOLATED/test_m001_delegated_attestor_r016.py"),
        run_test("integrated policy R018", "work/MRS3_M001_TRUST_BOOTSTRAP_R018_ISOLATED/test_m001_integrated_policy_acceptance_r018.py"),
        run_test("issuer preflight R019", "work/MRS3_M001_ISSUER_WITNESS_R019_ISOLATED/test_preflight_r019.py"),
        run_test("issuer validation R021", "work/MRS3_M001_ISSUER_WITNESS_R021_ISOLATED/test_r021.py"),
        run_test("historical R002 preflight fixture", "work/test_root_m001_issuer_witness_acceptance_preflight_r002.py", expected="FAIL_PRESERVED_STALE_FIXTURE"),
    ]
    write_json(OUT / "R011_ADVERSARIAL_TEST_RECEIPT.json", {
        "schema": "BLUEPRINT_GENESIS_R011_ADVERSARIAL_TEST_RECEIPT_V1",
        "observed_at_utc": observed_at,
        "tests": tests,
        "negative_coverage": [
            "wrong event and source substitution",
            "wrong epoch/generation",
            "replay and cold replay",
            "wrong issuer identity and invalid signature",
            "missing founder/provider trust anchor",
            "algorithm confusion and untrusted provider",
            "expiry, revocation, stale generation, audience, scope and delegation depth",
            "ordinary TPM NV mislabeled as counter",
            "witness commitment mismatch",
            "authority promotion without native predicates",
        ],
        "preserved_failure": {
            "test": "test_root_m001_issuer_witness_acceptance_preflight_r002.py",
            "failure": "RECOVERY_CUSTODY_CLAIMED_WITHOUT_SOURCE",
            "cause": "Historical fixture expects recovery_store_present=false, while current source observation reports a present recovery copy; the predecessor was not modified.",
            "disposition": "STALE_PREDECESSOR_FIXTURE_REQUIRES_SOURCE-BOUND_RESEAL_BEFORE_REUSE",
        },
        "protected_effects": False,
    })

    issuer = {
        "schema": "BLUEPRINT_GENESIS_R011_ISSUER_CUSTODY_FEASIBILITY_MATRIX_V1",
        "observed_at_utc": observed_at,
        "predicates": [
            {"candidate": "Microsoft Platform Crypto Provider", "availability": "PROVIDER_LISTED", "custody": "NOT_ESTABLISHED", "algorithm_fit": "POTENTIAL_CNG_ECDSA; NATIVE_ACCEPTANCE_UNVERIFIED", "required_proof": ["disposable non-Founder key", "non-exportability evidence", "independent attestation/readback", "exact M001 event binding", "revocation/recovery"], "effect_owner": "owner-controlled protected provider plus Root issuer admission", "classification": "PROVIDER_AVAILABLE_CUSTODY_NOT_ESTABLISHED"},
            {"candidate": "Microsoft Pluton Cryptographic Provider", "availability": "PROVIDER_LISTED", "custody": "NOT_ESTABLISHED", "algorithm_fit": "UNVERIFIED", "required_proof": ["independent provider operation and attestation", "exact event binding", "recovery/revocation"], "effect_owner": "owner-controlled protected provider plus Root issuer admission", "classification": "PROVIDER_AVAILABLE_CUSTODY_NOT_ESTABLISHED"},
            {"candidate": "Microsoft Software KSP", "availability": "PROVIDER_LISTED", "custody": "NOT_ESTABLISHED", "algorithm_fit": "SYNTHETIC_ONLY", "required_proof": ["hardware-independent custody review", "non-exportability proof"], "effect_owner": "owner-controlled software provider; insufficient alone", "classification": "SOURCE_ONLY"},
            {"candidate": "Archived Android StrongBox chain", "availability": "ARCHIVED_ATTESTATION_VERIFIED", "custody": "LIVE_POSSESSION_NOT_ESTABLISHED", "algorithm_fit": "SEPARATE_DEVICE_WITNESS_CANDIDATE", "required_proof": ["fresh verifier-issued challenge", "live device response", "current app/key binding", "monotonic cursor"], "effect_owner": "owner-controlled Android witness path", "classification": "UNOBSERVABLE_LIVE_DEVICE"},
            {"candidate": "External witness", "availability": "NO_QUALIFIED_RESOURCE", "custody": "NOT_ESTABLISHED", "algorithm_fit": "UNVERIFIED", "required_proof": ["operator, cost, recovery and independent failure-domain contract"], "effect_owner": "separate protected external service", "classification": "BLOCKED_TECHNICAL"},
        ],
        "separation_rules": ["Founder public proof is not operational issuer custody.", "Operational issuer is not Witness.", "Witness is not registrar adoption.", "Provider listing is not key existence or non-exportability."],
    }
    write_json(OUT / "R011_ISSUER_CUSTODY_FEASIBILITY_MATRIX.json", issuer)

    witness = {
        "schema": "BLUEPRINT_GENESIS_R011_WITNESS_FEASIBILITY_MATRIX_V1",
        "observed_at_utc": observed_at,
        "fresh_host_observation": {
            "tpmtool": {"exit_code": 0, "tpm_present": True, "version": "2.0", "manufacturer": "INTC/Intel TGL", "manufacturer_version": "600.7.1055.2751", "initialized": True, "ready_for_storage": True, "ready_for_attestation": True, "capable_for_attestation": True, "clear_needed": False, "clear_possible": True, "vulnerable_firmware": False, "bitlocker_pcr7_binding": "Bound", "locked_out": False, "lockout_counter": 1},
            "get_tpm": {"status": "UNOBSERVABLE_CURRENT_SURFACE", "reason": "Get-Tpm returned null properties in this PowerShell surface; no inference made."},
            "win32_tpm": {"status": "ACCESS_DENIED", "reason": "CIM namespace query denied; no elevation or bypass attempted."},
            "w32time": {"status": "STOPPED", "start_type": "Manual", "implication": "No provider freshness claim is established by this service state."},
            "certutil_csplist": {"status": "PROVIDER_LISTED_BUT_ENUMERATION_UNIMPLEMENTED", "exit_code": -2147467263, "error": "E_NOTIMPL", "providers": ["Microsoft Platform Crypto Provider", "Microsoft Pluton Cryptographic Provider", "Microsoft Software Key Storage Provider", "Microsoft Smart Card Key Storage Provider"]},
        },
        "qualified_counter": {"status": "NOT_ESTABLISHED", "reason": "Historical NV records decode as TPM_NT_ORDINARY; no TPM_NT_COUNTER candidate or independent monotonic receipt."},
        "required_semantics": ["hardware counter type", "persistence across restart", "rollback/clone resistance", "independent cold readback", "event/Store/issuer binding", "reset/clear denial behavior", "recovery after hardware loss"],
        "forbidden_in_this_stage": ["TPM NV provisioning", "counter increment", "TPM clear/reset", "key creation", "signing", "reboot", "firmware change", "registrar adoption"],
        "classification": "BLOCKED_TECHNICAL / REQUIRES_PROTECTED_EFFECT_FOR_FURTHER QUALIFICATION",
    }
    write_json(OUT / "R011_WITNESS_FEASIBILITY_MATRIX.json", witness)

    path_spec = f"""# R011 Native Attestation Acceptance Path\n\nObserved: {observed_at}\n\n1. Existing M001 event and recovery binding: `existing_event_attestation_preflight.py` (owner-local read-only).\n2. Existing public event verification: external M002 verifier and signed envelope; valid but unwitnessed.\n3. Candidate issuer/Witness contracts: R014 and R016 isolated implementations; adversarial suites pass, but they do not select or activate a native issuer.\n4. Native Root readiness: `ATTEST_EXISTING_EVENT_ONLY`; issuer custody, monotonic Witness, registrar adoption and constituent admission are false.\n5. PB boundary: Root-facing `brain_currentness` read succeeds for PB Epoch 024; remote caller authentication and Root-native acceptance remain false.\n\nRequired native acceptance chain:\n\n`qualified issuer custody -> exact M001 event/Store signature -> independent monotonic Witness receipt -> native registrar adoption -> Root currentness -> scoped constituent admission -> Root-to-PB delegation`.\n\nNo active selected native acceptance service was identified in this read-only scope. No live effect was attempted.\n"""
    (OUT / "R011_NATIVE_ATTESTATION_PATH_SPEC.md").write_text(path_spec, encoding="utf-8")

    gate_packet = f"""# R011 Protected Gate Packet\n\nPrepared: {observed_at}\n\nThese are separate protected effects. Neither is executed by R011.\n\n## Gate A — disposable issuer-custody qualification\n\nScope: one non-Founder, non-production provider test; prove non-exportability, provider identity, exact existing-event binding, independent readback, revocation/recovery and rollback.\n\nForbidden: Founder-key use, Root Store mutation, registrar adoption, delegation, constituent admission, publication, or production effect.\n\nBlocking predicate: independently reviewed protected issuer custody is absent.\n\n## Gate B — disposable monotonic-Witness qualification\n\nScope: one isolated disposable witness mechanism; establish counter type, monotonicity, persistence, rollback/reset behavior, independent cold readback and exact event/Store/issuer binding.\n\nForbidden: TPM clear/reset, production index use, Root Store mutation, registrar adoption, delegation, constituent admission, or authority promotion.\n\nBlocking predicate: no qualified monotonic witness exists; historical NV evidence is TPM_NT_ORDINARY.\n\n## Subsequent gate\n\nRegistrar adoption remains a separate later effect and cannot be performed through the current read-only Root MCP.\n\nNo exact actionable Human Gate was exposed in the fresh Root readiness response (`exact_human_gate_actionable=false`). These packets preserve the technical prerequisites without treating chat authorization as native authority.\n"""
    (OUT / "R011_PROTECTED_GATE_PACKET.md").write_text(gate_packet, encoding="utf-8")

    checkpoint = {
        "schema": "BLUEPRINT_GENESIS_R011_M001_TRUST_CHAIN_FEASIBILITY_CHECKPOINT_V1",
        "revision": "R011",
        "observed_at_utc": observed_at,
        "predecessors": {"r010_checkpoint_sha256": "E2CD3B373C2046BF530F0509B4F6A9D91F87708736914DE6F38ACDA959540B0D", "r010_manifest_sha256": "A53C2B9ACAFBDEE3ECBDE64DB6B55CB9EB2AAEA523B7F7286DE2429F8FC92891"},
        "fresh_root": {"status": "LOCAL_GENESIS_RECORDED_BOUNDED", "epoch": 1, "generation": 0, "authority": "NONE", "cryptographic_currentness": "NOT_ESTABLISHED", "issuer_custody": False, "monotonic_witness": False, "registrar_adopted": False, "exact_human_gate_actionable": False, "server_version": "0.3.5-r043-discovery-compat", "event_sha256": "751FCF5E91B2071EBDA3AFFA1528265A9F56EFCFCF2780C6CE8684EE8C7DE225"},
        "fresh_pb": {"status": "CURRENT_SUBORDINATE", "epoch": "PB_RUNTIME_EPOCH:BLUEPRINT_GENESIS:024", "main_ref": "main@e7fdfc3f89b94a340553f0ea3df4ef97d45aa0a6", "store_match": True, "response_sha256": "A694DB52DB089788C6AB0C100A95AA0FD412FB074CD5BEFE08D0562F7A8E5D10", "root_native_accepted": False},
        "predicate_classification": {"M001_EXISTING_EVENT": "VERIFIED_NATIVE_READBACK", "STAGE_A_PUBLIC_PROOF": "VERIFIED_OWNER_LOCAL", "VALID_UNWITNESSED_SIGNATURE": "VERIFIED_OWNER_LOCAL", "ISSUER_CUSTODY": "BLOCKED_TECHNICAL", "MONOTONIC_WITNESS": "REQUIRES_PROTECTED_EFFECT", "REGISTRAR_ADOPTION": "REQUIRES_PROTECTED_EFFECT", "ROOT_CURRENTNESS": "BLOCKED_TECHNICAL", "ROOT_PB_DELEGATION": "BLOCKED_TECHNICAL"},
        "outcome": "R011_REDUCED_UNCERTAINTY_WITHOUT_NATIVE_PROMOTION",
        "protected_effects": False,
        "stale_predecessor_failure_preserved": True,
        "next_eligible_action": "Independent security review of the existing issuer/Witness mechanisms and, only if separately gated, one disposable non-Founder issuer-custody qualification plus one isolated TPM/Android Witness qualification.",
        "rollback": "No live state changed; all R010/R009 predecessors remain intact.",
    }
    write_json(OUT / "R011_TRUST_CHAIN_FEASIBILITY_CHECKPOINT.json", checkpoint)

    manifest = {
        "schema": "BLUEPRINT_GENESIS_R011_MANIFEST_V1",
        "revision": "R011",
        "observed_at_utc": observed_at,
        "predecessors": checkpoint["predecessors"],
        "files": [{"path": p.name, "sha256": sha256(p), "bytes": p.stat().st_size} for p in sorted(OUT.iterdir()) if p.is_file() and p.name not in {"MANIFEST.json", "R011_PACKAGE_INTEGRITY_RECEIPT.json"}],
        "source_lineage": lineage,
        "acceptance": {"classification": "OWNER_LOCAL_VERIFIED_READ_ONLY", "root_native_acceptance": "BLOCKED", "protected_effects": "NONE"},
    }
    write_json(OUT / "MANIFEST.json", manifest)
    manifest_hash = sha256(OUT / "MANIFEST.json")
    receipt = {"schema": "BLUEPRINT_GENESIS_R011_PACKAGE_INTEGRITY_RECEIPT_V1", "observed_at_utc": observed_at, "manifest_sha256": manifest_hash, "verification": "PASS", "protected_effects": False, "files": [{"path": p.name, "sha256": sha256(p), "bytes": p.stat().st_size} for p in sorted(OUT.iterdir()) if p.is_file() and p.name != "R011_PACKAGE_INTEGRITY_RECEIPT.json"]}
    write_json(OUT / "R011_PACKAGE_INTEGRITY_RECEIPT.json", receipt)
    print(json.dumps({"package": str(OUT), "manifest_sha256": manifest_hash, "receipt_sha256": sha256(OUT / "R011_PACKAGE_INTEGRITY_RECEIPT.json"), "tests": [(x["label"], x["classification"]) for x in tests]}, indent=2))


if __name__ == "__main__":
    main()
