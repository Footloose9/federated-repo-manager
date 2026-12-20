"""Rebind active Hive to a freshly validated, owner-local private current source.

Uses existing PB source builder + Hive guard. Does not create work, leases, or
invoke providers. --apply writes one new source observation and CAS replaces the
existing binding; the selected runtime/Store remain unchanged.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--apply", action="store_true")
args = parser.parse_args()

REPO = Path(r"C:\Users\iamhu\OpenClaw\project-brain-control-plane")
sys.path.insert(0, str(REPO))
from src.bootstrap.runtime_epoch_attachment_projection import project_runtime_epoch_to_attachment
from src.bootstrap.current_state_runtime_attachment import inspect_runtime_attachment, build_attached_current_source_state_bundle
from src.core.hive_catalog_source_guard import guard_hive_catalog_source

manifest_path = Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json")
binding_path = Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\PB_LOCAL_HIVE_CATALOG_BINDING.json")
assert hashlib.sha256(manifest_path.read_bytes()).hexdigest().upper() == (
    "5E5DB3D3280FF71609987C935D529E99F95D6F857DF8366A2C16735D22DD64A5"
), "LIVE_RUNTIME_CHANGED_ABORT"
before_binding = binding_path.read_bytes()
assert hashlib.sha256(before_binding).hexdigest().upper() == (
    "4DACDFED82A593FBEDA5E028EA4CBCCB3EB6E6E6008500B8675E6B68E2481FDE"
), "LIVE_BINDING_CHANGED_ABORT"
manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
binding = json.loads(before_binding.decode("utf-8-sig"))
catalog = json.loads(Path(binding["catalog_path"]).read_text(encoding="utf-8-sig"))
assert len(catalog.get("work_records") or []) == 2
assert all(w.get("authority_state") == "REVIEW_REQUIRED" for w in catalog["work_records"])
assert manifest["brain_store"]["sha256"].lower() == hashlib.sha256(
    Path(manifest["brain_store"]["path"]).read_bytes()
).hexdigest()
scope = ["PROJECT_PRIVATE", "PRIVATE_ROOT", "SHARED_EXPLICIT", "PUBLIC"]
projection = project_runtime_epoch_to_attachment(manifest, privacy_classes=scope)
assert projection["status"] == "PASS", f"ATTACHMENT_PROJECTION:{projection.get('reason')}"
inspection = inspect_runtime_attachment(projection["attachment_manifest"])
assert inspection["status"] == "PASS", f"ATTACHMENT_INVALID:{inspection.get('reason')}"
bundle = build_attached_current_source_state_bundle(projection["attachment_manifest"])
assert bundle["status"] == "PASS", f"SOURCE_BUILD_FAILED:{bundle.get('reason')}"
assert bundle["read_only"] is True and bundle["authority_effect"] == "NONE"
guard = guard_hive_catalog_source(
    runtime_manifest=manifest,
    catalog=catalog,
    binding=binding,
    source_observation=bundle,
)
assert guard["status"] == "PASS", f"CURRENT_SOURCE_GUARD:{guard.get('reason')}"
assert guard["scheduler_ready_source_reconciled"] is True
assert guard["execution_authorized"] is False and guard["caller_authenticated"] is False
serialized = (json.dumps(bundle, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
bundle_hash = hashlib.sha256(serialized).hexdigest().upper()
source_path = binding_path.parent / "source-observations" / f"PB_CURRENT_SOURCE_STATE_{bundle_hash}.json"
result = {
    "schema": "PB_LIVE_HIVE_SOURCE_REBIND_R001",
    "status": "PLAN_READY",
    "source_guard_status": guard["status"],
    "scheduler_lineage_reconciled": True,
    "source_observation_sha256": bundle_hash,
    "source_observation_path": str(source_path),
    "catalog_id": catalog["catalog_id"],
    "work_records": 2,
    "ready_work": 0,
    "caller_authenticated": False,
    "authority_effect": "NONE",
    "binding_mutated": False,
}
if args.apply:
    assert binding_path.read_bytes() == before_binding, "BINDING_CHANGED_BEFORE_WRITE"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    if source_path.exists():
        assert source_path.read_bytes() == serialized, "EXISTING_BUNDLE_HASH_COLLISION"
    else:
        with source_path.open("xb") as handle:
            handle.write(serialized)
    assert hashlib.sha256(source_path.read_bytes()).hexdigest().upper() == bundle_hash
    updated = dict(binding)
    updated["currentness_observation_path"] = str(source_path)
    # Do not alter catalog, selected main, grants, or authority.
    tmp = binding_path.with_name(binding_path.name + ".r001-atomic.tmp")
    with tmp.open("xb") as handle:
        handle.write((json.dumps(updated, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    assert binding_path.read_bytes() == before_binding, "BINDING_CHANGED_BEFORE_REPLACE"
    os.replace(tmp, binding_path)
    cold = json.loads(binding_path.read_text(encoding="utf-8"))
    assert cold == updated
    cold_source = json.loads(source_path.read_text(encoding="utf-8"))
    assert guard_hive_catalog_source(
        runtime_manifest=manifest, catalog=catalog, binding=cold, source_observation=cold_source
    )["status"] == "PASS"
    result.update(status="SOURCE_BOUND", binding_mutated=True,
                  binding_sha256_after=hashlib.sha256(binding_path.read_bytes()).hexdigest().upper())
print(json.dumps(result, sort_keys=True))
