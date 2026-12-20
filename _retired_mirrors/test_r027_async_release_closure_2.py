"""Disposable source-closure and packaged-entrypoint checks for R027."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import seal_r027_async_release as sealer


REQUESTS = "\n".join(
    json.dumps(value, sort_keys=True)
    for value in (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "r027-package", "version": "1"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "root_bounded_status", "arguments": {}}},
    )
) + "\n"
FINGERPRINT = "27087C85A4DF4078A79AD7F21CA7F71DDE021445ECE124B14B18D765E21ACAEC"


class R027AsyncReleaseClosureTests(unittest.TestCase):
    def test_seal_and_verify_disposable_release(self):
        with tempfile.TemporaryDirectory(prefix="r027-release-") as raw:
            output = Path(raw)
            manifest = sealer.build_release(output)
            self.assertFalse(manifest["live_adoption"])
            self.assertEqual(manifest["tool_count"], 34)
            self.assertEqual(sealer.verify_release(output)["classification"], "STAGED_SOURCE_CLOSED_CANDIDATE_NOT_SELECTED")

    def test_packaged_entrypoint_preserves_host_schema(self):
        with tempfile.TemporaryDirectory(prefix="r027-release-") as raw:
            output = Path(raw)
            sealer.build_release(output)
            completed = subprocess.run(
                [sys.executable, "-B", str(output / "server" / "root_mcp_stdio.py")],
                input=REQUESTS,
                text=True,
                capture_output=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, msg=completed.stderr)
            self.assertEqual(completed.stderr, "")
            replies = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
            self.assertEqual(len(replies), 3)
            self.assertEqual(len(replies[1]["result"]["tools"]), 34)
            self.assertEqual(replies[1]["result"]["toolSurfaceFingerprint"], FINGERPRINT)

    def test_unlisted_file_and_tampered_dependency_fail_closed(self):
        with tempfile.TemporaryDirectory(prefix="r027-release-") as raw:
            output = Path(raw)
            sealer.build_release(output)
            (output / "server" / "unexpected.py").write_text("# drift\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "UNLISTED_OR_MISSING_SERVER_FILES"):
                sealer.verify_release(output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
