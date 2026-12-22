"""Tests for read-only GitHub mirror intake."""
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from Core.archaeology.ledger import Ledger
from Core.recomposition import github_intake as gi


def _make_bare(tmp: Path, name: str = "demo") -> Path:
    src = tmp / ("src_" + name)
    src.mkdir()
    (src / "README.md").write_text("# Demo\nA test repository.\n", encoding="utf-8")
    (src / "app.py").write_text("def main():\n    return 42\n", encoding="utf-8")
    (src / "tests").mkdir()
    (src / "tests" / "test_app.py").write_text("import app\nassert app.main() == 42\n", encoding="utf-8")
    (src / "data.json").write_text('{"a": 1}\n', encoding="utf-8")
    for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "t@example.com"],
                ["git", "config", "user.name", "T"], ["git", "add", "-A"],
                ["git", "commit", "-q", "-m", "init"]):
        subprocess.run(cmd, cwd=src, check=True, capture_output=True)
    dest = tmp / "mirrors" / (name + ".git")
    dest.parent.mkdir(exist_ok=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(src), str(dest)], check=True, capture_output=True)
    return dest


class TestGithubIntake(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_run_hashes_classifies_and_marks_known_bytes(self):
        _make_bare(self.t)
        led = Ledger(self.t / "ledger.db")
        known_sha = hashlib.sha256(b"def main():\n    return 42\n").hexdigest()
        led.record_occurrence(known_sha, "C:/x/app.py", root="C:/x", size=26)
        led._conn.close()
        out = gi.run(self.t / "mirrors", ledger_path=self.t / "ledger.db",
                     summary_path=self.t / "s.json", files_path=self.t / "f.jsonl",
                     index_path=self.t / "i.json")
        self.assertEqual(out["totals"]["repositories"], 1)
        self.assertEqual(out["totals"]["files"], 4)
        rows = [json.loads(x) for x in (self.t / "f.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 4)
        by = {r["path"]: r for r in rows}
        self.assertEqual(by["app.py"]["sha256"], known_sha)
        self.assertTrue(by["app.py"]["already_in_ledger"])
        self.assertEqual(by["app.py"]["class"], "code")
        self.assertEqual(by["tests/test_app.py"]["class"], "test")
        self.assertEqual(by["README.md"]["class"], "docs")
        self.assertEqual(by["data.json"]["class"], "data")
        self.assertFalse(by["README.md"]["already_in_ledger"])
        self.assertEqual(out["totals"]["new_files"], 3)
        self.assertEqual(out["authority_effect"], "NONE")

    def test_second_run_skips_unchanged_mirror(self):
        _make_bare(self.t)
        kw = dict(ledger_path=self.t / "none.db", summary_path=self.t / "s.json",
                  files_path=self.t / "f.jsonl", index_path=self.t / "i.json")
        first = gi.run(self.t / "mirrors", **kw)
        second = gi.run(self.t / "mirrors", **kw)
        self.assertEqual(len(second["skipped"]), 1)
        self.assertEqual(second["skipped"][0]["reason"], "unchanged")
        rows = (self.t / "f.jsonl").read_text().splitlines()
        self.assertEqual(len(rows), first["totals"]["files"])
        self.assertEqual(second["repositories"][0]["files"], first["totals"]["files"])

    def test_cross_repo_overlap_detected(self):
        _make_bare(self.t, "alpha")
        _make_bare(self.t, "beta")
        out = gi.run(self.t / "mirrors", ledger_path=self.t / "none.db",
                     summary_path=self.t / "s.json", files_path=self.t / "f.jsonl",
                     index_path=self.t / "i.json")
        self.assertEqual(out["totals"]["repositories"], 2)
        self.assertEqual(out["cross_repo_same_bytes"]["count"], 4)

    def test_status_before_and_after(self):
        _make_bare(self.t)
        self.assertFalse(gi.status(self.t / "s.json", self.t / "f.jsonl")["present"])
        gi.run(self.t / "mirrors", ledger_path=self.t / "none.db",
               summary_path=self.t / "s.json", files_path=self.t / "f.jsonl",
               index_path=self.t / "i.json")
        st = gi.status(self.t / "s.json", self.t / "f.jsonl")
        self.assertTrue(st["present"])
        self.assertEqual(st["file_rows"], 4)


if __name__ == "__main__":
    unittest.main()
