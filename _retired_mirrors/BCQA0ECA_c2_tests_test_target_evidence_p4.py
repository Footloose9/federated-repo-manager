"""Target P4 integrated evidence, causal/HUD and shadow adversarial tests."""
from __future__ import annotations
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
import target_evidence_import as m
from target_evidence_view import EvidenceView
from target_source_bound_planner import VerifiedHistoricalCustody
from greenfield_root import DisposableStore,GreenfieldRoot,TargetError,TestIssuer

OBS=json.loads((ROOT/"data/native/R003_P3_NATIVE_READ_ONLY_OBSERVATION.json").read_text(encoding="utf-8"))

class EvidenceIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="p4-evidence-test-")
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)
        self.db=self.home/"TARGET_DISPOSABLE_P4_TEST.sqlite"
        m.freeze_sources(self.home)
        self.store=DisposableStore(self.db)
        self.view=EvidenceView(self.store,self.home)

    def imp(self):
        return m.migrate(self.home,self.db)

    def test_01_bundle_is_pinned_and_self_contained(self):
        manifest=m.verify_bundle_manifest()
        self.assertEqual(len(manifest["sources"]),6)
        self.assertTrue(all((m.ROOT/f["relative_path"]).is_file() for f in manifest["sources"]))
        self.assertEqual(len(m.list_records(m.verify_frozen(self.home))),85)

    def test_02_import_exact_and_no_work_or_grants(self):
        proof=self.imp()
        self.assertEqual((proof["sources"],proof["records"],proof["claims"],proof["quarantine"]),(6,85,182,0))
        self.assertEqual((proof["work_items_created"],proof["authorizations_created"]),(0,0))
        self.assertEqual(self.store.snapshot()["pending"],[])
        self.assertEqual(self.store.snapshot()["completed"],[])

    def test_03_import_idempotent_with_one_event(self):
        self.imp()
        first=self.store.verify_chain()["events"]
        proof=self.imp()
        self.assertEqual(proof["status"],"IDEMPOTENT_NO_NEW_IMPORT")
        self.assertEqual(self.store.verify_chain()["events"],first)

    def test_04_historical_component_projection_exact(self):
        self.imp()
        rows=self.view.components()
        self.assertEqual(len(rows),26)
        self.assertIn("ROOT-M001",{r["component_id"] for r in rows})
        self.assertTrue(all(not r["selected_live"] for r in rows))
        self.assertTrue(all(r["authority_effect"]=="NONE" for r in rows))

    def test_05_tasks_are_historical_never_native_ready(self):
        self.imp()
        rows=self.view.historical_tasks()
        self.assertEqual(len(rows),13)
        self.assertTrue(all(not r["native_ready_work_selected"] and not r["target_runnable_work_created"] for r in rows))
        self.assertTrue(all(r["historical_status"]==r["retrospective_status"] for r in rows))

    def test_06_historical_dependencies_not_mechanically_verified(self):
        self.imp()
        graph=self.view.cause_graph()
        self.assertEqual(graph["component_count"],26)
        self.assertGreaterEqual(graph["historical_dependency_declarations"],1)
        self.assertEqual(graph["mechanically_verified_effect_edges"],0)
        self.assertTrue(all(not r["mechanically_verified"] for r in graph["edges"]))
        self.assertEqual(graph["authority_effect"],"NONE")

    def test_07_trace_gap_preserves_unknown_and_human_gate(self):
        self.imp()
        g=self.view.trace_gap()
        self.assertEqual(g["status"],"HISTORICAL_GAPS_UNRESOLVED")
        codes={x["code"] for x in g["items"]}
        self.assertIn("HISTORICAL_CENSUS_BOUNDED",codes)
        self.assertIn("ROOT_AUTHORITY_NOT_ESTABLISHED",codes)
        self.assertIn("UNQUALIFIED_HISTORICAL_CAUSAL_EDGES",codes)

    def test_08_cold_readonly_shadow_parity_is_not_behavioral_acceptance(self):
        self.imp()
        shadow=self.view.readonly_shadow(OBS)
        self.assertEqual(shadow["status"],"PASS_HISTORICAL_SEMANTIC_AND_STATUS_COMPARISON")
        self.assertFalse(shadow["behavioral_live_equivalence_established"])
        self.assertFalse(shadow["cryptographically_attested_live_authority"])
        self.assertIsNone(shadow["target_test_proposals_pending"])

    def test_09_forged_native_root_authority_creates_review_required(self):
        self.imp()
        obs=json.loads(json.dumps(OBS))
        obs["root"]["authority_granted"]=True
        report=self.view.readonly_shadow(obs)
        self.assertEqual(report["status"],"REVIEW_REQUIRED")
        self.assertIn("legacy_root_authority_not_established",report["mismatch_keys"])

    def test_10_stale_pb_main_creates_review_required(self):
        self.imp()
        obs=json.loads(json.dumps(OBS))
        obs["pb"]["canonical_main"]="main@FORGED"
        self.assertEqual(self.view.readonly_shadow(obs)["status"],"REVIEW_REQUIRED")

    def test_11_missing_live_observation_surface_is_refused(self):
        self.imp()
        obs=json.loads(json.dumps(OBS))
        obs["sources"].pop()
        with self.assertRaisesRegex(RuntimeError,"OBSERVATION_SOURCE_SET_INCOMPLETE"):
            self.view.readonly_shadow(obs)

    def test_12_spoofed_native_attestation_class_refused(self):
        self.imp()
        obs=json.loads(json.dumps(OBS))
        obs["classification"]="ROOT_NATIVE_ACCEPTED"
        with self.assertRaisesRegex(RuntimeError,"UNTRUSTED_OBSERVATION_CLASSIFICATION"):
            self.view.readonly_shadow(obs)

    def test_13_unknown_source_cannot_be_used_as_provenance(self):
        self.imp()
        with self.assertRaisesRegex(ValueError,"SOURCE_NOT_ALLOWLISTED"):
            self.view.source_ref("SECRET_OR_UNKNOWN")
        self.assertEqual(self.view.source_ref("R022")["sha256"],m.FILES["R022"][1])

    def test_14_source_manifest_pin_cannot_be_overridden_unnoticed(self):
        with patch.object(m,"BUNDLE_MANIFEST_SHA","0"*64):
            with self.assertRaisesRegex(RuntimeError,"BUNDLE_MANIFEST_PIN_MISMATCH"):
                m.verify_frozen(self.home)

    def test_15_changed_frozen_document_refused(self):
        self.imp()
        path=m.frozen_path(self.home,"R022")
        path.write_bytes(path.read_bytes()+b"\n")
        with self.assertRaisesRegex(RuntimeError,"FROZEN_PIN_MISMATCH:R022"):
            self.view.components()

    def test_16_changed_claim_row_refused(self):
        self.imp()
        mod=m.target_module()
        with mod.connection(self.db) as con:
            con.execute("UPDATE legacy_claims SET claim_json='\"NATIVE_ACCEPTED\"' "
                        "WHERE source_id='R022' AND predicate='R022_ORIGINAL_QUALIFICATION'")
        with self.assertRaisesRegex(RuntimeError,"IMPORTED_CLAIM_TAMPERED"):
            self.view.trace_gap()

    def test_17_conflicting_historical_assertion_stays_quarantined(self):
        self.imp()
        mod=m.target_module()
        with mod.connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            state=m._claim(con,self.store,source_id="R036_CROSSWALK",
              subject="COMPONENT:ROOT-M001",
              predicate="R022_ORIGINAL_QUALIFICATION",
              value="SYNTHETIC_FALSE_NATIVE_ADMISSION")
            con.commit()
        self.assertEqual(state,"QUARANTINED")
        self.assertEqual(m.verify_import(self.home,self.db)["quarantine"],1)
        self.assertEqual(self.view.trace_gap()["status"],"QUARANTINED_REVIEW_REQUIRED")
        self.assertEqual(self.view.readonly_shadow(OBS)["status"],"REVIEW_REQUIRED")
        self.assertEqual(self.store.snapshot()["pending"],[])

    def test_18_interrupted_migration_is_atomic(self):
        with self.assertRaisesRegex(RuntimeError,"INJECTED_INTERRUPTION_BEFORE_COMMIT"):
            m.migrate(self.home,self.db,interrupt_before_commit=True)
        self.assertEqual(self.store.verify_chain()["events"],0)
        self.assertEqual(self.imp()["records"],85)

    def test_19_foreign_db_path_rejected(self):
        self.imp()
        with self.assertRaisesRegex(RuntimeError,"DB_OUTSIDE_ISOLATED_WORKSPACE"):
            m.migrate(self.home,self.home/"subdir/TARGET_DISPOSABLE_NOT_ALLOWED.sqlite")

    def test_20_integrates_test_only_signed_intent_through_learning_ack(self):
        self.imp()
        issuer=TestIssuer()
        root=GreenfieldRoot(self.store,issuer=issuer)
        edge=self.view.cause_graph()["edges"][0]
        custody=VerifiedHistoricalCustody(self.store,self.home)
        ref=custody.record_ref("R022","component",edge["from_component"])
        evidence_proof=custody.issue_proof(
            [ref], generation=root.generation, domain="TEST_DOMAIN_A",
            privacy_class="TEST_ONLY", effect="SIMULATED_NO_EXTERNAL_EFFECT")
        task=root.propose(domain="TEST_DOMAIN_A",intent="Review exactly source-bound historical dependencies",
                          source_refs=[ref],cause_edges=[edge],evidence_proof=evidence_proof)["task_id"]
        root.authorize_simulated(task)
        result=root.execute_simulated(task)
        self.assertEqual(result["status"],"SIMULATED_COMPLETE")
        self.assertEqual(root.retrieve(task,"TEST_DOMAIN_A")["ack_digest"],result["ack_digest"])
        proof=m.verify_import(self.home,self.db)
        self.assertEqual(proof["work_items_created"],0)
        self.assertEqual(proof["authorizations_created"],0)
        self.assertEqual(proof["current_runtime_counts"]["work"],1)
        self.assertEqual(proof["current_runtime_counts"]["learning"],1)
        hud=self.view.hud(root,OBS)
        self.assertEqual(hud["historical_evidence"]["record_count"],85)
        self.assertEqual(hud["authority_effect"],"NONE")
        self.assertEqual(hud["non_authoritative_shadow"]["status"],
                         "PASS_HISTORICAL_SEMANTIC_AND_STATUS_COMPARISON")
        self.assertFalse(hud["non_authoritative_shadow"]["work_count_semantics_equivalent"])

    def test_21_cold_process_import_graph_readback(self):
        self.imp()
        code=("import sys,json;sys.path.insert(0,sys.argv[1]);"
              "from pathlib import Path;"
              "from greenfield_root import DisposableStore;"
              "from target_evidence_view import EvidenceView;"
              "from target_evidence_import import verify_import;"
              "home=Path(sys.argv[2]);db=Path(sys.argv[3]);"
              "v=EvidenceView(DisposableStore(db),home);"
              "print(json.dumps({'proof':verify_import(home,db)['records'],"
              "'components':len(v.components()),'deps':v.cause_graph()['historical_dependency_declarations'],"
              "'authority':v.trace_gap()['authority_effect']}))")
        r=subprocess.run([sys.executable,"-B","-c",code,str(ROOT/"src"),str(self.home),str(self.db)],
                         check=True,text=True,capture_output=True,timeout=12)
        data=json.loads(r.stdout)
        self.assertEqual(data["proof"],85)
        self.assertEqual(data["components"],26)
        self.assertEqual(data["authority"],"NONE")

    def test_22_projection_does_not_change_test_store_file(self):
        self.imp()
        before=m.digest(self.db.read_bytes())
        self.view.components()
        self.view.historical_tasks()
        self.view.cause_graph()
        self.view.trace_gap()
        self.view.readonly_shadow(OBS)
        after=m.digest(self.db.read_bytes())
        self.assertEqual(before,after)

    def test_23_wrong_evidence_home_cannot_read_another_store(self):
        other=Path(self.home)/"another"
        other.mkdir()
        with self.assertRaisesRegex(RuntimeError,"EVIDENCE_HOME_MUST_BE_SAME_DISPOSABLE_STORE_PARENT"):
            EvidenceView(self.store,other)

if __name__=="__main__":
    unittest.main(verbosity=2)
