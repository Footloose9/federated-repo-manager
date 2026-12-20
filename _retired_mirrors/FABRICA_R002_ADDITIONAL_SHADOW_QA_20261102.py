"""Bounded source-only adversarial observations for R002; no real process effects."""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

source = Path(__file__).with_name("ROOT_FABRICA_RESOURCE_LIFECYCLE_FABRIC_R002") / "fabrica_resource_lifecycle_fabric_r002.py"
digest = hashlib.sha256(source.read_bytes()).hexdigest().upper()
expected = "E793D77C0388FAEBA6BEBB0320AC663AA731DA7DD5E9CCD166EEEEE303F460C0"
if digest != expected:
    raise RuntimeError("SOURCE_DIGEST_NOT_MATCHED")
spec = importlib.util.spec_from_file_location("r002_qa", str(source))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

def record(**kw):
    v = {"pid": 321, "creation_time_100ns": 123456, "executable_identity_hash": "A" * 64,
         "parent_chain": [], "owner_scope": "OWNER_LOCAL_DISPOSABLE",
         "operation_id": "SYNTHETIC_REVIEW_ONLY", "lifecycle_state": "COMPLETED_RESTARTABLE",
         "restart_recipe_ref": "receipt://synthetic", "active_consumer": False,
         "active_session": False, "lease_state": "NONE", "protected": False,
         "observed_at_utc": "2026-11-02T09:00:00Z"}
    v.update(kw)
    return v

def resource(status, stamp, available=500.0):
    return {"resource_admission_status": status, "observed_at_utc": stamp,
            "available_physical_mib": available, "system_committed_mib": 19000.0,
            "system_commit_limit_mib": 32000.0, "hard_page_reads_per_sec": 0.0}

findings = []
pressure = m.build_shadow_plan([record()], resource("DEFER_INSUFFICIENT_PHYSICAL_HEADROOM", "2026-11-02T09:00:00Z"), plan_id="NO_EFFECT")
findings.append({"id": "RECLAIM_CANDIDATE_HIDDEN_BY_ADMISSION", "observed_action": pressure["entries"][0]["proposed_action"], "observed": pressure["entries"][0]["proposed_action"] == "PRESERVE"})
old = [resource("ADMIT_WITHIN_BUDGET", "2020-01-01T00:00:0%dZ" % i, 600.0) for i in range(3)]
old_result = m.evaluate_pressure_bootstrap(old, expected_peak_mib=10.0, recovery_margin_mib=10.0, expected_commit_mib=10.0)
findings.append({"id": "PRESSURE_SAMPLES_MISSING_RECENCY", "observed_status": old_result["status"], "observed": old_result["status"] == "ELIGIBLE_FOR_OWNER_LOCAL_CANARY"})
negative = m.build_shadow_plan([record()], resource("ADMIT_WITHIN_BUDGET", "2026-11-02T09:00:00Z", -1.0), plan_id="NEGATIVE_PHYSICAL")
findings.append({"id": "INVALID_PHYSICAL_INPUT_SHADOW_CANDIDATE", "observed_action": negative["entries"][0]["proposed_action"], "observed": negative["entries"][0]["proposed_action"] == "SHADOW_CANDIDATE"})
restarted = []
r = m.rehydrate(record(lifecycle_state="RETIRED"), effect_preflight=lambda _: {"status": "NO_CONFLICTING_INSTANCE"},
    launcher=lambda _: (restarted.append(True) or {"status": "REHYDRATION_STARTED"}),
    observer=lambda _: {"status": "REHYDRATED_IDENTITY_VERIFIED", "pid": 999,
                        "parent_chain_reconciled": True, "consumer_recovery_verified": True})
findings.append({"id": "REHYDRATION_REQUIRES_QUALIFIED_OBSERVER_NOT_ONLY_STATUS", "fake_callback_accepted": bool(restarted), "observed": bool(restarted), "note": "Contract accepts injected typed assertions; no executable/start-time independently checked in this layer."})
print(json.dumps({"schema": "FABRICA_R002_ADDITIONAL_SHADOW_QA_V1", "source_sha256": digest, "observed_cases": len(findings), "reproduced": sum(bool(f["observed"]) for f in findings), "classification": "SOURCE_CONTRACT_OBSERVATIONS_ONLY", "real_process_effects": 0, "root_pb_effect": "NONE", "findings": findings}, indent=2))
