import hashlib
import json
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import owner_sign_existing_event_local as signer


class OwnerSignerTests(unittest.TestCase):
    def test_preflight_is_ready_without_opening_private_key(self):
        result = signer.preflight()
        self.assertEqual(result["status"], "READY_FOR_HUMAN_SIGNATURE")
        self.assertTrue(result["human_gate_required"])

    def test_wrong_public_key_is_refused(self):
        request = signer.load_request()
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(
            signer.serialization.Encoding.Raw, signer.serialization.PublicFormat.Raw
        )
        with self.assertRaisesRegex(signer.SignerRefused, "PUBLIC_HASH_MISMATCH"):
            signer.build_envelope(request, key, public)

    def test_canonical_payload_hash_is_stable(self):
        request = signer.load_request()
        self.assertEqual(hashlib.sha256(signer.canonical(request["payload"])).hexdigest(), request["payload_sha256"])

    def test_human_phrase_is_distinct_and_exact(self):
        self.assertEqual(signer.HUMAN_PHRASE, "I AUTHORIZE FINAL EXISTING-EVENT ED25519 SIGNATURE ONLY")


if __name__ == "__main__":
    unittest.main(verbosity=2)
