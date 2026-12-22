"""Tests for the GitHub digest (decisions over recorded mirror files)."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import github_digest as gd


def _make_bare(tmp: Path, name: str, files: dict) -> Path:
    src = tmp / ("src_" + name)
    src.mkdir(parents=True)
    for rel, text in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=src, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=src, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=src, check=True)
    subprocess.run(["git", "add", "-A"], cwd=src, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=src, check=True)
    dest = tmp / "mirrors" / (name + ".git")
    subprocess.run(["git", "clone", "-q", "--bare", str(src), str(dest)], check=True)
    return dest


def _intake_rows(tmp: Path) -> Path:
    import hashlib
    rows = []
    for repo, files in {
        "alpha": {"README.md": "The authority of the owner is primary.\n",
                  "app.py": "def main():\n    return 'truth'\n",
                  "shared.txt": "same bytes here\n"},
        "beta": {"shared.txt": "same bytes here\n",
                 "notes.md": "nothing relevant\n"},
    }.items():
        gitdir = tmp / "mirrors" / (repo + ".git")
        for rel, text in files.items():
            blob = subprocess.run(["git", "--git-dir", str(gitdir), "rev-parse", "HEAD:" + rel],
                                  capture_output=True, text=True, check=True).stdout.strip()
            b = text.encode("utf-8")
            rows.append({"repo": repo, "commit": "HEAD", "path": rel, "git_blob": blob,
                         "sha256": hashlib.sha256(b).hexdigest(), "size": len(b),
                         "class": "docs" if rel.endswith(".md") else ("test" if rel.startswith("test_") else "code"),
                         "language": "markdown" if rel.endswith(".md") else "python",
                         "already_in_ledger": rel == "notes.md"})
    p = tmp / "intake.jsonl"
    p.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n", encoding="utf-8")
    return p


class TestGithubDigest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        _make_bare(self.t, "alpha", {"README.md": "The authority of the owner is primary.\n",
                                     "app.py": "def main():\n    return 'truth'\n",
                                     "shared.txt": "same bytes here\n"})
        _make_bare(self.t, "beta", {"shared.txt": "same bytes here\n",
                                    "notes.md": "nothing relevant\n"})
        self.intake = _intake_rows(self.t)
        self.terms = self.t / "terms.json"
        self.terms.write_text(json.dumps({"dictionary": {"entries": {"authority": {}, "truth": {}}}}),
                              encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self):
        return gd.run(mirror_root=self.t / "mirrors", files_path=self.intake,
                      rows_path=self.t / "rows.jsonl", summary_path=self.t / "summary.json",
                      terms_path=self.terms)

    def test_dispositions_and_counts(self):
        s = self._run()
        self.assertEqual(s["files"], 5)
        self.assertEqual(s["dispositions"]["known_in_estate"], 1)
        self.assertEqual(s["dispositions"]["cross_repo_duplicate"], 2)
        self.assertEqual(s["dispositions"]["raw_material_docs"], 1)
        self.assertEqual(s["dispositions"]["raw_material_code"], 1)

    def test_term_hits_route_without_authority(self):
        self._run()
        rows = [json.loads(x) for x in (self.t / "rows.jsonl").read_text(encoding="utf-8").splitlines()]
        readme = [r for r in rows if r["path"] == "README.md"][0]
        app = [r for r in rows if r["path"] == "app.py"][0]
        self.assertIn("authority", readme["terms"])
        self.assertIn("truth", app["terms"])
        self.assertTrue(all(r["authority_effect"] == "NONE" for r in rows))

    def test_cross_repo_names_first_reference(self):
        self._run()
        rows = [json.loads(x) for x in (self.t / "rows.jsonl").read_text(encoding="utf-8").splitlines()]
        dups = [r for r in rows if r["disposition"] == "cross_repo_duplicate"]
        self.assertEqual(len(dups), 2)
        self.assertTrue(all(r["same_bytes_as"] == "alpha:shared.txt" for r in dups))

    def test_status_absent_is_not_present(self):
        st = gd.status(self.t / "missing.json", self.t / "missing.jsonl")
        self.assertFalse(st["present"])


if __name__ == "__main__":
    unittest.main()
