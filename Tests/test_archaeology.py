"""Archaeology fabric tests: occurrence ledger, event stream, resolver,
capability inventory, disposition planner, retirement plan, engine hook."""
import json
import os
import tempfile
import types
import unittest
from pathlib import Path

import _test_state  # noqa: F401  (isolates engine state base)

from Core.archaeology.ledger import Ledger, default_ledger_path
from Core.archaeology.observer import ArchaeologyObserver
from Core.archaeology import resolver, planner, retirement, capabilities, cohort
from Core.archaeology.backfill import store_identity_report


class _Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="arch_test_")
        self.dir = Path(self._td.name)
        self.ledger = Ledger(self.dir / "ledger.db")

    def tearDown(self):
        self.ledger.close()
        self._td.cleanup()


class TestLedgerAndObserver(_Tmp):
    def test_decision_subject_is_indexed(self):
        names = {r[0] for r in self.ledger._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='decision'")}
        self.assertIn("idx_dec_subject", names)

    def test_copy_is_an_occurrence_not_a_new_content(self):
        obs = ArchaeologyObserver(self.ledger, roots=[str(self.dir / "a")])
        h = "a" * 64
        obs.note(str(self.dir / "a" / "one.txt"), h, size=3, outcome="registered")
        obs.note(str(self.dir / "a" / "two.txt"), h, size=3, outcome="dup_hash")
        res = obs.flush(ts=100.0)
        self.assertEqual(res["new"], 2)
        c = self.ledger.counts()
        self.assertEqual(c["occurrences"], 2)
        self.assertEqual(c["distinct_hashes"], 1)
        self.assertEqual(c["redundant_occurrences"], 1)
        self.assertEqual(c["events"], 2)  # one occurrence.new per path

    def test_reobserve_is_idempotent_and_appends_no_event(self):
        obs = ArchaeologyObserver(self.ledger, roots=[str(self.dir)])
        h = "b" * 64
        obs.note(str(self.dir / "f.txt"), h, outcome="registered")
        obs.flush(ts=1.0)
        obs.note(str(self.dir / "f.txt"), h, outcome="registered")
        res = obs.flush(ts=2.0)
        self.assertEqual(res, {"noted": 1, "new": 0, "modified": 0, "duplicate": 1})
        self.assertEqual(self.ledger.counts()["occurrences"], 1)
        self.assertEqual(self.ledger.counts()["events"], 1)

    def test_modification_keeps_history_and_emits_event(self):
        obs = ArchaeologyObserver(self.ledger, roots=[str(self.dir)])
        p = str(self.dir / "m.py")
        obs.note(p, "c" * 64, outcome="registered")
        obs.flush(ts=10.0)
        obs.note(p, "d" * 64, outcome="registered")
        res = obs.flush(ts=20.0)
        self.assertEqual(res["modified"], 1)
        lineage = resolver.path_lineage(self.ledger, p.replace("\\", "/"))
        self.assertEqual(len(lineage), 2)  # old row kept (historical truth)
        self.assertEqual(self.ledger.current_for_path(p.replace("\\", "/"))["content_sha256"],
                         "d" * 64)
        ev = self.ledger.events(kind="occurrence.modified")
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["detail"]["previous_sha256"], "c" * 64)

    def test_identity_report_groups_occurrences(self):
        obs = ArchaeologyObserver(self.ledger, roots=[str(self.dir)])
        obs.note(str(self.dir / "x.txt"), "e" * 64, outcome="registered")
        obs.note(str(self.dir / "y.txt"), "e" * 64, outcome="dup_hash")
        obs.flush(ts=1.0)
        rep = resolver.identity_report(self.ledger, "e" * 64)
        self.assertEqual(rep["occurrences"], 2)
        self.assertEqual(len(rep["paths"]), 2)

    def test_default_ledger_path_is_test_isolated(self):
        p = default_ledger_path()
        self.assertTrue(str(p).startswith(os.environ["FABRICA_TEST_STATE_BASE"]), p)

    def test_cycle_event_appends(self):
        obs = ArchaeologyObserver(self.ledger)
        obs.observe_cycle(7, {"capability_index": 3}, ts=55.0)
        ev = self.ledger.events(kind="cycle.complete")
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["subject"], "cycle:7")
        self.assertEqual(ev[0]["detail"]["capability_index"], 3)

    def test_readonly_ledger_refuses_writes(self):
        ro = Ledger(self.ledger.path, readonly=True)
        try:
            with self.assertRaises(PermissionError):
                ro.add_event("x", "y")
        finally:
            ro.close()


class TestEngineHook(_Tmp):
    def test_assimilate_records_occurrences_and_duplicates(self):
        from Core.assimilation import assimilate

        def make_engine():
            cap_index = {}

            class _TE:
                def register_capability(self, cap):
                    cap_index[cap.name] = cap

            eng = types.SimpleNamespace(
                transfer_engine=_TE(),
                _assimilation_store={},
                _assimilation_path_index={},
                _assimilation_index_dirty=[],
                _archaeology_observer=ArchaeologyObserver(
                    self.ledger, roots=[str(self.dir / "estate")]),
            )
            eng.transfer_engine.capability_index = cap_index
            return eng

        estate = self.dir / "estate"
        estate.mkdir()
        (estate / "note.md").write_text("# Gravity\nGravity is a force.\n" * 3, encoding="utf-8")
        (estate / "copy.md").write_text("# Gravity\nGravity is a force.\n" * 3, encoding="utf-8")
        eng = make_engine()
        stats = assimilate(eng, [str(estate)], verbose=False)
        self.assertEqual(stats["registered"], 1)
        self.assertEqual(stats["dup_hash"], 1)
        # both the registered file and the identical-bytes copy are occurrences
        self.assertEqual(eng._archaeology_last_flush.get("new"), 2)
        stats2 = assimilate(eng, [str(estate)], verbose=False)
        self.assertEqual(stats2["unchanged"], 2)
        c = self.ledger.counts()
        self.assertEqual(c["distinct_hashes"], 1)
        self.assertEqual(c["occurrences"], 2)


class TestResolverAndCohort(_Tmp):
    def test_multiplicity_and_duplicate_groups(self):
        obs = ArchaeologyObserver(self.ledger)
        obs.note(str(self.dir / "p1"), "1" * 64)
        obs.note(str(self.dir / "p2"), "1" * 64)
        obs.note(str(self.dir / "p3"), "2" * 64)
        obs.flush(ts=1.0)
        dist = resolver.multiplicity_distribution(self.ledger)
        self.assertEqual(dist, {1: 1, 2: 1})
        groups = resolver.duplicate_groups(self.ledger, limit=5)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["occurrences"], 2)

    def test_loss_candidates_absent_hash_only(self):
        obs = ArchaeologyObserver(self.ledger)
        obs.note("F:/x/old.py", "a" * 64, root="F:/x")
        obs.note("F:/x/kept.py", "b" * 64, root="F:/x")
        obs.note("C:/live/old.py", "a" * 64, root="C:/live")
        obs.note("C:/live/kept.py", "b" * 64, root="C:/live")
        obs.flush(ts=1.0)
        cands = resolver.loss_candidates(self.ledger, earlier_root="F:/x",
                                         later_root="C:/live")
        self.assertEqual(cands, [])  # every F: hash exists in the later root
        obs.note("F:/x/gone.py", "9" * 64, root="F:/x")
        obs.flush(ts=2.0)
        cands = resolver.loss_candidates(self.ledger, earlier_root="F:/x",
                                         later_root="C:/live")
        self.assertEqual([c["sha256"] for c in cands], ["9" * 64])
        self.assertEqual(cands[0]["occurrences_anywhere"], 0)  # nowhere outside F:/x

    def test_loss_candidates_order_and_limit_follow_first_occurrence(self):
        obs = ArchaeologyObserver(self.ledger)
        for n in range(1, 6):
            obs.note(f"F:/x/lost{n}.py", f"{n}" * 64, root="F:/x")
            obs.note(f"F:/x/kept{n}.py", f"k{n}" * 32, root="F:/x")
            obs.note(f"C:/live/kept{n}.py", f"k{n}" * 32, root="C:/live")
        obs.flush(ts=1.0)
        cands = resolver.loss_candidates(self.ledger, earlier_root="F:/x",
                                         later_root="C:/live", limit=3)
        self.assertEqual([c["sha256"] for c in cands],
                         [f"{n}" * 64 for n in (1, 2, 3)])
        all_cands = resolver.loss_candidates(self.ledger, earlier_root="F:/x",
                                             later_root="C:/live", limit=50)
        self.assertEqual([c["sha256"] for c in all_cands],
                         [f"{n}" * 64 for n in (1, 2, 3, 4, 5)])
        self.assertEqual(all_cands[0]["earlier_path"], "F:/x/lost1.py")

    def test_probe_population_and_compare(self):
        pop = self.dir / "pop"
        pop.mkdir()
        for i in range(6):
            (pop / f"f{i}.txt").write_text("same" if i % 2 == 0 else f"unique-{i}",
                                            encoding="utf-8")
        rep = cohort.probe_population(str(pop), sample=10)
        self.assertEqual(rep["enumerated"], 6)
        self.assertGreaterEqual(rep["duplicate_groups"], 1)
        earlier = {"a": "h1", "b": "h2"}
        later = {"a": "h1", "c": "h3"}
        diff = cohort.compare_maps(earlier, later)
        self.assertEqual(diff["lost_hashes"], ["h2"])
        self.assertEqual(diff["lost_paths"], ["b"])


class TestCapabilities(_Tmp):
    def test_inventory_tiers(self):
        root = self.dir / "repo"
        (root / "Core").mkdir(parents=True)
        (root / "Faculties").mkdir()
        (root / "Tests").mkdir()
        (root / "Core" / "alpha.py").write_text(
            "def run():\n    return 1\n\nclass Thing:\n    def go(self):\n        pass\n"
            "if __name__ == '__main__':\n    run()\n", encoding="utf-8")
        (root / "Faculties" / "beta.py").write_text(
            "from Core.alpha import run\n\ndef beta():\n    return run()\n", encoding="utf-8")
        (root / "Core" / "unused.py").write_text("def lonely():\n    return 0\n",
                                                 encoding="utf-8")
        (root / "Tests" / "test_alpha.py").write_text(
            "from Core import alpha\n", encoding="utf-8")
        inv = capabilities.inventory(root)
        by_mod = {m["module"]: m for m in inv["modules"]}
        self.assertTrue(by_mod["Core.alpha"]["entrypoint"])
        self.assertTrue(by_mod["Core.alpha"]["tested"])
        self.assertIn("Faculties.beta", by_mod["Core.alpha"]["consumed_by"])
        self.assertEqual(by_mod["Core.unused"]["public_callables"], 1)
        self.assertEqual(inv["tiers"]["entrypoint"], 1)
        self.assertEqual(inv["test_files"], 1)


class TestPlannerAndRetirement(_Tmp):
    def test_policy_path_is_never_restoration(self):
        c = {"sha256": "a" * 64, "earlier_path": "F:/FabricaUltima/quarantine/x.py",
             "occurrences_anywhere": 1}
        v = planner.classify_loss(c, self.ledger, live_roots=[str(self.dir)],
                                  later_root_complete=True)
        self.assertEqual(v["disposition"], "retired_by_authority_or_policy")

    def test_incomplete_later_observation_routes_to_human_choice(self):
        c = {"sha256": "b" * 64, "earlier_path": "F:/x/unique.py",
             "occurrences_anywhere": 1}
        v = planner.classify_loss(c, self.ledger, live_roots=[str(self.dir)],
                                  later_root_complete=False)
        self.assertEqual(v["disposition"], "candidate_for_human_choice")
        self.assertTrue(v["incomplete_history"])

    def test_content_equivalent_and_referenced_candidate(self):
        live = self.dir / "live"
        live.mkdir()
        (live / "runner.py").write_text(
            "REFERENCE = 'legacy_module.py'\n", encoding="utf-8")
        obs = ArchaeologyObserver(self.ledger)
        obs.note("F:/x/legacy_module.py", "c" * 64, root="F:/x")
        obs.flush(ts=1.0)
        v = planner.classify_loss(
            {"sha256": "c" * 64, "earlier_path": "F:/x/legacy_module.py",
             "occurrences_anywhere": 1},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v["disposition"], "archive_content_equivalent")
        v2 = planner.classify_loss(
            {"sha256": "c" * 64, "earlier_path": "F:/x/legacy_module.py",
             "occurrences_anywhere": 0},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v2["disposition"], "restoration_candidate")
        self.assertTrue(v2["human_application_required"])
        self.assertTrue(v2["basis"]["live_referrers"][0].endswith("live/runner.py"))

    def test_doc_mention_and_record_surface_are_not_live_referrers(self):
        live = self.dir / "live_docs"
        (live / "_retired_mirrors").mkdir(parents=True)
        (live / "checkpoints").mkdir()
        (live / "notes.md").write_text("we once used legacy_module.py here", encoding="utf-8")
        (live / "_retired_mirrors" / "m.py").write_text(
            "X = 'legacy_module.py'\n", encoding="utf-8")
        (live / "checkpoints" / "probe.py").write_text(
            "X = 'legacy_module.py'\n", encoding="utf-8")
        (live / "runner.py").write_text("print('ok')\n", encoding="utf-8")
        v = planner.classify_loss(
            {"sha256": "d" * 64, "earlier_path": "F:/x/legacy_module.py",
             "occurrences_anywhere": 0},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v["disposition"], "archive_no_restoration")
        self.assertEqual(v["basis"]["live_referrers"], [])

    def test_generic_basename_mention_is_not_a_referrer(self):
        live = self.dir / "live_generic"
        (live / "Core").mkdir(parents=True)
        (live / "Core" / "README.md").write_text("readme", encoding="utf-8")
        (live / "Core" / "runner.py").write_text(
            "open('README.md').read()\n", encoding="utf-8")
        v = planner.classify_loss(
            {"sha256": "e" * 64, "earlier_path": "F:/x/README.md",
             "occurrences_anywhere": 0},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v["disposition"], "archive_no_restoration")

    def test_substring_mention_is_not_a_referrer(self):
        live = self.dir / "live_substr"
        live.mkdir()
        (live / "runner.py").write_text(
            "A = 'my_legacy_module.py'\nB = 'legacy_module.py.bak'\n", encoding="utf-8")
        v = planner.classify_loss(
            {"sha256": "f" * 64, "earlier_path": "F:/x/legacy_module.py",
             "occurrences_anywhere": 0},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v["disposition"], "archive_no_restoration")

    def test_path_mention_in_live_code_names_the_referrer(self):
        live = self.dir / "live_path"
        (live / "Core").mkdir(parents=True)
        (live / "Core" / "loader.py").write_text(
            "PATH = 'Core/legacy_module.py'\n", encoding="utf-8")
        v = planner.classify_loss(
            {"sha256": "9" * 64, "earlier_path": "F:/x/legacy_module.py",
             "occurrences_anywhere": 0},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v["disposition"], "restoration_candidate")
        self.assertTrue(v["basis"]["live_referrers"][0].endswith("Core/loader.py"))

    def test_ambiguous_basename_mention_is_not_a_referrer(self):
        live = self.dir / "live_ambig"
        live.mkdir()
        (live / "runner.py").write_text(
            "PATH = 'engine_state/CHECKPOINT.json'\n", encoding="utf-8")
        obs = ArchaeologyObserver(self.ledger)
        obs.note("R:/stage/M045/CHECKPOINT.json", "1" * 64, root="R:/stage")
        obs.note("R:/stage/M056/CHECKPOINT.json", "2" * 64, root="R:/stage")
        obs.flush(ts=1.0)
        v = planner.classify_loss(
            {"sha256": "1" * 64, "earlier_path": "R:/stage/M045/CHECKPOINT.json",
             "occurrences_anywhere": 0},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v["disposition"], "archive_no_restoration")
        self.assertEqual(v["basis"]["live_referrers"], [])
        self.assertEqual(v["basis"]["live_referrer_rule"],
                         "ambiguous_basename_not_evidence_v2")

    def test_docstring_and_comment_mentions_are_not_code_uses(self):
        live = self.dir / "live_docs_py"
        live.mkdir()
        (live / "loader.py").write_text(
            '"""Loader. We replaced unique_old_module.py with this."""\n'
            "# see unique_old_module.py for the old approach\n"
            "VALUE = 1\n", encoding="utf-8")
        v = planner.classify_loss(
            {"sha256": "3" * 64, "earlier_path": "F:/x/unique_old_module.py",
             "occurrences_anywhere": 0},
            self.ledger, live_roots=[str(live)], later_root_complete=True)
        self.assertEqual(v["disposition"], "archive_no_restoration")
        self.assertEqual(v["basis"]["live_referrers"], [])

    def test_retirement_plan_classifies_without_deleting(self):
        obs = ArchaeologyObserver(self.ledger)
        obs.note("F:/F/has_custody.bin", "1" * 64, root="F:/F")
        obs.note("R:/R/has_custody.bin", "1" * 64, root="R:/R")
        obs.note("F:/F/unique.bin", "2" * 64, root="F:/F")
        obs.flush(ts=1.0)
        plan = retirement.consolidation_plan(
            self.ledger, f_root="F:/F", custody_roots=["R:/R"],
            live_roots=[str(self.dir / "nolive")])
        self.assertEqual(plan["counts"]["redundant_with_custody"], 1)
        self.assertEqual(plan["counts"]["preserve_required"], 1)
        self.assertFalse(plan["executable"])
        self.assertIn("1" * 64, plan["samples"]["redundant_with_custody"])

    def test_store_identity_report_detects_generations(self):
        p = self.dir / "store.json"
        p.write_text('{"a": {"hash": "0123456789abcdef"}, "b": {"hash": "' + "f" * 64 + '"}}',
                     encoding="utf-8")
        rep = store_identity_report(str(p))
        self.assertEqual(rep["legacy_prefix_16"], 1)
        self.assertEqual(rep["full_sha256_64"], 1)


def _git(cwd, *args):
    import subprocess
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                       env=env, timeout=30)
    if r.returncode != 0:
        raise RuntimeError(r.stderr)
    return r.stdout


class TestGitFossil(_Tmp):
    def _make_repo(self) -> Path:
        repo = self.dir / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "a.txt").write_text("base\n", encoding="utf-8")
        _git(repo, "add", "a.txt")
        _git(repo, "commit", "-q", "-m", "base")
        _git(repo, "checkout", "-q", "-b", "feature")
        (repo / "a.txt").write_text("feature change\n", encoding="utf-8")
        _git(repo, "commit", "-q", "-am", "feature commit")
        _git(repo, "checkout", "-q", "main")
        return repo

    def test_census_classifies_unmerged_branch(self):
        from Core.archaeology.gitfossil import branch_census
        repo = self._make_repo()
        c = branch_census(repo)
        self.assertEqual(c["branch_count"], 2)
        by = {b["branch"]: b for b in c["branches"]}
        self.assertEqual(by["main"]["class"], "baseline_tip")
        self.assertEqual(by["feature"]["class"], "fast_forward_ahead")
        self.assertEqual(by["feature"]["ahead"], 1)
        self.assertEqual(by["feature"]["behind"], 0)
        self.assertTrue(by["feature"]["has_fossil_candidate"])
        self.assertEqual(c["fossil_candidates"], 1)
        # read-only: no new commits, branches untouched
        self.assertEqual(_git(repo, "rev-list", "--count", "--all").strip(), "2")

    def test_refuses_bundle_inside_repository(self):
        from Core.archaeology.gitfossil import branch_census, write_bundle, CensusError
        repo = self._make_repo()
        c = branch_census(repo)
        with self.assertRaises(CensusError):
            write_bundle(c, repo / "archaeology_out")

    def test_bundle_verifies_and_tamper_is_detected(self):
        from Core.archaeology.gitfossil import (branch_census, write_bundle,
                                                verify_bundle, CensusError)
        repo = self._make_repo()
        c = branch_census(repo)
        out = self.dir / "bundle"
        write_bundle(c, out)
        self.assertTrue(verify_bundle(out, rederive=True)["ok"])
        with self.assertRaises(CensusError):  # never overwrite
            write_bundle(c, self.dir / "bundle")
        # tamper the report: verification must refuse
        rp = out / "report.json"
        d = json.loads(rp.read_text(encoding="utf-8"))
        d["fossil_candidates"] = 0
        rp.write_text(json.dumps(d), encoding="utf-8")
        v = verify_bundle(out, rederive=False)
        self.assertFalse(v["ok"])
        self.assertTrue(any("digest" in r for r in v["reasons"]))

    def test_emit_events_appends_one_per_branch(self):
        from Core.archaeology.gitfossil import branch_census, emit_events
        repo = self._make_repo()
        c = branch_census(repo)
        n = emit_events(c, self.ledger)
        self.assertEqual(n, 2)
        ev = self.ledger.events(kind="git.branch_observed")
        self.assertEqual(len(ev), 2)
        self.assertTrue(any(e["detail"]["fossil_candidate"] for e in ev))


class TestEngineObserverWiring(_Tmp):
    def test_engine_attaches_observer_in_isolated_state(self):
        from Core.autonomous_integration import AutonomousReconciliationEngine
        estate = self.dir / "estate"
        estate.mkdir()
        eng = AutonomousReconciliationEngine([str(estate)])
        self.assertIsNotNone(eng._archaeology_observer)
        path = str(eng._archaeology_observer.ledger.path)
        self.assertTrue(path.startswith(os.environ["FABRICA_TEST_STATE_BASE"]), path)
        eng._archaeology_observer.ledger.close()


if __name__ == "__main__":
    unittest.main()
