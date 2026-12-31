"""Tests for weave refresh efficiency and single-flight behaviour (Core/recomposition/weave.py).

Synthetic repo only: no Blender, no real estate. They pin the idle fast-path (no builder
pass when inputs, digest, views, manifest, scene and live layer all agree), the separate
builder-input digest, and the non-blocking busy-lock result the engine cycle hook relies on.
"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


def _write_ready(base: Path) -> str:
    """A repo whose published projection fully agrees with its inputs; returns its digest."""
    for rel, obj in INPUTS.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj), encoding="utf-8")
    es = base / "engine_state"
    (es / "estate_weave.blend").write_bytes(b"BLENDDATA")
    (es / "weave_build.py").write_text("# synthetic builder\n", encoding="utf-8")
    (es / "weave_live.py").write_text("# synthetic live layer\n", encoding="utf-8")
    digest = weave.source_digest(base)
    inputs = weave.inputs_digest(base)
    blend_sha = hashlib.sha256((es / "estate_weave.blend").read_bytes()).hexdigest()
    (es / "estate_weave_manifest.json").write_text(json.dumps({
        "schema": weave.MANIFEST_SCHEMA, "source_digest": digest,
        "artifacts": {"blender_scene": {"sha256": blend_sha, "bytes": 9}},
    }), encoding="utf-8")
    (es / "weave_runtime.json").write_text(json.dumps({
        "schema": weave.RUNTIME_SCHEMA, "engine": weave.ENGINE, "digest": digest,
        "inputs_digest": inputs, "inputs_stamp": weave._inputs_stamp(base),
        "cycle": 7, "health_ok": True, "scene": {"objects": 1},
        "generated_utc": "2026-12-27T00:00:00Z",
    }), encoding="utf-8")
    (es / "weave_live_status.json").write_text(json.dumps({
        "cycle": 7, "health": {"ok": True},
    }), encoding="utf-8")
    return digest


class WeaveInputsDigest(unittest.TestCase):
    def test_inputs_digest_ignores_builder_outputs_but_sees_source_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_ready(base)
            src0, in0 = weave.source_digest(base), weave.inputs_digest(base)
            # a builder output changes: source digest moves, inputs digest does not
            p = base / "engine_state/fabrica_ultima_weave.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            doc["threads"]["t2"] = {"source_mtime": 2}
            p.write_text(json.dumps(doc), encoding="utf-8")
            self.assertNotEqual(weave.source_digest(base), src0)
            self.assertEqual(weave.inputs_digest(base), in0)
            # a real source input changes: both move
            p = base / "engine_state/components.json"
            p.write_text(json.dumps({"components": {"c1": {"id": "c1"}, "c2": {"id": "c2"}}}),
                         encoding="utf-8")
            self.assertNotEqual(weave.inputs_digest(base), in0)

    def test_builder_outputs_are_exactly_the_three_projection_files(self):
        self.assertEqual(set(weave.BUILDER_OUTPUTS),
                         {"engine_state/fabrica_ultima_weave.json",
                          "engine_state/priority_scores.json",
                          "engine_state/conservation_ledger.json"})
        self.assertTrue(set(weave.SOURCE_INPUTS).isdisjoint(weave.BUILDER_OUTPUTS))
        self.assertEqual(set(weave.SOURCE_INPUTS) | set(weave.BUILDER_OUTPUTS),
                         set(weave.INPUT_FILES))


class WeaveIdleFastPath(unittest.TestCase):
    def test_idle_refresh_skips_the_builder_entirely(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            digest = _write_ready(base)
            with mock.patch.object(weave, "_run", side_effect=AssertionError("builder ran")):
                out = weave.refresh(base, scene=True)
            self.assertTrue(out["ok"])
            self.assertFalse(out["changed"])
            self.assertTrue(out.get("skipped_build"))
            self.assertTrue(out.get("stat_fast_path"))
            self.assertEqual(out["digest"], digest)

    def test_changed_input_defeats_the_fast_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_ready(base)
            p = base / "engine_state/components.json"
            p.write_text(json.dumps({"components": {"c9": {"id": "c9"}}}), encoding="utf-8")
            calls = []

            def fake_run(cmd, **kw):
                calls.append(cmd)
                raise RuntimeError("stop after first builder call")

            with mock.patch.object(weave, "_run", side_effect=fake_run):
                with self.assertRaises(RuntimeError):
                    weave.refresh(base, scene=True)
            self.assertEqual(len(calls), 1)

    def test_stale_views_registry_is_restamped_without_a_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            digest = _write_ready(base)
            vp = base / "engine_state/weave_views.json"
            vp.write_text(json.dumps({"source_digest": "0" * 64}), encoding="utf-8")
            with mock.patch.object(weave, "_run", side_effect=AssertionError("builder ran")):
                out = weave.refresh(base, scene=True)
            self.assertTrue(out["ok"])
            self.assertFalse(out["changed"])
            self.assertTrue(out.get("views_registry_restamped"))
            self.assertEqual(json.loads(vp.read_text(encoding="utf-8"))["source_digest"], digest)


    def test_missing_inputs_digest_is_stamped_and_the_next_refresh_fast_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            digest = _write_ready(base)
            rt_path = base / "engine_state/weave_runtime.json"
            rt = json.loads(rt_path.read_text(encoding="utf-8"))
            rt.pop("inputs_digest")
            rt_path.write_text(json.dumps(rt), encoding="utf-8")
            (base / "engine_state/weave_views.json").write_text(
                json.dumps({"source_digest": "0" * 64}), encoding="utf-8")

            class _OK:
                returncode = 0
                stdout = ""
                stderr = ""

            with mock.patch.object(weave, "_run", return_value=_OK()):
                out = weave.refresh(base, scene=True)
            self.assertTrue(out["ok"])
            self.assertFalse(out["changed"])
            self.assertEqual(json.loads(rt_path.read_text(encoding="utf-8"))["inputs_digest"],
                             weave.inputs_digest(base))
            views = json.loads((base / "engine_state/weave_views.json").read_text(encoding="utf-8"))
            self.assertEqual(views["source_digest"], digest)
            # the stamp makes the next idle refresh take the fast path (builder not called)
            with mock.patch.object(weave, "_run", side_effect=AssertionError("builder ran")):
                out2 = weave.refresh(base, scene=True)
            self.assertTrue(out2.get("skipped_build"))


class WeaveBusyLock(unittest.TestCase):
    def test_busy_lock_returns_a_benign_skip_instead_of_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            digest = _write_ready(base)
            lock = base / "engine_state/weave_refresh.lock"
            lock.write_text(str(os.getpid()), encoding="utf-8")
            try:
                out = weave.refresh(base, scene=True, wait_s=0.05)
            finally:
                lock.unlink(missing_ok=True)
            self.assertTrue(out["ok"])
            self.assertTrue(out.get("skipped"))
            self.assertFalse(out["changed"])
            self.assertEqual(out["stage"], "lock_busy")
            self.assertEqual(out["digest"], digest)

    def test_lock_is_released_after_a_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _write_ready(base)
            weave.refresh(base, scene=True)  # fast path, but under the lock
            self.assertFalse((base / "engine_state/weave_refresh.lock").exists())


if __name__ == "__main__":
    unittest.main()
