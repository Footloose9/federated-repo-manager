from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from target_local_workspace_effect import LocalWorkspaceEffect, LocalWorkspaceEffectError


def request(relative: str = "root-cycle/path-race.txt", content: str = "r012-safe\n") -> dict[str, str]:
    return {
        "schema": "BG_TARGET_OWNER_LOCAL_WORKSPACE_EFFECT_V1",
        "generation": "ROOT_LOCAL_GENERATION_001",
        "domain": "BLUEPRINT_GENESIS",
        "privacy_class": "OWNER_LOCAL",
        "execution_mode": "OWNER_LOCAL_CANDIDATE",
        "authority_effect": "NONE",
        "relative_path": relative,
        "content": content,
    }


class WindowsPathRaceTests(unittest.TestCase):
    def setUp(self):
        if os.name != "nt":
            self.skipTest("R012 cases require Windows handle semantics")
        self.temp = tempfile.TemporaryDirectory(prefix="root-r012-current-")
        self.workspace = Path(self.temp.name) / "workspace"
        self.workspace.mkdir()
        self.effect = LocalWorkspaceEffect(self.workspace, generation="ROOT_LOCAL_GENERATION_001")

    def tearDown(self):
        self.temp.cleanup()

    def test_lock_cleanup_does_not_use_swappable_pathname(self):
        lock = self.workspace / ".target-owner-local-effect.lock"
        calls: list[Path] = []
        original = Path.unlink

        def forbidden(path: Path, *args, **kwargs):
            if path == lock:
                calls.append(path)
                raise AssertionError("pathname lock deletion was used")
            return original(path, *args, **kwargs)

        with patch.object(Path, "unlink", forbidden):
            receipt = self.effect.apply(request())
        self.assertTrue(receipt["created_new"])
        self.assertEqual(calls, [])
        self.assertFalse(lock.exists())

    def test_rollback_does_not_delete_a_replaced_pathname(self):
        receipt = self.effect.apply(request("root-cycle/rollback.txt", "rollback\n"))
        target = self.workspace / "root-cycle" / "rollback.txt"
        calls: list[Path] = []
        original = Path.unlink

        def forbidden(path: Path, *args, **kwargs):
            if path == target:
                calls.append(path)
                raise AssertionError("pathname rollback deletion was used")
            return original(path, *args, **kwargs)

        with patch.object(Path, "unlink", forbidden):
            result = self.effect._rollback_verified(receipt)
        self.assertEqual(result["status"], "ROLLED_BACK")
        self.assertEqual(calls, [])
        self.assertFalse(target.exists())

    def test_directory_reparse_after_validation_fails_before_write(self):
        parent = self.workspace / "root-cycle"
        parent.mkdir()
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        backup = self.workspace / "validated-directory"
        original = LocalWorkspaceEffect._target
        installed = {"value": False}

        def replace_after_validation(instance, relative_path):
            selected = original(instance, relative_path)
            if not installed["value"]:
                os.replace(parent, backup)
                try:
                    os.symlink(outside, parent, target_is_directory=True)
                except OSError:
                    os.replace(backup, parent)
                    raise
                installed["value"] = True
            return selected

        try:
            with patch.object(LocalWorkspaceEffect, "_target", replace_after_validation):
                with self.assertRaisesRegex(LocalWorkspaceEffectError, "REPARSE|DIRECTORY"):
                    self.effect.apply(request("root-cycle/escaped.txt"))
            self.assertFalse((outside / "escaped.txt").exists())
        finally:
            if parent.is_symlink():
                parent.unlink()
            if backup.exists():
                os.replace(backup, parent)


if __name__ == "__main__":
    unittest.main(verbosity=2)
