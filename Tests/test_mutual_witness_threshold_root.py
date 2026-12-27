"""Threshold offline root and verifier policy ratchet tests."""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from Core.mutual_witness import crypto, registry
from Core.mutual_witness.errors import RegistryInvalid


class ThresholdFixture:
    def __init__(self, policy=None, epoch=7):
        self.roots = [crypto.Signer.generate() for _ in range(3)]
        self.anchor = registry.RootAnchor(tuple(r.pub_raw for r in self.roots), 2)
        self.entry_signer = crypto.Signer.generate()
        self.entry = dict(signer=self.entry_signer, vertex="laptop",
                          fault_domain="d-laptop", root_type="software",
                          evidence_digest=None, valid_seq_from=1, valid_seq_to=None)
        self.policy = policy or {"threshold": 1, "min_hardware_domains": 0,
                                 "require_hw_endorsement": False}
        self.epoch = epoch
        self.raw = registry.build_threshold_registry(
            self.roots[:2], 2, epoch, self.policy, [self.entry])


class ThresholdRootTests(unittest.TestCase):
    def test_two_of_three_root_keys_verify_and_expose_epoch(self):
        f = ThresholdFixture()
        reg = registry.parse_registry(f.raw, root_anchor=f.anchor, minimum_epoch=7)
        self.assertEqual(reg.epoch, 7)
        self.assertEqual(reg.unsigned["epoch"], 7)

    def test_one_root_signature_cannot_author_registry(self):
        f = ThresholdFixture()
        one = copy.deepcopy(f.raw)
        one["root_sigs"] = one["root_sigs"][:1]
        with self.assertRaisesRegex(RegistryInvalid, "root_threshold_not_met"):
            registry.parse_registry(one, root_anchor=f.anchor)

    def test_second_signature_from_unknown_key_rejected(self):
        f = ThresholdFixture()
        rogue = crypto.Signer.generate()
        bad = copy.deepcopy(f.raw)
        unsigned = {k: v for k, v in bad.items() if k != "root_sigs"}
        bad["root_sigs"] = [
            {"key_id": f.roots[0].key_id,
             "sig": f.roots[0].sign_object("registry", unsigned)},
            {"key_id": rogue.key_id, "sig": rogue.sign_object("registry", unsigned)},
        ]
        with self.assertRaisesRegex(RegistryInvalid, "root_sig_unknown_key"):
            registry.parse_registry(bad, root_anchor=f.anchor)

    def test_rotated_registry_cannot_use_same_threshold_under_anchor_change(self):
        f = ThresholdFixture()
        new_anchor = registry.RootAnchor(
            tuple(r.pub_raw for r in f.roots[1:]) + (crypto.Signer.generate().pub_raw,), 2)
        with self.assertRaisesRegex(RegistryInvalid, "root_sig_unknown_key"):
            registry.parse_registry(f.raw, root_anchor=new_anchor)

    def test_epoch_below_verifier_floor_rejected(self):
        f = ThresholdFixture(epoch=6)
        with self.assertRaisesRegex(RegistryInvalid, "registry_epoch_below_floor"):
            registry.parse_registry(f.raw, root_anchor=f.anchor, minimum_epoch=7)

    def test_root_cannot_disable_hardware_endorsement_floor(self):
        f = ThresholdFixture(policy={"threshold": 1, "min_hardware_domains": 0,
                                     "require_hw_endorsement": False})
        with self.assertRaisesRegex(RegistryInvalid, "policy_ratchet_require_hw_endorsement"):
            registry.parse_registry(f.raw, root_anchor=f.anchor,
                                    require_hw_endorsement=True)

    def test_root_cannot_drop_min_hardware_domains_floor(self):
        f = ThresholdFixture(policy={"threshold": 1, "min_hardware_domains": 0,
                                     "require_hw_endorsement": False})
        with self.assertRaisesRegex(RegistryInvalid, "policy_ratchet_min_hardware_domains"):
            registry.parse_registry(f.raw, root_anchor=f.anchor, minimum_hw_domains=1)

    def test_v1_single_root_still_parses_but_floor_applies(self):
        root = crypto.Signer.generate()
        signer = crypto.Signer.generate()
        entry = dict(signer=signer, vertex="laptop", fault_domain="d-laptop",
                     root_type="software", evidence_digest=None,
                     valid_seq_from=1, valid_seq_to=None)
        raw = registry.build_registry(root, {"threshold": 1,
                                             "min_hardware_domains": 0}, [entry])
        reg = registry.parse_registry(raw, root.pub_raw)
        self.assertEqual(reg.epoch, 0)
        with self.assertRaisesRegex(RegistryInvalid, "registry_epoch_below_floor"):
            registry.parse_registry(raw, root.pub_raw, minimum_epoch=1)


if __name__ == "__main__":
    unittest.main()
