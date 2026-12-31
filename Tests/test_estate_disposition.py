"""Tests for the estate disposition map (Core/recomposition/estate_disposition.py) — R290.

Synthetic repo / census only. Pins: classification rules (live estate, mirrors, backups,
caches, key custody, knowledge corpus), census selection (real census vs addendum),
digest stability, status honesty (current/fresh), and wiring: godmode criterion, trace-gap
G13, CLI, HUD helper, and the reconciled proven-morphism metric used by the legacy driver.
"""
import datetime
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import estate_disposition as ed

REPO = Path(__file__).resolve().parents[1]


def _item(path, files, ext_top=None, name=None):
    if ext_top and not isinstance(ext_top[0], (list, tuple)):
        ext_top = [ext_top]
    return {"path": str(path), "name": name or Path(str(path)).name, "parent": "",
            "files": files, "bytes": files * 1000, "ext_top": ext_top or [[".py", files]]}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.es = self.root / "engine_state"
        self.es.mkdir()
        self.repo = self.root
        (self.root / "Core").mkdir()
        (self.root / "_retired_mirrors").mkdir()
        self.items = [
            _item(self.root / "Core", 40),
            _item(self.root / "_retired_mirrors", 12),
            _item("F:/FabricaUltima", 500, [".py", 300], name="FabricaUltima"),
            _item("R:/GitHub_Estate_main", 20, [".js", 12], name="GitHub_Estate_main"),
            _item("C:/Users/x/OldBackup", 30, [".txt", 30]),
            _item("F:/LocalModels", 10, [".(none)", 10]),
            _item("C:/Users/x/.ollama", 8, [".(none)", 8]),
            _item("C:/Users/x/Fabrica/Documents/https_cache", 5, [".json", 5]),
            _item("R:/ROOT_GENESIS_PRIVATE_FOUNDER_KEY_CUSTODY_STAGE_A", 4, [".json", 3]),
            _item("R:/VaultWithKey", 5, [".pem", 1], name="VaultWithKey"),
            _item("C:/Users/x/SomeCorpus", 100, [[".py", 80], [".md", 20]]),
            _item("C:/Users/x/HFMCPish", 200, [[".json", 150], [".py", 50]]),
            _item("C:/Users/x/GifPack", 230, [[".json", 115], [".gif", 115]]),
            _item("C:/Users/x/Pictures", 5, [[".ini", 4], [".mp4", 1]]),
            _item("C:/Users/x/Media", 5000, [[".jpg", 5000]]),
        ]
        self.census = self.es / "estate_census_refresh_test.json"
        self.census.write_text(json.dumps({
            "generated_utc": "2026-12-31T09:49:26Z",
            "items": self.items,
            "totals": {"assimilated_records": 42}}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()


class Rules(Fixture):
    def test_classification_of_every_item_kind(self):
        doc = ed.run(base=self.root)
        self.assertTrue(doc["ok"])
        got = {r["name"]: r["disposition"] for r in doc["records"]}
        self.assertEqual(got["Core"], "live_estate")
        self.assertEqual(got["_retired_mirrors"], "archive_backup")
        self.assertEqual(got["FabricaUltima"], "custody_mirror")
        self.assertEqual(got["GitHub_Estate_main"], "custody_mirror")
        self.assertEqual(got["OldBackup"], "archive_backup")
        self.assertEqual(got["LocalModels"], "cache_model")
        self.assertEqual(got[".ollama"], "cache_model")
        self.assertEqual(got["https_cache"], "cache_model")
        self.assertEqual(got["ROOT_GENESIS_PRIVATE_FOUNDER_KEY_CUSTODY_STAGE_A"], "restricted")
        self.assertEqual(got["VaultWithKey"], "restricted")
        self.assertEqual(got["SomeCorpus"], "knowledge")
        self.assertEqual(got["HFMCPish"], "knowledge")
        self.assertEqual(got["GifPack"], "other")   # data share 50% < 60%, no code/doc share
        self.assertEqual(got["Pictures"], "other")  # too small to count as corpus
        self.assertEqual(got["Media"], "other")
        k = doc["counts"]["knowledge"]
        self.assertEqual(k["items"], 2)
        self.assertEqual(k["files"], 300)
        self.assertEqual([x["name"] for x in doc["assimilable_items"]], ["HFMCPish", "SomeCorpus"])
        self.assertEqual(sorted(doc["mirrors"]), ["F:/FabricaUltima", "R:/GitHub_Estate_main"])
        self.assertIn(str("F:/LocalModels"), doc["caches"])
        self.assertEqual(doc["totals"]["items"], len(self.items))
        self.assertEqual(doc["totals"]["files"], sum(i["files"] for i in self.items))
        self.assertEqual(doc["coverage"]["assimilated_records"], 42)

    def test_digest_is_stable_and_ignores_time(self):
        a = ed.run(base=self.root)
        b = ed.run(base=self.root)
        self.assertEqual(a["digest"], b["digest"])
        self.assertNotEqual(a["generated_epoch"], None)

    def test_newest_census_skips_addenda_without_items(self):
        add = self.es / "estate_census_zzz_addendum.json"
        add.write_text(json.dumps({"note": "reconciliation only"}), encoding="utf-8")
        self.assertEqual(ed.newest_census(base=self.root).name, self.census.name)
        doc = ed.run(base=self.root)
        self.assertEqual(doc["census"]["name"], self.census.name)


class Status(Fixture):
    def test_absent_map_is_not_present(self):
        st = ed.status(base=self.root)
        self.assertFalse(st["present"])
        self.assertFalse(st["ok"])
        self.assertIn("estate-disposition", st["note"])

    def test_status_ok_then_not_current_when_census_moves(self):
        ed.run(base=self.root)
        st = ed.status(base=self.root)
        self.assertTrue(st["ok"] and st["current"] and st["fresh"])
        self.assertEqual(st["items"], len(self.items))
        self.assertEqual(st["assimilable_items"], 2)
        self.assertEqual(st["assimilable_files"], 300)
        doc = json.loads(self.census.read_text(encoding="utf-8"))
        doc["items"].append(_item("C:/Users/x/NewCorpus", 30, [[".md", 30]]))
        self.census.write_text(json.dumps(doc), encoding="utf-8")
        st2 = ed.status(base=self.root)
        self.assertTrue(st2["present"])
        self.assertFalse(st2["current"])
        self.assertFalse(st2["ok"])

    def test_status_stale_when_map_ages(self):
        ed.run(base=self.root)
        p = self.es / ed.OUT_NAME
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["generated_epoch"] = datetime.datetime.now(datetime.timezone.utc).timestamp() - ed.FRESH_MAX_AGE_S - 60
        p.write_text(json.dumps(doc), encoding="utf-8")
        st = ed.status(base=self.root)
        self.assertTrue(st["present"])
        self.assertFalse(st["fresh"])
        self.assertFalse(st["ok"])

    def test_no_census_fails_loudly(self):
        self.census.unlink()
        doc = ed.run(base=self.root)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["stage"], "census")


class Wiring(unittest.TestCase):
    def test_module_contract(self):
        self.assertEqual(ed.ENGINE, "ESTATE_DISPOSITION_R001")
        self.assertEqual(ed.SCHEMA, "fu_estate_disposition_v1")
        self.assertEqual(ed.OUT_NAME, "estate_disposition.json")
        self.assertIn("restricted", ed.DISPOSITIONS)

    def test_godmode_carries_the_disposition_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("estate_disposition_mapped", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("estate_disposition_mapped", godmode.GROUP)

    def test_trace_gap_carries_g13(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G13", rules)
        self.assertEqual(rules["G13"][4], "estate_disposition_mapped")
        self.assertEqual(rules["G13"][2], "engine_state/estate_disposition.json")

    def test_cli_exposes_estate_disposition(self):
        import contextlib
        import io
        from Core.recomposition import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["estate-disposition", "--action", "status"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out.get("engine"), ed.ENGINE)

    def test_hud_reading_and_finding_exist(self):
        hud = (REPO / "engine_state" / "estate_operating_hud.py").read_text(encoding="utf-8")
        self.assertIn("def estate_disposition_finding", hud)
        self.assertIn("estate_disposition_finding()", hud)
        self.assertIn('"estate_disposition"', hud)

    def test_legacy_proven_metric_accepts_acceptance_evidence(self):
        spec = importlib.util.spec_from_file_location("legacy_godmode", REPO / "engine_state" / "godmode.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        need = mod._morphism_is_proven
        self.assertFalse(need({}))
        self.assertFalse(need({"proven": True}))
        self.assertTrue(need({"proven": True, "evidence_pair": {"a": 1}}))
        self.assertTrue(need({"proven": True, "acceptance_scheme": "independent-acceptance-v2-task-grounded",
                              "accepted": True, "accepted_task_evidence": [{"task_id": "t"}]}))
        self.assertFalse(need({"proven": True, "acceptance_scheme": "x", "accepted": False,
                               "accepted_task_evidence": [{"task_id": "t"}]}))

    def test_orchestrator_gate_prefers_fresh_live_metrics(self):
        src = (REPO / "engine_state" / "core_outward_orchestrator.py").read_text(encoding="utf-8")
        self.assertIn("proven_morphisms_source", src)
        self.assertIn("benchmark_proven_morphisms", src)
        self.assertIn("live_engine", src)
        self.assertIn("self_drive_status (live engine", src)


if __name__ == "__main__":
    unittest.main()
