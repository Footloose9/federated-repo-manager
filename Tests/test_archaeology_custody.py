"""Custody verification tests: the ledger hash never verifies itself."""
import hashlib
import tempfile
import unittest
from pathlib import Path

import _test_state  # noqa: F401  (isolates engine state base)

from Core.archaeology.ledger import Ledger
from Core.archaeology.retirement import consolidation_plan, verify_custody


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class TestCustodyVerification(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="arch_cust_")
        self.dir = Path(self._td.name)
        self.f_root = self.dir / "f"
        self.r_root = self.dir / "r"
        self.live = self.dir / "live"
        for d in (self.f_root, self.r_root, self.live):
            d.mkdir()
        self.ledger = Ledger(self.dir / "ledger.db")
        bodies = {"same.bin": b"same", "gone.bin": b"gone",
                  "changed.bin": b"orig", "liveonly.bin": b"live"}
        for name, body in bodies.items():
            (self.f_root / name).write_bytes(body)
            self.ledger.record_occurrence(
                _sha(body), str(self.f_root / name),
                root=self.f_root.as_posix(), ts=1.0)
        for name in ("same.bin", "gone.bin", "changed.bin"):
            (self.r_root / name).write_bytes(bodies[name])
            self.ledger.record_occurrence(
                _sha(bodies[name]), str(self.r_root / name),
                root=self.r_root.as_posix(), ts=1.0)
        (self.live / "liveonly.bin").write_bytes(bodies["liveonly.bin"])
        self.ledger.record_occurrence(
            _sha(b"live"), str(self.live / "liveonly.bin"),
            root=self.live.as_posix(), ts=1.0)
        # the custody copy vanishes and another one changes after recording
        (self.r_root / "gone.bin").unlink()
        (self.r_root / "changed.bin").write_bytes(b"modified later")

    def tearDown(self):
        self.ledger.close()
        self._td.cleanup()

    def _verify(self, **kw):
        return verify_custody(self.ledger, f_root=str(self.f_root),
                              custody_roots=[str(self.r_root)],
                              live_roots=[str(self.live)], **kw)

    def test_verdicts_follow_fresh_bytes_not_ledger_rows(self):
        rep = self._verify()
        self.assertEqual(rep["hashes_on_f"], 4)
        self.assertEqual(rep["candidates"], 4)
        self.assertEqual(rep["counts"], {"verified": 2, "custody_file_missing": 1,
                                         "custody_bytes_changed": 1, "unverifiable": 0})
        self.assertEqual(rep["samples"]["custody_file_missing"][0]["custody_path"],
                         str(self.r_root / "gone.bin"))
        self.assertFalse(rep["executable"])
        self.assertFalse(rep["deletion_performed"])
        self.assertEqual(rep["authority_effect"], "NONE")

    def test_consolidation_plan_recognises_windows_style_live_root(self):
        # ledger roots are stored with forward slashes; a caller passing a
        # Windows-style live root must still be recognised as a custody holder
        plan = consolidation_plan(self.ledger, f_root=str(self.f_root),
                                  custody_roots=[str(self.r_root)],
                                  live_roots=[str(self.live).replace("/", "\\")],
                                  reference_check_limit=0)
        self.assertEqual(plan["counts"]["preserve_required"], 0)
        self.assertEqual(plan["counts"]["redundant_with_custody"], 4)

    def test_workers_match_sequential_counts(self):
        seq = self._verify()
        par = self._verify(workers=4)
        self.assertEqual(seq["counts"], par["counts"])
        self.assertEqual(par["workers"], 4)
        self.assertEqual(par["checked"], seq["checked"])

    def test_limit_caps_checked_hashes(self):
        rep = self._verify(limit=2)
        self.assertEqual((rep["candidates"], rep["checked"]), (4, 2))

    def test_no_holder_rows_means_no_candidates(self):
        empty = self.dir / "empty"
        empty.mkdir()
        rep = verify_custody(self.ledger, f_root=str(self.f_root),
                             custody_roots=[str(empty)])
        self.assertEqual((rep["candidates"], rep["checked"]), (0, 0))
        self.assertEqual(sum(rep["counts"].values()), 0)

    def test_event_recorded_only_when_asked(self):
        subject = self.f_root.as_posix()
        before = len(self.ledger.events(subject=subject, kind="custody.verified",
                                        limit=1000))
        self._verify(record_event=False)
        self.assertEqual(len(self.ledger.events(subject=subject, kind="custody.verified",
                                                limit=1000)), before)
        rep = self._verify(record_event=True, ts=50.0)
        evs = self.ledger.events(subject=subject, kind="custody.verified", limit=1000)
        self.assertEqual(len(evs), before + 1)
        self.assertEqual(evs[-1]["detail"]["report_digest"], rep["report_digest"])
        self.assertEqual(evs[-1]["detail"]["counts"], rep["counts"])


if __name__ == "__main__":
    unittest.main()
