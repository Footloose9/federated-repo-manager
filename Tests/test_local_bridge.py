"""Tests for Core/recomposition/local_bridge.py — loopback local-LM bridge."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core.recomposition import local_bridge


class LocalBridgeTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.repo = Path(self.td.name)
        (self.repo / "engine_state").mkdir()
        real = local_bridge.REPO / "engine_state" / "lexicon.jsonl"
        if not real.is_file():
            self.skipTest("no seeded lexicon.jsonl in repo")
        shutil.copy(real, self.repo / "engine_state" / "lexicon.jsonl")
        self.store = self.repo / "engine_state" / "local_lm_exchanges.jsonl"

    def tearDown(self):
        self.td.cleanup()

    def test_non_loopback_endpoints_are_refused(self):
        for url in ("http://192.168.1.5:11434", "https://127.0.0.1:11434", "http://example.com:11434"):
            with self.assertRaises(local_bridge.NotLoopback):
                local_bridge.ask("m", "p", url=url)
        # loopback accepted (transport mocked)
        with mock.patch.object(local_bridge, "_post", return_value={"response": "ok", "done": True}) as p:
            local_bridge.ask("m", "p", url="http://127.0.0.1:11434")
        self.assertEqual(p.call_args[0][1], "/api/generate")

    def test_prompt_carries_fingerprint_and_statement(self):
        from Core.recomposition import lexicon
        lex = lexicon.Store(self.repo / "engine_state" / "lexicon.jsonl", create=False)
        mf = local_bridge.machine_form(lex, ["TRUTH"])
        st = {t: lex.definitions[t]["statement"] for t in mf if t in lex.definitions}
        prompt = local_bridge.build_prompt(mf, None, st)
        self.assertIn("TERM TRUTH", prompt)
        self.assertIn(mf["TRUTH"]["fingerprint"], prompt)
        self.assertIn("UNSUPPORTED", prompt)
        self.assertIn("Do not invent definitions", prompt)

    def test_exchange_appends_and_is_never_proof(self):
        fake = {"response": "restated text", "done": True, "model": "llama3.2:1b"}
        with mock.patch.object(local_bridge, "_post", return_value=fake):
            r1 = local_bridge.exchange(self.repo, model="llama3.2:1b", terms=["TRUTH"], store_path=self.store)
            r2 = local_bridge.exchange(self.repo, model="llama3.2:1b", terms=["TRUTH"], store_path=self.store)
        self.assertEqual(r1["epistemic_state"], "HYPOTHESIS")
        self.assertEqual(r1["authority_effect"], "NONE")
        self.assertTrue(r1["provider_done"])
        self.assertEqual(r1["prompt_sha256"], r2["prompt_sha256"])
        rows = local_bridge.read_store(self.store)
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["response_sha256"], None)
        st = local_bridge.status(store_path=self.store, url="http://127.0.0.1:11434")
        self.assertEqual(st["exchanges"], 2)
        self.assertEqual(st["completed"], 2)
        self.assertEqual(st["models_answered"], ["llama3.2:1b"])

    def test_llama_cpp_resident_provider_uses_chat_completions(self):
        fake = {"model": "g2-1b", "choices": [{"finish_reason": "stop",
                "message": {"role": "assistant", "content": "resident answer"}}]}
        with mock.patch.object(local_bridge, "_post", return_value=fake) as p:
            rec = local_bridge.exchange(self.repo, model="g2-1b", terms=["TRUTH"],
                                        store_path=self.store,
                                        url=local_bridge.RESIDENT_URL, provider="llama_cpp")
        self.assertEqual(p.call_args[0][1], "/v1/chat/completions")
        payload = p.call_args[0][2]
        self.assertEqual(payload["messages"][0]["role"], "user")
        self.assertEqual(payload["temperature"], 0)
        self.assertEqual(payload["seed"], 0)
        self.assertFalse(payload["stream"])
        self.assertEqual(rec["provider"], "llama_cpp")
        self.assertEqual(rec["endpoint"], "http://127.0.0.1:18080")
        self.assertTrue(rec["provider_done"])
        self.assertEqual(rec["response_text"], "resident answer")
        self.assertEqual(rec["epistemic_state"], "HYPOTHESIS")
        self.assertEqual(rec["authority_effect"], "NONE")
        with mock.patch.object(local_bridge, "live_models", return_value=["g2-1b"]):
            st = local_bridge.status(store_path=self.store, url=local_bridge.RESIDENT_URL,
                                     provider="llama_cpp")
        self.assertEqual(st["provider"], "llama_cpp")
        self.assertTrue(st["provider_up"])
        self.assertEqual(st["completed"], 1)

    def test_llama_cpp_provider_still_refuses_non_loopback(self):
        with self.assertRaises(local_bridge.NotLoopback):
            local_bridge.ask("g2-1b", "p", url="http://192.168.40.41:18080",
                             provider="llama_cpp")
        with self.assertRaises(ValueError):
            local_bridge.ask("g2-1b", "p", provider="unknown")

    def test_provider_failure_is_recorded_not_raised(self):
        with mock.patch.object(local_bridge, "_post", side_effect=OSError("refused")):
            r = local_bridge.exchange(self.repo, model="x", terms=["TRUTH"], store_path=self.store)
        self.assertIn("refused", r["error"])
        self.assertFalse(r["provider_done"])
        self.assertIsNone(r["response_text"])
        self.assertEqual(local_bridge.status(store_path=self.store)["completed"], 0)


if __name__ == "__main__":
    unittest.main()
