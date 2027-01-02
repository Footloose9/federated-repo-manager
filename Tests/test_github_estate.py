"""Tests for the read-only GitHub estate inventory/mirror manifest."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core.recomposition import github_estate as g


def _repo(recs):
    return [{k: r.get(k) for k in ("name", "full_name", "private", "fork", "archived", "size",
                                   "language", "pushed_at", "default_branch", "clone_url")}
            for r in recs] if recs and "size" in recs[0] else recs


class TestInventory(unittest.TestCase):
    def test_inventory_writes_sorted_metadata_without_secrets(self):
        pages = [{"name": "zeta", "full_name": "u/zeta", "private": True, "size": 5,
                  "default_branch": "main", "clone_url": "https://github.com/u/zeta.git"},
                 {"name": "alpha", "full_name": "u/alpha", "private": False, "size": 1,
                  "default_branch": "main", "clone_url": "https://github.com/u/alpha.git"}]
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with mock.patch.object(g, "INVENTORY", tmp / "inv.json"), \
                 mock.patch.object(g, "_api_pages", return_value=pages):
                res = g.inventory(tmp)
            self.assertTrue(res["ok"])
            self.assertEqual((res["repositories"], res["private"], res["public"]), (2, 1, 1))
            data = json.loads((tmp / "engine_state" / "github_inventory.json").read_text())
            self.assertEqual([r["name"] for r in data["repositories"]], ["alpha", "zeta"])
            text = json.dumps(data)
            for bad in ("token", "password", "gho_", "github_pat"):
                self.assertNotIn(bad, text.lower())

    def test_status_without_inventory_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = g.status(tmp)
            self.assertFalse(st["ok"])


class TestStatus(unittest.TestCase):
    def test_missing_and_stale_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inv = {"account": "u", "observed_at": "2026-01-02T00:00:00Z",
                   "repositories": [{"name": "a", "private": False}, {"name": "b", "private": True}]}
            md = tmp / "mirror.git"
            md.mkdir()
            mir = {"mirror_root": str(tmp), "mirrors": {"a": {"path": str(md),
                                                              "fetched_at": "2026-01-01T00:00:00Z"}}}
            (tmp / "engine_state").mkdir()
            (tmp / "engine_state" / "github_inventory.json").write_text(json.dumps(inv))
            (tmp / "engine_state" / "github_mirrors.json").write_text(json.dumps(mir))
            st = g.status(tmp)
            self.assertFalse(st["ok"])
            self.assertEqual(st["missing"], ["b"])
            self.assertEqual(st["stale"], ["a"])
            self.assertEqual(st["mirrored"], 1)


class TestMirror(unittest.TestCase):
    def test_mirror_records_head_and_keeps_other_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "root"
            (tmp / "engine_state").mkdir()
            inv = {"account": "u", "observed_at": "2026-01-02T00:00:00Z",
                   "repositories": [{"name": "a", "full_name": "u/a", "private": False,
                                     "clone_url": "https://github.com/u/a.git"}]}
            (tmp / "engine_state" / "github_inventory.json").write_text(json.dumps(inv))
            old = {"account": "u", "mirror_root": "old", "mirrors": {"keep": {"path": "x", "fetched_at": "t"}}}
            (tmp / "engine_state" / "github_mirrors.json").write_text(json.dumps(old))

            def fake_stream(cmd, **kw):
                if cmd[:2] == ["git", "clone"]:
                    Path(cmd[-1]).mkdir(parents=True, exist_ok=True)
                if "rev-parse" in cmd:
                    return mock.Mock(returncode=0, stdout="abc123\n", stderr="", stalled=False)
                return mock.Mock(returncode=0, stdout="", stderr="", stalled=False)

            with mock.patch.object(g, "MIRRORS", tmp / "engine_state" / "github_mirrors.json"), \
                 mock.patch.object(g, "_git_auth_env", return_value={}), \
                 mock.patch.object(g, "run_stream", side_effect=fake_stream) as run:
                res = g.mirror(tmp, dest=root, only=["a"])
            self.assertTrue(res["ok"], res)
            now = json.loads((tmp / "engine_state" / "github_mirrors.json").read_text())
            self.assertEqual(now["mirrors"]["a"]["head"], "abc123")
            self.assertIn("keep", now["mirrors"])  # untouched when --only is used

            def fake_stream2(cmd, **kw):
                if "rev-parse" in cmd:
                    return mock.Mock(returncode=0, stdout="def456\n", stderr="", stalled=False)
                return mock.Mock(returncode=0, stdout="", stderr="", stalled=False)

            with mock.patch.object(g, "MIRRORS", tmp / "engine_state" / "github_mirrors.json"), \
                 mock.patch.object(g, "_git_auth_env", return_value={}), \
                 mock.patch.object(g, "run_stream", side_effect=fake_stream2) as run2:
                res = g.mirror(tmp, dest=root)
            self.assertTrue(res["ok"], res)
            self.assertEqual(json.loads((tmp / "engine_state" / "github_mirrors.json").read_text())
                             ["mirrors"]["a"]["head"], "def456")
            self.assertTrue(any("remote" in c.args[0] for c in run2.call_args_list))

    def test_mirror_without_inventory_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                g.mirror(tmp, dest=tmp)


class TestLevels(unittest.TestCase):
    def test_levels_cover_every_criterion_exactly_once(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        lv = [i for _, _, _, members in godmode.LEVELS for i in members]
        self.assertEqual(len(lv), len(set(lv)))
        self.assertEqual(set(lv), set(ids))


if __name__ == "__main__":
    unittest.main()
