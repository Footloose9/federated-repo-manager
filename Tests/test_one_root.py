"""Tests for the one-root declaration (Core/recomposition/one_root.py).

Pure unit tests over a synthetic repo root: no live estate, no network. They pin the
single-root contract — one sovereign root, composite brains inside it, census labels
classified as locations of the one root — and its wiring into godmode / trace-gap / steward.
"""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core.recomposition import one_root

EVIDENCE = (
    "engine_state/root_brain_catalog_batch1.json",
    "Knowledge/R281_ESTATE_ASSIMILATION_SCOPE_DRAFT_20261228.md",
    "engine_state/estate_assimilation_manifest_batch2_genesis_recovery.json",
    "Knowledge/LIVING_BLUEPRINT_GENEALOGY_R150_20261218.md",
    "engine_state/estate_assimilation_manifest_batch1_root_brain.json",
)
ARTIFACTS = ("steward.json", "trace_gap.json", "lexicon.jsonl")

WEAVE_DOC = {
    "threads": {
        "core.alpha": {"id": "core.alpha", "kind": "module"},
        "root.beta": {"id": "root.beta", "kind": "module"},
        "fac.anima": {"id": "fac.anima", "kind": "faculty", "path": "Faculties/anima.py"},
    },
    "subsystems": {"GOD_MODE": {"id": "GOD_MODE", "name": "God Mode", "threads": ["core.alpha"]}},
}


def _write_repo(base: Path) -> None:
    es = base / "engine_state"
    es.mkdir(parents=True)
    (es / "weave_runtime.json").write_text(
        json.dumps({"digest": "d" * 64, "cycle": 7}), encoding="utf-8")
    (es / "self_drive_status.json").write_text(json.dumps({
        "pid": 4242, "active_drivers": [], "last_outcome": "watching",
        "measured_fidelity": 1.0, "proven_morphisms": 10,
    }), encoding="utf-8")
    for name in ARTIFACTS:
        (es / name).write_text("", encoding="utf-8")
    for rel in EVIDENCE:
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{}", encoding="utf-8")
    # Brains + catalogs + the woven projection: the one-root checks require the
    # composite brains to be declared in-tree and woven into the one-OS weave (L1B).
    weave_doc = json.loads(json.dumps(WEAVE_DOC))
    weave_doc["one_operating_system"] = {"layers": []}
    woven_brains = []
    for brain_id in ("project_brain", "blueprint_genesis", "root_brain_work"):
        p = base / "Brains" / f"{brain_id}.py"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")
        cat = base / "Brains" / "catalogs" / f"{brain_id}.json"
        cat.parent.mkdir(parents=True, exist_ok=True)
        cat.write_text(json.dumps({"brain": {"id": brain_id}, "materialized_count": 1}),
                       encoding="utf-8")
        weave_doc["threads"][f"brain.{brain_id}"] = {"id": f"brain.{brain_id}", "kind": "brain"}
        woven_brains.append({"id": brain_id,
                             "catalog_sha256": hashlib.sha256(cat.read_bytes()).hexdigest()})
    weave_doc["composite_brains"] = {"count": len(woven_brains), "brains": woven_brains}
    weave_doc["one_operating_system"]["layers"].append(
        {"id": "L1B", "thread_count": len(woven_brains)})
    (es / "fabrica_ultima_weave.json").write_text(json.dumps(weave_doc), encoding="utf-8")
    db = es / "archaeology_ledger.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE occurrence (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                 "content_sha256 TEXT NOT NULL, root TEXT NOT NULL)")
    rows = [
        (str(base), "a" * 64), (str(base / "Knowledge"), "b" * 64),
        ("C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/x", "c" * 64),
        ("F:/FabricaUltima", "d" * 64),
        ("F:/EstateArchive/GitHub_Reconciliation_20261216", "e" * 64),
    ]
    conn.executemany("INSERT INTO occurrence (content_sha256, root) VALUES (?, ?)",
                     [(h, root) for root, h in rows])
    conn.commit()
    conn.close()


def _weave_ok(**kw):
    status = {"present": True, "fresh": True, "ok": True}
    status.update(kw)
    return mock.patch("Core.recomposition.weave.status", return_value=status)


class OneRootModel(unittest.TestCase):
    def test_engine_and_authority_are_declared(self):
        self.assertEqual(one_root.ENGINE, "SOVEREIGN_ONE_ROOT_R001")
        self.assertIn("NONE", one_root.AUTHORITY)
        self.assertIn("SPARTAN_300_AGENTS.md", one_root.AUTHORITY)

    def test_declares_one_sovereign_root_with_three_composite_brains(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            with _weave_ok():
                p = one_root.build(base)
            self.assertTrue(p["root"]["sovereign"])
            self.assertEqual(p["sovereign_count"], 1)
            self.assertEqual([b["id"] for b in p["composite_brains"]],
                             ["project_brain", "blueprint_genesis", "root_brain_work"])
            for brain in p["composite_brains"]:
                self.assertEqual(brain["parent"], one_root.ROOT_ID)
                self.assertIs(brain["sovereign"], False)
                self.assertTrue(brain["basis_present"])
            self.assertTrue(p["ok"], p["checks"])

    def test_census_labels_are_locations_of_the_one_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            with _weave_ok():
                p = one_root.build(base)
            fams = {f["id"]: f for f in p["location_families"]}
            self.assertIn("sovereign_root", fams)
            self.assertTrue(fams["sovereign_root"]["within_root"])
            self.assertEqual(fams["sovereign_root"]["census_labels"], 2)  # repo + repo/Knowledge
            self.assertIn("root_brain_work", fams)
            self.assertIn("fabricaultima_archive_f", fams)
            self.assertIn("github_reconciliation", fams)
            for f in p["location_families"]:
                self.assertIs(f["sovereign"], False)
            self.assertEqual(p["census_root_labels"], 5)
            self.assertEqual(sum(f["census_labels"] for f in p["location_families"]), 5)

    def test_family_matching_prefers_the_longest_prefix(self):
        base = "C:/Users/iamhu/FabricaUltima"
        self.assertEqual(one_root._family_for(base + "/Core", base)[0], "sovereign_root")
        self.assertEqual(one_root._family_for(
            "C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/deep", base)[0], "root_brain_work")
        self.assertEqual(one_root._family_for(
            "F:/EstateArchive/GitHub_Reconciliation_20261216/sub", base)[0], "github_reconciliation")
        self.assertEqual(one_root._family_for("R:/FabricaUltima/x", base)[0], "fabricaultima_archive_r")
        self.assertTrue(one_root._family_for("Z:/elsewhere/thing", base)[0].startswith("other:"))

    def test_checks_catch_a_second_sovereign_or_a_missing_basis(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            with _weave_ok():
                p = one_root.build(base)
            self.assertTrue(p["checks"]["one_sovereign_root"])
            self.assertTrue(p["checks"]["composite_brains_under_root"])
            # a composite that claims sovereignty breaks the one-sovereign check
            p["composite_brains"][0]["sovereign"] = True
            p["composite_brains"][1]["parent"] = "SOME_OTHER_ROOT_ID"
            chk = one_root._checks(base, p["root"], p["composite_brains"], p["inner_weaves"],
                                   p["location_families"], p["one_runtime"], p["sources"])
            self.assertFalse(chk["one_sovereign_root"])
            self.assertFalse(chk["composite_brains_under_root"])

    def test_weave_not_current_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            with _weave_ok(fresh=False):
                p = one_root.build(base)
            self.assertFalse(p["checks"]["weave_runtime_current"])
            self.assertFalse(p["ok"])

    def test_two_live_drivers_is_not_a_single_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            (base / "engine_state/self_drive_status.json").write_text(json.dumps({
                "pid": 1, "last_outcome": "skipped",
                "active_drivers": ["2|python.exe|watcher-a", "3|pythonw.exe|watcher-b"],
            }), encoding="utf-8")
            with _weave_ok():
                p = one_root.build(base)
            self.assertFalse(p["checks"]["single_driver"])
            self.assertFalse(p["ok"])

    def test_one_live_driver_seen_by_a_skipped_tick_is_still_single(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            (base / "engine_state/self_drive_status.json").write_text(json.dumps({
                "pid": 1, "last_outcome": "skipped",
                "active_drivers": ["2|pythonw.exe|watcher-a"],
            }), encoding="utf-8")
            with _weave_ok():
                p = one_root.build(base)
            self.assertTrue(p["checks"]["single_driver"])
            self.assertTrue(p["ok"], p["checks"])


class OneRootRuntime(unittest.TestCase):
    def test_run_then_status_is_fresh_ok_and_verify_agrees(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            with _weave_ok():
                self.assertFalse(one_root.status(base)["present"])
                p = one_root.run(base)
                self.assertTrue(p["ok"])
                st = one_root.status(base)
                self.assertTrue(st["present"] and st["fresh"] and st["ok"])
                self.assertTrue(one_root.verify(base)["agrees"])
                # idempotent: a second run with unchanged sources keeps the digest
                p2 = one_root.run(base)
                self.assertEqual(p["digest"], p2["digest"])
                self.assertTrue((base / "engine_state/one_root.json").is_file())
                self.assertTrue((base / "engine_state/one_root_log.jsonl").is_file())

    def test_ledger_growth_makes_the_snapshot_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            with _weave_ok():
                one_root.run(base)
                self.assertTrue(one_root.status(base)["fresh"])
                conn = sqlite3.connect(base / "engine_state/archaeology_ledger.db")
                conn.execute("INSERT INTO occurrence (content_sha256, root) VALUES (?, ?)",
                             ("f" * 64, "C:/Users/iamhu/Documents/ChatGPT/Root Brain/new"))
                conn.commit()
                conn.close()
                st = one_root.status(base)
                self.assertFalse(st["fresh"])
                self.assertFalse(st["ok"])
                self.assertFalse(st["checks"]["sources_current"])

    def test_weave_digest_change_makes_the_snapshot_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            with _weave_ok():
                one_root.run(base)
                (base / "engine_state/weave_runtime.json").write_text(
                    json.dumps({"digest": "e" * 64, "cycle": 8}), encoding="utf-8")
                self.assertFalse(one_root.status(base)["fresh"])


class OneRootWiring(unittest.TestCase):
    def test_godmode_carries_the_one_root_criterion_in_a_level_and_group(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("one_root_one_runtime", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        self.assertIn("one_root_one_runtime", members)
        self.assertEqual(len(members), len(set(members)))
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("one_root_one_runtime", godmode.GROUP)

    def test_trace_gap_carries_the_one_root_rule(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G07", rules)
        self.assertEqual(rules["G07"][4], "one_root_one_runtime")
        self.assertEqual(rules["G07"][1], "engine_state/weave_runtime.json")

    def test_steward_repairs_one_root_between_weave_and_trace_gap(self):
        from Core.recomposition import steward
        names = [a[0] for a in steward.ACTIONS]
        self.assertIn("one_root", names)
        self.assertLess(names.index("weave"), names.index("one_root"))
        self.assertLess(names.index("one_root"), names.index("trace_gap"))
        argv = dict((a, v) for a, v, _ in steward.ACTIONS)["one_root"]
        self.assertEqual(argv, ["one-root", "--action", "run"])


if __name__ == "__main__":
    unittest.main()
