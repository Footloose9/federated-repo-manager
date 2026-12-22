"""Tests for the recomposition loop: anchors, authority scope, classification."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from Core.archaeology.ledger import Ledger
from Core.recomposition import anchors, authority, loop

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.led = Ledger(self.root / "ledger.db")
        self.repo = self.root / "repo"
        (self.repo / "live").mkdir(parents=True)

    def tearDown(self):
        try:
            self.led._conn.close()
        except Exception:
            pass
        self.tmp.cleanup()

    def _occ(self, sha, path, *, root="", size=10):
        self.led.record_occurrence(sha, str(path), root=root, volume="C", size=size)


class AuthorityTests(_Base):
    def test_self_grant_is_delegated_not_authority(self):
        g = authority.self_grant("recomposition.classify", "sha256:" + SHA_A)
        self.assertEqual(g["kind"], "delegated_self_grant")
        self.assertFalse(g["widens_scope"])
        self.assertEqual(g["base"], authority.STANDING_AUTHORIZATION)
        self.assertEqual(len(g["grant_id"]), 24)

    def test_protected_effects_require_owner(self):
        for eff in ("delete.any", "overwrite.recorded_bytes", "move.historical_custody",
                    "apply.restoration_to_live", "execute.legacy_code", "widen.scope",
                    "amend.owner_constitution"):
            self.assertIn(eff, authority.PROTECTED_EFFECTS)
            with self.assertRaises(authority.OwnerGrantRequired):
                authority.self_grant(eff, "sha256:" + SHA_A)
        self.assertFalse(authority.PROTECTED_EFFECTS & authority.SELF_GRANTABLE_EFFECTS)

    def test_unknown_effect_is_not_self_granted(self):
        with self.assertRaises(authority.OwnerGrantRequired):
            authority.self_grant("anything.not.listed", "x")

    def test_request_owner_grant_records_open_request(self):
        did = authority.request_owner_grant(
            self.led, subject="sha256:" + SHA_A, effect="apply.restoration_to_live",
            rationale="would change live code", requested_scope="one file",
        )
        self.assertIsInstance(did, int)
        open_reqs = authority.open_grant_requests(self.led)
        self.assertEqual(len(open_reqs), 1)
        self.assertEqual(open_reqs[0]["effect"], "apply.restoration_to_live")
        self.assertEqual(open_reqs[0]["subject"], "sha256:" + SHA_A)
        with self.assertRaises(ValueError):
            authority.request_owner_grant(
                self.led, subject="x", effect="repo.read", rationale="not protected")

    def test_only_decision_table_written(self):
        self._occ(SHA_A, self.root / "elsewhere" / "a.txt")
        n_occ = self.led._conn.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0]
        authority.request_owner_grant(
            self.led, subject="sha256:" + SHA_A, effect="delete.any", rationale="r")
        self.assertEqual(self.led._conn.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0], n_occ)
        self.assertTrue((self.root / "elsewhere" / "a.txt").exists() is False)  # never created


class ClassifyTests(_Base):
    def _ctx(self):
        return loop.LoopContext(repo=str(self.repo), tracked=set(), name_owners={}, ref_root=[str(self.repo)])

    def test_active_in_runtime(self):
        f = self.repo / "live" / "a.py"
        f.write_text("x = 1\n", encoding="utf-8")
        self._occ(SHA_A, f, root=str(self.repo))
        ctx = loop.LoopContext(repo=str(self.repo), tracked={"live/a.py"}, name_owners={})
        res = loop.classify(loop.piece_facts(self.led, SHA_A), ctx, self.led)
        self.assertEqual(res["disposition"], "active_in_runtime")
        self.assertEqual(res["verdict"], "already_active")
        self.assertEqual(res["next_action"], "none_already_active")

    def test_live_referrer_lifts_candidate(self):
        (self.repo / "live" / "runner.py").write_text(
            'NAME = "lost_feature_alpha.py"\n', encoding="utf-8")
        self._occ(SHA_B, "F:/elsewhere/lost_feature_alpha.py", root="F:/elsewhere")
        res = loop.classify(loop.piece_facts(self.led, SHA_B), self._ctx(), self.led)
        self.assertEqual(res["disposition"], "live_code_dependency_missing")
        self.assertEqual(res["next_action"], "stage_disposable_clone")
        self.assertTrue(any(r.lower().endswith("live/runner.py") for r in res["basis"]["referrers"]))

    def test_record_surface_path_is_not_active(self):
        f = self.repo / "_retired_mirrors" / "x.py"
        f.parent.mkdir(parents=True)
        f.write_text("old\n", encoding="utf-8")
        self._occ(SHA_A, f, root=str(self.repo))
        ctx = loop.LoopContext(repo=str(self.repo), tracked={"_retired_mirrors/x.py"},
                               name_owners={}, ref_root=[str(self.repo)])
        res = loop.classify(loop.piece_facts(self.led, SHA_A), ctx, self.led)
        self.assertNotEqual(res["disposition"], "active_in_runtime")

    def test_policy_retired(self):
        self._occ(SHA_C, "R:/FabricaUltima/quarantine/Objects/abc.bin", root="R:/FabricaUltima")
        res = loop.classify(loop.piece_facts(self.led, SHA_C), self._ctx(), self.led)
        self.assertEqual(res["disposition"], "retired_by_policy")
        self.assertEqual(res["next_action"], "none_archived_by_policy")

    def test_ambiguous_basename_not_referrer_evidence(self):
        (self.repo / "live" / "runner.py").write_text('NAME = "lost_feature_alpha.py"\n', encoding="utf-8")
        self._occ(SHA_B, "F:/elsewhere/lost_feature_alpha.py", root="F:/elsewhere")
        ctx = loop.LoopContext(repo=str(self.repo), tracked=set(),
                               name_owners={"lost_feature_alpha.py": 2}, ref_root=[str(self.repo)])
        res = loop.classify(loop.piece_facts(self.led, SHA_B), ctx, self.led)
        self.assertEqual(res["disposition"], "archived_elsewhere_no_live_use")

    def test_unversioned_copy_in_repo(self):
        self._occ(SHA_A, self.repo / "notes.txt", root=str(self.repo))
        res = loop.classify(loop.piece_facts(self.led, SHA_A), self._ctx(), self.led)
        self.assertEqual(res["disposition"], "unversioned_live_copy")
        self.assertEqual(res["next_action"], "flag_unversioned")

    def test_present_untracked_referenced_file_is_unversioned_not_missing(self):
        f = self.repo / "engine_state" / "cycle_count.json"
        f.parent.mkdir(parents=True)
        f.write_text("{}", encoding="utf-8")
        (self.repo / "live" / "reader.py").write_text('p = "cycle_count.json"\n', encoding="utf-8")
        self._occ(SHA_A, f, root=str(self.repo))
        res = loop.classify(loop.piece_facts(self.led, SHA_A), self._ctx(), self.led)
        self.assertEqual(res["disposition"], "unversioned_live_copy")

    def test_external_present_referenced_file_is_active_not_missing(self):
        ext = self.root / "outside" / "live_anchor.json"
        ext.parent.mkdir(parents=True)
        ext.write_text("{}", encoding="utf-8")
        (self.repo / "live" / "reader.py").write_text('p = "live_anchor.json"\n', encoding="utf-8")
        self._occ(SHA_A, ext, root=str(ext.parent))
        res = loop.classify(loop.piece_facts(self.led, SHA_A), self._ctx(), self.led)
        self.assertEqual(res["disposition"], "active_in_runtime")
        self.assertIn(str(ext).replace("\\", "/"), res["basis"]["external_active_paths"])

    def test_policy_retirement_wins_over_a_referrer(self):
        q = self.repo / "_retired_mirrors" / "old_tool_alpha.py"
        q.parent.mkdir(parents=True)
        q.write_text("x = 1\n", encoding="utf-8")
        (self.repo / "live" / "runner.py").write_text('m = "old_tool_alpha.py"\n', encoding="utf-8")
        self._occ(SHA_A, q, root=str(self.repo))
        res = loop.classify(loop.piece_facts(self.led, SHA_A), self._ctx(), self.led)
        self.assertEqual(res["disposition"], "retired_by_policy")

    def test_custody_only(self):
        self._occ(SHA_B, "F:/archive/thing.txt", root="F:/archive")
        res = loop.classify(loop.piece_facts(self.led, SHA_B), self._ctx(), self.led)
        self.assertEqual(res["disposition"], "archived_elsewhere_no_live_use")
        self.assertEqual(res["next_action"], "none_kept_in_custody")


class LoopTests(_Base):
    def test_run_is_resumable_and_idempotent(self):
        f = self.repo / "live" / "a.py"
        f.write_text("x = 1\n", encoding="utf-8")
        self._occ(SHA_A, f, root=str(self.repo))
        self._occ(SHA_B, "F:/archive/other.txt", root="F:/archive")
        ctx = loop.LoopContext(repo=str(self.repo), tracked={"live/a.py"},
                               name_owners={}, ref_root=[str(self.repo)])
        r1 = loop.run(self.led, max_pieces=1, ctx=ctx)
        self.assertEqual(r1["processed"], 1)
        self.assertEqual(r1["pending_after"], 1)
        r2 = loop.run(self.led, max_pieces=10, ctx=ctx)
        self.assertEqual(r2["processed"], 1)
        self.assertEqual(r2["pending_after"], 0)
        r3 = loop.run(self.led, max_pieces=10, ctx=ctx)
        self.assertEqual(r3["processed"], 0)
        rows = self.led._conn.execute(
            "SELECT subject, disposition, basis, actor FROM decision ORDER BY id").fetchall()
        self.assertEqual(len(rows), 2)
        basis = json.loads(rows[0]["basis"])
        self.assertTrue(basis["classification_only"])
        self.assertEqual(basis["applied_effect"], "none")
        self.assertEqual(len(basis["grants"]), 2)
        self.assertEqual(basis["anchors"]["governing"], "SPARTAN_300_AGENTS.md")
        self.assertEqual(rows[0]["actor"], "recomposition")
        # occurrences untouched
        self.assertEqual(self.led._conn.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0], 2)

    def test_status_reports_tally(self):
        self._occ(SHA_B, "F:/archive/other.txt", root="F:/archive")
        ctx = loop.LoopContext(repo=str(self.repo), tracked=set(), name_owners={}, ref_root=[str(self.repo)])
        loop.run(self.led, max_pieces=5, ctx=ctx)
        st = loop.status(self.led)
        self.assertEqual(st["pieces_total"], 1)
        self.assertEqual(st["pieces_decided"], 1)
        self.assertEqual(st["pieces_pending"], 0)
        self.assertEqual(st["tally"]["archived_elsewhere_no_live_use"], 1)
        self.assertEqual(st["open_grant_requests"], 0)


class AnchorTests(unittest.TestCase):
    def test_truth_definition_is_the_owner_statement(self):
        self.assertIn("one unknowable truth", anchors.TRUTH_DEFINITION_CURRENT)
        self.assertIn("capital T", anchors.TRUTH_DEFINITION_CURRENT)
        self.assertIn("authority stems from me", anchors.AUTHORITY_ORIGIN_CURRENT)
        self.assertEqual(len(anchors.OWNER_STATEMENTS_SHA256), 64)
        self.assertTrue(any("Lies are actually emanations of the truth" in s
                            for s in anchors.TRUTH_EXCERPTS_HISTORICAL))

    def test_derived_values_align_with_owner_ranks(self):
        ranks = [v["rank"] for v in anchors.DERIVED_VALUE_ORDER]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(len(ranks), len(set(ranks)))
        self.assertIn("owner Rank 0", anchors.DERIVED_VALUE_ORDER[0]["derived_from"])

    def test_live_entrypoint_anchor_verifies(self):
        res = {r["role"]: r for r in anchors.verify()}
        live = res["live_governing_entrypoint"]
        self.assertTrue(live["ok"], live)
        self.assertEqual(live["missing_phrases"], [])


if __name__ == "__main__":
    unittest.main()
