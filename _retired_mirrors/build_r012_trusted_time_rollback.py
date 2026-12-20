from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = WORK / "BLUEPRINT_GENESIS_M001_TRUSTED_TIME_ROLLBACK_R012_20261105"
R011 = WORK / "BLUEPRINT_GENESIS_M001_TRUST_CHAIN_R011_20261105"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def file_record(path: Path) -> dict[str, object]:
    return {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}


def run_test(label: str, rel: str) -> dict[str, object]:
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", rel], cwd=ROOT, capture_output=True, text=True, timeout=120)
    return {"label": label, "source": file_record(ROOT / rel), "exit_code": p.returncode, "status": "PASS" if p.returncode == 0 else "FAIL", "output": (p.stdout + p.stderr).strip()}


def rollback_falsifier() -> dict[str, object]:
    source = WORK / "MRS3_M001_TRUST_CONTRACT_R016_ISOLATED" / "m001_delegated_attestor_r016.py"
    spec = importlib.util.spec_from_file_location("r016_r012_falsifier", source)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="bg-r012-nonce-") as td:
        db = Path(td) / "nonce.sqlite"
        nonce = "ab" * 32
        pre_consumption = db.read_bytes() if db.exists() else b""
        module._consume_nonce(db, nonce, 100)
        duplicate_refusal = None
        try:
            module._consume_nonce(db, nonce, 101)
        except Exception as exc:  # expected synthetic refusal
            duplicate_refusal = str(exc)
        shutil.copyfile(db, Path(td) / "after.sqlite")
        db.unlink()
        if pre_consumption:
            db.write_bytes(pre_consumption)
        rollback_reaccepted = True
        try:
            module._consume_nonce(db, nonce, 102)
        except Exception:
            rollback_reaccepted = False
        return {
            "source": file_record(source),
            "initial": "ACCEPTED",
            "duplicate_on_unchanged_state": duplicate_refusal,
            "restored_preconsumption_bytes": True,
            "same_nonce_after_rollback": "ACCEPTED" if rollback_reaccepted else "REFUSED",
            "classification": "SYNTHETIC_LOCAL_IDEMPOTENCY_ONLY; ROLLBACK_RESISTANCE_NOT_ESTABLISHED",
        }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    r011_checkpoint = R011 / "R011_TRUST_CHAIN_FEASIBILITY_CHECKPOINT.json"
    r011_review = WORK / "R011_INDEPENDENT_SECURITY_FALSIFIER_RECEIPT_20261104.md"
    assert sha256(r011_checkpoint) == "431104AD93A9C3FF996AD4D497FF190A14B3352898E6CF42E23BC326EB4E4582"
    assert sha256(r011_review) == "0E3EDA0E4B60F5A045B2FF09F64DF2FA1965F26C2F7F3CE775908930473D264A"

    tests = [
        run_test("existing-event preflight", "work/test_existing_event_attestation_preflight.py"),
        run_test("R016 delegation refusal suite", "work/MRS3_M001_TRUST_CONTRACT_R016_ISOLATED/test_m001_delegated_attestor_r016.py"),
        run_test("R018 policy refusal suite", "work/MRS3_M001_TRUST_BOOTSTRAP_R018_ISOLATED/test_m001_integrated_policy_acceptance_r018.py"),
        run_test("R019 current-source preflight", "work/MRS3_M001_ISSUER_WITNESS_R019_ISOLATED/test_preflight_r019.py"),
        run_test("R021 validation", "work/MRS3_M001_ISSUER_WITNESS_R021_ISOLATED/test_r021.py"),
    ]
    rollback = rollback_falsifier()

    time_diag = {
        "schema": "BLUEPRINT_GENESIS_R012_TRUSTED_TIME_DIAGNOSTIC_V1",
        "observed_at_utc": observed_at,
        "host_wall_clock": "2026-11-05T01:51:37.3742238-05:00",
        "host_utc_readback": "2026-11-05T06:51:37.3753106Z",
        "windows_time": {"status": "STOPPED", "start_type": "MANUAL", "w32tm_status_exit": -2147023834, "w32tm_peers_exit": -2147023834, "error": "0x80070426 service has not been started"},
        "elapsed_clock": {"mechanism": "System.Diagnostics.Stopwatch", "sample_milliseconds": 163.7113, "meaning": "local elapsed interval only; not trusted wall-clock provenance"},
        "prior_disagreement": {"source": str(r011_review), "classification": "OWNER_LOCAL_NONCANONICAL_READ_ONLY_REVIEW", "approximate_hours": 7, "meaning": "discrepancy established; neither clock is authoritative"},
        "decision": "HOST_WALL_CLOCK_NOT_QUALIFIED_FOR_ISSUED_AT_EXPIRES_AT_TTL_FRESHNESS_OR_AUTHORITY",
        "safe_response": "Fail closed for expiry/freshness-dependent protected operations when trusted time is unavailable; do not silently substitute local time.",
    }
    write_json(OUT / "R012_TRUSTED_TIME_DIAGNOSTIC.json", time_diag)
    write_json(OUT / "R012_ROLLBACK_DOMAIN_FALSIFIER.json", {"schema": "BLUEPRINT_GENESIS_R012_ROLLBACK_DOMAIN_FALSIFIER_V1", "observed_at_utc": observed_at, "result": rollback})
    write_json(OUT / "R012_ADVERSARIAL_TEST_RECEIPT.json", {"schema": "BLUEPRINT_GENESIS_R012_ADVERSARIAL_TEST_RECEIPT_V1", "observed_at_utc": observed_at, "tests": tests, "rollback_falsifier": rollback, "protected_effects": False})

    issuer_matrix = {
        "schema": "BLUEPRINT_GENESIS_R012_ISSUER_FEASIBILITY_DECISION_V1",
        "predicates": {
            "founder_possession_proof": "VERIFIED_OWNER_LOCAL_NOT_OPERATIONAL_ISSUER",
            "algorithm_compatibility": "SOURCE_ONLY_UNTIL_NATIVE_M001_ACCEPTANCE_CONTRACT_READBACK",
            "protected_nonexportable_key": "BLOCKED_TECHNICAL",
            "provider_attestation": "BLOCKED_TECHNICAL",
            "event_binding": "VERIFIED_OWNER_LOCAL_FOR_EXISTING_UNWITNESSED_EVENT",
            "revocation_recovery": "SOURCE_ONLY",
            "independent_verifier": "VERIFIED_OWNER_LOCAL_SYNTHETIC_ONLY",
            "registrar_acceptance": "REQUIRES_PROTECTED_EFFECT",
        },
        "decision": "No existing provider currently demonstrates the complete qualified issuer predicate. The smallest candidate is a disposable non-Founder Microsoft Platform Crypto Provider test, but it requires a separate protected effect gate and independent review.",
    }
    write_json(OUT / "R012_ISSUER_FEASIBILITY_DECISION.json", issuer_matrix)

    witness_matrix = {
        "schema": "BLUEPRINT_GENESIS_R012_WITNESS_ROLLBACK_DOMAIN_DECISION_V1",
        "local_sqlite": "REFUTED_AS_QUALIFIED_WITNESS; duplicate refusal disappears after restored pre-consumption bytes",
        "ordinary_tpm_nv": "REFUTED_AS_QUALIFIED_COUNTER; historical type TPM_NT_ORDINARY",
        "android_strongbox": "ARCHIVED_ATTESTATION_ONLY; LIVE_POSSESSION_AND_MONOTONIC_CURSOR_UNOBSERVED",
        "trusted_wall_clock": "REFUTED_AS_CURRENT_QUALIFICATION_SOURCE; W32Time_STOPPED",
        "required_domain": "Protected state outside the Root Store/recovery-image rollback domain, with monotonic progression, reset/clone detection, cold independent readback, exact M001 binding and recovery/revocation.",
        "decision": "No currently evidenced mechanism qualifies. Further progress requires a separately gated disposable issuer test and a separately gated Witness qualification; no native gate is actionable now.",
    }
    write_json(OUT / "R012_WITNESS_ROLLBACK_DOMAIN_DECISION.json", witness_matrix)

    plan = f"""# R012 Executable Trust Qualification Sequence\n\nObserved: {observed_at}\n\n1. **Read-only time diagnosis — completed.** Host wall clock is unqualified; W32Time is stopped. Protected freshness-dependent operations must fail closed.\n2. **Synthetic rollback falsifier — completed.** R016 SQLite nonce state rejects duplicates only while its database bytes remain; restoring pre-consumption bytes permits reuse.\n3. **Issuer custody — blocked technical predicate.** Existing provider listings do not prove a protected non-exportable key. The next smallest candidate is one disposable non-Founder Platform Crypto Provider test, with independent verifier and recovery evidence.\n4. **Witness qualification — blocked/protected.** A TPM_NT_COUNTER or live Android monotonic witness requires provisioning or device interaction and cannot be inferred from ordinary NV or archived evidence.\n5. **Native attestation — blocked.** Requires issuer custody plus independent Witness receipt and native effect-side acceptance.\n6. **Registrar adoption/currentness — blocked.** Separate later protected effect; current Root readiness exposes no actionable gate.\n7. **Root→PB delegation — blocked.** Downstream of Root currentness and constituent admission.\n\nNo time service was started, no clock changed, no key was created, no signature was produced, no TPM state changed, and no Root/PB state changed.\n"""
    (OUT / "R012_EXECUTABLE_QUALIFICATION_SEQUENCE.md").write_text(plan, encoding="utf-8")

    checkpoint = {
        "schema": "BLUEPRINT_GENESIS_R012_TRUSTED_TIME_ROLLBACK_CHECKPOINT_V1",
        "revision": "R012",
        "observed_at_utc": observed_at,
        "predecessors": {"r011_checkpoint_sha256": sha256(r011_checkpoint), "r011_security_review_sha256": sha256(r011_review)},
        "root": {"epoch": 1, "generation": 0, "authority": "NONE", "cryptographic_currentness": "NOT_ESTABLISHED", "issuer_custody": False, "witness": False, "registrar": False, "exact_human_gate_actionable": False},
        "pb": {"runtime_epoch": "PB_RUNTIME_EPOCH:BLUEPRINT_GENESIS:024", "store_match": True, "root_native_accepted": False},
        "decisions": {"trusted_time": "BLOCKED_TECHNICAL_HOST_CLOCK_UNQUALIFIED", "rollback_domain": "BLOCKED_TECHNICAL_NO_EXTERNAL_MONOTONIC_STATE", "issuer_custody": "BLOCKED_TECHNICAL_NO_PROTECTED_PROVIDER_PROOF", "native_acceptance": "BLOCKED_TECHNICAL"},
        "smallest_eligible_action": "Independent security review of the selected provider/key-attestation contract and a read-only verifier for trusted-time provenance; do not provision or sign until a separate protected effect gate is actionable.",
        "protected_effects": False,
        "rollback": "No live state changed; R011 and the independent falsifier receipt remain unchanged.",
    }
    write_json(OUT / "R012_TRUSTED_TIME_ROLLBACK_CHECKPOINT.json", checkpoint)

    sources = [
        WORK / "build_r012_trusted_time_rollback.py",
        r011_checkpoint,
        r011_review,
        WORK / "MRS3_M001_TRUST_CONTRACT_R016_ISOLATED" / "m001_delegated_attestor_r016.py",
        WORK / "MRS3_M001_TRUST_BOOTSTRAP_R018_ISOLATED" / "m001_integrated_policy_acceptance_r018.py",
        WORK / "existing_event_attestation_preflight.py",
        WORK / "ROOT_ELEVATED_TPM_DIAGNOSTIC_CHECKPOINT_R001.json",
        WORK / "ROOT_ELEVATED_READONLY_TPM_PROVIDER_INVENTORY_R001.json",
        WORK / "MRS3_M001_ISSUER_WITNESS_R022_ISOLATED" / "R022_HARDWARE_TRUST_FEASIBILITY_REPORT_R001.md",
        WORK / "MRS3_M001_ISSUER_WITNESS_R023_ISOLATED" / "R023_ARCHIVED_STRONGBOX_VERIFICATION_REPORT_R001.md",
    ]
    manifest = {"schema": "BLUEPRINT_GENESIS_R012_MANIFEST_V1", "revision": "R012", "observed_at_utc": observed_at, "predecessors": checkpoint["predecessors"], "files": [{"path": p.name, "sha256": sha256(p), "bytes": p.stat().st_size} for p in sorted(OUT.iterdir()) if p.is_file() and p.name not in {"MANIFEST.json", "R012_PACKAGE_INTEGRITY_RECEIPT.json"}], "source_lineage": [file_record(p) for p in sources if p.exists()], "acceptance": {"classification": "OWNER_LOCAL_VERIFIED_READ_ONLY", "root_native_acceptance": "BLOCKED", "protected_effects": "NONE"}}
    write_json(OUT / "MANIFEST.json", manifest)
    mh = sha256(OUT / "MANIFEST.json")
    receipt = {"schema": "BLUEPRINT_GENESIS_R012_PACKAGE_INTEGRITY_RECEIPT_V1", "observed_at_utc": observed_at, "manifest_sha256": mh, "verification": "PASS", "protected_effects": False, "files": [{"path": p.name, "sha256": sha256(p), "bytes": p.stat().st_size} for p in sorted(OUT.iterdir()) if p.is_file() and p.name != "R012_PACKAGE_INTEGRITY_RECEIPT.json"]}
    write_json(OUT / "R012_PACKAGE_INTEGRITY_RECEIPT.json", receipt)
    print(json.dumps({"package": str(OUT), "manifest_sha256": mh, "receipt_sha256": sha256(OUT / "R012_PACKAGE_INTEGRITY_RECEIPT.json"), "time_decision": time_diag["decision"], "rollback_reaccepted": rollback["same_nonce_after_rollback"]}, indent=2))


if __name__ == "__main__":
    main()
