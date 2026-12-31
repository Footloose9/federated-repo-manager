"""Prototype integration tests for hive_catalog_source_guard (ported from
project-brain-control-plane tests/core/test_hive_catalog_source_guard.py; only import
paths changed). Uses the ported LocalHiveServiceTests fixture."""
"""Native Hive source-currentness integration and stale catalog refusal."""
import hashlib
import json
from pathlib import Path

from Core.coordination.hive_catalog_source_guard import guard_hive_catalog_source
from Core.coordination.current_source_state_bundle import stable_ref
from Core.coordination.local_hive_service import run_local_hive_service_cycle
from test_local_hive_service import LocalHiveServiceTests as HiveFixture


def _documents():
    main = "main@current"
    m = {"schema": "PB_RUNTIME_EPOCH_MANIFEST_V1", "epoch_status": "CURRENT_RUNTIME_EPOCH",
         "runtime_epoch_id": "PB_RUNTIME_EPOCH:TEST", "canonical_main_ref": main,
         "scope": {"subject_id": "SUBJECT:TEST"}}
    c = {"schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1", "status": "ACTIVE_CURRENT_PROJECTION",
         "catalog_id": "CAT:TEST", "observed_main_ref": main, "source_state_ref": "STATE:TEST"}
    b = {"schema": "PB_LOCAL_HIVE_CATALOG_BINDING_V1", "status": "ACTIVE",
         "catalog_id": "CAT:TEST", "current_main_ref": main}
    o = {"schema": "PB_CURRENT_SOURCE_STATE_BUNDLE_V1", "status": "PASS",
         "canonical_main_ref": main,
         "source_refs": {"canonical_main": main, "frontier_projection": "FRONTIER:TEST",
                         "scheduler_projection": "SCHEDULER:TEST","task_state": "TASK:TEST",
                         "claim_state": "CLAIM:TEST","lease_state": "LEASE:TEST",
                         "authority_state": "AUTHORITY:TEST"},
         "read_only": True, "authority_effect": "NONE",
         "snapshot": {"scope": {"subject_id": "SUBJECT:TEST",
                                "privacy_classes": ["PRIVATE_ROOT", "PROJECT_PRIVATE"]}}}
    o["source_state_ref"] = stable_ref("PB_CURRENT_SOURCE_STATE_V1", o["source_refs"])
    return m, c, b, o


def test_current_matching_bound_source_is_bounded_read_only_not_authority():
    m, c, b, o = _documents()
    out = guard_hive_catalog_source(
        runtime_manifest=m, catalog=c, binding=b, source_observation=o)
    assert out["status"] == "PASS"
    assert out["execution_authorized"] is False
    assert out["caller_authenticated"] is False
    assert out["material_catalog_generation_reconciled"] is False


def test_stale_separate_bundle_refused_even_when_catalog_main_matches():
    m, c, b, o = _documents()
    o["canonical_main_ref"] = "main@older"
    out = guard_hive_catalog_source(
        runtime_manifest=m, catalog=c, binding=b, source_observation=o)
    assert out["status"] == "FAIL_CLOSED"
    assert out["reason"] == "HIVE_SOURCE_BUNDLE_MAIN_STALE"
    assert "snapshot" not in out


def test_refuse_wrong_catalog_binding_id_or_selected_main():
    m, c, b, o = _documents()
    b["catalog_id"] = "CAT:WRONG"
    assert guard_hive_catalog_source(runtime_manifest=m, catalog=c, binding=b, source_observation=o)["reason"] == "HIVE_CATALOG_ID_MISMATCH"
    b["catalog_id"] = c["catalog_id"]
    m["canonical_main_ref"] = "main@changed"
    assert guard_hive_catalog_source(runtime_manifest=m, catalog=c, binding=b, source_observation=o)["reason"] == "HIVE_CATALOG_BINDING_MAIN_MISMATCH"


def test_refuse_unsigned_read_write_or_wrong_subject_bundle():
    m, c, b, o = _documents()
    o["read_only"] = False
    assert guard_hive_catalog_source(runtime_manifest=m, catalog=c, binding=b, source_observation=o)["reason"] == "HIVE_SOURCE_BUNDLE_NOT_READ_ONLY"
    o["read_only"] = True
    o["snapshot"]["scope"]["subject_id"] = "SUBJECT:WRONG"
    assert guard_hive_catalog_source(runtime_manifest=m, catalog=c, binding=b, source_observation=o)["reason"] == "HIVE_SOURCE_BUNDLE_SUBJECT_MISMATCH"


def test_forged_declared_bundle_source_state_ref_cannot_pass_native_guard():
    m, c, b, o = _documents()
    assert guard_hive_catalog_source(
        runtime_manifest=m,catalog=c,binding=b,source_observation=o
    )["status"] == "PASS"
    o["source_state_ref"] = "PB_CURRENT_SOURCE_STATE_V1:SELF_ASSERTED_FORGED"
    rejected = guard_hive_catalog_source(
        runtime_manifest=m,catalog=c,binding=b,source_observation=o
    )
    assert rejected["status"] == "FAIL_CLOSED"
    assert rejected["reason"] == "HIVE_SOURCE_BUNDLE_REF_NOT_CONTENT_BOUND"


def test_tampered_source_dependencies_must_change_cryptographic_bundle_ref():
    m, c, b, o = _documents()
    o["source_refs"]["authority_state"] = "AUTHORITY:FORGED"
    rejected = guard_hive_catalog_source(
        runtime_manifest=m,catalog=c,binding=b,source_observation=o
    )
    assert rejected["status"] == "FAIL_CLOSED"
    assert rejected["reason"] == "HIVE_SOURCE_BUNDLE_REF_NOT_CONTENT_BOUND"


def _service_case(*, source_main="main@test", missing_obs=False, catalog_id=None):
    fixture = HiveFixture("test_cycle_writes_plan_heartbeat_state_and_capsule")
    fixture.setUp()
    manifest = json.loads(fixture.manifest.read_text(encoding="utf-8"))
    catalog = json.loads(fixture.catalog.read_text(encoding="utf-8"))
    if catalog_id is not None:
        catalog["catalog_id"] = catalog_id
    canon = fixture.root / "catalogs"
    canon.mkdir()
    catalog_path = canon / (str(catalog["catalog_id"]).replace(":", "_") + ".json")
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    binding = {
        "schema": "PB_LOCAL_HIVE_CATALOG_BINDING_V1", "status": "ACTIVE",
        "catalog_id": ("CAT:DIFFERENT" if catalog_id is not None else catalog["catalog_id"]),
        "current_main_ref": manifest["canonical_main_ref"],
        "catalog_path": str(catalog_path),
    }
    binding_path = fixture.root / "binding.json"
    binding_path.write_text(json.dumps(binding), encoding="utf-8")
    observation_path = fixture.root / "current-source.json"
    obs = {
        "schema": "PB_CURRENT_SOURCE_STATE_BUNDLE_V1", "status": "PASS",
        "canonical_main_ref": source_main,
        "source_refs":{"canonical_main":source_main, "frontier_projection":"FRONTIER:FIXTURE",
                       "scheduler_projection":"SCHEDULER:FIXTURE","task_state":"TASK:FIXTURE",
                       "claim_state":"CLAIM:FIXTURE","lease_state":"LEASE:FIXTURE",
                       "authority_state":"AUTHORITY:FIXTURE"},
        "read_only": True, "authority_effect": "NONE",
        "snapshot": {"scope": {"subject_id": manifest["scope"]["subject_id"],
                               "privacy_classes": ["PROJECT_PRIVATE"]}},
    }
    obs["source_state_ref"] = stable_ref("PB_CURRENT_SOURCE_STATE_V1", obs["source_refs"])
    observation_path.write_text(json.dumps(obs), encoding="utf-8")
    before = hashlib.sha256(fixture.db.read_bytes()).hexdigest()
    try:
        out = run_local_hive_service_cycle(
            hive_id="H1", runtime_manifest_path=fixture.manifest,
            catalog_path=catalog_path, slots_path=fixture.slots,
            state_dir=fixture.state_dir, current_main_ref=manifest["canonical_main_ref"],
            catalog_binding_path=binding_path,
            currentness_observation_path=(None if missing_obs else observation_path),
            max_active_slots=1,
        )
        after = hashlib.sha256(fixture.db.read_bytes()).hexdigest()
        return out, after == before, fixture.state_dir.exists(), (
            json.loads(binding_path.read_text(encoding="utf-8")) == binding
        )
    finally:
        fixture.tearDown()


def test_native_hive_service_rejects_live_stale_bundle_before_planning_or_store_writes():
    out, unchanged, state_dir_exists, binding_preserved = _service_case(source_main="main@old")
    assert out["status"] == "FAIL_CLOSED"
    assert out["reason"] == "HIVE_BOUND_CURRENT_SOURCE_UNQUALIFIED"
    assert out["source_guard"]["reason"] == "HIVE_SOURCE_BUNDLE_MAIN_STALE"
    assert out["provider_calls_performed"] is False
    assert out["capsule_count"] == 0
    assert unchanged and binding_preserved and not state_dir_exists


def test_native_hive_service_current_bundle_preserves_existing_planning():
    out, unchanged, state_dir_exists, binding_preserved = _service_case()
    assert out["status"] == "PASS"
    assert out["capsule_count"] == 1
    assert out["provider_calls_performed"] is False
    assert unchanged and state_dir_exists and binding_preserved


def test_native_hive_bound_service_requires_source_observation():
    out, unchanged, state_dir_exists, binding_preserved = _service_case(missing_obs=True)
    assert out["status"] == "FAIL_CLOSED"
    assert out["reason"] == "HIVE_BOUND_CURRENT_SOURCE_OBSERVATION_REQUIRED"
    assert unchanged and not state_dir_exists and binding_preserved


def test_native_hive_mismatched_catalog_cannot_rebind_before_currentness():
    out, unchanged, state_dir_exists, binding_preserved = _service_case(catalog_id="CAT:NEW")
    assert out["status"] == "FAIL_CLOSED"
    assert out["reason"] == "CATALOG_BINDING_RECONCILIATION_REQUIRED_BEFORE_WRITE"
    assert unchanged and not state_dir_exists and binding_preserved


def test_bound_ready_work_material_lineage_must_match_current_source():
    from Core.coordination.ready_work_source import materialize_ready_work_source

    m, c, b, o = _documents()
    o.update({
        "frontier_projection": {"schema": "PB_FRONTIER_PROJECTION_V1", "domains": []},
        "dependency_projection": {"schema": "PB_DEPENDENCY_PROJECTION_V1", "domains": []},
        "schedule_results": [], "task_records": [], "lease_records": [],
        "claim_state": {"schema": "HF_TASK_CLAIM_STATE_V1", "tasks": []},
        "authority_decisions": [],
        "source_refs": {
            "canonical_main": "main@current",
            "frontier_projection": "FRONTIER:CURRENT",
            "scheduler_projection": "SCHEDULER:CURRENT",
            "task_state": "TASK:CURRENT",
            "claim_state": "CLAIM:CURRENT",
            "lease_state": "LEASE:CURRENT",
            "authority_state": "AUTHORITY:CURRENT",
        },
    })
    r = materialize_ready_work_source(
        frontier_projection=o["frontier_projection"],
        dependency_projection=o["dependency_projection"],
        schedule_results=o["schedule_results"],
        task_records=o["task_records"],
        lease_records=o["lease_records"],
        task_claim_state=o["claim_state"],
        authority_decisions=o["authority_decisions"],
        source_refs=o["source_refs"],
    )
    assert r["status"] == "PASS"
    o["source_state_ref"] = stable_ref("PB_CURRENT_SOURCE_STATE_V1", o["source_refs"])
    c["source_manifest"] = [{
        "source_class": "CURRENT_SCHEDULER_FRONTIER_SOURCE",
        "source_id": "PROJECTION:OLD",
        "source_state_ref": "PB_READY_WORK_SOURCE_STATE_V1:OLD",
        "record_count": 0,
    }]
    stale = guard_hive_catalog_source(
        runtime_manifest=m, catalog=c, binding=b, source_observation=o)
    assert stale["status"] == "FAIL_CLOSED"
    assert stale["reason"] == "HIVE_READY_SOURCE_LINEAGE_STALE"
    c["source_manifest"][0]["source_state_ref"] = r["source_state_ref"]
    current = guard_hive_catalog_source(
        runtime_manifest=m, catalog=c, binding=b, source_observation=o)
    assert current["status"] == "PASS"
    assert current["scheduler_ready_source_reconciled"] is True
    assert current["execution_authorized"] is False


def test_current_ready_source_count_mismatch_refused():
    from Core.coordination.ready_work_source import materialize_ready_work_source

    m, c, b, o = _documents()
    o.update({
        "frontier_projection": {"schema": "PB_FRONTIER_PROJECTION_V1", "domains": []},
        "dependency_projection": {"schema": "PB_DEPENDENCY_PROJECTION_V1", "domains": []},
        "schedule_results": [], "task_records": [], "lease_records": [],
        "claim_state": {"schema": "HF_TASK_CLAIM_STATE_V1", "tasks": []},
        "authority_decisions": [],
        "source_refs": {k: k.upper() for k in (
            "canonical_main", "frontier_projection", "scheduler_projection",
            "task_state", "claim_state", "lease_state", "authority_state")},
    })
    ready = materialize_ready_work_source(
        frontier_projection=o["frontier_projection"],
        dependency_projection=o["dependency_projection"],
        schedule_results=o["schedule_results"],
        task_records=o["task_records"],
        lease_records=o["lease_records"],
        task_claim_state=o["claim_state"],
        authority_decisions=o["authority_decisions"],
        source_refs=o["source_refs"],
    )
    assert ready["status"] == "PASS"
    o["source_state_ref"] = stable_ref("PB_CURRENT_SOURCE_STATE_V1", o["source_refs"])
    c["source_manifest"] = [{
        "source_class": "CURRENT_SCHEDULER_FRONTIER_SOURCE",
        "source_id": ready["source_state_ref"],
        "source_state_ref": ready["source_state_ref"],
        "record_count": 3,
    }]
    result = guard_hive_catalog_source(
        runtime_manifest=m, catalog=c, binding=b, source_observation=o)
    assert result["reason"] == "HIVE_READY_SOURCE_RECORD_COUNT_DRIFT"
