"""Tests for advisory scope intents (Core/recomposition/scope_intents.py).

Synthetic repo only. They pin the file-level scope contract the HUD reads: claim with
overlap reporting, release by token, expiry purge, status adoption, and the criterion /
trace-gap / CLI wiring.
"""
import json
import tempfile
import time
import unittest
from pathlib import Path

from Core.recomposition import scope_intents

REPO = Path(__file__).resolve().parents[1]


class ScopeRules(unittest.TestCase):
    def test_norm_scope_is_repo_relative_forward_slash_and_lower(self):
        base = Path("C:/Users/x/Repo")
        self.assertEqual(scope_intents.norm_scope("C:\\Users\\x\\Repo\\Core\\Recomposition\\weave.py", base),
                         "core/recomposition/weave.py")
        self.assertEqual(scope_intents.norm_scope("./Core/", base), "core")
        self.assertEqual(scope_intents.norm_scope("  Core\\weave.py  ", base), "core/weave.py")

    def test_overlap_is_prefix_by_path_component(self):
        ov = scope_intents.scopes_overlap
        self.assertTrue(ov("core/recomposition/weave.py", "core/recomposition/weave.py"))
        self.assertTrue(ov("core/recomposition", "core/recomposition/weave.py"))
        self.assertTrue(ov("core/recomposition/weave.py", "CORE/RECOMPOSITION"))
        self.assertFalse(ov("core/recomposition/weave.py", "core/recomposition/weave_views.py"))
        self.assertFalse(ov("core/recom", "core/recomposition"))
        self.assertFalse(ov("", "core"))


class ScopeLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_absent_ledger_is_not_present_not_ok(self):
        st = scope_intents.status(self.base)
        self.assertFalse(st["present"])
        self.assertFalse(st["ok"])
        self.assertFalse(st["adopted"])
        self.assertEqual(st["counts"]["total"], 0)

    def test_claim_creates_ledger_and_marks_adopted(self):
        out = scope_intents.claim("hermes:s1", ["Core/recomposition/weave.py"], purpose="r287", base=self.base)
        self.assertTrue(out["ok"])
        self.assertTrue(out["created"])
        self.assertFalse(out["overlap"])
        self.assertEqual(out["conflicts"], [])
        self.assertEqual(len(out["release_token"]), 24)
        self.assertEqual(out["intent"]["state"], "active")
        self.assertEqual(out["intent"]["actor"], "hermes:s1")
        path, _lock = scope_intents._paths(self.base)
        self.assertTrue(path.is_file())
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], scope_intents.SCHEMA)
        self.assertEqual(len(doc["intents"]), 1)
        st = scope_intents.status(self.base)
        self.assertTrue(st["present"] and st["ok"] and st["adopted"])
        self.assertEqual(st["counts"], {"total": 1, "active": 1, "expired": 0, "released": 0, "overlaps": 0})
        self.assertEqual(st["active"][0]["actor"], "hermes:s1")

    def test_overlapping_claim_of_another_actor_reports_conflict(self):
        a = scope_intents.claim("hermes:s1", "Core/recomposition", purpose="inc A", base=self.base)
        b = scope_intents.claim("codex:w1", ["Core/recomposition/weave.py"], purpose="inc B", base=self.base)
        self.assertTrue(b["ok"])
        self.assertTrue(b["overlap"])  # reported, never blocks the claim
        self.assertEqual(len(b["conflicts"]), 1)
        self.assertEqual(b["conflicts"][0]["id"], a["intent"]["id"])
        self.assertEqual(b["conflicts"][0]["actor"], "hermes:s1")
        st = scope_intents.status(self.base)
        self.assertEqual(st["counts"]["overlaps"], 1)
        self.assertEqual(st["overlaps"][0]["actors"], ["hermes:s1", "codex:w1"])

    def test_same_actor_and_disjoint_scopes_do_not_conflict(self):
        scope_intents.claim("hermes:s1", "core/recomposition", base=self.base)
        again = scope_intents.claim("hermes:s1", "core/recomposition/weave.py", base=self.base)
        self.assertFalse(again["overlap"])
        other = scope_intents.claim("codex:w1", "Tests/test_scope_intents.py", base=self.base)
        self.assertFalse(other["overlap"])
        self.assertEqual(scope_intents.status(self.base)["counts"]["overlaps"], 0)

    def test_check_is_read_only(self):
        scope_intents.claim("hermes:s1", "core/recomposition", base=self.base)
        before = scope_intents.status(self.base)["counts"]
        res = scope_intents.check(["core/recomposition/weave.py"], actor="codex:w1", base=self.base)
        self.assertTrue(res["overlap"])
        self.assertEqual(len(res["conflicts"]), 1)
        self.assertEqual(scope_intents.status(self.base)["counts"], before)
        self.assertFalse(scope_intents.check(["core/archaeology"], actor="codex:w1", base=self.base)["overlap"])

    def test_release_requires_the_token_and_only_releases_once(self):
        out = scope_intents.claim("hermes:s1", "core/recomposition/weave.py", base=self.base)
        iid, token = out["intent"]["id"], out["release_token"]
        bad = scope_intents.release(iid, "0" * 24, base=self.base)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["status"], "not_released")
        self.assertEqual(scope_intents.status(self.base)["counts"]["active"], 1)
        good = scope_intents.release(iid, token, base=self.base)
        self.assertTrue(good["ok"])
        self.assertEqual(good["status"], "released")
        st = scope_intents.status(self.base)
        self.assertEqual(st["counts"]["active"], 0)
        self.assertEqual(st["counts"]["released"], 1)
        self.assertTrue(st["ok"])  # history keeps the ledger adopted
        self.assertFalse(scope_intents.release(iid, token, base=self.base)["ok"])

    def test_expired_intents_are_purged_and_reported(self):
        out = scope_intents.claim("hermes:s1", "core/recomposition", ttl_minutes=1, base=self.base)
        path, _lock = scope_intents._paths(self.base)
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["intents"][0]["expires_epoch"] = time.time() - 10
        path.write_text(json.dumps(doc), encoding="utf-8")
        st = scope_intents.status(self.base)
        self.assertEqual(st["counts"]["active"], 0)
        self.assertEqual(st["counts"]["expired"], 1)
        self.assertEqual(st["active"], [])
        self.assertTrue(st["ok"])
        self.assertTrue(out["release_token"])

    def test_missing_actor_or_scope_is_refused(self):
        self.assertFalse(scope_intents.claim("", "core", base=self.base)["ok"])
        self.assertFalse(scope_intents.claim("hermes:s1", [], base=self.base)["ok"])
        self.assertFalse(scope_intents.claim("hermes:s1", " , ", base=self.base)["ok"])


class ScopeWiring(unittest.TestCase):
    def test_ledger_file_matches_the_hud_contract(self):
        self.assertEqual(scope_intents.INTENTS_NAME, "estate_operating_hud_intents.json")
        self.assertEqual(scope_intents.SCHEMA, "fabrica.estate_operating_hud_intents.v1")
        self.assertIn("ADVISORY ONLY", scope_intents.AUTHORITY)

    def test_godmode_carries_the_scope_intents_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("scope_intents_adopted", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        self.assertIn("scope_intents_adopted", members)
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("scope_intents_adopted", godmode.GROUP)

    def test_trace_gap_carries_g11(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G11", rules)
        self.assertEqual(rules["G11"][4], "scope_intents_adopted")
        self.assertEqual(rules["G11"][1], "engine_state/estate_operating_hud_intents.json")
        self.assertEqual(rules["G11"][2], "engine_state/estate_operating_hud.json")

    def test_cli_exposes_the_scope_command(self):
        import contextlib
        import io
        from Core.recomposition import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["scope", "--action", "status"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out.get("engine"), "SCOPE_INTENTS_R001")


if __name__ == "__main__":
    unittest.main()
