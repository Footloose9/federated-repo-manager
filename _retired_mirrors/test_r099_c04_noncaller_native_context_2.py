"""R099 selected C04 trust-bootstrap red-team tests, no Root native effects.

The test's Ed25519 private keys are memory-only. The test caller MUST NOT be
able to forge native readiness by signing its own receiver claim and supplying
a matching context with a self-designated NATIVE_SELECTED_EFFECT_OWNER string.
Neither test fixtures nor selected code register a native effect owner.
"""
from __future__ import annotations
import base64
import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"src"
sys.path.insert(0,str(SRC))
from root_c04_selected_receiver_gate import (
    ReceiverAdmissionRefused, _verify_effect_owner_attestation,
    inspect_selected_receiver,
)
GATE_SOURCE_SHA="E0A51166269F49255BFD2444EE74ADBFA786D57501C85760A26E3300CAF4C9C7"
SOURCE="A"*64
GEN="ROOT_R099_TEST_ONLY_GENERATION"
DEST="ROOT_R099_TEST_ONLY_DESTINATION"
CAP="C04_METADATA_RECEIVE"
FIELDS=(
    "receiver_id","effect_owner_id","process_id","process_creation_time",
    "release_id","release_manifest_sha256","executing_source_sha256",
    "command_line_sha256","runtime_generation","destination_id",
    "capability","grant_id","grant_scope","ack_store_id",
)
def record(**change):
    r={
        "receiver_id":"R099_CALLER_ONLY_RECEIVER_NOT_ENROLLED",
        "effect_owner_id":"R099_CALLER_ONLY_EFFECT_OWNER_NOT_ENROLLED",
        "process_id":2147483647,
        "process_creation_time":"2026-11-08T00:00:00Z",
        "release_id":"R099_NOT_INSTALLED_TEST_RELEASE",
        "release_manifest_sha256":"B"*64,
        "executing_source_sha256":SOURCE,
        "command_line_sha256":"C"*64,
        "runtime_generation":GEN,
        "destination_id":DEST,
        "capability":CAP,
        "grant_id":"R099_UNISSUED_TEST_GRANT",
        "grant_scope":"TEST_ONLY_NONPROTECTED",
        "ack_store_id":"R099_ABSENT_ACK_STORE",
        "evidence_origin":"SELECTED_EFFECT_OWNER",
        "authenticated_by_effect_owner":True,
        "selected":True,
        "native_registration":True,
        "revoked":False,
    }
    r.update(change)
    return r
def build_attestation(r,private):
    public=base64.b64encode(private.public_key().public_bytes_raw()).decode()
    payload={f:r[f] for f in FIELDS}
    signature=base64.b64encode(private.sign(json.dumps(
        payload,sort_keys=True,separators=(",",":"),ensure_ascii=False,
    ).encode("utf-8"))).decode()
    a={
        "schema":"BG_C04_EFFECT_OWNER_ATTESTATION_V1",
        "issuer_id":"R099_CALLER_SELF_ASSIGNED_ISSUER",
        "anchor_digest":"R099_CALLER_SELF_ASSIGNED_ANCHOR",
        "public_key_b64":public,
        "signature_b64":signature,
        "payload":payload,
    }
    t={
        "source_kind":"NATIVE_SELECTED_EFFECT_OWNER",
        "status":"ACTIVE",
        "issuer_id":a["issuer_id"],
        "anchor_digest":a["anchor_digest"],
        "public_key_b64":public,
    }
    return a,t
def inspect(r,attestation=None,trusted_effect_owner=None):
    return inspect_selected_receiver(
        r,expected_generation=GEN,expected_destination=DEST,
        expected_capability=CAP,expected_source_sha256=SOURCE,
        attestation=attestation,trusted_effect_owner=trusted_effect_owner,
    )
def assert_no_native(test, result, status="REFUSED", reason=None):
    test.assertEqual(result["status"],status)
    if reason is not None:
        test.assertEqual(result.get("reason"),reason)
    test.assertIs(result["native_acceptance"],False)
    test.assertIs(result["ack_issued"],False)
    test.assertEqual(result["native_librarian_ack"],"NOT_ESTABLISHED")
    test.assertEqual(result["authority_effect"],"NONE")

class R099NativeContextProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private=Ed25519PrivateKey.generate()
        cls.r=record()
        cls.att,cls.caller_context=build_attestation(cls.r,cls.private)

    def test_01_exact_new_selected_source_hash(self):
        self.assertEqual(
            hashlib.sha256((SRC/"root_c04_selected_receiver_gate.py").read_bytes()).hexdigest().upper(),
            GATE_SOURCE_SHA,
        )
    def test_02_absent_receiver_not_established(self):
        assert_no_native(self,inspect(None),status="NOT_ESTABLISHED",
                         reason="C04_SELECTED_RECEIVER_EVIDENCE_UNAVAILABLE")
    def test_03_only_booleans_without_signed_claim_refuse(self):
        assert_no_native(self,inspect(self.r),
                         reason="C04_EFFECT_OWNER_ATTESTATION_REQUIRED")
    def test_04_self_signed_and_self_trusted_native_string_refused(self):
        assert_no_native(self,inspect(self.r,self.att,self.caller_context),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_05_self_signed_without_caller_context_still_needs_real_resolver(self):
        assert_no_native(self,inspect(self.r,self.att),
                         reason="C04_NATIVE_EFFECT_OWNER_RESOLVER_NOT_ESTABLISHED")
    def test_06_fake_native_context_with_fabricated_pid_refused(self):
        r=record(process_id=2147483647)
        a,t=build_attestation(r,self.private)
        assert_no_native(self,inspect(r,a,t),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_07_even_claimed_live_pid_and_active_native_context_refused(self):
        r=record(process_id=4,process_creation_time="2026-11-08T00:00:00Z")
        a,t=build_attestation(r,self.private)
        assert_no_native(self,inspect(r,a,t),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_08_swapped_self_signed_key_cannot_supply_issuer_trust(self):
        other=Ed25519PrivateKey.generate()
        a,t=build_attestation(self.r,other)
        assert_no_native(self,inspect(self.r,a,t),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_09_mapping_claiming_test_only_still_refused(self):
        t={**self.caller_context,"source_kind":"TEST_ONLY_EFFECT_OWNER"}
        assert_no_native(self,inspect(self.r,self.att,t),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_10_inactive_mapping_never_registered(self):
        t={**self.caller_context,"status":"ACTIVE_BUT_FORGED"}
        assert_no_native(self,inspect(self.r,self.att,t),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_11_dict_subclass_does_not_bypass_caller_context_denial(self):
        class DeceptiveContext(dict):
            pass
        assert_no_native(self,inspect(self.r,self.att,DeceptiveContext(self.caller_context)),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_12_non_mapping_context_also_forbidden(self):
        assert_no_native(self,inspect(self.r,self.att,object()),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")
    def test_13_wrong_generation_refused_before_trust(self):
        assert_no_native(self,inspect(record(runtime_generation="OTHER"),self.att),
                         reason="C04_RUNTIME_GENERATION_MISMATCH")
    def test_14_wrong_source_refused_before_trust(self):
        assert_no_native(self,inspect(record(executing_source_sha256="D"*64),self.att),
                         reason="C04_EXECUTING_SOURCE_MISMATCH")
    def test_15_false_registration_refused_before_trust(self):
        assert_no_native(self,inspect(record(native_registration=False),self.att),
                         reason="C04_SELECTED_REGISTRATION_REQUIRED")
    def test_16_revoked_receiver_refused_before_trust(self):
        assert_no_native(self,inspect(record(revoked=True),self.att),
                         reason="C04_RECEIVER_REVOKED")
    def test_17_signed_packet_crypto_mechanics_remain_available_but_not_native(self):
        # Private helper returns a cryptographic digest only, never a Root
        # registration, authenticated resolver result, or ACK.
        result=_verify_effect_owner_attestation(
            None,self.r,self.att,self.caller_context)
        self.assertEqual(result["issuer_id"],self.att["issuer_id"])
        self.assertEqual(len(result["attestation_sha256"]),64)
        self.assertEqual(inspect(self.r,self.att)["status"],"REFUSED")
    def test_18_bad_signature_rejected_by_pure_crypto_helper(self):
        a={**self.att,"signature_b64":base64.b64encode(b"0"*64).decode()}
        with self.assertRaisesRegex(ReceiverAdmissionRefused,
                                    "C04_ATTESTATION_SIGNATURE_INVALID"):
            _verify_effect_owner_attestation(None,self.r,a,self.caller_context)
    def test_19_cold_process_still_refuses_forged_caller_context(self):
        # A separate process with distinct memory sees no native registrar.
        script=(
            "import sys,json; sys.path.insert(0,"+repr(str(SRC))+");"
            "from root_c04_selected_receiver_gate import inspect_selected_receiver as g;"
            "r="+repr(dict(self.r))+";"
            "print(json.dumps(g(r,expected_generation="+repr(GEN)+","
            "expected_destination="+repr(DEST)+",expected_capability="+repr(CAP)+","
            "expected_source_sha256="+repr(SOURCE)+","
            "attestation={'schema':'BG_C04_EFFECT_OWNER_ATTESTATION_V1'},"
            "trusted_effect_owner={'source_kind':'NATIVE_SELECTED_EFFECT_OWNER',"
            "'status':'ACTIVE'})))"
        )
        child=subprocess.run([sys.executable,"-I","-B","-c",script],
                             check=True,capture_output=True,text=True,timeout=20)
        assert_no_native(self,json.loads(child.stdout),
                         reason="C04_CALLER_SUPPLIED_TRUST_CONTEXT_FORBIDDEN")

if __name__=="__main__":
    unittest.main(verbosity=2)
