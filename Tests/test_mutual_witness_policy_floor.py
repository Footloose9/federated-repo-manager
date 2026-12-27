"""Compiled-in verifier floor cannot be lowered by a root-signed registry."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from Core.mutual_witness import crypto, policy_floor, registry
from Core.mutual_witness.errors import RegistryInvalid

P256_PUB = ("04fdf1c6483631cc3a14a9cf4cf48bf6771f9e0ced342104d5aaff0de45ef1fe"
            "dfece537a158a9cc3c36dd2420b6847812f7ad45ef9c751d21613fe172510879c2")


def _anchor(roots):
    return registry.RootAnchor(tuple(r.pub_raw for r in roots), 2)


class PolicyFloorTests(unittest.TestCase):
    def _raw(self, policy):
        roots = [crypto.Signer.generate() for _ in range(3)]
        signer = crypto.Signer.generate()
        entry = dict(signer=signer, vertex="laptop", fault_domain="d-laptop",
                     root_type="software", evidence_digest=None,
                     valid_seq_from=1, valid_seq_to=None)
        return roots, registry.build_threshold_registry(
            roots, 2, 1, policy, [entry])

    def test_compiled_floor_accepts_canonical_strength_policy(self):
        roots = [crypto.Signer.generate() for _ in range(3)]
        signers = [crypto.Signer.generate() for _ in range(3)]
        entries = []
        for s, dom in zip(signers, ("d-a", "d-b", "d-c")):
            entries.append(dict(
                signer=s, vertex="w-" + dom, fault_domain=dom,
                root_type="hardware", evidence_digest="a" * 64,
                valid_seq_from=1, valid_seq_to=None,
                hw_pub=P256_PUB, hw_alg="p256-sha256", hw_enforced_from_seq=1))
        raw = registry.build_threshold_registry(
            roots, 2, 1,
            {"threshold": 3, "min_hardware_domains": 3,
             "require_hw_endorsement": True}, entries)
        reg = policy_floor.parse_registry(raw, root_anchor=_anchor(roots))
        self.assertTrue(reg.policy.require_hw_endorsement)
        self.assertEqual(reg.epoch, 1)

    def test_epoch_zero_registry_rejected(self):
        roots, raw = self._raw({"threshold": 3, "min_hardware_domains": 3,
                                "require_hw_endorsement": True})
        raw["epoch"] = 0
        # Re-sign so only the floor can reject it.
        raw["root_sigs"] = sorted(
            [{"key_id": s.key_id,
              "sig": s.sign_object("registry",
                                   {k: v for k, v in raw.items()
                                    if k != "root_sigs"})}
             for s in roots[:2]], key=lambda x: x["key_id"])
        with self.assertRaisesRegex(RegistryInvalid, "registry_epoch_below_floor"):
            policy_floor.parse_registry(raw, root_anchor=_anchor(roots))

    def test_signed_policy_below_compiled_floor_rejected(self):
        roots, raw = self._raw({"threshold": 3, "min_hardware_domains": 1,
                                "require_hw_endorsement": True})
        with self.assertRaisesRegex(RegistryInvalid, "policy_ratchet_min_hardware_domains"):
            policy_floor.parse_registry(raw, root_anchor=_anchor(roots))

    def test_signed_disable_of_hw_endorsement_rejected(self):
        roots, raw = self._raw({"threshold": 3, "min_hardware_domains": 3,
                                "require_hw_endorsement": False})
        with self.assertRaisesRegex(RegistryInvalid, "policy_ratchet_require_hw_endorsement"):
            policy_floor.parse_registry(raw, root_anchor=_anchor(roots))

    def test_caller_cannot_lower_compiled_floor(self):
        roots, raw = self._raw({"threshold": 3, "min_hardware_domains": 3,
                                "require_hw_endorsement": True})
        with self.assertRaisesRegex(RegistryInvalid, "policy_ratchet_floor_lowered"):
            policy_floor.parse_registry(raw, root_anchor=_anchor(roots),
                                        require_hw_endorsement=False)


if __name__ == "__main__":
    unittest.main()
