from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import target_local_workspace_effect as effect_module
from target_local_workspace_effect import LocalWorkspaceEffect


def request() -> dict[str, str]:
    return {
        "schema": "BG_TARGET_OWNER_LOCAL_WORKSPACE_EFFECT_V1",
        "generation": "ROOT_LOCAL_GENERATION_001",
        "domain": "BLUEPRINT_GENESIS",
        "privacy_class": "OWNER_LOCAL",
        "execution_mode": "OWNER_LOCAL_CANDIDATE",
        "authority_effect": "NONE",
        "relative_path": "root-cycle/r017-transient.txt",
        "content": "R017 in-flight confinement\n",
    }


class R017TransientConfinementTests(unittest.TestCase):
    def test_parent_rename_is_refused_before_stage_and_target_publication(self):
        if os.name != "nt":
            self.skipTest("R017 in-flight confinement requires Windows")
        with tempfile.TemporaryDirectory(prefix="root-r017-confinement-") as raw:
            root = Path(raw)
            workspace = root / "workspace"
            workspace.mkdir()
            parent = workspace / "root-cycle"
            parent.mkdir()
            moved = root / "moved-outside-workspace"
            external = root / "external"
            external.mkdir()
            observed = {"rename_attempted": False, "rename_succeeded": False, "stage_outside": False}
            original_mkstemp = effect_module.tempfile.mkstemp

            def staged_then_attack(*args, **kwargs):
                fd, name = original_mkstemp(*args, **kwargs)
                observed["rename_attempted"] = True
                try:
                    os.replace(parent, moved)
                    observed["rename_succeeded"] = True
                    os.symlink(external, parent, target_is_directory=True)
                except OSError:
                    pass
                return fd, name

            try:
                with patch.object(effect_module.tempfile, "mkstemp", staged_then_attack):
                    receipt = LocalWorkspaceEffect(
                        workspace, generation="ROOT_LOCAL_GENERATION_001"
                    ).apply(request())
                self.assertFalse(observed["rename_succeeded"])
                self.assertFalse((moved / "r017-transient.txt").exists())
                self.assertFalse((external / "r017-transient.txt").exists())
                self.assertTrue((workspace / "root-cycle" / "r017-transient.txt").is_file())
                self.assertEqual(receipt["relative_path"], "root-cycle/r017-transient.txt")
            finally:
                if parent.is_symlink():
                    parent.unlink()
                if moved.exists() and not parent.exists():
                    os.replace(moved, parent)


if __name__ == "__main__":
    unittest.main(verbosity=2)
