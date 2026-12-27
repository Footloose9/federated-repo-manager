"""Continuation-note tests: regeneration derives state from disk and preserves
the owner-directed active increment verbatim."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _test_state  # noqa: F401  (isolates engine state base)

from Core import continuation
from Core.mutual_witness import crypto


class TestContinuation(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="cont_test_")
        self.repo = Path(self._td.name)
        (self.repo / "Knowledge").mkdir()
        (self.repo / "engine_state").mkdir()

    def tearDown(self):
        self._td.cleanup()

    def test_verified_state_comes_from_disk(self):
        (self.repo / "engine_state" / "cycle_count.json").write_text(
            json.dumps({"cycle_count": 42}), encoding="utf-8")
        (self.repo / "Knowledge" / "R900_EXAMPLE_20261231.md").write_text(
            "# R900 — Example report\n\nbody\n", encoding="utf-8")
        state = continuation.observe_state(self.repo)
        self.assertEqual(state["cycle_count"], 42)
        self.assertEqual(state["latest_reports"][0]["file"],
                         "Knowledge/R900_EXAMPLE_20261231.md")
        self.assertIn("R900 — Example report", state["latest_reports"][0]["title"])
        self.assertIsNone(state["ledger"])

    def test_active_block_is_preserved_across_regeneration(self):
        now = self.repo / "Knowledge" / "NOW.md"
        first = continuation.write_now(now, self.repo, active="Do the increment X.")
        self.assertTrue(now.is_file())
        self.assertEqual(first["state"]["cycle_count"], None)
        # second pass with no active arg must carry the block forward verbatim
        second = continuation.write_now(now, self.repo)
        self.assertTrue(second["active_preserved"])
        self.assertEqual(continuation.read_active_block(now), "Do the increment X.")
        # changing an observed fact changes the verified block, not the active one
        (self.repo / "engine_state" / "cycle_count.json").write_text(
            json.dumps({"cycle_count": 7}), encoding="utf-8")
        third = continuation.write_now(now, self.repo)
        text = now.read_text(encoding="utf-8")
        self.assertIn("Runtime cycle: 7", text)
        self.assertIn("Do the increment X.", text)
        self.assertEqual(third["active_preserved"], True)

    def test_restoration_contract_pointer_never_names_an_absent_file(self):
        state = continuation.observe_state(self.repo)
        text = continuation.render(state, "x")
        self.assertNotIn("`docs/RESTORATION_CONTRACT.md`", text)
        self.assertIn("Core/archaeology/planner.py", text)
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "RESTORATION_CONTRACT.md").write_text("# contract\n", encoding="utf-8")
        text2 = continuation.render(continuation.observe_state(self.repo), "x")
        self.assertIn("- Contract for any restoration/historical work: `docs/RESTORATION_CONTRACT.md`", text2)

    def test_missing_active_block_falls_back_to_placeholder(self):
        now = self.repo / "Knowledge" / "NOW.md"
        now.write_text("# stale\n", encoding="utf-8")
        continuation.write_now(now, self.repo)
        block = continuation.read_active_block(now)
        self.assertIn("No active increment is recorded", block)

    def _witness_dir(self, base: Path) -> Path:
        """Temp witness state dir: the keystore pins one generated key while
        keys/ also holds an unpinned key that must never be chosen."""
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        def pem(k):
            return k.private_bytes(serialization.Encoding.PEM,
                                   serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption())

        wdir = base / "witness"
        keys = wdir / "keys"
        keys.mkdir(parents=True)
        pinned = Ed25519PrivateKey.generate()
        pub_raw = pinned.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        (keys / "aaa_unpinned.pem").write_bytes(pem(Ed25519PrivateKey.generate()))
        (keys / "owner_signer.pem").write_bytes(pem(pinned))
        store = {"schema": "mw/owner-keys/v1", "keys": [{
            "alg": "ed25519", "key_id": crypto.key_id(pub_raw), "pub": pub_raw.hex(),
            "pinned_utc": "2026-12-27T00:00:00Z", "source": "test"}]}
        (wdir / "owner_keys.json").write_text(json.dumps(store), encoding="utf-8")
        return wdir

    def test_owner_key_is_only_taken_from_the_pinned_keystore(self):
        with tempfile.TemporaryDirectory(prefix="cont_witness_") as wd:
            wdir = self._witness_dir(Path(wd))
            state = str(wdir / "anchors.jsonl")
            with mock.patch.dict(os.environ, {"FABRICA_WITNESS_STATE": state}, clear=False):
                os.environ.pop("FABRICA_WITNESS_KEY", None)
                self.assertEqual(continuation._owner_key_path().name, "owner_signer.pem")
                override = Path(wd) / "override.pem"
                override.write_bytes((wdir / "keys" / "owner_signer.pem").read_bytes())
                os.environ["FABRICA_WITNESS_KEY"] = str(override)
                self.assertEqual(continuation._owner_key_path(), override)
                os.environ.pop("FABRICA_WITNESS_KEY", None)
            # without a keystore no key may be chosen, even though key files exist
            (wdir / "owner_keys.json").unlink()
            with mock.patch.dict(os.environ, {"FABRICA_WITNESS_STATE": state}, clear=False):
                os.environ.pop("FABRICA_WITNESS_KEY", None)
                self.assertIsNone(continuation._owner_key_path())

    def test_main_does_not_anchor_a_scratch_note(self):
        out_path = self.repo / "Knowledge" / "NOW.md"
        fake_state = {"repo": str(self.repo), "cycle_count": None, "git_head": None,
                      "git_subject": None, "latest_reports": []}
        with tempfile.TemporaryDirectory(prefix="cont_witness_") as wd:
            env = {"FABRICA_WITNESS_STATE": str(Path(wd) / "anchors.jsonl")}
            with mock.patch.dict(os.environ, env, clear=False):
                os.environ.pop("FABRICA_WITNESS_KEY", None)
                buf = io.StringIO()
                with mock.patch.object(continuation, "observe_state", return_value=fake_state), \
                        contextlib.redirect_stdout(buf):
                    rc = continuation.main(["--path", str(out_path)])
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertNotIn("anchor", out)
            self.assertTrue(out_path.is_file())
            self.assertFalse((Path(wd) / "anchors.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
