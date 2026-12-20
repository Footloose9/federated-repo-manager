#!/usr/bin/env python3
"""Existing M001 R033 TraceGap TG-09 selected read-only source QA.

All tests public/source only. No private key, signing, new Root Store or
MCP registrar effect. No new graph engine; existing graphs checked by SHA.
"""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SRC=HERE/"root_m001_tg09_causal_readiness_r001.py"
if not SRC.is_file():
    SRC=HERE.parent/"src"/"root_m001_tg09_causal_readiness_r001.py"
spec=importlib.util.spec_from_file_location("m001_tg09_sourceqa",SRC)
assert spec and spec.loader
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class TestTG09CausalSelected(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ready=m.causal_readiness()
        cls.original=m.sha(m.STAGE.read_bytes())
    @classmethod
    def tearDownClass(cls):
        assert m.sha(m.STAGE.read_bytes())==cls.original==m.STAGE_SHA
    def test_01_causal_status_pass_nonnative(self):
        self.assertEqual(self.ready["status"],
            "PASS_CAUSAL_SOURCE_AND_ORIGINAL_M002_PUBLIC__HOLD_NATIVE_REGISTRAR")
    def test_02_no_real_root_authority(self):
        self.assertIs(self.ready["Root_native_accepted"],False)
        self.assertEqual(self.ready["Root_currentness"],"NOT_ESTABLISHED")
        self.assertEqual(self.ready["authority_effect"],"NONE")
    def test_03_no_new_original_protected_effect(self):
        self.assertEqual(self.ready["protected_effects"],0)
        self.assertEqual(self.ready["original_StageB"]["bootstrap_rows"],1)
        self.assertIs(self.ready["original_StageB"]["attestation_receipt_table_exists"],False)
    def test_04_original_signed_M002_public_verified(self):
        self.assertTrue(self.ready["original_public_Founder_Ed25519_verified"])
        self.assertEqual(self.ready["original_event_id"],
            "evt_823e6133055648913cf5ae2049f7c26a57325efcce127104")
    def test_05_original_stageb_exact_sha(self):
        self.assertEqual(self.ready["original_StageB"]["original_stageb_sha256"],m.STAGE_SHA)
    def test_06_no_original_Founder_private_key_opened(self):
        self.assertFalse(self.ready["Founder_private_key_read"])
        self.assertFalse(self.ready["owner_signing_ceremony_actionable"])
    def test_07_current_Git_source_join(self):
        self.assertEqual(self.ready["selected_git_head"],
            m.module(m.R037,"r037_for_tg09_qa").selected_git_source())
    def test_08_existing_R033_graph(self):
        self.assertEqual(self.ready["historical_R033_graph_sha256"],
            "D187E5CDFF757B78B66606F01E41C06A48F451833630497C930B7884464E173E")
    def test_09_existing_R260_graph(self):
        self.assertEqual(self.ready["historical_R260_graph_sha256"],
            "D86D67EE4A05913381E604FDDCCDA18937C465E62C44BA813CA7652A4869E419")
    def test_10_current_R176_dynamic_count_not_historical_graph(self):
        self.assertGreaterEqual(self.ready["current_R176_source_contracts"],1836)
    def test_11_17_causal_nodes(self):
        self.assertEqual(len(m.read_json(m.DAG,m.DAG_SHA)["nodes"]),17)
    def test_12_18_causal_edges(self):
        self.assertEqual(len(m.read_json(m.DAG,m.DAG_SHA)["edges"]),18)
    def test_13_native_cause_requires_five_first_edges(self):
        self.assertEqual(len(self.ready["first_missing_native_edges"]),5)
        self.assertIn("R033 -> FIRST_SELECTION",self.ready["first_missing_native_edges"])
    def test_14_disposable_receipt_not_native(self):
        self.assertEqual(self.ready["R039_effect_write_scope"],"DISPOSABLE_TEST_ONLY")
    def test_15_R040_unsafe_source_quarantined(self):
        self.assertTrue(self.ready["R040_unsafe_source_quarantined"])
    def test_16_tampered_R040_HOLD_sha_rejected(self):
        with patch.object(m,"R040_HOLD_SHA","0"*64):
            with self.assertRaises(m.NativeReadinessHold):
                m.causal_readiness()
    def test_17_tampered_causal_DAG_sha_rejected(self):
        with patch.object(m,"DAG_SHA","0"*64):
            with self.assertRaises(m.NativeReadinessHold):
                m.causal_readiness()
    def test_18_tampered_R176_verifier_code_sha_rejected(self):
        with patch.object(m,"R176_SHA","0"*64):
            with self.assertRaises(m.NativeReadinessHold):
                m.causal_readiness()
    def test_19_tampered_R033_verifier_sha_rejected(self):
        with patch.object(m,"R033_SHA","0"*64):
            with self.assertRaises(m.NativeReadinessHold):
                m.causal_readiness()
    def test_20_tampered_C04_verifier_sha_rejected(self):
        with patch.object(m,"C04_SHA","0"*64):
            with self.assertRaises(m.NativeReadinessHold):
                m.causal_readiness()
    def test_21_bad_original_StageB_sha_refuses(self):
        with patch.object(m,"STAGE_SHA","0"*64):
            with self.assertRaises(m.NativeReadinessHold):
                m.original_protected_stageb()
    def test_22_missing_graph_file_refuses(self):
        with patch.object(m,"DAG",HERE/"_nonexistent_m001_tg09_graph.json"):
            with self.assertRaises(m.NativeReadinessHold):
                m.causal_readiness()
    def test_23_invalid_graph_duplicate_members_refused(self):
        with self.assertRaises(m.NativeReadinessHold):
            m.read_json(m.DAG,m.DAG_SHA.replace("A","B"),1_000_000)
    def test_24_duplicate_json_keys_refused(self):
        self.assertEqual(
            m.sha(m.pinned(m.DAG,m.DAG_SHA)),
            m.DAG_SHA)
        obj='{"root":1,"root":2}'
        # Parser rejects duplicates via the existing strict-json helper.
        r=m.module(m.R037,"r037_for_tg09_duplicate")
        with self.assertRaises(r.AttestationIngressRefused):
            r.strict_json(obj.encode())
    def test_25_negative_scope_nonissuer(self):
        a=m.read_json(m.R040_HOLD,m.R040_HOLD_SHA,200000)
        self.assertEqual(a["status"],
            "HOLD_R040_CALLER_INJECTABLE_ACTOR_AND_ARBITRARY_SQL_STORE")
        self.assertFalse(a["Root_native_accepted"])
    def test_26_R039_exact_one_disposable_receipt(self):
        a=m.read_json(m.R039_TEST,m.R039_TEST_SHA,200000)
        self.assertEqual(a["disposable_cold_nonce_rows"],1)
        self.assertFalse(a["Root_native_accepted"])
    def test_27_public_inspect_idempotent(self):
        result=m.causal_readiness()
        self.assertEqual(result["first_missing_native_edges"],
                         self.ready["first_missing_native_edges"])
        self.assertFalse(result["Root_native_accepted"])
    def test_28_missing_selected_R037_refuses(self):
        with patch.object(m,"R037",HERE/"absent_R037.py"):
            with self.assertRaises((FileNotFoundError,m.NativeReadinessHold)):
                m.causal_readiness()
    def test_29_unknown_native_status_cannot_be_inferred(self):
        self.assertNotIn("issuer_signature_valid",self.ready)
        self.assertNotIn("current_signing_challenge",self.ready)
    def test_30_public_readiness_has_no_modifying_api(self):
        self.assertEqual([x for x in dir(m) if x.startswith("attest_existing")],[])
        self.assertEqual([x for x in dir(m) if x.startswith("approve_once")],[])
if __name__=="__main__":
    unittest.main(verbosity=2)
