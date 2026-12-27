"""Custody graph tests: every custodian move is a fingerprint-backed edge in
the archaeology ledger, traceable by content hash, path, rule or generation,
idempotent on replay, and crash-safe via the pending queue."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _test_state  # noqa: F401  (isolates engine state base)

from Core import custodian as C
from Core.archaeology import custody as G
from Core.archaeology.ledger import Ledger


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class _Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="custody_graph_")
        self.root = Path(self._td.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.ledger_path = self.root / "archaeology_ledger.db"
        self._patches = [
            mock.patch.object(C, "STATE_DIR", self.state),
            mock.patch.object(C, "RECEIPTS", self.state / "receipts.jsonl"),
            mock.patch.object(C, "STATUS", self.state / "status.json"),
            mock.patch.dict(os.environ, {"CUSTODIAN_ALLOW_DESTRUCTIVE": "1",
                                        "GOD_MODE_STATE_DB": str(self.root / "god_mode_state.db")}),
            mock.patch("Core.effect_guard.require_witness", return_value={"ok": True}),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._td.cleanup()


class TestRecordAndTrace(_Base):
    def _record(self, sha="a" * 64, **kw):
        entries = [{"path": "sub/a.txt", "bytes": 5, "sha256": sha, "mtime_ns": 1},
                   {"path": "b.txt", "bytes": 3, "sha256": "b" * 64, "mtime_ns": 2}]
        args = dict(rule_id="r1", action="relocate", src="C:/old/tree",
                    dst="F:/archive/tree", quarantine_path="C:/state/quarantine/tree-1",
                    manifest_path="C:/state/manifests/m1.jsonl", manifest_sha256="m" * 64,
                    entries=entries, result="relocated", verified=True,
                    ledger_path=self.ledger_path, ts=1000.0)
        args.update(kw)
        return G.record_move(**args)

    def test_event_and_occurrences_recorded(self):
        info = self._record()
        self.assertEqual(info["kind"], "custody.relocated")
        self.assertEqual(info["rows"], 4)
        self.assertEqual(info["new_rows"], 4)
        self.assertEqual(info["generation"], f"custodian:r1:{'m' * 64}")
        led = Ledger(self.ledger_path, readonly=True)
        try:
            sha = "a" * 64
            out = G.trace(led, sha=sha)
            self.assertEqual(len(out["occurrences"]), 2, out)
            paths = {o["path"]: o for o in out["occurrences"]}
            src, dst = paths["C:/old/tree/sub/a.txt"], paths["F:/archive/tree/sub/a.txt"]
            self.assertEqual(src["volume"], "C:")
            self.assertEqual(dst["volume"], "F:")
            self.assertEqual(src["generation"], dst["generation"])
            self.assertEqual(src["first_event"], dst["first_event"])
            self.assertEqual(len(out["moves"]), 1)
            d = out["moves"][0]["detail"]
            self.assertEqual(d["quarantine_path"], "C:/state/quarantine/tree-1")
            self.assertEqual(d["manifest_sha256"], "m" * 64)
            self.assertTrue(d["content_verified"])
            # old path resolves to the same move
            by_path = G.trace(led, path="C:/old/tree/b.txt")
            self.assertEqual(len(by_path["occurrences"]), 1)
            self.assertEqual(len(by_path["moves"]), 1)
            by_rule = G.trace(led, rule_id="r1")
            self.assertEqual(len(by_rule["moves"]), 1)
        finally:
            led.close()

    def test_replay_is_idempotent(self):
        first = self._record()
        second = self._record(src="C:\\old\\tree")
        self.assertTrue(second.get("already_recorded"))
        self.assertEqual(second["event_id"], first["event_id"])
        self.assertEqual(second["rows"], 0)
        led = Ledger(self.ledger_path, readonly=True)
        try:
            self.assertEqual(len(G.custody_events(led)), 1)
            self.assertEqual(led.counts()["occurrences"], 4)
        finally:
            led.close()

    def test_pending_queue_flush(self):
        entries = [{"path": "x.txt", "bytes": 1, "sha256": "c" * 64}]
        payload = dict(rule_id="r2", action="archive", src="C:/src2", dst="F:/dst2",
                       quarantine_path="C:/q2", manifest_path="C:/m2.jsonl",
                       manifest_sha256="n" * 64, entries=entries,
                       result="archived", verified=True)
        pending = self.root / "custody_pending.jsonl"
        self.assertTrue(G.enqueue_pending(payload, path=pending))
        self.assertTrue(pending.exists())
        res = G.flush_pending(ledger_path=self.ledger_path, pending_path=pending)
        self.assertEqual(res["flushed"], 1, res)
        self.assertEqual(res["remaining"], 0)
        self.assertFalse(pending.exists())
        led = Ledger(self.ledger_path, readonly=True)
        try:
            out = G.trace(led, sha="c" * 64)
            self.assertEqual(len(out["moves"]), 1)
            self.assertEqual(out["moves"][0]["kind"], "custody.archived")
        finally:
            led.close()


class TestCustodianIntegration(_Base):
    def test_archive_records_graph_and_trace_resolves_content(self):
        src = self.root / "cold"
        dst = self.root / "store" / "cold"
        _write(src / "a.txt", "alpha")
        _write(src / "sub" / "b.txt", "bravo")
        policy = {"reserve_gb": 0, "rules": [{
            "id": "archive-cold", "action": "archive", "path": str(src),
            "to": str(dst), "why": "test archive"}]}
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "archived", rec)
        self.assertIn("custody_graph", rec, rec)
        self.assertNotIn("error", rec["custody_graph"], rec["custody_graph"])
        sha = hashlib.sha256(b"bravo").hexdigest()
        led = Ledger(self.ledger_path, readonly=True)
        try:
            out = G.trace(led, sha=sha)
            self.assertEqual(len(out["moves"]), 1, out)
            paths = {o["path"] for o in out["occurrences"]}
            self.assertIn(str(src / "sub" / "b.txt").replace("\\", "/"), paths)
            self.assertIn(str(dst / "sub" / "b.txt").replace("\\", "/"), paths)
            detail = out["moves"][0]["detail"]
            self.assertEqual(detail["rule_id"], "archive-cold")
            self.assertEqual(detail["result"], "archived")
            self.assertTrue(Path(detail["quarantine_path"]).exists())
            self.assertTrue(Path(detail["manifest_path"]).exists())
        finally:
            led.close()

    def test_relocate_records_junction_move(self):
        src = self.root / "live"
        dst = self.root / "store2" / "live"
        _write(src / "a.txt", "alpha")
        _write(src / "sub" / "b.txt", "bravo")
        policy = {"reserve_gb": 0, "rules": [{
            "id": "rel-live", "action": "relocate", "path": str(src),
            "to": str(dst), "why": "test relocate"}]}
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "relocated", rec)
        self.assertNotIn("error", rec["custody_graph"], rec["custody_graph"])
        # reading through the junction still works
        self.assertEqual((src / "a.txt").read_text(encoding="utf-8"), "alpha")
        led = Ledger(self.ledger_path, readonly=True)
        try:
            out = G.trace(led, path=str(src / "a.txt"))
            self.assertEqual(len(out["moves"]), 1)
            self.assertEqual(out["moves"][0]["kind"], "custody.relocated")
            self.assertEqual(out["moves"][0]["detail"]["quarantine_path"],
                             str(Path(rec["quarantine_path"])).replace("\\", "/"))
        finally:
            led.close()


    def test_trace_directory_and_generation(self):
        src = self.root / "tree"
        dst = self.root / "store3" / "tree"
        _write(src / "a.txt", "alpha")
        _write(src / "sub" / "b.txt", "bravo")
        policy = {"reserve_gb": 0, "rules": [{
            "id": "rel-tree", "action": "relocate", "path": str(src),
            "to": str(dst), "why": "test trace"}]}
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "relocated", rec)
        gen = None
        led = Ledger(self.ledger_path, readonly=True)
        try:
            gen = led._conn.execute(  # noqa: SLF001
                "SELECT generation FROM occurrence WHERE outcome='custodian:rel-tree:source' "
                "LIMIT 1").fetchone()[0]
            self.assertTrue(gen.startswith("custodian:rel-tree:"), gen)
            # A directory query traces every file beneath it at its old path.
            out = G.trace(led, path=str(src))
            self.assertEqual(len(out["occurrences"]), 2, out["occurrences"])
            self.assertEqual(len(out["moves"]), 1, out["moves"])
            # A generation query returns both sides of the move plus the event.
            out = G.trace(led, generation=gen)
            self.assertEqual(len(out["occurrences"]), 4, out["occurrences"])
            self.assertEqual(len(out["moves"]), 1, out["moves"])
            outcomes = sorted(o["outcome"] for o in out["occurrences"])
            self.assertEqual(outcomes, ["custodian:rel-tree:destination"] * 2
                             + ["custodian:rel-tree:source"] * 2)
            # A rule query matches the same generation by prefix.
            out = G.trace(led, rule_id="rel-tree")
            self.assertEqual(len(out["occurrences"]), 4, out["occurrences"])
            # Path + generation narrows to the source side only.
            out = G.trace(led, path=str(src), generation=gen)
            self.assertEqual(len(out["occurrences"]), 2, out["occurrences"])
        finally:
            led.close()


class TestGodModeBridge(_Base):
    def test_apply_mirrors_move_into_god_mode_graph(self):
        import hashlib as _h
        import sqlite3
        from Core.archaeology import godmode_bridge as B
        god = self.root / "god_mode_state.db"
        conn = sqlite3.connect(str(god))
        conn.execute(B.COMPONENTS_DDL)
        conn.execute(B.CHANGE_LOG_DDL)
        src = self.root / "tree"
        dst = self.root / "store4" / "tree"
        _write(src / "a.txt", "alpha")
        _write(src / "sub" / "b.txt", "bravo")
        old_a = str(src / "a.txt").replace("\\", "/")
        old_id = "C:_" + _h.md5(old_a.encode()).hexdigest()[:12]
        conn.execute("INSERT INTO components (id, path) VALUES (?,?)", (old_id, old_a))
        conn.commit()
        conn.close()
        policy = {"reserve_gb": 0, "rules": [{
            "id": "rel-god", "action": "relocate", "path": str(src),
            "to": str(dst), "why": "test god"}]}
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "relocated", rec)
        self.assertNotIn("error", rec["god_mode"], rec["god_mode"])
        self.assertEqual(rec["god_mode"]["moved"], 2, rec["god_mode"])
        conn = sqlite3.connect(str(god))
        edges = conn.execute("SELECT path, old_path FROM change_log WHERE change_type='moved' "
                             "ORDER BY old_path").fetchall()
        want = sorted([(str(dst / rel).replace("\\", "/"), str(src / rel).replace("\\", "/"))
                       for rel in ("a.txt", "sub/b.txt")], key=lambda t: t[1])
        self.assertEqual(edges, want)
        comp = conn.execute("SELECT change_type, superseded_by FROM components WHERE id=?",
                            (old_id,)).fetchone()
        conn.close()
        self.assertEqual(comp[0], "moved")
        chain = json.loads(comp[1])
        self.assertEqual(len(chain), 1, chain)
        self.assertNotEqual(chain[0], old_id)  # a successor id was chained on
        again = B.record_move(
            rule_id="rel-god", action="relocate", src=str(src), dst=str(dst),
            quarantine_path=rec["quarantine_path"], manifest_path=rec["manifest_path"],
            manifest_sha256=rec["manifest_sha256"],
            generation=rec["custody_graph"]["generation"])
        self.assertEqual((again["moved"], again["skipped"]), (0, 2), again)


class TestMoveReconciler(_Base):
    def test_reconcile_detects_out_of_band_move_and_missing(self):
        import sqlite3
        from Core.archaeology import godmode_bridge as B
        from Core.archaeology import move_reconciler as R
        god = self.root / "god_mode_state.db"
        conn = sqlite3.connect(str(god))
        conn.execute(B.COMPONENTS_DDL)
        conn.execute(B.CHANGE_LOG_DDL)
        a = self.root / "cold" / "a.txt"
        b = self.root / "cold" / "b.txt"
        a.parent.mkdir(parents=True)
        a.write_text("alpha", encoding="utf-8")
        b.write_text("bravo", encoding="utf-8")
        sha_a = hashlib.sha256(b"alpha").hexdigest()
        old_a = str(a).replace("\\", "/")
        old_id = "C:_" + hashlib.md5(old_a.encode()).hexdigest()[:12]
        conn.execute("INSERT INTO components (id, path, sha256, size, status) VALUES (?,?,?,?,?)",
                     (old_id, old_a, sha_a, 5, "active"))
        conn.execute("INSERT INTO components (id, path, sha256, size, status) VALUES (?,?,?,?,?)",
                     ("C:_gone", str(b).replace("\\", "/"),
                      hashlib.sha256(b"bravo").hexdigest(), 5, "active"))
        conn.commit()
        conn.close()
        # Simulate an out-of-band move (rename) with no custodian receipt.
        warm = self.root / "warm" / "a_moved.txt"
        warm.parent.mkdir(parents=True)
        a.rename(warm)
        b.unlink()
        dry = R.reconcile_moves(roots=[str(self.root)], db_path=str(god), dry_run=True)
        self.assertEqual((dry["vanished"], dry["moved"]), (2, 1), dry)
        out = R.reconcile_moves(roots=[str(self.root)], db_path=str(god))
        self.assertEqual((out["moved"], out["missing"]), (1, 1), out)
        conn = sqlite3.connect(str(god))
        edge = conn.execute("SELECT old_path, path FROM change_log WHERE change_type='moved' "
                            "AND old_path=?", (old_a,)).fetchone()
        self.assertEqual(edge[1], str(warm).replace("\\", "/"))
        miss = conn.execute("SELECT path, details FROM change_log WHERE change_type='missing'"
                            ).fetchall()
        comp = conn.execute("SELECT change_type, superseded_by FROM components WHERE id=?",
                            (old_id,)).fetchone()
        conn.close()
        self.assertEqual(len(miss), 1, miss)
        self.assertTrue(miss[0][0].endswith("/cold/b.txt"), miss)
        self.assertEqual(comp[0], "moved")
        self.assertEqual(len(json.loads(comp[1])), 1)
        again = R.reconcile_moves(roots=[str(self.root)], db_path=str(god))
        self.assertEqual((again["moved"], again["missing"], again["vanished"]), (0, 0, 0), again)


if __name__ == "__main__":
    unittest.main()
