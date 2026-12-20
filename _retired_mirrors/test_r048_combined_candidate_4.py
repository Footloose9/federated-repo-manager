"""R048 source-closed 35-tool/R033 wrapper cold-process smoke regression."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "src" / "root_baton_r033_combined_candidate_r048.py"
FINGERPRINT = "F2ADB26C4CD978B4F41202587F100D7683683B2F7DCA00DE0705922D808FCD29"


class R048CombinedCandidateTests(unittest.TestCase):
    def test_cold_process_preserves_35_tool_surface_and_root_independence(self):
        with tempfile.TemporaryDirectory(prefix="r048-candidate-", dir=ROOT) as state:
            env = {
                key: value
                for key, value in os.environ.items()
                if not key.upper().startswith(("OPENAI_", "ANTHROPIC_", "AWS_", "AZURE_"))
                and not key.upper().endswith(("_API_KEY", "_PASSWORD", "_SECRET", "_TOKEN"))
            }
            env.update(
                ROOT_R048_BATON_R033_CANDIDATE="1",
                ROOT_BATON_MCP_CANDIDATE="1",
                ROOT_BATON_STATE_DIR=str(state),
                PYTHONDONTWRITEBYTECODE="1",
            )
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                    "protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "r048-test", "version": "1"},
                }},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
                    "name": "root_transport_profile", "arguments": {},
                }},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
                    "name": "root_bounded_status", "arguments": {},
                }},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {
                    "name": "brain_work_claim", "arguments": {},
                }},
            ]
            run = subprocess.run(
                [sys.executable, "-I", "-B", str(ENTRY)],
                input="".join(json.dumps(item, separators=(",", ":")) + "\n" for item in requests),
                text=True,
                capture_output=True,
                cwd=ROOT,
                env=env,
                timeout=20,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stderr, "")
            replies = [json.loads(line) for line in run.stdout.splitlines() if line.strip()]
            self.assertEqual([item["id"] for item in replies], [1, 2, 3, 4, 5])
            listed = replies[1]["result"]
            self.assertEqual(len(listed["tools"]), 35)
            self.assertEqual(listed["toolSurfaceFingerprint"], FINGERPRINT)
            profile = replies[2]["result"]["structuredContent"]
            self.assertEqual(profile["tool_surface_count"], 35)
            self.assertEqual(profile["tool_surface_fingerprint"], FINGERPRINT)
            self.assertEqual(len(profile["allowed_tools"]), 35)
            self.assertIn("root_local_baton", profile["allowed_tools"])
            self.assertEqual(profile["release_state"]["installed_registered"], "STAGED_ONLY")
            self.assertEqual(profile["release_state"]["live_consumer_accepted"], "NOT_ESTABLISHED")
            root = replies[3]["result"]["structuredContent"]
            self.assertEqual(root["authority_effect"], "NONE")
            self.assertEqual(root["cryptographic_root_native_currentness"], "NOT_ESTABLISHED")
            denied = replies[4]["result"]
            self.assertTrue(denied["isError"])
            self.assertFalse(denied["structuredContent"]["root_native_accepted"])


if __name__ == "__main__":
    unittest.main()
