# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/hive_catalog_source_guard.py
# Only import paths (if any) are changed to the FU coordination package (S6 assimilation).
"""Fail-closed current-source guard at an EXISTING Hive/worker-ingress boundary.

This is a read-only contract check. Source-bundle PASS is not native runtime
currentness, caller identity, an authenticated privacy grant or work authority.
"""
from __future__ import annotations

from collections.abc import Mapping

SCHEMA = "PB_HIVE_CATALOG_SOURCE_BINDING_GUARD_V1"
BUNDLE_SCHEMA = "PB_CURRENT_SOURCE_STATE_BUNDLE_V1"
BROKER_OBSERVATION_SCHEMA = "PB_PORTFOLIO_CATALOG_CURRENTNESS_OBSERVATION_V1"
CATALOG_SCHEMA = "PB_PORTFOLIO_READY_WORK_CATALOG_V1"
BINDING_SCHEMA = "PB_LOCAL_HIVE_CATALOG_BINDING_V1"


def _fail(reason: str) -> dict:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        "current_source_qualified": False,
        "execution_authorized": False,
        "caller_authenticated": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def guard_hive_catalog_source(*, runtime_manifest, catalog, binding, source_observation):
    """Reject stale separately bound source data even on exact catalog-main match.

    Older broker currentness observations retain their existing material-lineage
    validation contract. A PB_CURRENT_SOURCE_STATE_BUNDLE must match the selected
    runtime, not merely have PASS status and a valid SQLite snapshot.
    """
    if not all(isinstance(x, Mapping) for x in (
        runtime_manifest, catalog, binding, source_observation,
    )):
        return _fail("SOURCE_BINDING_INPUT_NOT_OBJECT")
    if runtime_manifest.get("schema") != "PB_RUNTIME_EPOCH_MANIFEST_V1":
        return _fail("SELECTED_RUNTIME_SCHEMA_INVALID")
    if runtime_manifest.get("epoch_status") != "CURRENT_RUNTIME_EPOCH":
        return _fail("SELECTED_RUNTIME_EPOCH_NOT_CURRENT")
    main = runtime_manifest.get("canonical_main_ref")
    epoch = runtime_manifest.get("runtime_epoch_id")
    if not isinstance(main, str) or not main or not isinstance(epoch, str) or not epoch:
        return _fail("SELECTED_RUNTIME_IDENTITY_INCOMPLETE")
    if binding.get("schema") != BINDING_SCHEMA or binding.get("status") != "ACTIVE":
        return _fail("HIVE_CATALOG_BINDING_NOT_ACTIVE")
    if binding.get("current_main_ref") != main:
        return _fail("HIVE_CATALOG_BINDING_MAIN_MISMATCH")
    if catalog.get("schema") != CATALOG_SCHEMA or catalog.get("status") != "ACTIVE_CURRENT_PROJECTION":
        return _fail("HIVE_CATALOG_NOT_CURRENT_PROJECTION")
    if catalog.get("observed_main_ref") != main:
        return _fail("HIVE_CATALOG_SOURCE_MAIN_MISMATCH")
    if catalog.get("catalog_id") != binding.get("catalog_id"):
        return _fail("HIVE_CATALOG_ID_MISMATCH")
    if not isinstance(catalog.get("source_state_ref"), str) or not catalog.get("source_state_ref"):
        return _fail("HIVE_CATALOG_SOURCE_STATE_REF_MISSING")
    if source_observation.get("status") != "PASS":
        return _fail("HIVE_SOURCE_OBSERVATION_NOT_PASS")
    schema = source_observation.get("schema")
    scheduler_ready_source_reconciled = False
    if schema == BUNDLE_SCHEMA:
        # This exact-source test is intentionally stricter than the portfolio
        # broker's exact-catalog-main shortcut; the latter does not establish
        # that an independent SQLite/current-source bundle is still current.
        if source_observation.get("canonical_main_ref") != main:
            return _fail("HIVE_SOURCE_BUNDLE_MAIN_STALE")
        if source_observation.get("read_only") is not True:
            return _fail("HIVE_SOURCE_BUNDLE_NOT_READ_ONLY")
        if source_observation.get("authority_effect") != "NONE":
            return _fail("HIVE_SOURCE_BUNDLE_AUTHORITY_EFFECT_INVALID")
        snapshot = source_observation.get("snapshot")
        if not isinstance(snapshot, Mapping):
            return _fail("HIVE_SOURCE_BUNDLE_SNAPSHOT_MISSING")
        snapshot_scope = snapshot.get("scope")
        selected_scope = runtime_manifest.get("scope")
        if not isinstance(snapshot_scope, Mapping) or not isinstance(selected_scope, Mapping):
            return _fail("HIVE_SOURCE_BUNDLE_SCOPE_UNAVAILABLE")
        if any(not isinstance(scope.get("subject_id"), str) or not scope["subject_id"].strip()
               for scope in (snapshot_scope, selected_scope)):
            return _fail("HIVE_SOURCE_BUNDLE_SUBJECT_UNAVAILABLE")
        if snapshot_scope.get("subject_id") != selected_scope.get("subject_id"):
            return _fail("HIVE_SOURCE_BUNDLE_SUBJECT_MISMATCH")
        privacy = snapshot_scope.get("privacy_classes")
        if (not isinstance(privacy, list) or not privacy
                or any(not isinstance(value, str) or value not in {
                    "PRIVATE_ROOT", "PROJECT_PRIVATE", "SHARED_EXPLICIT", "PUBLIC"
                } for value in privacy)
                or len(set(privacy)) != len(privacy)):
            return _fail("HIVE_SOURCE_BUNDLE_PRIVACY_SCOPE_UNQUALIFIED")
        if not isinstance(source_observation.get("source_state_ref"), str):
            return _fail("HIVE_SOURCE_BUNDLE_REF_INVALID")
        # A caller can otherwise forge the advertised bounded source-state
        # identity while retaining apparently valid projections. Bind the
        # declared ref to the exact native source-refs content digest.
        source_refs = source_observation.get("source_refs")
        if not isinstance(source_refs, Mapping):
            return _fail("HIVE_SOURCE_BUNDLE_SOURCE_REFS_INVALID")
        from .current_source_state_bundle import stable_ref
        expected_source_ref = stable_ref("PB_CURRENT_SOURCE_STATE_V1", dict(source_refs))
        if source_observation["source_state_ref"] != expected_source_ref:
            return _fail("HIVE_SOURCE_BUNDLE_REF_NOT_CONTENT_BOUND")
        # The catalog's scheduler-derived material producer is a separate
        # dependency. A matching main and source bundle alone do NOT make old
        # Ready Work records current. Reuse the real current source producer.
        source_manifest = catalog.get("source_manifest")
        scheduler_ready_source_reconciled = False
        if source_manifest is not None:
            if not isinstance(source_manifest, list):
                return _fail("HIVE_CATALOG_SOURCE_MANIFEST_INVALID")
            scheduler_sources = [
                row for row in source_manifest
                if isinstance(row, Mapping)
                and row.get("source_class") == "CURRENT_SCHEDULER_FRONTIER_SOURCE"
            ]
            if len(scheduler_sources) != 1:
                return _fail("HIVE_CURRENT_SCHEDULER_SOURCE_CARDINALITY_INVALID")
            required_bundle = (
                "frontier_projection", "dependency_projection", "schedule_results",
                "task_records", "lease_records", "claim_state",
                "authority_decisions", "source_refs",
            )
            if any(key not in source_observation for key in required_bundle):
                return _fail("HIVE_CURRENT_SCHEDULER_SOURCE_PROJECTION_UNAVAILABLE")
            from .ready_work_source import materialize_ready_work_source
            ready = materialize_ready_work_source(
                frontier_projection=source_observation["frontier_projection"],
                dependency_projection=source_observation["dependency_projection"],
                schedule_results=source_observation["schedule_results"],
                task_records=source_observation["task_records"],
                lease_records=source_observation["lease_records"],
                task_claim_state=source_observation["claim_state"],
                authority_decisions=source_observation["authority_decisions"],
                source_refs=source_observation["source_refs"],
            )
            if ready.get("status") != "PASS":
                return _fail("HIVE_CURRENT_SCHEDULER_SOURCE_MATERIALIZATION_FAILED")
            if scheduler_sources[0].get("source_state_ref") != ready.get("source_state_ref"):
                return _fail("HIVE_READY_SOURCE_LINEAGE_STALE")
            if scheduler_sources[0].get("record_count") != len(ready.get("work_records") or []):
                return _fail("HIVE_READY_SOURCE_RECORD_COUNT_DRIFT")
            scheduler_ready_source_reconciled = True
        observation_class = "CURRENT_SOURCE_BUNDLE_BOUNDED_READ"
        obs_ref = source_observation["source_state_ref"]
    elif schema == BROKER_OBSERVATION_SCHEMA:
        # Preserve the broker's distinct material-lineage observation contract.
        if (
            source_observation.get("catalog_id") != catalog.get("catalog_id")
            or source_observation.get("catalog_source_main_ref") != catalog.get("observed_main_ref")
            or source_observation.get("current_main_ref") != main
            or not all(source_observation.get(key) is True for key in (
                "catalog_lineage_valid", "catalog_present_on_current_main",
                "relevant_dependencies_current", "intervening_changes_noncolliding",
            ))
        ):
            return _fail("HIVE_BROKER_CURRENTNESS_NOT_QUALIFIED")
        observation_class = "BROKER_MATERIAL_LINEAGE"
        obs_ref = source_observation.get("observation_ref")
    else:
        return _fail("HIVE_SOURCE_OBSERVATION_SCHEMA_UNSUPPORTED")
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "current_source_qualified": True,
        "runtime_epoch_id": epoch,
        "current_main_ref": main,
        "catalog_id": catalog["catalog_id"],
        "catalog_source_state_ref": catalog["source_state_ref"],
        "source_observation_class": observation_class,
        "source_observation_ref": obs_ref,
        "scheduler_ready_source_reconciled": scheduler_ready_source_reconciled,
        "bounded_read_only": True,
        "cross_source_atomic": False,
        "material_catalog_generation_reconciled": False,
        "caller_authenticated": False,
        "execution_authorized": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
