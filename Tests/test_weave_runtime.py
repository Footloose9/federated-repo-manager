"""Tests for the deterministic weave projection runtime (Core/recomposition/weave.py).

Pure unit tests over a synthetic repo root: no Blender, no subprocess, no mutation of the
real estate. They pin the canonical-digest contract (timestamp-free, content-addressed) and
the freshness checks consumed by godmode / trace-gap / steward.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import weave

INPUTS = {
    "engine_state/components.json": {"components": {"c1": {"id": "c1"}}},
    "engine_state/morphisms.json": {"morphisms": []},
    "engine_state/duplicate_report.json": {"families": []},
    "engine_state/weave_hierarchy.json": {"families": []},
    "engine_state/weave_lenses.json": {"lenses": []},
    "launch_pad_mapping.json": {"mappings": {}},
    "engine_state/fabrica_ultima_weave.json": {"generated_utc": "2026-12-27T00:00:00Z",
                                               "threads": {"t": {"source_mtime": 1}}},
    "engine_state/priority_scores.json": {"generated_utc": "2026-12-27T00:00:00Z",
                                          "scores": {}},
    "engine_state/conservation_ledger.json": {"generated_utc": "2026-12-27T00:00:00Z",
                                              "observations": []},
}


def _write_repo(base: Path) -> None:
    for rel, obj in INPUTS.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj), encoding="utf-8")
    es = base / "engine_state"
    (es / "estate_weave.blend").write_bytes(b"BLENDDATA")


def _publish(base: Path, digest: str, cycle: int = 1, health: bool = True) -> None:
    """Write a manifest + runtime + live status consistent with ``digest`` for the fake blend."""
    es = base / "engine_state"
    blend_sha = hashlib.sha256((es / "estate_weave.blend").read_bytes()).hexdigest()
    (es / "estate_weave_manifest.json").write_text(json.dumps({
        "schema": weave.MANIFEST_SCHEMA, "source_digest": digest,
        "artifacts": {"blender_scene": {"sha256": blend_sha, "bytes": 9}},
    }), encoding="utf-8")
    (es / "weave_runtime.json").write_text(json.dumps({
        "schema": weave.RUNTIME_SCHEMA, "engine": weave.ENGINE, "digest": digest,
        "cycle": cycle, "health_ok": bool(health), "scene": {"objects": 1},
        "generated_utc": "2026-12-27T00:00:00Z",
    }), encoding="utf-8")
    (es / "weave_live_status.json").write_text(json.dumps({
        "cycle": cycle, "health": {"ok": bool(health)},
    }), encoding="utf-8")


class WeaveDigestContract(unittest.TestCase):
    def test_digest_is_content_addressed_and_stamp_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            d1 = weave.source_digest(base)
            # restamp volatile fields: digest must not move
            weave_doc = base / "engine_state/fabrica_ultima_weave.json"
            doc = json.loads(weave_doc.read_text(encoding="utf-8"))
            doc["generated_utc"] = "2027-01-01T00:00:00Z"
            doc["threads"]["t"]["source_mtime"] = 999
            weave_doc.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(d1, weave.source_digest(base))
            # semantic change moves the digest
            comps = base / "engine_state/components.json"
            comps.write_text(json.dumps({"components": {"c1": {}, "c2": {}}}), encoding="utf-8")
            self.assertNotEqual(d1, weave.source_digest(base))

    def test_live_cycle_counter_does_not_move_the_digest(self):
        # conservation_ledger.observations carries live per-cycle counters (engine cycles):
        # bookkeeping, not weave state — an idle estate must keep a stable digest.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            d1 = weave.source_digest(base)
            led = base / "engine_state/conservation_ledger.json"
            led.write_text(json.dumps({"generated_utc": "2026-12-27T00:00:00Z",
                                       "observations": [{"metric": "cycles", "value": 9999}],
                                       "high_water": {"cycles": 9999}}),
                           encoding="utf-8")
            self.assertEqual(d1, weave.source_digest(base))
            # a real reconciliation change is semantic and does move the digest
            led.write_text(json.dumps({"generated_utc": "2026-12-27T00:00:00Z",
                                       "observations": [{"metric": "cycles", "value": 9999}],
                                       "reconciliations": [{"id": "R-NEW"}]}), encoding="utf-8")
            self.assertNotEqual(d1, weave.source_digest(base))

    def test_weave_conservation_high_water_does_not_move_the_digest(self):
        # fabrica_ultima_weave.json embeds a conservation summary whose high-water counters
        # grow with live engine activity; it is bookkeeping, not weave structure.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            d1 = weave.source_digest(base)
            wf = base / "engine_state/fabrica_ultima_weave.json"
            doc = json.loads(wf.read_text(encoding="utf-8"))
            doc["conservation"] = {"high_water": {"treasure_lineage_entries": 999},
                                   "file": "engine_state/conservation_ledger.json"}
            wf.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(d1, weave.source_digest(base))
            # a structural change (threads) does move the digest
            doc["threads"]["t2"] = {"path": "Core/x.py"}
            wf.write_text(json.dumps(doc), encoding="utf-8")
            self.assertNotEqual(d1, weave.source_digest(base))

    def test_missing_input_is_part_of_the_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            d1 = weave.source_digest(base)
            (base / "launch_pad_mapping.json").unlink()
            self.assertNotEqual(d1, weave.source_digest(base))


class WeaveStatusChecks(unittest.TestCase):
    def test_absent_runtime_is_not_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            st = weave.status(base)
            self.assertFalse(st["present"])
            self.assertFalse(st["ok"])
            self.assertFalse(st["fresh"])

    def test_current_projection_is_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            digest = weave.source_digest(base)
            _publish(base, digest)
            st = weave.status(base)
            self.assertTrue(st["ok"], st)
            self.assertTrue(st["fresh"])
            self.assertTrue(all(st["checks"].values()), st["checks"])

    def test_estate_change_makes_projection_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            digest = weave.source_digest(base)
            _publish(base, digest)
            comps = base / "engine_state/components.json"
            comps.write_text(json.dumps({"components": {"c1": {}, "c9": {}}}), encoding="utf-8")
            st = weave.status(base)
            self.assertFalse(st["fresh"])
            self.assertFalse(st["ok"])
            self.assertFalse(st["checks"]["digest_current"])
            self.assertTrue(st["checks"]["scene_matches_manifest"])

    def test_scene_not_matching_manifest_is_not_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            digest = weave.source_digest(base)
            _publish(base, digest)
            (base / "engine_state/estate_weave.blend").write_bytes(b"TAMPERED")
            st = weave.status(base)
            self.assertFalse(st["checks"]["scene_matches_manifest"])
            self.assertFalse(st["fresh"])
            self.assertFalse(st["ok"])

    def test_live_health_failure_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            digest = weave.source_digest(base)
            _publish(base, digest)
            (base / "engine_state/weave_live_status.json").write_text(
                json.dumps({"cycle": 1, "health": {"ok": False}}), encoding="utf-8")
            st = weave.status(base)
            self.assertTrue(st["fresh"])
            self.assertFalse(st["checks"]["live_health_ok"])
            self.assertFalse(st["ok"])

    def test_live_cycle_mismatch_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_repo(base)
            digest = weave.source_digest(base)
            _publish(base, digest, cycle=3)
            (base / "engine_state/weave_live_status.json").write_text(
                json.dumps({"cycle": 2, "health": {"ok": True}}), encoding="utf-8")
            st = weave.status(base)
            self.assertFalse(st["checks"]["live_cycle_match"])
            self.assertFalse(st["ok"])


class WeaveRuntimeContract(unittest.TestCase):
    def test_engine_id_and_authority_are_declared(self):
        self.assertEqual(weave.ENGINE, "WEAVE_PROJECTION_RUNTIME_R001")
        self.assertIn("NONE", weave.AUTHORITY)
        self.assertIn("SPARTAN_300_AGENTS.md", weave.AUTHORITY)
        self.assertEqual(weave.VOLATILE_KEYS, frozenset({"generated_utc", "source_mtime"}))

    def test_godmode_carries_the_weave_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("weave_projection_current", ids)
        self.assertEqual(len(ids), len(set(ids)))

    def test_trace_gap_carries_the_weave_rule(self):
        from Core.recomposition import trace_gap
        ids = [r[0] for r in trace_gap.RULES]
        self.assertIn("G06", ids)

    def test_steward_repairs_weave_before_trace_gap(self):
        from Core.recomposition import steward
        names = [a[0] for a in steward.ACTIONS]
        self.assertIn("weave", names)
        self.assertLess(names.index("weave"), names.index("trace_gap"))


if __name__ == "__main__":
    unittest.main()
