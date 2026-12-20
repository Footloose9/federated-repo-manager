from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import target_local_workspace_effect as effect_module
from target_local_workspace_effect import LocalWorkspaceEffect


GENERATION = "ROOT_LOCAL_GENERATION_001"


def request(relative_path: str) -> dict[str, str]:
    return {
        "schema": "BG_TARGET_OWNER_LOCAL_WORKSPACE_EFFECT_V1",
        "generation": GENERATION,
        "domain": "BLUEPRINT_GENESIS",
        "privacy_class": "OWNER_LOCAL",
        "execution_mode": "OWNER_LOCAL_CANDIDATE",
        "authority_effect": "NONE",
        "relative_path": relative_path,
        "content": "R020 current-source movement fence\n",
    }


ATTACK = (
    "import json,os,sys\n"
    "try:\n"
    " os.replace(sys.argv[1],sys.argv[2])\n"
    "except OSError as e:\n"
    " print(json.dumps({'status':'MOVE_REFUSED','winerror':getattr(e,'winerror',None)}))\n"
    " sys.exit(0)\n"
    "print(json.dumps({'status':'UNSAFE_MOVED'}))\n"
    "sys.exit(3)\n"
)


@unittest.skipUnless(os.name == "nt", "R020 movement fence requires Windows")
class R020CurrentSourceMovementFenceTests(unittest.TestCase):
    def test_immediate_ancestor_nonleaf_and_workspace_moves_are_refused(self):
        for mode in ("immediate", "ancestor", "workspace"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix="root-r020-current-") as raw:
                root = Path(raw)
                workspace = root / "workspace"
                workspace.mkdir()
                parent = workspace / "root-cycle"
                parent.mkdir()
                deep = parent / "deep"
                if mode == "ancestor":
                    deep.mkdir()
                    relative = "root-cycle/deep/result.txt"
                    moved = root / "moved-ancestor"
                    attack_source = parent
                elif mode == "workspace":
                    relative = "root-cycle/result.txt"
                    moved = root / "moved-workspace"
                    attack_source = workspace
                else:
                    relative = "root-cycle/result.txt"
                    moved = root / "moved-parent"
                    attack_source = parent
                observations: dict[str, object] = {}
                original_mkstemp = effect_module.tempfile.mkstemp

                def stage_then_attack(*args, **kwargs):
                    fd, name = original_mkstemp(*args, **kwargs)
                    process = subprocess.run(
                        [sys.executable, "-I", "-B", "-c", ATTACK,
                         str(attack_source), str(moved)],
                        capture_output=True, text=True, timeout=10,
                    )
                    observations["attack"] = json.loads(process.stdout)
                    observations["exit"] = process.returncode
                    observations["stage_inside"] = Path(name).is_file()
                    observations["outside_stage"] = any(moved.rglob(".target-stage-*")) if moved.exists() else False
                    return fd, name

                with patch.object(effect_module.tempfile, "mkstemp", stage_then_attack):
                    receipt = LocalWorkspaceEffect(workspace, generation=GENERATION).apply(
                        request(relative)
                    )
                attack = observations["attack"]
                self.assertEqual(attack["status"], "MOVE_REFUSED")
                self.assertEqual(attack["winerror"], 32 if mode != "workspace" else 32)
                self.assertEqual(observations["exit"], 0)
                self.assertTrue(observations["stage_inside"])
                self.assertFalse(observations["outside_stage"])
                self.assertFalse(moved.exists())
                target = workspace / relative
                self.assertTrue(target.is_file())
                self.assertEqual(
                    hashlib.sha256(target.read_bytes()).hexdigest().upper(),
                    receipt["content_sha256"],
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
