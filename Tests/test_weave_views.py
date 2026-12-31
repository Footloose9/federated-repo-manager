"""Tests for the canonical weave view registry (Core/recomposition/weave_views.py).

Pure unit tests, no Blender and no estate mutation: they pin the view ids, the zoom ladder
camera contract, the machine wall tile grid, and the digest-stamped registry file that the
Blender view builder and the live add-on both consume.
"""
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import weave_views as wv


class WeaveViewsRegistryTests(unittest.TestCase):
    def test_registry_is_deterministic_and_json_serializable(self):
        a = wv.registry(digest="abc123", generated_utc="2026-01-01T00:00:00Z")
        b = wv.registry(digest="abc123", generated_utc="2026-01-01T00:00:00Z")
        self.assertEqual(a, b)
        self.assertEqual(a["schema"], wv.SCHEMA)
        self.assertEqual(a["engine"], wv.ENGINE)
        self.assertEqual(a["source_digest"], "abc123")
        json.dumps(a)

    def test_every_view_declares_a_complete_zoom_ladder(self):
        for view in wv.views():
            for key in ("id", "title", "question", "scene", "base_camera", "target",
                        "frame_width", "collections", "bands", "stage_collection"):
                self.assertIn(key, view, view["id"])
            self.assertTrue(view["collections"], view["id"])
            for cname in view["collections"]:
                self.assertIn(cname, wv.ALL_CONTENT_COLLECTIONS, (view["id"], cname))
            self.assertNotIn("FU_LIGHTS_CAMERA", view["collections"])
            for band, mult in wv.BANDS:
                spec = view["bands"][band]
                self.assertEqual(spec["camera"], "FU_CAM_%s_%s" % (view["id"].upper(), band.upper()))
                self.assertAlmostEqual(spec["scale"], view["frame_width"] * mult, places=2)
            scales = [view["bands"][b]["scale"] for b, _ in wv.BANDS]
            self.assertEqual(scales, sorted(scales), view["id"])

    def test_view_ids_are_unique(self):
        ids = [v["id"] for v in wv.views()]
        self.assertEqual(len(ids), len(set(ids)))
        scenes = [v["scene"] for v in wv.views()]
        self.assertEqual(len(scenes), len(set(scenes)))

    def test_stale_views_registry_marks_the_projection_not_fresh(self):
        import hashlib
        from Core.recomposition import weave
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            es = base / "engine_state"
            es.mkdir()
            (es / "estate_weave.blend").write_bytes(b"BLENDDATA")
            cur = weave.source_digest(base)
            blend_sha = hashlib.sha256(b"BLENDDATA").hexdigest()
            (es / "estate_weave_manifest.json").write_text(json.dumps({
                "source_digest": cur,
                "artifacts": {"blender_scene": {"sha256": blend_sha, "bytes": 9}},
            }), encoding="utf-8")
            (es / "weave_runtime.json").write_text(json.dumps({
                "digest": cur, "cycle": 1, "health_ok": True, "scene": {"objects": 1},
            }), encoding="utf-8")
            (es / "weave_live_status.json").write_text(json.dumps({
                "cycle": 1, "health": {"ok": True},
            }), encoding="utf-8")
            (es / "weave_views.json").write_text(json.dumps({"source_digest": "stale"}), encoding="utf-8")
            st = weave.status(base)
            self.assertTrue(st["checks"]["digest_current"])
            self.assertFalse(st["checks"]["views_registry_current"])
            self.assertFalse(st["fresh"])
            self.assertFalse(st["ok"])
            (es / "weave_views.json").write_text(json.dumps({"source_digest": cur}), encoding="utf-8")
            st = weave.status(base)
            self.assertTrue(st["checks"]["views_registry_current"])
            self.assertTrue(st["fresh"])
            self.assertTrue(st["ok"])

    def test_machine_wall_tiles_cover_every_view_on_one_plane(self):
        views = {v["id"] for v in wv.views()}
        wall = wv.registry()["machine_wall"]
        self.assertEqual(set(wall["order"]), views)
        tiles = wall["tiles"]
        self.assertEqual(len(tiles), len(views))
        self.assertEqual([t["view"] for t in tiles], wall["order"])
        centers = {(t["center"][0], t["center"][1]) for t in tiles}
        self.assertEqual(len(centers), len(tiles))
        for tile in tiles:
            self.assertEqual(tile["center"][2], wall["origin"][2])
            self.assertEqual(tile["width"], wall["tile_width"])
            self.assertEqual(tile["height"], wall["tile_height"])

    def test_describe_reports_freshness_against_the_runtime_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            es = base / "engine_state"
            es.mkdir()
            (es / "weave_runtime.json").write_text(json.dumps({"digest": "d1"}), encoding="utf-8")
            (es / "weave_views.json").write_text(json.dumps(wv.registry(digest="d0")), encoding="utf-8")
            st = wv.describe(base)
            self.assertTrue(st["present"])
            self.assertFalse(st["current"])
            self.assertEqual(st["source_digest"], "d0")
            self.assertEqual(st["runtime_digest"], "d1")
            self.assertTrue(st["note"])
            (es / "weave_views.json").write_text(json.dumps(wv.registry(digest="d1")), encoding="utf-8")
            st = wv.describe(base)
            self.assertTrue(st["current"])
            self.assertEqual(st["view_ids"], [v["id"] for v in wv.views()])
            self.assertEqual(len(st["machine_wall"]["tiles"]), len(wv.views()))

    def test_godmode_criterion_and_trace_gap_rule_are_registered(self):
        from Core.recomposition import godmode, trace_gap
        self.assertIn("weave_views_current", dict(godmode.CRITERIA))
        self.assertIn("weave_views_current", godmode.GROUP)
        l2 = [m for lid, _n, _q, m in godmode.LEVELS if lid == "L2"][0]
        self.assertIn("weave_views_current", l2)
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G10", rules)
        self.assertEqual(rules["G10"][1], "engine_state/weave_runtime.json")
        self.assertEqual(rules["G10"][2], "engine_state/weave_views.json")
        self.assertEqual(rules["G10"][4], "weave_views_current")

    def test_trace_gap_detects_a_stale_view_registry(self):
        import hashlib
        from Core.recomposition import trace_gap, weave
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            es = base / "engine_state"
            es.mkdir()
            (es / "estate_weave.blend").write_bytes(b"BLENDDATA")
            cur = weave.source_digest(base)
            blend_sha = hashlib.sha256(b"BLENDDATA").hexdigest()
            (es / "estate_weave_manifest.json").write_text(json.dumps({
                "source_digest": cur,
                "artifacts": {"blender_scene": {"sha256": blend_sha, "bytes": 9}},
            }), encoding="utf-8")
            (es / "weave_runtime.json").write_text(json.dumps({
                "digest": cur, "cycle": 1, "health_ok": True, "scene": {"objects": 1},
            }), encoding="utf-8")
            (es / "weave_live_status.json").write_text(json.dumps({
                "cycle": 1, "health": {"ok": True},
            }), encoding="utf-8")
            (es / "weave_views.json").write_text(json.dumps({"source_digest": "stale"}), encoding="utf-8")
            gaps = trace_gap.detect(base)
            self.assertIn("G10", [g["id"] for g in gaps])
            g10 = [g for g in gaps if g["id"] == "G10"][0]
            self.assertEqual(g10["kind"], "weave_views_drift")
            self.assertEqual(g10["predicted_criterion"], "weave_views_current")
            (es / "weave_views.json").write_text(json.dumps({"source_digest": cur}), encoding="utf-8")
            gaps = trace_gap.detect(base)
            self.assertNotIn("G10", [g["id"] for g in gaps])

    def test_cli_weave_views_prints_the_machine_view_index(self):
        import contextlib
        import io
        from Core.recomposition import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["weave", "--views"])
        self.assertEqual(rc, 0)
        doc = json.loads(buf.getvalue())
        self.assertEqual(doc["engine"], wv.ENGINE)
        self.assertEqual(doc["view_ids"], [v["id"] for v in wv.views()])
        self.assertIn("machine_wall", doc)
        self.assertIn("current", doc)

    def test_focus_views_are_generated_with_parents_and_bands(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            es = base / "engine_state"
            es.mkdir()
            (es / "fabrica_ultima_weave.json").write_text(json.dumps({
                "subsystems": {"ALPHA": {"id": "ALPHA", "name": "Alpha", "threads": ["t1", "t2"], "thread_count": 2},
                               "BETA": {"id": "BETA", "name": "Beta", "threads": ["t3"], "thread_count": 1}},
                "component_weave": {"relations": [
                    {"source": "COMP_A", "target": "COMP_B", "kind": "incoming_from"}]},
            }), encoding="utf-8")
            (es / "one_root.json").write_text(json.dumps({"location_families": [
                {"id": "FAM1", "label": "Live subtree", "census_labels": 10},
                {"id": "FAM2", "label": "Archive", "census_labels": 4},
                {"id": "FAM3", "label": "Quarantine", "census_labels": 2}]}), encoding="utf-8")
            (es / "priority_scores.json").write_text(json.dumps({"scores": {
                "COMP_A": {"priority_tier": "P0_IMMEDIATE", "priority_rank": 1, "priority_score": 50.0,
                           "stitch_type": "gold_primary"},
                "COMP_B": {"priority_tier": "P1_HIGH", "priority_rank": 2, "priority_score": 20.0,
                           "stitch_type": "silver_secondary"},
                "COMP_C": {"priority_tier": "P2_ROUTINE", "priority_rank": 3, "priority_score": 5.0,
                           "stitch_type": "copper_tier4"}}}), encoding="utf-8")
            focus = wv.build_focus(base)
            ids = [f["id"] for f in focus]
            self.assertEqual(ids.count("focus.subsystem.ALPHA"), 1)
            self.assertIn("focus.family.FAM1", ids)
            self.assertIn("focus.component.COMP_A", ids)
            for f in focus:
                self.assertEqual(sorted(f["bands"]), sorted(b for b, _ in wv.BANDS))
                for band, spec in f["bands"].items():
                    self.assertEqual(spec["camera"], "%s_%s" % (f["camera_prefix"], band.upper()))
                    self.assertLessEqual(len(spec["camera"]), 63)
                self.assertTrue(f["parent"])
                self.assertTrue(1 <= int(f["level"]) <= 2)
            comp_a = [f for f in focus if f["id"] == "focus.component.COMP_A"][0]
            self.assertEqual(comp_a["parent"], "core_weave")
            self.assertIn("COMP_B", comp_a["neighbors"])
            tree = wv.recursion_tree(focus)
            self.assertEqual(tree["root"], "overview")
            self.assertIn("0", tree["levels"])
            self.assertIn("1", tree["levels"])
            self.assertIn("2", tree["levels"])
            self.assertIn({"from": "core_weave", "to": "focus.subsystem.ALPHA"}, tree["edges"])

    def test_write_registry_includes_focus_views_and_recursion(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            es = base / "engine_state"
            es.mkdir()
            (es / "fabrica_ultima_weave.json").write_text(json.dumps({
                "subsystems": {"ONLY": {"id": "ONLY", "name": "Only", "threads": []}}}), encoding="utf-8")
            (es / "one_root.json").write_text(json.dumps({"location_families": []}), encoding="utf-8")
            (es / "priority_scores.json").write_text(json.dumps({"scores": {}}), encoding="utf-8")
            doc = json.loads(Path(wv.write_registry(base, digest="dg")).read_text(encoding="utf-8"))
            self.assertEqual(len(doc["focus_views"]), 1)
            self.assertEqual(doc["focus_views"][0]["id"], "focus.subsystem.ONLY")
            self.assertIn("1", doc["recursion"]["levels"])
            self.assertEqual(doc["bands"], [b for b, _ in wv.BANDS])
            self.assertEqual(len(doc["bands"]), 5)

    def test_hud_views_view_projects_the_registry(self):
        import importlib.util
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            "estate_operating_hud_views_test", root / "engine_state" / "estate_operating_hud.py")
        hud = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hud)
        with tempfile.TemporaryDirectory() as tmp:
            es = Path(tmp) / "engine_state"
            es.mkdir()
            (es / "weave_runtime.json").write_text(json.dumps({"digest": "d1"}), encoding="utf-8")
            focus = [{"id": "focus.subsystem.X", "title": "Subsystem — X", "level": 1,
                      "parent": "core_weave", "bands": {"meso": {"camera": "C"}}}]
            (es / "weave_views.json").write_text(json.dumps(wv.registry(digest="d1", focus_views=focus)),
                                                 encoding="utf-8")
            old = hud.ENGINE
            hud.ENGINE = es
            try:
                v = hud._weave_views_view()
            finally:
                hud.ENGINE = old
            self.assertTrue(v["current"])
            self.assertFalse(v["error"] if "error" in v else False)
            self.assertEqual([x["id"] for x in v["views"]], [x["id"] for x in wv.views()])
            self.assertEqual(v["focus_count"], 1)
            self.assertEqual(v["focus_levels"], [1])
            self.assertEqual(v["machine_wall"]["tiles"], wv.MACHINE_WALL["order"])
            self.assertEqual(len(v["marker_legend"]), len(wv.MARKER_LEGEND))

    def test_focus_camera_names_are_unique_when_slugs_collide(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            es = base / "engine_state"
            es.mkdir()
            (es / "fabrica_ultima_weave.json").write_text(json.dumps({"subsystems": {}}), encoding="utf-8")
            (es / "one_root.json").write_text(json.dumps({"location_families": [
                {"id": "fabricaultima_archive_r", "label": "Archive R"},
                {"id": "fabricaultima_archive_f", "label": "Archive F"}]}), encoding="utf-8")
            (es / "priority_scores.json").write_text(json.dumps({"scores": {}}), encoding="utf-8")
            focus = wv.build_focus(base)
            self.assertEqual(len(focus), 2)
            names = [spec["camera"] for f in focus for spec in f["bands"].values()]
            self.assertEqual(len(names), len(set(names)))
            for f in focus:
                for spec in f["bands"].values():
                    self.assertLessEqual(len(spec["camera"]), 63)

    def test_write_registry_is_stable_and_digest_stamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            path = Path(wv.write_registry(base, digest="d1"))
            first = path.read_text(encoding="utf-8")
            doc = json.loads(first)
            self.assertEqual(doc["source_digest"], "d1")
            self.assertTrue(doc.get("generated_utc"))
            # Same digest + same content: the generated_utc alone must not rewrite the file.
            wv.write_registry(base, digest="d1")
            self.assertEqual(path.read_text(encoding="utf-8"), first)
            # A moved digest rewrites the file and re-stamps it.
            wv.write_registry(base, digest="d2")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["source_digest"], "d2")


if __name__ == "__main__":
    unittest.main()
