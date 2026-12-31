"""Tests for S6 — hive_catalog_source_guard port (Core.coordination.hive_catalog_source_guard).

The prototype's own test file depends on the store-backed local_hive_service and is not
ported; these tests exercise the pure guard contract over the BROKER material-lineage
observation and the CURRENT_SOURCE_STATE_BUNDLE observation.
"""
import unittest

from Core.coordination.current_source_state_bundle import stable_ref
from Core.coordination.hive_catalog_source_guard import guard_hive_catalog_source

MAIN = "commit:abc123"
EPOCH = "PB_RUNTIME_EPOCH:epoch1"
CAT_ID = "PB_READY_CATALOG:c1"
SRC_REFS = {"frontier": "f1", "dependencies": "d1"}


def _inputs():
    runtime = {"schema": "PB_RUNTIME_EPOCH_MANIFEST_V1", "epoch_status": "CURRENT_RUNTIME_EPOCH",
               "canonical_main_ref": MAIN, "runtime_epoch_id": EPOCH,
               "scope": {"subject_id": "SUBJ:1"}}
    binding = {"schema": "PB_LOCAL_HIVE_CATALOG_BINDING_V1", "status": "ACTIVE",
               "current_main_ref": MAIN, "catalog_id": CAT_ID}
    catalog = {"schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
               "status": "ACTIVE_CURRENT_PROJECTION", "observed_main_ref": MAIN,
               "catalog_id": CAT_ID, "source_state_ref": "PB_CURRENT_SOURCE_STATE_V1:x"}
    broker_obs = {"schema": "PB_PORTFOLIO_CATALOG_CURRENTNESS_OBSERVATION_V1", "status": "PASS",
                  "catalog_id": CAT_ID, "catalog_source_main_ref": MAIN, "current_main_ref": MAIN,
                  "catalog_lineage_valid": True, "catalog_present_on_current_main": True,
                  "relevant_dependencies_current": True, "intervening_changes_noncolliding": True,
                  "observation_ref": "obs:1"}
    bundle_obs = {"schema": "PB_CURRENT_SOURCE_STATE_BUNDLE_V1", "status": "PASS",
                  "canonical_main_ref": MAIN, "read_only": True, "authority_effect": "NONE",
                  "snapshot": {"scope": {"subject_id": "SUBJ:1",
                                         "privacy_classes": ["PROJECT_PRIVATE"]}},
                  "source_refs": SRC_REFS,
                  "source_state_ref": stable_ref("PB_CURRENT_SOURCE_STATE_V1", dict(SRC_REFS))}
    return runtime, catalog, binding, broker_obs, bundle_obs


class HiveCatalogSourceGuardTests(unittest.TestCase):
    def test_broker_material_lineage_pass_is_coordination_only(self):
        runtime, catalog, binding, broker_obs, _ = _inputs()
        out = guard_hive_catalog_source(runtime_manifest=runtime, catalog=catalog,
                                        binding=binding, source_observation=broker_obs)
        self.assertEqual(out["status"], "PASS")
        self.assertEqual(out["source_observation_class"], "BROKER_MATERIAL_LINEAGE")
        self.assertTrue(out["current_source_qualified"])
        self.assertFalse(out["execution_authorized"])
        self.assertFalse(out["caller_authenticated"])
        self.assertEqual(out["authority_effect"], "NONE")

    def test_broker_observation_not_qualified_and_catalog_mismatch(self):
        runtime, catalog, binding, broker_obs, _ = _inputs()
        broker_obs["intervening_changes_noncolliding"] = False
        out = guard_hive_catalog_source(runtime_manifest=runtime, catalog=catalog,
                                        binding=binding, source_observation=broker_obs)
        self.assertEqual(out["reason"], "HIVE_BROKER_CURRENTNESS_NOT_QUALIFIED")
        _, catalog2, binding2, broker_obs2, _ = _inputs()
        catalog2["observed_main_ref"] = "commit:other"
        out2 = guard_hive_catalog_source(runtime_manifest=runtime, catalog=catalog2,
                                         binding=binding2, source_observation=broker_obs2)
        self.assertEqual(out2["reason"], "HIVE_CATALOG_SOURCE_MAIN_MISMATCH")
        _, c3, b3, o3, _ = _inputs()
        b3["status"] = "STALE"
        self.assertEqual(guard_hive_catalog_source(runtime_manifest=runtime, catalog=c3,
                                                   binding=b3, source_observation=o3)["reason"],
                         "HIVE_CATALOG_BINDING_NOT_ACTIVE")

    def test_current_source_bundle_pass_and_stale_or_forged_refusals(self):
        runtime, catalog, binding, _, bundle_obs = _inputs()
        out = guard_hive_catalog_source(runtime_manifest=runtime, catalog=catalog,
                                        binding=binding, source_observation=bundle_obs)
        self.assertEqual(out["status"], "PASS")
        self.assertEqual(out["source_observation_class"], "CURRENT_SOURCE_BUNDLE_BOUNDED_READ")
        self.assertTrue(out["bounded_read_only"])
        self.assertFalse(out["cross_source_atomic"])
        self.assertFalse(out["scheduler_ready_source_reconciled"])
        # stale separate bundle even though catalog main matches
        stale = dict(bundle_obs, canonical_main_ref="commit:old")
        self.assertEqual(guard_hive_catalog_source(runtime_manifest=runtime, catalog=catalog,
                                                   binding=binding, source_observation=stale)["reason"],
                         "HIVE_SOURCE_BUNDLE_MAIN_STALE")
        # forged declared ref → content-bound check refuses
        forged = dict(bundle_obs, source_state_ref="PB_CURRENT_SOURCE_STATE_V1:forged")
        self.assertEqual(guard_hive_catalog_source(runtime_manifest=runtime, catalog=catalog,
                                                   binding=binding, source_observation=forged)["reason"],
                         "HIVE_SOURCE_BUNDLE_REF_NOT_CONTENT_BOUND")
        # wrong subject scope
        runtime2 = dict(runtime, scope={"subject_id": "SUBJ:2"})
        self.assertEqual(guard_hive_catalog_source(runtime_manifest=runtime2, catalog=catalog,
                                                   binding=binding, source_observation=bundle_obs)["reason"],
                         "HIVE_SOURCE_BUNDLE_SUBJECT_MISMATCH")
        # unsupported observation schema
        bad = dict(bundle_obs, schema="UNKNOWN")
        self.assertEqual(guard_hive_catalog_source(runtime_manifest=runtime, catalog=catalog,
                                                   binding=binding, source_observation=bad)["reason"],
                         "HIVE_SOURCE_OBSERVATION_SCHEMA_UNSUPPORTED")


if __name__ == "__main__":
    unittest.main()
