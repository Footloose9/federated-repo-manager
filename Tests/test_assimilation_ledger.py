"""Tests for INCR-030 — the assimilation-debt ledger (Core.recomposition.assimilation_ledger)."""
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import assimilation_ledger as al


class AssimilationLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        coord = self.repo / "Core" / "coordination"
        coord.mkdir(parents=True)
        (self.repo / "Core" / "recomposition").mkdir(parents=True)
        (self.repo / "engine_state").mkdir()
        # coordination package: used -> helper (relative), dead (nothing imports it)
        (coord / "used.py").write_text("from .helper import x\n", encoding="utf-8")
        (coord / "helper.py").write_text("x = 1\n", encoding="utf-8")
        (coord / "dead.py").write_text("y = 2\n", encoding="utf-8")
        (self.repo / "Core" / "recomposition" / "caller.py").write_text(
            "from Core.coordination import used\n", encoding="utf-8")
        # a test importing dead must NOT count as a reachable FU entry point
        (self.repo / "Tests").mkdir()
        (self.repo / "Tests" / "test_x.py").write_text(
            "from Core.coordination import dead\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def loop(self):
        return al.coordination_graph(self.repo)

    def test_reachability_follows_relative_imports_and_ignores_tests(self):
        g = self.loop()
        self.assertEqual(g["modules"], ["dead", "helper", "used"])
        self.assertEqual(g["reachable"], ["helper", "used"])
        self.assertEqual(g["unreachable"], ["dead"])
        self.assertEqual(g["importers"], {"Core/recomposition/caller.py": ["used"]})
        self.assertEqual((g["module_count"], g["reachable_count"], g["unreachable_count"]), (3, 2, 1))

    def test_prototype_inventory_flags_ported_and_portable_now(self):
        proto = self.repo / "proto"
        (proto / "src" / "core").mkdir(parents=True)
        (proto / "src" / "core" / "used.py").write_text('"""Doc used."""\nfrom src.core.helper import x\n',
                                                         encoding="utf-8")
        (proto / "src" / "core" / "helper.py").write_text('"""Doc helper."""\nx = 1\n', encoding="utf-8")
        (proto / "src" / "core" / "other.py").write_text('"""Doc other."""\nfrom src.unknown.pkg import z\n',
                                                         encoding="utf-8")
        inv = al.prototype_inventory(proto_root=proto, coord_dir=self.repo / "Core" / "coordination")
        self.assertTrue(inv["present"])
        self.assertEqual(inv["totals"], {"modules": 3, "ported": 2, "unported": 1, "portable_now": 0})
        m = inv["modules"]
        self.assertTrue(m["used"]["ported"])
        self.assertFalse(m["helper"]["portable_now"])  # already ported
        self.assertFalse(m["other"]["portable_now"])   # unresolved src.* dependency
        self.assertFalse(m["used"]["portable_now"])
        # an absent prototype root is reported, not invented
        miss = al.prototype_inventory(proto_root=self.repo / "nope",
                                      coord_dir=self.repo / "Core" / "coordination")
        self.assertFalse(miss["present"])
        self.assertEqual(miss["totals"], {})

    def test_run_writes_ledger_and_status_reads_debt_back(self):
        proto = self.repo / "proto"
        (proto / "src" / "core").mkdir(parents=True)
        (proto / "src" / "core" / "used.py").write_text("from src.core.helper import x\n", encoding="utf-8")
        (proto / "src" / "core" / "helper.py").write_text("x = 1\n", encoding="utf-8")
        self.assertFalse(al.status(self.repo)["present"])
        out = al.run(self.repo, proto_root=proto)
        self.assertTrue(out["ok"])
        self.assertTrue((self.repo / "engine_state" / al.LEDGER_NAME).is_file())
        self.assertEqual(out["unreachable"], ["dead"])
        self.assertEqual(out["debt"]["coordination_modules"], 3)
        self.assertEqual(out["debt"]["coordination_reachable"], 2)
        self.assertEqual(out["debt"]["prototype_modules"], 2)
        self.assertEqual(out["debt"]["prototype_ported"], 2)
        self.assertEqual(out["debt"]["prototype_unported"], 0)
        self.assertEqual(out["debt"]["prototype_reachable_from_fu"], 2)  # used + helper both reachable
        st = al.status(self.repo)
        self.assertTrue(st["present"])
        self.assertTrue(st["fresh"])
        self.assertEqual(st["unreachable"], ["dead"])
        led = json.loads((self.repo / "engine_state" / al.LEDGER_NAME).read_text(encoding="utf-8"))
        self.assertEqual(led["schema"], al.SCHEMA)
        self.assertEqual(led["authority_effect"], "NONE")
        # corrupt ledger → status reports the error instead of raising
        (self.repo / "engine_state" / al.LEDGER_NAME).write_text("{not json", encoding="utf-8")
        self.assertIn("error", al.status(self.repo))


if __name__ == "__main__":
    unittest.main()
