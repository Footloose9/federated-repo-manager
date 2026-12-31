"""Tests for the FU local Ollama hive adapter (Scripts/ollama_hive_adapter.py)."""
import json
import subprocess
import sys
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "Scripts" / "ollama_hive_adapter.py"


def _ollama_up() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3).read()
        return True
    except Exception:
        return False


def _run(request: dict) -> dict:
    r = subprocess.run([sys.executable, "-B", str(ADAPTER)], input=json.dumps(request).encode("utf-8"),
                       capture_output=True, timeout=150)
    return json.loads(r.stdout.decode("utf-8", errors="replace"))


class OllamaAdapterTests(unittest.TestCase):
    def test_missing_prompt_is_a_well_formed_fail_response(self):
        out = _run({"schema": "PB_JSON_STDIO_PROVIDER_REQUEST_V1", "prompt": ""})
        self.assertEqual(out["schema"], "PB_JSON_STDIO_PROVIDER_RESPONSE_V1")
        self.assertEqual(out["status"], "FAIL")
        self.assertEqual(out["reason"], "prompt_required")
        self.assertEqual(out["provenance_refs"], [])

    @unittest.skipUnless(_ollama_up(), "local Ollama is not reachable")
    def test_adapter_answers_through_json_stdio_provider(self):
        from Core.coordination.json_stdio_provider import (JsonStdioProvider,
                                                           JsonStdioProviderConfig)
        cfg = JsonStdioProviderConfig(command=(sys.executable, "-B", str(ADAPTER)),
                                      provider_id="provider:ollama-local", timeout_seconds=120.0)
        res = JsonStdioProvider(cfg).complete(
            prompt="Reply with exactly: OK", context={"items": []}, metadata={"request_id": "t"})
        self.assertTrue(str(res.get("answer") or "").strip())
        self.assertEqual(res.get("model_metadata", {}).get("adapter"), "fu_ollama_hive_adapter")


if __name__ == "__main__":
    unittest.main()
