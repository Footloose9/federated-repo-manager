#!/usr/bin/env python3
"""R037 selected-source mandatory M001 attestation runbook/guard regression QA.

No Founder private signer, PEM, passphrase, TPMS, Android, Root/PB protected
Store, selected C04 mutation, real nonce issuance, or real native effect.
"""
from __future__ import annotations
import hashlib, importlib.util, json, pathlib, sys, tempfile, unittest
from unittest.mock import patch
from cryptography.exceptions import InvalidSignature

HERE=pathlib.Path(__file__).resolve().parent
ROOT=HERE.parent
R037_SOURCE=HERE/"root_m001_attestation_registrar_bridge_r037.py"
if not R037_SOURCE.is_file():
    R037_SOURCE=ROOT/"src"/"root_m001_attestation_registrar_bridge_r037.py"
RUNBOOK=HERE/"ORIGINAL_M001_ATTEST_EXISTING_EVENT_SINGLE_APPROVAL.md"
if not RUNBOOK.is_file():
    RUNBOOK=ROOT/"docs"/"ORIGINAL_M001_ATTEST_EXISTING_EVENT_SINGLE_APPROVAL.md"
spec=importlib.util.spec_from_file_location("r037_guarded_source_qa",R037_SOURCE)
assert spec and spec.loader
r=importlib.util.module_from_spec(spec);sys.modules[spec.name]=r;spec.loader.exec_module(r)

class R037Preflight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ready=r.checked_public_chain()
    def test_01_actual_public_chain_ready_but_native_hold(self):
        self.assertEqual(self.ready["status"],"PASS_R037_STRICT_PUBLIC_CHAIN__HOLD_NATIVE_EFFECT_OWNER")
    def test_02_exact_original_M001_event_and_no_new_genesis(self):
        self.assertEqual(self.ready["existing_event_id"],"evt_823e6133055648913cf5ae2049f7c26a57325efcce127104")
        self.assertEqual(self.ready["existing_event_sha256"],
                         "751FCF5E91B2071EBDA3AFFA1528265A9F56EFCFCF2780C6CE8684EE8C7DE225")
    def test_03_actual_founder_public_signature_independently_valid(self):
        self.assertTrue(self.ready["historical_M002_public_Ed25519_signature_verified"])
        self.assertEqual(self.ready["Founder_public_key_sha256"],
                         "45C3F09D9C42E996411F8F03BDE1FD30A7829920F94870B0C71C840EAB060810")
    def test_04_source_chained_R033_and_C04(self):
        self.assertEqual(self.ready["selected_R033_verifier_sha256"],r.R033_SHA)
        self.assertEqual(self.ready["selected_C04_gate_sha256"],r.C04_SHA)
        self.assertEqual(r.sha(r.R033.read_bytes()),r.R033_SHA)
        self.assertEqual(r.sha(r.C04.read_bytes()),r.C04_SHA)
    def test_05_R036_test_only_QA_and_cold_read(self):
        self.assertEqual(self.ready["isolated_R036_strict_SQL_receipt_source_sha256"],r.R036_SHA)
        self.assertEqual(r.sha(r.R036_QA.read_bytes()),r.R036_QA_SHA)
        self.assertEqual(r.sha(r.R036_COLD.read_bytes()),r.R036_COLD_SHA)
        self.assertEqual(r.sha(r.R036_DB.read_bytes()),r.R036_DB_SHA)
    def test_06_R036_test_only_receipt_not_a_native_ack(self):
        self.assertFalse(self.ready["native_protected_receipt_issued"])
        self.assertFalse(self.ready["Root_native_accepted"])
        self.assertEqual(self.ready["authority_effect"],"NONE")
        self.assertEqual(self.ready["protected_effects"],0)
    def test_07_root_currentness_not_established(self):
        self.assertEqual(self.ready["Root_currentness"],"NOT_ESTABLISHED")
        self.assertFalse(self.ready["native_registrar_adopted"])
        self.assertFalse(self.ready["native_issuer_adopted"])
    def test_08_C04_selected_receiver_not_available(self):
        self.assertEqual(self.ready["native_C04_selected_owner_status"],"NOT_ESTABLISHED")
        self.assertEqual(self.ready["native_C04_selected_owner_reason"],
                         "C04_SELECTED_RECEIVER_EVIDENCE_UNAVAILABLE")
    def test_09_no_Founder_private_PEM_opened(self):
        self.assertIs(self.ready["existing_Founder_private_key_opened"],False)
        self.assertIs(self.ready["current_owner_one_action_available"],False)
        self.assertIs(self.ready["new_challenge_or_TTL_issued"],False)
    def test_10_git_preimage_or_exact_next_release_parent_only(self):
        self.assertEqual(r.selected_git_source(),self.ready["selected_git_head"])
    def test_11_recheck_is_repeatable_without_state_mutation(self):
        again=r.checked_public_chain()
        self.assertEqual(again,self.ready)
        self.assertFalse(again["native_issuer_adopted"])
    def test_12_existing_R033_signature_falsification_rejected(self):
        m=r.load_module("r037_test_real_R033_verified",r.R033,r.R033_SHA)
        signed=m.strict_json(m.ENVELOPE.read_bytes())
        signed["payload"]["existing_stage_b_event_id"]="evt_tampered"
        with self.assertRaises(m.R033Refused):
            m.original_founder_anchor(m.canonical(signed),require_real_envelope_sha=False)
    def test_13_negative_R035_cases_not_promoted(self):
        qa=r.strict_json(r.R036_QA.read_bytes())
        self.assertTrue(qa["R036_five_prior_R035_weak_cases_now_denied"])
        self.assertEqual(qa["R035_unsafe_source_policy_negatives_found"],5)
        self.assertFalse(qa["R036_selected_genuine_native_effect_owner_installed"])
    def test_14_no_caller_trust_fields_in_native_selected_api(self):
        import inspect
        params=inspect.signature(r.attest_existing_event_once).parameters
        self.assertEqual(list(params),["signed_envelope","untrusted_claims"])
        self.assertTrue(set(r.DISALLOWED_FIELDS)>={"trusted_effect_owner","founder_private_key","force_native"})
    def test_15_normal_direct_native_approval_fails_closed(self):
        with self.assertRaisesRegex(r.AttestationIngressRefused,"NATIVE_SELECTED_EFFECT_OWNER_NOT_ENROLLED"):
            r.attest_existing_event_once(b"\0"*64)
    def test_16_native_claims_in_call_rejected_pre_approval(self):
        with self.assertRaisesRegex(r.AttestationIngressRefused,"CALLER_TRUST_CONTEXT_FORBIDDEN"):
            r.attest_existing_event_once(b"\0"*64,trusted_effect_owner={"status":"ACTIVE"})
    def test_17_injected_native_boolean_from_caller_rejected(self):
        with self.assertRaisesRegex(r.AttestationIngressRefused,"CALLER_TRUST_CONTEXT_FORBIDDEN"):
            r.attest_existing_event_once(b"\0"*64,native_root_accepted=True)
    def test_18_empty_signed_bytes_refused(self):
        with self.assertRaisesRegex(r.AttestationIngressRefused,"SIGNED_ENVELOPE_BYTES_REQUIRED"):
            r.attest_existing_event_once(b"")
    def test_19_nonbytes_signed_request_refused(self):
        with self.assertRaisesRegex(r.AttestationIngressRefused,"SIGNED_ENVELOPE_BYTES_REQUIRED"):
            r.attest_existing_event_once("foo")
    def test_20_malicious_duplicate_json_rejected(self):
        with self.assertRaisesRegex(r.AttestationIngressRefused,"JSON_DUPLICATE_KEY"):
            r.strict_json(b'{"nonce":"foo","nonce":"bar"}')
    def test_21_nonfinite_json_rejected(self):
        with self.assertRaises(r.AttestationIngressRefused):
            r.strict_json(b'{"t":NaN}')
    def test_22_exact_unreviewed_source_generation_rejected(self):
        with patch.object(r,"SELECTED_PREIMAGE_HEAD","0"*40):
            with self.assertRaises(r.AttestationIngressRefused):
                r.selected_git_source()
    def test_23_selected_verifier_sha_mismatch_rejected(self):
        with patch.object(r,"R033_SHA","0"*64):
            with self.assertRaisesRegex(r.AttestationIngressRefused,"SOURCE_SHA_DRIFT"):
                r.checked_public_chain()
    def test_24_R036_final_QA_sha_mismatch_rejected(self):
        with patch.object(r,"R036_QA_SHA","0"*64):
            with self.assertRaisesRegex(r.AttestationIngressRefused,"SOURCE_SHA_DRIFT"):
                r.checked_public_chain()
    def test_25_R036_disposable_receipt_sha_mismatch_rejected(self):
        with patch.object(r,"R036_COLD_SHA","0"*64):
            with self.assertRaisesRegex(r.AttestationIngressRefused,"SOURCE_SHA_DRIFT"):
                r.checked_public_chain()
    def test_26_C04_gate_sha_mismatch_rejected(self):
        with patch.object(r,"C04_SHA","0"*64):
            with self.assertRaisesRegex(r.AttestationIngressRefused,"SOURCE_SHA_DRIFT"):
                r.checked_public_chain()
    def test_27_path_symlink_or_absent_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(r.AttestationIngressRefused,"SOURCE_ABSENT_OR_LINK"):
                r.pinned_file(pathlib.Path(t)/"absent.py","0"*64)
    def test_28_runbook_present_and_complete(self):
        content=RUNBOOK.read_text(encoding="utf-8")
        for term in ("Root-first fresh check","Native effect-owner decision",
                     "One LOCAL owner-presence action","Atomic selected native acceptance",
                     "Independent cold verification","Do not repeat historical M002",
                     "R035","R036","R037","900"):
            self.assertIn(term,content)
    def test_29_no_auto_background_service_or_new_key(self):
        source=R037_SOURCE.read_text(encoding="utf-8")
        self.assertNotIn("load_pem_private_key(",source)
        self.assertNotIn("Ed25519PrivateKey.generate(",source)
        self.assertNotIn("schtasks.exe",source)
        self.assertNotIn("subprocess.Popen(",source)
    def test_30_source_pin_survives_original_readiness_inspection(self):
        self.assertEqual(r.sha(r.R036.read_bytes()),r.R036_SHA)
        self.assertEqual(r.sha(r.R036_TEST.read_bytes()),r.R036_TEST_SHA)
        self.assertEqual(r.sha(r.R036_DB.read_bytes()),r.R036_DB_SHA)
if __name__=="__main__":unittest.main(verbosity=2)
