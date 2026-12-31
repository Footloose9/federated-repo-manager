"""Tests for the composite brains woven into the one-OS weave projection (R285).

Pure unit tests over a synthetic repo: the weave builder reads the deterministic
Brains/catalogs, ``Core.recomposition.brains.woven`` compares the weave document with
the registry and the catalog bytes, and the criterion / trace-gap rule / weave inputs
are wired. No live estate is read.
"""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import brains

REPO = Path(__file__).resolve().parents[1]
IDS = ("project_brain", "blueprint_genesis", "root_brain_work")


def _weave_build():
    spec = importlib.util.spec_from_file_location("fu_weave_build_under_test",
                                                  REPO / "engine_state" / "weave_build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_tree(base: Path) -> None:
    es = base / "engine_state"
    es.mkdir(parents=True, exist_ok=True)
    for i in IDS:
        (base / "Brains").mkdir(exist_ok=True)
        (base / "Brains" / f"{i}.py").write_text("", encoding="utf-8")
        cat = base / "Brains" / "catalogs" / f"{i}.json"
        cat.parent.mkdir(parents=True, exist_ok=True)
        cat.write_text(json.dumps({
            "brain": {"id": i, "name": i.replace("_", " ").title(), "role": "synthetic",
                      "parent": "FABRICA_ULTIMA_M001", "module": f"Brains/{i}.py",
                      "artifacts_dir": f"Brains/artifacts/{i}"},
            "custody_locations": [{"path": "X:/none", "exists": False}],
            "materialized_count": 2, "materialized_bytes": 10,
        }), encoding="utf-8")
        (base / "Brains" / "artifacts" / i).mkdir(parents=True, exist_ok=True)


def _weave_doc(base: Path, wb) -> dict:
    cb = wb.build_composite_brains(str(base))
    threads = {f"brain.{i}": {"id": f"brain.{i}", "kind": "brain"} for i in IDS}
    return {"threads": threads, "composite_brains": cb,
            "one_operating_system": {"layers": [{"id": "L1B", "thread_count": cb["count"]}]}}


def _write_weave(base: Path, doc: dict) -> None:
    (base / "engine_state" / "fabrica_ultima_weave.json").write_text(
        json.dumps(doc), encoding="utf-8")


class WovenCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="brains-woven-"))
        self.base = self.tmp / "repo"
        _write_tree(self.base)
        self.wb = _weave_build()
        self.doc = _weave_doc(self.base, self.wb)
        _write_weave(self.base, self.doc)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_woven_ok_when_weave_carries_every_brain(self):
        wv = brains.woven(self.base)
        self.assertTrue(wv["ok"], wv["checks"])
        self.assertEqual(wv["engine"], brains.WOVEN_ENGINE)
        self.assertEqual(wv["woven_ids"], sorted(IDS))
        self.assertEqual(wv["count"], 3)
        self.assertEqual(wv["materialized_count"], 6)
        self.assertIn("brain.project_brain", wv["thread_ids"])
        self.assertTrue(all(wv["checks"].values()))

    def test_changed_catalog_is_not_woven(self):
        cat = self.base / "Brains" / "catalogs" / "project_brain.json"
        cat.write_text(cat.read_text(encoding="utf-8").replace("synthetic", "edited"),
                       encoding="utf-8")
        wv = brains.woven(self.base)
        self.assertFalse(wv["ok"])
        self.assertFalse(wv["checks"]["catalog_sha_matches"])
        self.assertFalse(wv["brains"][0]["catalog_sha_matches"])

    def test_missing_brain_thread_is_not_woven(self):
        self.doc["threads"].pop("brain.blueprint_genesis")
        _write_weave(self.base, self.doc)
        wv = brains.woven(self.base)
        self.assertFalse(wv["ok"])
        self.assertFalse(wv["checks"]["brain_threads_present"])

    def test_missing_layer_is_not_woven(self):
        self.doc["one_operating_system"]["layers"] = []
        _write_weave(self.base, self.doc)
        wv = brains.woven(self.base)
        self.assertFalse(wv["ok"])
        self.assertFalse(wv["checks"]["layer_present"])

    def test_brain_dropped_from_the_block_is_not_woven(self):
        self.doc["composite_brains"]["brains"] = [
            b for b in self.doc["composite_brains"]["brains"] if b["id"] != "root_brain_work"]
        _write_weave(self.base, self.doc)
        wv = brains.woven(self.base)
        self.assertFalse(wv["ok"])
        self.assertFalse(wv["checks"]["each_brain_woven"])

    def test_no_weave_document_is_not_present(self):
        (self.base / "engine_state" / "fabrica_ultima_weave.json").unlink()
        wv = brains.woven(self.base)
        self.assertFalse(wv["present"])
        self.assertFalse(wv["ok"])
        self.assertFalse(wv["checks"]["weave_present"])


class WeaveBuilder(unittest.TestCase):
    def test_builder_reads_brains_from_catalogs_only(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            _write_tree(base)
            wb = _weave_build()
            cb = wb.build_composite_brains(str(base))
            self.assertEqual(cb["schema"], "fu_weave_composite_brains_v1")
            self.assertEqual(cb["parent_root"], "FABRICA_ULTIMA_M001")
            self.assertEqual(cb["count"], 3)
            self.assertEqual([b["id"] for b in cb["brains"]], sorted(IDS))
            self.assertEqual(cb["materialized_count"], 6)
            self.assertEqual(cb["materialized_bytes"], 30)
            self.assertIn("never separate roots", cb["statement"])
            self.assertTrue(all(len(b["catalog_sha256"]) == 64 for b in cb["brains"]))
            self.assertEqual(cb["brains"][0]["custody_present"], [])

    def test_brain_modules_are_brain_threads(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            _write_tree(base)
            for d in ("Core", "engine_state", "Faculties"):
                (base / d).mkdir(parents=True, exist_ok=True)
            wb = _weave_build()
            threads = wb.build_threads({}, rep=str(base))
            brain_threads = sorted(t for t, v in threads.items() if v["kind"] == "brain")
            self.assertEqual(brain_threads, ["brain.blueprint_genesis", "brain.project_brain",
                                             "brain.root_brain_work"])
            self.assertEqual(wb.resolve_module("brain.project_brain"), "Brains.project_brain")


class InWeaveWiring(unittest.TestCase):
    def test_godmode_carries_the_in_weave_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("composite_brains_in_weave", ids)
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        self.assertIn("composite_brains_in_weave", members)
        self.assertEqual(len(ids), len(set(ids)))
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("composite_brains_in_weave", godmode.GROUP)

    def test_trace_gap_carries_g09(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G09", rules)
        self.assertEqual(rules["G09"][4], "composite_brains_in_weave")
        self.assertEqual(rules["G09"][1], "engine_state/composite_brains.json")
        self.assertEqual(rules["G09"][2], "engine_state/fabrica_ultima_weave.json")

    def test_weave_digest_covers_the_brain_catalogs(self):
        from Core.recomposition import weave
        for i in IDS:
            self.assertIn(f"Brains/catalogs/{i}.json", weave.INPUT_FILES)

    def test_steward_order_still_repairs_weave_first(self):
        from Core.recomposition import steward
        names = [a[0] for a in steward.ACTIONS]
        self.assertLess(names.index("weave"), names.index("one_root"))
        self.assertLess(names.index("one_root"), names.index("brains"))
        self.assertLess(names.index("brains"), names.index("trace_gap"))


if __name__ == "__main__":
    unittest.main()
