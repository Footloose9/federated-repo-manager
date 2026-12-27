"""R256 adversarial hardening: state_externally_anchored requires owner-trusted signer."""

import unittest

from Core.recomposition.godmode import _anchor_verdict


def _current(**overrides):
    state = {
        "anchored": "CURRENT",
        "chain_ok": True,
        "records": 16,
        "signed_records": 16,
        "unsigned_records": 0,
        "signer": {"key_id": "k", "pinned": True, "trusted": True},
        "receipts_verified": 8,
        "receipts_invalid": [],
    }
    state.update(overrides)
    return state


class AnchorVerdictTests(unittest.TestCase):
    def test_trusted_signed_current_chain_passes(self):
        status, ev = _anchor_verdict(_current())
        self.assertEqual(status, "PASS")
        self.assertEqual(ev["signer"]["trusted"], True)
        self.assertEqual(ev["signed_records"], 16)

    def test_unsigned_chain_fails_even_when_current(self):
        status, ev = _anchor_verdict(_current(signed_records=0))
        self.assertEqual(status, "FAIL")
        self.assertEqual(ev["signed_records"], 0)

    def test_untrusted_signer_fails_even_when_current(self):
        status, ev = _anchor_verdict(
            _current(signer={"key_id": "k", "pinned": False, "trusted": False})
        )
        self.assertEqual(status, "FAIL")
        self.assertEqual(ev["signer"]["trusted"], False)

    def test_absent_keystore_self_verified_signer_fails(self):
        status, ev = _anchor_verdict(
            _current(signer={"key_id": "embedded", "pinned": False, "trusted": None})
        )
        self.assertEqual(status, "FAIL")
        self.assertIsNone(ev["signer"]["trusted"])

    def test_no_anchor_stays_unknown(self):
        status, _ = _anchor_verdict({"anchored": "NO_ANCHOR"})
        self.assertEqual(status, "UNKNOWN")

    def test_drifted_chain_fails_and_exposes_receipts(self):
        status, ev = _anchor_verdict(
            _current(anchored="DRIFTED", receipts_verified=7,
                     receipts_invalid=["M9_RECEIPT.json:tampered"])
        )
        self.assertEqual(status, "FAIL")
        self.assertEqual(ev["receipts_invalid"], ["M9_RECEIPT.json:tampered"])

    def test_broken_chain_fails(self):
        status, _ = _anchor_verdict(_current(chain_ok=False))
        self.assertEqual(status, "FAIL")


if __name__ == "__main__":
    unittest.main()
