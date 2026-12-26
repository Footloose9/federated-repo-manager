"""Tests for deterministic pinned-bundle answer checking."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core.recomposition import answer_check, local_bridge


class AnswerCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.facts = [
            {"id": "F1", "claim": "Authority remains NONE.", "required": True},
            {"id": "F2", "claim": "No TPM write was performed.", "required": True},
            {"id": "F3", "claim": "The check is rendering-only.", "required": False},
        ]
        self.bundle_path, self.bundle_sha = self._write_bundle(self.facts)

    def tearDown(self):
        self.tmp.cleanup()

    def _write_bundle(self, facts, contract=answer_check.BUNDLE_CONTRACT, name="bundle.json"):
        p = self.root / name
        obj = {"contract": contract, "bundle_id": "TEST-BUNDLE", "facts": facts}
        raw = json.dumps(obj).encode("utf-8")
        p.write_bytes(raw)
        return p, hashlib.sha256(raw).hexdigest()

    def _exchange_row(self, text, prompt=None):
        if prompt is None:
            bundle = answer_check.load_bundle(self.bundle_path, self.bundle_sha)
            prompt = answer_check.build_bundle_prompt(bundle)
        return {
            "contract": local_bridge.CONTRACT, "provider": "ollama", "endpoint": "http://127.0.0.1:11434",
            "model": "llama3.2:1b", "response_text": text, "prompt": prompt,
            "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "response_sha256": hashlib.sha256((text or "").encode("utf-8")).hexdigest(),
            "provider_done": True, "error": None,
        }

    def _check_exchange(self, text, prompt=None):
        store = self.root / "exchanges.jsonl"
        row = self._exchange_row(text, prompt=prompt)
        store.write_text(json.dumps(row) + "\n", encoding="utf-8")
        return answer_check.check_exchange(
            bundle_path=self.bundle_path, bundle_sha256=self.bundle_sha,
            exchange_sha256=row["response_sha256"], checks_path=self.root / "checks.jsonl",
            exchange_store_path=store)

    def test_exact_required_lines_accept_and_are_not_authority(self):
        rec = self._check_exchange("Authority remains NONE.\nNo TPM write was performed.\n")
        self.assertEqual(rec["outcome"], "ACCEPT")
        self.assertEqual(rec["reason"], "ALL_REQUIRED_EXACT_LINES_PRESENT")
        self.assertEqual(rec["required_total"], 2)
        self.assertEqual(rec["required_covered"], 2)
        self.assertEqual(rec["authority_effect"], "NONE")
        self.assertEqual(rec["epistemic_state"], "EXACT_RENDERING_CHECK")
        self.assertEqual(rec["bundle_sha256"], self.bundle_sha)
        exchange = json.loads((self.root / "exchanges.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(rec["prompt_sha256"], exchange["prompt_sha256"])

    def test_exchange_with_wrong_prompt_refuses(self):
        with self.assertRaises(ValueError) as ctx:
            self._check_exchange("Authority remains NONE.\nNo TPM write was performed.\n",
                                 prompt="different prompt")
        self.assertIn("exchange_prompt_mismatch", str(ctx.exception))
        self.assertFalse((self.root / "checks.jsonl").exists())

    def test_tampered_response_hash_refuses(self):
        row = self._exchange_row("Authority remains NONE.\nNo TPM write was performed.\n")
        row["response_sha256"] = "a" * 64
        store = self.root / "tampered.jsonl"
        store.write_text(json.dumps(row) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            answer_check.check_exchange(
                bundle_path=self.bundle_path, bundle_sha256=self.bundle_sha,
                exchange_sha256="a" * 64, checks_path=self.root / "checks.jsonl",
                exchange_store_path=store)
        self.assertIn("exchange_response_hash_mismatch", str(ctx.exception))

    def test_bullets_and_whitespace_are_normalised(self):
        rec = self._check_exchange("- Authority   remains NONE.\n2. No TPM write was performed.\n")
        self.assertEqual(rec["outcome"], "ACCEPT")

    def test_optional_line_may_appear(self):
        rec = self._check_exchange(
            "Authority remains NONE.\nNo TPM write was performed.\nThe check is rendering-only.\n")
        self.assertEqual(rec["outcome"], "ACCEPT")
        self.assertEqual(rec["covered_fact_ids"], ["F1", "F2", "F3"])

    def test_unsupported_line_rejects(self):
        rec = self._check_exchange(
            "Authority remains NONE.\nNo TPM write was performed.\nThe device is trusted.\n")
        self.assertEqual(rec["outcome"], "REJECT")
        self.assertIn("UNSUPPORTED_LINES", rec["reason"])
        self.assertEqual(rec["unsupported_lines"], ["The device is trusted."])

    def test_negated_or_reworded_claim_rejects(self):
        rec = self._check_exchange("Authority does not remain NONE.\nNo TPM write was performed.\n")
        self.assertEqual(rec["outcome"], "REJECT")
        self.assertEqual(rec["missing_fact_ids"], ["F1"])
        self.assertIn("Authority does not remain NONE.", rec["unsupported_lines"])

    def test_missing_required_rejects(self):
        rec = self._check_exchange("Authority remains NONE.\n")
        self.assertEqual(rec["outcome"], "REJECT")
        self.assertEqual(rec["missing_fact_ids"], ["F2"])
        self.assertEqual(rec["unsupported_lines"], [])

    def test_empty_answer_rejects(self):
        rec = self._check_exchange("  \n")
        self.assertEqual(rec["outcome"], "REJECT")
        self.assertEqual(rec["reason"], "EMPTY_ANSWER")

    def test_duplicate_lines_reject(self):
        rec = self._check_exchange(
            "Authority remains NONE.\nNo TPM write was performed.\nAuthority remains NONE.\n")
        self.assertEqual(rec["outcome"], "REJECT")
        self.assertIn("DUPLICATE_LINES", rec["reason"])
        self.assertEqual(rec["duplicate_lines"], ["Authority remains NONE."])

    def test_bundle_digest_mismatch_refuses(self):
        with self.assertRaises(answer_check.BundleError) as ctx:
            answer_check.load_bundle(self.bundle_path, "0" * 64)
        self.assertIn("bundle_digest_mismatch", str(ctx.exception))

    def test_bad_contract_and_duplicate_fact_refuse(self):
        bad, sha = self._write_bundle(self.facts, contract="OTHER", name="bad_contract.json")
        with self.assertRaises(answer_check.BundleError):
            answer_check.load_bundle(bad, sha)
        dup, sha = self._write_bundle([
            {"id": "F1", "claim": "Same claim.", "required": True},
            {"id": "F2", "claim": "Same claim.", "required": False},
        ], name="dup.json")
        with self.assertRaises(answer_check.BundleError):
            answer_check.load_bundle(dup, sha)
        noreq, sha = self._write_bundle([
            {"id": "F1", "claim": "Only optional.", "required": False},
        ], name="noreq.json")
        with self.assertRaises(answer_check.BundleError):
            answer_check.load_bundle(noreq, sha)

    def test_unknown_exchange_is_not_laundered(self):
        with self.assertRaises(LookupError):
            answer_check.check_exchange(
                bundle_path=self.bundle_path, bundle_sha256=self.bundle_sha,
                exchange_sha256="a" * 64, checks_path=self.root / "checks.jsonl",
                exchange_store_path=self.root / "missing.jsonl")

    def test_verify_runs_model_and_appends_both_records(self):
        payload = {"response": "Authority remains NONE.\nNo TPM write was performed.",
                   "done": True, "model": "llama3.2:1b"}
        with mock.patch.object(local_bridge, "_post", return_value=payload) as post:
            rec = answer_check.verify_bundle(
                self.root, self.bundle_path, self.bundle_sha, model="llama3.2:1b",
                url=local_bridge.DEFAULT_URL, provider="ollama",
                store_path=self.root / "exchanges.jsonl",
                checks_path=self.root / "checks.jsonl")
        self.assertEqual(rec["outcome"], "ACCEPT")
        self.assertEqual(rec["authority_effect"], "NONE")
        self.assertEqual(post.call_count, 1)
        requested_prompt = post.call_args.args[2]["prompt"]
        self.assertIn("Authority remains NONE.", requested_prompt)
        self.assertIn("You may also include OPTIONAL lines exactly as written, at most once each.", requested_prompt)
        self.assertIn("Emit all 2 required line(s); no other lines are allowed.", requested_prompt)
        exchanges = local_bridge.read_store(self.root / "exchanges.jsonl")
        checks = answer_check.read_checks(self.root / "checks.jsonl")
        self.assertEqual(len(exchanges), 1)
        self.assertEqual(len(checks), 1)
        self.assertEqual(exchanges[0]["epistemic_state"], "HYPOTHESIS")
        self.assertEqual(exchanges[0]["authority_effect"], "NONE")

    def test_verify_fabricated_extra_line_rejects_and_records(self):
        payload = {"response": "Authority remains NONE.\nNo TPM write was performed.\nTrust me.",
                   "done": True, "model": "llama3.2:1b"}
        with mock.patch.object(local_bridge, "_post", return_value=payload):
            rec = answer_check.verify_bundle(
                self.root, self.bundle_path, self.bundle_sha, model="llama3.2:1b",
                url=local_bridge.DEFAULT_URL, provider="ollama",
                store_path=self.root / "exchanges.jsonl",
                checks_path=self.root / "checks.jsonl")
        self.assertEqual(rec["outcome"], "REJECT")
        self.assertEqual(rec["unsupported_lines"], ["Trust me."])
        self.assertEqual(len(answer_check.read_checks(self.root / "checks.jsonl")), 1)


if __name__ == "__main__":
    unittest.main()
