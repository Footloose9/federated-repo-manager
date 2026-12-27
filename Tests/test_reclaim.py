"""Tests for grant-gated reclamation and its deletion record."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core.archaeology.ledger import Ledger
from Core.recomposition import reclaim


class TestReclaim(unittest.TestCase):
    def setUp(self):
        self._witness = mock.patch("Core.effect_guard.require_witness",
                                   return_value={"ok": True, "tier": "tier_local"})
        self._witness.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.led = self.dir / "ledger.db"
        self.rec = self.dir / "record.jsonl"
        self.plan_path = self.dir / "plan.json"
        self.root_a = "T:/staging"
        self.root_b = "T:/custody"
        self.a = self.dir / "staging" / "dup.txt"
        self.b = self.dir / "custody" / "dup.txt"
        self.a.parent.mkdir(); self.b.parent.mkdir()
        self.a.write_text("same bytes")
        self.b.write_text("same bytes")
        led = Ledger(self.led)
        import hashlib
        h = hashlib.sha256(b"same bytes").hexdigest()
        led.record_occurrence(h, str(self.a), root=self.root_a, size=10)
        led.record_occurrence(h, str(self.b), root=self.root_b, size=10)
        led.add_event("census", "test")
        led._conn.close()

    def tearDown(self):
        self._witness.stop()
        self.tmp.cleanup()

    def test_plan_is_read_only_and_finds_duplicate(self):
        p = reclaim.plan(self.root_a, self.led, out=self.plan_path)
        self.assertEqual(p["eligible"], 1)
        self.assertEqual(p["candidates_in_plan"], 1)
        self.assertEqual(p["candidates"][0]["custody_roots"], [self.root_b])
        self.assertTrue(self.a.is_file())
        self.assertEqual(p["plan_sha256"], reclaim.load_plan(self.plan_path)[1])

    def test_execute_without_owner_grant_is_refused(self):
        reclaim.plan(self.root_a, self.led, out=self.plan_path)
        with self.assertRaises(PermissionError):
            reclaim.execute(self.plan_path, 999, record_path=self.rec, ledger_path=self.led)
        self.assertTrue(self.a.is_file())

    def test_execute_without_witness_quorum_is_refused(self):
        reclaim.plan(self.root_a, self.led, out=self.plan_path)
        grant = reclaim.record_owner_grant(self.plan_path, "owner approved", self.led)
        self._witness.stop()
        with mock.patch("Core.effect_guard.require_witness",
                        side_effect=PermissionError("witness denied")):
            with self.assertRaises(PermissionError):
                reclaim.execute(self.plan_path, grant["grant_decision_id"],
                                record_path=self.rec, ledger_path=self.led)
        self.assertTrue(self.a.is_file())
        self._witness.start()

    def test_execute_deletes_only_listed_and_records_it(self):
        reclaim.plan(self.root_a, self.led, out=self.plan_path)
        grant = reclaim.record_owner_grant(self.plan_path, "owner approved", self.led)
        res = reclaim.execute(self.plan_path, grant["grant_decision_id"],
                              record_path=self.rec, ledger_path=self.led)
        self.assertTrue(res["ok"]); self.assertEqual(res["deleted"], 1)
        self.assertFalse(self.a.exists()); self.assertTrue(self.b.is_file())
        row = json.loads(self.rec.read_text().strip())
        self.assertEqual(row["outcome"], "deleted")
        self.assertEqual(row["grant_decision_id"], grant["grant_decision_id"])
        self.assertEqual(row["lineage_point"], {"event_max_id": 1})
        self.assertEqual(reclaim.status(self.rec)["deleted"], 1)

    def test_changed_file_is_skipped_not_deleted(self):
        reclaim.plan(self.root_a, self.led, out=self.plan_path)
        grant = reclaim.record_owner_grant(self.plan_path, "", self.led)
        self.a.write_text("changed later")
        res = reclaim.execute(self.plan_path, grant["grant_decision_id"],
                              record_path=self.rec, ledger_path=self.led)
        self.assertEqual((res["deleted"], res["skipped_changed"]), (0, 1))
        self.assertTrue(self.a.is_file())

    def test_missing_live_custody_blocks_deletion(self):
        reclaim.plan(self.root_a, self.led, out=self.plan_path)
        grant = reclaim.record_owner_grant(self.plan_path, "", self.led)
        self.b.unlink()  # ledger still records custody, but bytes are gone
        res = reclaim.execute(self.plan_path, grant["grant_decision_id"],
                              record_path=self.rec, ledger_path=self.led)
        self.assertEqual((res["deleted"], res["skipped_changed"]), (0, 1))
        self.assertTrue(self.a.is_file())
        self.assertEqual(json.loads(self.rec.read_text().strip())["outcome"], "skipped_no_live_custody")

    def test_tampered_plan_is_refused(self):
        reclaim.plan(self.root_a, self.led, out=self.plan_path)
        data = json.loads(self.plan_path.read_text())
        data["candidates"][0]["path"] = str(self.b)
        self.plan_path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            reclaim.execute(self.plan_path, 1, record_path=self.rec, ledger_path=self.led)

    def test_grant_is_scoped_to_plan_fingerprint(self):
        reclaim.plan(self.root_a, self.led, out=self.plan_path)
        grant = reclaim.record_owner_grant(self.plan_path, "", self.led)
        other = self.dir / "plan2.json"
        p2 = reclaim.plan(self.root_a, self.led, out=other, max_items=0)
        self.assertNotEqual(p2["plan_sha256"], reclaim.load_plan(self.plan_path)[1])
        with self.assertRaises(PermissionError):
            reclaim.execute(other, grant["grant_decision_id"], record_path=self.rec, ledger_path=self.led)


if __name__ == "__main__":
    unittest.main()
