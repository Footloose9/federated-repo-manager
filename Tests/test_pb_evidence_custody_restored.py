#!/usr/bin/env python3
import json
import tempfile
import unittest
from pathlib import Path

from Core.control_plane.evidence_custody import (
    build_custody_manifest,
    default_evidence_dir,
    write_custody_manifest,
)


class EvidenceCustodyTests(unittest.TestCase):
    def test_default_path_is_repo_sibling_and_exact_head_scoped(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "OpenClaw" / "project-brain-control-plane"
            repo.mkdir(parents=True)
            out = default_evidence_dir(
                repo=repo,
                branch="feature/test",
                expected_commit="abc123",
            )
            self.assertEqual(
                out,
                repo.parent / "project-brain-local-evidence" / "jobs" / "feature__test" / "abc123",
            )

    def test_manifest_hashes_artifacts_and_excludes_itself(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "PB_REQUIRED_EVIDENCE.json").write_text(
                json.dumps({"schema": "PB_REQUIRED_EVIDENCE_EVALUATION_V1", "status": "PASS"}),
                encoding="utf-8",
            )
            (root / "PB_LOCAL_FOREMAN_RESULT.json").write_text(
                json.dumps({"schema": "PB_LOCAL_FOREMAN_RUNNER_RESULT_V1", "status": "PASS"}),
                encoding="utf-8",
            )
            path, manifest = write_custody_manifest(
                evidence_dir=root,
                repository_full_name="Footloose9/project-brain-control-plane",
                branch="b",
                expected_commit="c",
                profile="core",
                required_level="LEVEL_1_LOCAL_DETERMINISTIC",
            )
            self.assertTrue(path.is_file())
            self.assertEqual(manifest["artifact_count"], 2)
            self.assertNotIn(
                "PB_EVIDENCE_CUSTODY_MANIFEST.json",
                [row["relative_path"] for row in manifest["artifacts"]],
            )
            self.assertTrue(all(row["artifact_id"].startswith("sha256:") for row in manifest["artifacts"]))

    def test_manifest_is_deterministic_for_same_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "x.json").write_text('{"schema":"X"}\n', encoding="utf-8")
            first = build_custody_manifest(
                evidence_dir=root,
                repository_full_name="r",
                branch="b",
                expected_commit="c",
                profile="core",
                required_level="LEVEL_1_LOCAL_DETERMINISTIC",
            )
            second = build_custody_manifest(
                evidence_dir=root,
                repository_full_name="r",
                branch="b",
                expected_commit="c",
                profile="core",
                required_level="LEVEL_1_LOCAL_DETERMINISTIC",
            )
            self.assertEqual(first, second)
            self.assertFalse(first["currentness_established"])
            self.assertFalse(first["promotion_performed"])


if __name__ == "__main__":
    unittest.main()
