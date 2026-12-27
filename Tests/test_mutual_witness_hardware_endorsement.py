"""Hardware-endorsement tests for mutual-witness checkpoints and cosignatures.

The hardware key here is a software P-256 key standing in for the CNG/TPM key;
the wire format (SEC1 uncompressed pubkey, raw r||s signature) is identical.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

from Core.mutual_witness import canonical, checkpoint, crypto, registry
from Core.mutual_witness.errors import (
    QuorumNotMet, RegistryInvalid, SignatureInvalid,
)
from Core.mutual_witness.quorum import make_bundle, verify_quorum


class P256:
    def __init__(self):
        self.priv = ec.generate_private_key(ec.SECP256R1())
        nums = self.priv.public_key().public_numbers()
        self.pub_hex = "04" + f"{nums.x:064x}{nums.y:064x}"

    def sign_hw(self, domain, unsigned):
        sig = self.priv.sign(crypto.domain_input(domain, canonical.canonical_bytes(unsigned)),
                             ec.ECDSA(hashes.SHA256()))
        r, s = utils.decode_dss_signature(sig)
        return f"{r:064x}{s:064x}"


class Hybrid:
    """Ed25519 software signer with an attached P-256 hardware endorser."""

    def __init__(self, base, hw):
        self.base = base
        self.hw = hw

    @property
    def key_id(self):
        return self.base.key_id

    def sign_object(self, domain, obj):
        return self.base.sign_object(domain, obj)

    def sign_hw_object(self, domain, obj):
        return self.hw.sign_hw(domain, obj)


class Fixture:
    def __init__(self, hw_from=1, root_type="hardware", include_hw=True):
        self.root = crypto.Signer.generate()
        self.base = crypto.Signer.generate()
        self.hw = P256()
        self.signer = Hybrid(self.base, self.hw) if include_hw else self.base
        entry = dict(signer=self.base, vertex="laptop", fault_domain="d-laptop",
                     root_type=root_type, evidence_digest="a" * 64,
                     valid_seq_from=1, valid_seq_to=None)
        if include_hw:
            entry.update(hw_pub=self.hw.pub_hex, hw_alg="p256-sha256",
                         hw_enforced_from_seq=hw_from)
        raw = registry.build_registry(self.root, {"threshold": 1,
                                                   "min_hardware_domains": 0}, [entry])
        self.raw = raw
        self.reg = registry.parse_registry(raw, self.root.pub_raw)
        self.payload = {"kind": "hw-test"}
        self.challenge = "c" * 64

    def cp(self, seq=1):
        return checkpoint.make_checkpoint(self.signer, "laptop", seq, None, self.payload,
                                          self.challenge, "2026-12-25T00:00:00Z")

    def cs(self, seq=1, sig=None):
        return checkpoint.make_cosignature(sig or self.signer, "laptop", seq,
                                           self.cp(seq), self.challenge,
                                           "2026-12-25T00:00:00Z")


class HardwareEndorsementTests(unittest.TestCase):
    def test_registry_exposes_hardware_binding(self):
        fx = Fixture(hw_from=2)
        rec = fx.reg.witness_for("laptop", fx.raw["witnesses"][0]["key_id"], 2)
        self.assertEqual(rec.hw_pub, fx.hw.pub_hex)
        self.assertEqual(rec.hw_alg, "p256-sha256")
        self.assertEqual(rec.hw_enforced_from_seq, 2)
        self.assertFalse(rec.hw_required(1))
        self.assertTrue(rec.hw_required(2))

    def test_hardware_signed_checkpoint_and_cosignature_verify(self):
        fx = Fixture()
        cp = fx.cp()
        self.assertIn("hw_sig", cp)
        self.assertEqual(checkpoint.verify_checkpoint(fx.reg, cp, fx.payload).seq, 1)
        cs = fx.cs()
        self.assertIn("hw_sig", cs)
        self.assertEqual(checkpoint.verify_cosignature(fx.reg, cs, fx.challenge).seq, 1)

    def test_missing_hardware_signature_refused_when_enforced(self):
        fx = Fixture(hw_from=1, include_hw=False)
        # Build a registry carrying hw_pub but sign with the software-only signer.
        root = crypto.Signer.generate()
        base = crypto.Signer.generate()
        hw = P256()
        raw = registry.build_registry(root, {"threshold": 1, "min_hardware_domains": 0}, [dict(
            signer=base, vertex="laptop", fault_domain="d-laptop", root_type="hardware",
            evidence_digest="a" * 64, valid_seq_from=1, valid_seq_to=None,
            hw_pub=hw.pub_hex, hw_alg="p256-sha256", hw_enforced_from_seq=1)])
        reg = registry.parse_registry(raw, root.pub_raw)
        cp = checkpoint.make_checkpoint(base, "laptop", 1, None, {"kind": "hw-test"},
                                        "c" * 64, "2026-12-25T00:00:00Z")
        with self.assertRaises(SignatureInvalid):
            checkpoint.verify_checkpoint(reg, cp, {"kind": "hw-test"})

    def test_hardware_not_required_before_enforcement_seq(self):
        root = crypto.Signer.generate()
        base = crypto.Signer.generate()
        hw = P256()
        raw = registry.build_registry(root, {"threshold": 1, "min_hardware_domains": 0}, [dict(
            signer=base, vertex="laptop", fault_domain="d-laptop", root_type="hardware",
            evidence_digest="a" * 64, valid_seq_from=1, valid_seq_to=None,
            hw_pub=hw.pub_hex, hw_alg="p256-sha256", hw_enforced_from_seq=2)])
        reg = registry.parse_registry(raw, root.pub_raw)
        cp = checkpoint.make_checkpoint(base, "laptop", 1, None, {"kind": "hw-test"},
                                        "c" * 64, "2026-12-25T00:00:00Z")
        self.assertEqual(checkpoint.verify_checkpoint(reg, cp, {"kind": "hw-test"}).seq, 1)

    def test_tampered_hardware_signature_refused(self):
        fx = Fixture()
        cs = fx.cs()
        cs["hw_sig"] = ("0" if cs["hw_sig"][0] != "0" else "1") + cs["hw_sig"][1:]
        with self.assertRaises(SignatureInvalid):
            checkpoint.verify_cosignature(fx.reg, cs, fx.challenge)

    def test_hardware_signature_on_software_record_refused(self):
        fx = Fixture(include_hw=False)
        cs = checkpoint.make_cosignature(fx.base, "laptop", 1, fx.cp(), fx.challenge,
                                         "2026-12-25T00:00:00Z")
        cs["hw_sig"] = "00" * 64
        with self.assertRaises(Exception):
            checkpoint.verify_cosignature(fx.reg, cs, fx.challenge)

    def test_software_record_cannot_declare_hardware_key(self):
        root = crypto.Signer.generate()
        base = crypto.Signer.generate()
        raw = registry.build_registry(root, {"threshold": 1, "min_hardware_domains": 0}, [dict(
            signer=base, vertex="laptop", fault_domain="d-laptop", root_type="software",
            evidence_digest=None, valid_seq_from=1, valid_seq_to=None,
            hw_pub=P256().pub_hex, hw_alg="p256-sha256", hw_enforced_from_seq=1)])
        with self.assertRaises(RegistryInvalid):
            registry.parse_registry(raw, root.pub_raw)

    def test_bad_hardware_pubkey_refused(self):
        root = crypto.Signer.generate()
        base = crypto.Signer.generate()
        raw = registry.build_registry(root, {"threshold": 1, "min_hardware_domains": 0}, [dict(
            signer=base, vertex="laptop", fault_domain="d-laptop", root_type="hardware",
            evidence_digest="a" * 64, valid_seq_from=1, valid_seq_to=None,
            hw_pub="04" + "00" * 64, hw_alg="p256-sha256", hw_enforced_from_seq=1)])
        with self.assertRaises(RegistryInvalid):
            registry.parse_registry(raw, root.pub_raw)

    def test_hardware_policy_requires_hw_pub_on_hardware_root(self):
        root = crypto.Signer.generate()
        base = crypto.Signer.generate()
        raw = registry.build_registry(root, {
            "threshold": 1, "min_hardware_domains": 1,
            "require_hw_endorsement": True}, [dict(
            signer=base, vertex="laptop", fault_domain="d-laptop",
            root_type="hardware", evidence_digest="a" * 64,
            valid_seq_from=1, valid_seq_to=None)])
        with self.assertRaises(RegistryInvalid):
            registry.parse_registry(raw, root.pub_raw)

    def test_quorum_refuses_hardware_root_without_hw_endorsement(self):
        root = crypto.Signer.generate()
        base = crypto.Signer.generate()
        hw = P256()
        raw = registry.build_registry(root, {
            "threshold": 1, "min_hardware_domains": 1,
            "require_hw_endorsement": True}, [dict(
            signer=base, vertex="laptop", fault_domain="d-laptop",
            root_type="hardware", evidence_digest="a" * 64,
            valid_seq_from=1, valid_seq_to=None, hw_pub=hw.pub_hex,
            hw_alg="p256-sha256", hw_enforced_from_seq=2)])
        reg = registry.parse_registry(raw, root.pub_raw)
        cp = checkpoint.make_checkpoint(base, "laptop", 1, None,
                                        {"kind": "hw-test"}, "c" * 64,
                                        "2026-12-25T00:00:00Z")
        bundles = [make_bundle(cp, {"kind": "hw-test"}, [])]
        with self.assertRaises(QuorumNotMet):
            verify_quorum(reg, "c" * 64, bundles)

    def test_quorum_refuses_software_cosig_from_hw_root_when_required(self):
        root = crypto.Signer.generate()
        base_a = crypto.Signer.generate()
        hw_a = P256()
        base_b = crypto.Signer.generate()
        raw = registry.build_registry(root, {
            "threshold": 2, "min_hardware_domains": 1,
            "require_hw_endorsement": True}, [
            dict(signer=base_a, vertex="laptop-tpm", fault_domain="d-hw",
                 root_type="hardware", evidence_digest="a" * 64,
                 valid_seq_from=1, valid_seq_to=None,
                 hw_pub=hw_a.pub_hex, hw_alg="p256-sha256",
                 hw_enforced_from_seq=2),
            dict(signer=base_b, vertex="phone", fault_domain="d-soft",
                 root_type="software", evidence_digest=None,
                 valid_seq_from=1, valid_seq_to=None)])
        reg = registry.parse_registry(raw, root.pub_raw)
        payload = {"kind": "hw-test"}
        ch = "c" * 64
        cp_a = checkpoint.make_checkpoint(Hybrid(base_a, hw_a), "laptop-tpm", 1,
                                          None, payload, ch,
                                          "2026-12-25T00:00:00Z")
        cp_b = checkpoint.make_checkpoint(base_b, "phone", 1, None, payload, ch,
                                          "2026-12-25T00:00:00Z")
        cs_b = checkpoint.make_cosignature(base_b, "phone", 1, cp_a, ch,
                                           "2026-12-25T00:00:00Z")
        cs_a_soft = checkpoint.make_cosignature(base_a, "laptop-tpm", 1, cp_b, ch,
                                                "2026-12-25T00:00:00Z")
        bundles = [make_bundle(cp_a, payload, [cs_b]),
                   make_bundle(cp_b, payload, [cs_a_soft])]
        with self.assertRaisesRegex(
                QuorumNotMet, "cosig_hardware_endorsement_missing:laptop-tpm"):
            verify_quorum(reg, ch, bundles)


if __name__ == "__main__":
    unittest.main()
