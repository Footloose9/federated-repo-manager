from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from target_local_workspace_effect import LocalWorkspaceEffect, LocalWorkspaceEffectError


def request(content="owner-local canary\n"):
    return {
        "schema": "BG_TARGET_OWNER_LOCAL_WORKSPACE_EFFECT_V1",
        "generation": "TARGET_GENERATION_001",
        "domain": "BLUEPRINT_GENESIS",
        "privacy_class": "OWNER_LOCAL",
        "execution_mode": "OWNER_LOCAL_CANDIDATE",
        "authority_effect": "NONE",
        "relative_path": "canary/result.txt",
        "content": content,
    }


class LocalWorkspaceEffectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="target-owner-local-effect-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.effect = LocalWorkspaceEffect(self.workspace, generation="TARGET_GENERATION_001")

    def test_positive_write_is_scoped_and_receipted(self):
        receipt = self.effect.apply(request())
        self.assertEqual(receipt["schema"], "BG_TARGET_OWNER_LOCAL_WORKSPACE_RECEIPT_V2")
        self.assertTrue((self.workspace / "canary" / "result.txt").exists())
        self.assertFalse(receipt["native_acceptance"])
        self.assertEqual(receipt["authority_effect"], "NONE")

    def test_idempotent_replay_returns_same_content(self):
        first = self.effect.apply(request())
        second = self.effect.apply(request())
        self.assertTrue(second["idempotent"])
        self.assertEqual(first["content_sha256"], second["content_sha256"])

    def test_digest_collision_refused(self):
        self.effect.apply(request())
        with self.assertRaisesRegex(LocalWorkspaceEffectError, "TARGET_COLLISION_DIGEST_MISMATCH"):
            self.effect.apply(request("different\n"))

    def test_traversal_absolute_and_authority_refuse(self):
        for field, value, code in [
            ("relative_path", "../outside.txt", "PATH_TRAVERSAL_REFUSED"),
            ("relative_path", str(self.workspace / "outside.txt"), "ABSOLUTE_PATH_REFUSED"),
            ("authority_effect", "NATIVE_GRANTED", "EFFECT_AUTHORITY_ASSERTED"),
        ]:
            bad = request()
            bad[field] = value
            with self.assertRaisesRegex(LocalWorkspaceEffectError, code):
                self.effect.apply(bad)

    def test_stale_generation_refused(self):
        bad = request()
        bad["generation"] = "STALE"
        with self.assertRaisesRegex(LocalWorkspaceEffectError, "EFFECT_GENERATION_MISMATCH"):
            self.effect.apply(bad)

    def test_rollback_is_digest_bound(self):
        receipt = self.effect.apply(request())
        result = self.effect._rollback_verified(receipt)
        self.assertEqual(result["status"], "ROLLED_BACK")
        self.assertFalse((self.workspace / "canary" / "result.txt").exists())

    def test_receipt_only_rollback_is_refused(self):
        receipt = self.effect.apply(request())
        with self.assertRaisesRegex(LocalWorkspaceEffectError, "ROLLBACK_AUTHORIZATION_REQUIRED"):
            self.effect.rollback(receipt)
        self.assertTrue((self.workspace / "canary" / "result.txt").exists())

    def test_rollback_tamper_refused(self):
        receipt = self.effect.apply(request())
        (self.workspace / "canary" / "result.txt").write_text("tampered", encoding="utf-8")
        with self.assertRaisesRegex(LocalWorkspaceEffectError, "ROLLBACK_DIGEST_MISMATCH"):
            self.effect._rollback_verified(receipt)

    def test_cold_process_readback(self):
        receipt = self.effect.apply(request())
        payload = json.dumps({"workspace": str(self.workspace), "receipt": receipt})
        code = (
            "import json,sys;from pathlib import Path;"
            "x=json.loads(sys.stdin.read());"
            "p=Path(x['workspace'])/x['receipt']['relative_path'];"
            "print(json.dumps({'exists':p.exists(),'sha256':__import__('hashlib').sha256(p.read_bytes()).hexdigest().upper()}))"
        )
        run = subprocess.run([sys.executable, "-B", "-c", code], input=payload,
                             text=True, capture_output=True, check=True, timeout=12)
        cold = json.loads(run.stdout)
        self.assertTrue(cold["exists"])
        self.assertEqual(cold["sha256"], receipt["content_sha256"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
