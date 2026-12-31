"""Tests for composite-brain consolidation (Brains/ + Core/recomposition/brains.py).

Pure unit tests over a synthetic repo: the real estate's custody is never read. They pin
the contract — the three composite brains are declared in Brains/, their artifact sets are
copied verbatim into Brains/artifacts/ with hash-verified catalogs, status goes stale when
a source or a copy changes, and the criterion / trace-gap rule / steward action are wired.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Brains import BRAINS, BY_ID
from Brains._model import ROOT_ID, ArtifactSet, BrainSpec, enumerate_set
from Core.recomposition import brains

REPO = Path(__file__).resolve().parents[1]


def _spec(tmp: Path, brain_id: str) -> BrainSpec:
    src = tmp / "sources" / brain_id
    (src / "sub").mkdir(parents=True, exist_ok=True)
    (src / "docs").mkdir(exist_ok=True)
    (src / "README.md").write_text(f"{brain_id} readme", encoding="utf-8")
    (src / "sub" / "manifest.json").write_text(json.dumps({"brain": brain_id}), encoding="utf-8")
    (src / "docs" / "big.bin").write_bytes(b"x" * 64)
    return BrainSpec(
        id=brain_id, name=brain_id.replace("_", " ").title(),
        role=f"{brain_id} synthetic", locations=(), repo_evidence=(),
        artifact_sets=(
            ArtifactSet(source=str(src), dest="set", max_file_bytes=32),
            ArtifactSet(source=str(src / "README.md"), dest="."),
        ),
    )


def _write_repo(base: Path, ids=("project_brain", "blueprint_genesis", "root_brain_work")):
    es = base / "engine_state"
    es.mkdir(parents=True)
    one = {
        "root": {"id": ROOT_ID, "sovereign": True, "count": 1},
        "digest": "a" * 64,
        "composite_brains": [{"id": i, "module": f"Brains/{i}.py"} for i in ids],
    }
    (es / "one_root.json").write_text(json.dumps(one), encoding="utf-8")
    for i in ids:
        p = base / "Brains" / f"{i}.py"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# synthetic brain module\n", encoding="utf-8")
    tmp = Path(tempfile.mkdtemp(prefix="brains-src-"))
    specs = tuple(_spec(tmp, i) for i in ids)
    return specs, tmp


class BrainRegistry(unittest.TestCase):
    def test_brains_package_declares_three_composite_brains_in_tree(self):
        self.assertEqual([b.id for b in BRAINS],
                         ["project_brain", "blueprint_genesis", "root_brain_work"])
        self.assertEqual(set(BY_ID), {"project_brain", "blueprint_genesis", "root_brain_work"})
        for spec in BRAINS:
            self.assertTrue(spec.artifact_sets, spec.id)
            self.assertTrue((REPO / spec.module_rel).is_file(), spec.module_rel)
            self.assertTrue(spec.locations, spec.id)
            self.assertEqual(ROOT_ID, "FABRICA_ULTIMA_M001")

    def test_enumerate_set_is_sorted_and_records_oversize_as_skipped(self):
        tmp = Path(tempfile.mkdtemp(prefix="brains-enum-"))
        try:
            (tmp / "a.txt").write_text("a", encoding="utf-8")
            (tmp / "b.txt").write_text("b", encoding="utf-8")
            (tmp / "big.bin").write_bytes(b"x" * 50)
            items, skipped = enumerate_set(ArtifactSet(source=str(tmp), dest="s", max_file_bytes=32))
            self.assertEqual([i["rel"] for i in items], ["s/a.txt", "s/b.txt"])
            self.assertEqual([s["reason"] for s in skipped], ["too_large"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_missing_source_is_skipped_not_copied(self):
        items, skipped = enumerate_set(ArtifactSet(source="C:/no/such/dir-xyz", dest="s"))
        self.assertEqual(items, [])
        self.assertEqual(skipped[0]["reason"], "source_missing")


class BrainConsolidation(unittest.TestCase):
    def test_run_materialises_artifacts_catalogs_and_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "repo"
            base.mkdir()
            specs, tmp = _write_repo(base)
            try:
                self.assertFalse(brains.status(base, specs)["present"])
                pre = brains.build(base, specs)
                self.assertFalse(pre["ok"])
                self.assertFalse(pre["checks"]["artifacts_in_tree_match_sources"])
                self.assertFalse(pre["checks"]["catalogs_match_expected"])

                snap = brains.run(base, specs)
                self.assertTrue(snap["ok"], snap["checks"])
                st = brains.status(base, specs)
                self.assertTrue(st["present"] and st["fresh"] and st["ok"], st["checks"])
                self.assertTrue(brains.verify(base, specs)["agrees"])
                self.assertTrue((base / "engine_state/composite_brains.json").is_file())
                self.assertTrue((base / "engine_state/composite_brains_log.jsonl").is_file())

                copied = base / "Brains/artifacts/project_brain/set/README.md"
                self.assertTrue(copied.is_file())
                self.assertEqual(copied.read_text(encoding="utf-8"), "project_brain readme")
                cat = json.loads((base / "Brains/catalogs/project_brain.json").read_text(encoding="utf-8"))
                self.assertEqual(cat["brain"]["parent"], ROOT_ID)
                self.assertEqual(cat["schema"], brains.CATALOG_SCHEMA)
                self.assertTrue(all(a["sha256"] and a["bytes"] >= 0 for a in cat["materialized"]))
                self.assertTrue(cat["materialized_count"] <= 3)
                self.assertIn("too_large", [s["reason"] for s in cat["skipped"]])

                # idempotent: a second run copies nothing
                second = brains.run(base, specs)
                self.assertEqual(second["digest"], snap["digest"])
                last = (base / "engine_state/composite_brains_log.jsonl").read_text(
                    encoding="utf-8").strip().splitlines()[-1]
                self.assertEqual(json.loads(last)["copied"], 0)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_tampered_copy_is_not_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "repo"
            base.mkdir()
            specs, tmp = _write_repo(base)
            try:
                brains.run(base, specs)
                target = base / "Brains/artifacts/project_brain/set/README.md"
                target.write_text("tampered", encoding="utf-8")
                st = brains.status(base, specs)
                self.assertFalse(st["ok"])
                self.assertFalse(st["checks"]["artifacts_in_tree_match_sources"])
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_source_change_makes_status_stale_until_rerun(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "repo"
            base.mkdir()
            specs, tmp = _write_repo(base)
            try:
                snap = brains.run(base, specs)
                src = tmp / "sources" / "project_brain" / "README.md"
                src.write_text("project_brain readme v2", encoding="utf-8")
                st = brains.status(base, specs)
                self.assertFalse(st["fresh"])
                self.assertFalse(st["ok"])
                self.assertFalse(brains.verify(base, specs)["agrees"])
                snap2 = brains.run(base, specs)
                self.assertNotEqual(snap["digest"], snap2["digest"])
                self.assertTrue(brains.status(base, specs)["ok"])
                self.assertEqual((base / "Brains/artifacts/project_brain/README.md").read_text(encoding="utf-8"),
                                 "project_brain readme v2")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_one_root_declaring_a_brain_without_its_module_is_not_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "repo"
            base.mkdir()
            specs, tmp = _write_repo(base)
            try:
                brains.run(base, specs)
                one_path = base / "engine_state/one_root.json"
                one = json.loads(one_path.read_text(encoding="utf-8"))
                one["composite_brains"] = [b for b in one["composite_brains"]
                                           if b["id"] != "root_brain_work"]
                one_path.write_text(json.dumps(one), encoding="utf-8")
                st = brains.status(base, specs)
                self.assertFalse(st["ok"])
                self.assertFalse(st["checks"]["one_root_declares_each_brain"])
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_missing_module_is_not_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "repo"
            base.mkdir()
            specs, tmp = _write_repo(base)
            try:
                brains.run(base, specs)
                (base / "Brains/project_brain.py").unlink()
                st = brains.status(base, specs)
                self.assertFalse(st["ok"])
                self.assertFalse(st["checks"]["modules_in_tree"])
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


class BrainWiring(unittest.TestCase):
    def test_godmode_carries_the_composite_brains_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("composite_brains_consolidated", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        self.assertIn("composite_brains_consolidated", members)
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("composite_brains_consolidated", godmode.GROUP)

    def test_trace_gap_carries_g08(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G08", rules)
        self.assertEqual(rules["G08"][4], "composite_brains_consolidated")
        self.assertEqual(rules["G08"][1], "engine_state/one_root.json")
        self.assertEqual(rules["G08"][2], "engine_state/composite_brains.json")

    def test_steward_repairs_brains_between_one_root_and_trace_gap(self):
        from Core.recomposition import steward
        names = [a[0] for a in steward.ACTIONS]
        self.assertIn("brains", names)
        self.assertLess(names.index("one_root"), names.index("brains"))
        self.assertLess(names.index("brains"), names.index("trace_gap"))
        self.assertEqual(dict((a, v) for a, v, _ in steward.ACTIONS)["brains"],
                         ["brains", "--action", "run"])

    def test_one_root_entries_carry_their_brain_module(self):
        from Core.recomposition import one_root
        entries = one_root._composite_entries(REPO)
        self.assertEqual([e["id"] for e in entries],
                         ["project_brain", "blueprint_genesis", "root_brain_work"])
        for e in entries:
            self.assertEqual(e["module"], f"Brains/{e['id']}.py")
            self.assertTrue(e["module_present"])
            self.assertIs(e["sovereign"], False)


if __name__ == "__main__":
    unittest.main()
