"""Restoration ladder tests: plan, refusals, disposable-clone staging."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _test_state  # noqa: F401  (isolates engine state base)

from Core.archaeology.ledger import Ledger
from Core.archaeology import ladder

GIT = shutil.which("git")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class _Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="arch_ladder_")
        self.dir = Path(self._td.name)
        self.ledger = Ledger(self.dir / "ledger.db")
        self.src = self.dir / "src" / "cand.py"
        self.src.parent.mkdir(parents=True)
        self.src.write_text("VALUE = 42\n", encoding="utf-8")
        self.sha = _sha(self.src)
        self.ledger.record_occurrence(self.sha, str(self.src), root="R:/staging")

    def tearDown(self):
        self.ledger.close()
        self._td.cleanup()


class TestPlan(_Base):
    def test_plan_is_non_executable_and_requires_human(self):
        plan = ladder.build_plan(self.ledger, self.sha)
        self.assertTrue(plan["ok"])
        self.assertFalse(plan["executable"])
        self.assertTrue(plan["human_application_required"])
        self.assertEqual(plan["live_application"], "not_implemented_human_gate")
        self.assertEqual(plan["source"]["path"], str(self.src))
        self.assertIn(ladder.TARGET_PREFIX, plan["target_rel"])
        self.assertTrue(plan["target_rel"].endswith("cand.py"))

    def test_plan_refuses_tampered_source(self):
        self.src.write_text("VALUE = 43\n", encoding="utf-8")
        plan = ladder.build_plan(self.ledger, self.sha)
        self.assertFalse(plan["ok"])
        self.assertEqual(plan["reason"], "no_verified_source")
        self.assertTrue(any("content_mismatch" in n for n in plan["notes"]))

    def test_plan_refuses_policy_retired_source(self):
        qdir = self.dir / "quarantine"
        qdir.mkdir()
        q = qdir / "cand.py"
        q.write_bytes(self.src.read_bytes())
        self.ledger.record_occurrence(self.sha, str(q), root="R:/staging")
        plan = ladder.build_plan(self.ledger, self.sha, source=str(q))
        self.assertFalse(plan["ok"])
        self.assertTrue(any("policy_retired" in n for n in plan["notes"]))

    def test_unknown_sha_refuses(self):
        plan = ladder.build_plan(self.ledger, "0" * 64)
        self.assertFalse(plan["ok"])
        self.assertEqual(plan["reason"], "sha_not_in_ledger")


@unittest.skipUnless(GIT, "git not on PATH")
class TestDisposableClone(_Base):
    def _make_repo(self) -> Path:
        repo = self.dir / "live_repo"
        repo.mkdir()
        (repo / "README.md").write_text("live\n", encoding="utf-8")
        (repo / "Tests").mkdir()
        (repo / "Tests" / "test_ok.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n"
            "    def test_ok(self): self.assertTrue(True)\n", encoding="utf-8")
        for args in (["init", "-q"],
                     ["config", "user.email", "t@example.invalid"],
                     ["config", "user.name", "T"],
                     ["add", "-A"],
                     ["commit", "-q", "-m", "init"]):
            subprocess.run([GIT, "-C", str(repo), *args], check=True,
                           capture_output=True, text=True)
        return repo

    def test_ladder_stages_verifies_and_keeps_live_untouched(self):
        repo = self._make_repo()
        clones = self.dir / "clones"
        ev = self.dir / "evidence.json"
        repo_before = ladder.repo_state(repo)
        result = ladder.run_ladder(
            self.ledger, self.sha, repo=repo, clone_parent=str(clones),
            extra_verify=[[sys.executable, "-B", "-m", "unittest", "discover",
                           "-s", "Tests", "-p", "test_ok.py"]],
            evidence_path=str(ev))
        self.assertTrue(result["ok"], result.get("steps"))
        self.assertFalse(result["applied_to_live"])
        self.assertTrue(result["human_application_required"])
        self.assertTrue(result["live_repo_untouched"])
        self.assertEqual(ladder.repo_state(repo), repo_before)
        self.assertFalse((repo / result["plan"]["target_rel"]).exists())
        self.assertEqual(list(clones.iterdir()), [])  # disposable clone removed
        saved = json.loads(ev.read_text(encoding="utf-8"))
        self.assertTrue(saved["ok"])
        self.assertEqual([s["step"] for s in saved["steps"]],
                         ["plan", "stage_in_disposable_clone", "verify_0", "verify_1"])

    def test_ladder_keep_clone_leaves_staged_copy(self):
        repo = self._make_repo()
        clones = self.dir / "clones"
        result = ladder.run_ladder(self.ledger, self.sha, repo=repo,
                                   clone_parent=str(clones), keep_clone=True)
        self.assertTrue(result["ok"], result.get("steps"))
        clone = Path(result["clone_path"])
        staged = clone / result["plan"]["target_rel"]
        self.assertEqual(_sha(staged), self.sha)


if __name__ == "__main__":
    unittest.main()
