"""Owner-presence grants: signature, expiry, tamper, and fail-soft round record."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
ENGINE = os.path.join(ROOT, "engine_state")
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

from Core.mutual_witness import crypto, registry  # noqa: E402
import owner_presence as op  # noqa: E402

NOW = 1798600000
VERIFIED = NOW - 600


class Fixture:
    def __init__(self):
        self.root = crypto.Signer.generate()
        self.laptop = crypto.Signer.generate()
        entries = [dict(signer=self.laptop, vertex="laptop", fault_domain="laptop-host",
                        root_type="software", evidence_digest=None,
                        valid_seq_from=1, valid_seq_to=None)]
        raw = registry.build_registry(self.root, {"threshold": 1, "min_hardware_domains": 0},
                                      entries)
        self.reg = registry.parse_registry(raw, self.root.pub_raw)


def make_hello_grant(signer, verified_epoch, now, ttl_s, strength=op.STRENGTH_HELLO):
    body = {
        "schema": op.GRANT_SCHEMA,
        "grant_id": "PRESENCE_TEST",
        "vertex": "laptop",
        "key_id": signer.key_id,
        "strength": strength,
        "method": "windows_hello",
        "verified_epoch": verified_epoch,
        "verified_utc": op.utc_str(verified_epoch),
        "issued_epoch": now,
        "issued_utc": op.utc_str(now),
        "ttl_s": ttl_s,
        "expires_epoch": verified_epoch + ttl_s,
        "hello_signed": False,
        "local_assertion": True,
        "hello": {"ok": True, "result": 0, "verified_epoch": verified_epoch,
                  "elapsed_ms": 1200},
        "evidence": None,
    }
    body["sig"] = signer.sign_object(op.GRANT_DOMAIN, body)
    return body


class OwnerPresenceTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.tmp = tempfile.mkdtemp()
        self.patch = mock.patch.object(op, "GRANT_DIR", self.tmp)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _write(self, grant, name="PRESENCE_TEST.json"):
        with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as fh:
            json.dump(grant, fh)

    def test_fresh_hello_grant_is_present_and_bound(self):
        grant = make_hello_grant(self.fx.laptop, VERIFIED, NOW, 3600)
        self._write(grant)
        rec = op.round_presence(reg=self.fx.reg, now=NOW, ttl_s=3600)
        self.assertTrue(rec["present"])
        self.assertTrue(rec["within_ttl"])
        self.assertEqual(rec["age_s"], 600)
        self.assertEqual(rec["strength"], op.STRENGTH_HELLO)
        self.assertEqual(rec["verified_utc"], op.utc_str(VERIFIED))
        self.assertEqual(rec["grant_digest"],
                         op.canonical.digest({k: v for k, v in grant.items() if k != "sig"}))
        self.assertFalse(rec["hello_signed"])
        self.assertTrue(rec["local_assertion"])
        self.assertIsNone(rec["reason"])

    def test_expired_grant_reports_age_not_presence(self):
        grant = make_hello_grant(self.fx.laptop, VERIFIED, NOW, 3600)
        self._write(grant)
        rec = op.round_presence(reg=self.fx.reg, now=VERIFIED + 3601, ttl_s=3600)
        self.assertFalse(rec["present"])
        self.assertFalse(rec["within_ttl"])
        self.assertEqual(rec["reason"], "GRANT_EXPIRED")
        self.assertEqual(rec["age_s"], 3601)
        self.assertEqual(rec["verified_utc"], op.utc_str(VERIFIED))

    def test_round_ttl_overrides_longer_grant_ttl(self):
        grant = make_hello_grant(self.fx.laptop, VERIFIED, NOW, 86400)
        self._write(grant)
        rec = op.round_presence(reg=self.fx.reg, now=VERIFIED + 4000, ttl_s=3600)
        self.assertFalse(rec["present"])
        self.assertEqual(rec["ttl_s"], 3600)

    def test_tampered_body_is_rejected(self):
        grant = make_hello_grant(self.fx.laptop, VERIFIED, NOW, 3600)
        bad = copy.deepcopy(grant)
        bad["verified_epoch"] = VERIFIED + 1
        self._write(bad)
        with self.assertRaises(RuntimeError) as cm:
            op.verify_grant(bad, reg=self.fx.reg, now=NOW)
        self.assertIn("PRESENCE_GRANT_SIG_INVALID", str(cm.exception))
        rec = op.round_presence(reg=self.fx.reg, now=NOW, ttl_s=3600)
        self.assertFalse(rec["present"])
        self.assertEqual(rec["reason"], "NO_VALID_GRANT")

    def test_foreign_key_grant_is_rejected(self):
        other = crypto.Signer.generate()
        grant = make_hello_grant(other, VERIFIED, NOW, 3600)
        self._write(grant)
        rec = op.round_presence(reg=self.fx.reg, now=NOW, ttl_s=3600)
        self.assertFalse(rec["present"])
        self.assertEqual(rec["reason"], "NO_VALID_GRANT")

    def test_future_verified_epoch_is_rejected(self):
        grant = make_hello_grant(self.fx.laptop, NOW + 3600, NOW, 3600)
        self._write(grant)
        rec = op.round_presence(reg=self.fx.reg, now=NOW, ttl_s=3600)
        self.assertFalse(rec["present"])
        self.assertEqual(rec["reason"], "NO_VALID_GRANT")

    def test_unknown_strength_is_rejected(self):
        grant = make_hello_grant(self.fx.laptop, VERIFIED, NOW, 3600,
                                 strength="claimed_by_assertion")
        self._write(grant)
        with self.assertRaises(RuntimeError) as cm:
            op.verify_grant(grant, reg=self.fx.reg, now=NOW)
        self.assertIn("PRESENCE_GRANT_STRENGTH", str(cm.exception))

    def test_corrupt_grant_does_not_break_round_record(self):
        with open(os.path.join(self.tmp, "PRESENCE_BAD.json"), "w") as fh:
            fh.write("{not json")
        rec = op.round_presence(reg=self.fx.reg, now=NOW, ttl_s=3600)
        self.assertFalse(rec["present"])
        self.assertEqual(rec["reason"], "NO_VALID_GRANT")

    def test_missing_grant_dir_is_absent(self):
        with mock.patch.object(op, "GRANT_DIR", os.path.join(self.tmp, "nope")):
            rec = op.round_presence(reg=self.fx.reg, now=NOW, ttl_s=3600)
        self.assertFalse(rec["present"])
        self.assertEqual(rec["reason"], "NO_VALID_GRANT")

    def test_newest_valid_grant_wins_over_older(self):
        older = make_hello_grant(self.fx.laptop, VERIFIED, NOW, 3600)
        newer = make_hello_grant(self.fx.laptop, VERIFIED + 300, NOW, 3600)
        self._write(older, "PRESENCE_A.json")
        self._write(newer, "PRESENCE_B.json")
        rec = op.round_presence(reg=self.fx.reg, now=NOW, ttl_s=3600)
        self.assertTrue(rec["present"])
        self.assertEqual(rec["age_s"], 300)

    def test_triple_evidence_tamper_is_refused(self):
        ev_path = os.path.join(ENGINE, "mutual_witness", "TRIPLE_ROUND_20261229T101907Z",
                               "round.json")
        if not os.path.exists(ev_path):
            self.skipTest("no triple-round evidence on disk")
        src = json.load(open(ev_path, encoding="utf-8"))
        bad = copy.deepcopy(src)
        bad["verdict"] = {"pass": False, "reasons": ["tampered"]}
        tmp_ev = os.path.join(self.tmp, "triple.json")
        with open(tmp_ev, "w", encoding="utf-8") as fh:
            json.dump(bad, fh)
        with self.assertRaises(RuntimeError) as cm:
            op.verify_triple_round(tmp_ev)
        self.assertIn("PRESENCE_TRIPLE_VERDICT", str(cm.exception))

    def test_triple_evidence_real_file_verifies(self):
        ev_path = os.path.join(ENGINE, "mutual_witness", "TRIPLE_ROUND_20261229T101907Z",
                               "round.json")
        if not os.path.exists(ev_path):
            self.skipTest("no triple-round evidence on disk")
        out = op.verify_triple_round(ev_path)
        self.assertEqual(out["round_id"], "TRIPLE_20261229T101907Z")
        self.assertTrue(out["hello_verified_epoch"] > 0)
        self.assertEqual(out["window_limit_ms"], 5000)
        self.assertLessEqual(out["window_abs_ms"], out["window_limit_ms"])


if __name__ == "__main__":
    unittest.main()
