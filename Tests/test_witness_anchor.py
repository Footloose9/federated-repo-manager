"""Control-plane witness anchor (R024) — adversarial tests.

Each test attacks one claim the anchor makes.  The anchor is only worth
having if restoring/deleting/editing state inside the checkout shows up as
DRIFTED or REGRESSED against a record that lives outside it.
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from Core.recomposition import witness  # noqa: E402


def make_repo(root: Path, decisions=2, defs=3) -> Path:
    for rel in witness.scope_files(root):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# " + rel + "\n", encoding="utf-8")
    es = root / "engine_state"
    es.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(es / "archaeology_ledger.db")
    con.execute("CREATE TABLE occurrence (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT)")
    con.execute("CREATE TABLE event (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT)")
    con.execute("CREATE TABLE decision (id INTEGER PRIMARY KEY AUTOINCREMENT, disposition TEXT)")
    for _ in range(decisions):
        con.execute("INSERT INTO decision (disposition) VALUES ('kept')")
    con.commit()
    con.close()
    with open(es / "lexicon.jsonl", "w", encoding="utf-8") as fh:
        for i in range(defs):
            fh.write(json.dumps({"kind": "definition", "term": "t%d" % i}) + "\n")
        fh.write(json.dumps({"kind": "edge", "from": "a", "to": "b"}) + "\n")
    (root / "Knowledge").mkdir(parents=True, exist_ok=True)
    (root / "Knowledge" / "NOW.md").write_text("# state\n", encoding="utf-8")
    return root


class AnchorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo")
        self.state = Path(self.tmp.name) / "external" / "anchors.jsonl"

    def test_01_state_inside_repo_is_refused(self):
        inside = self.root / "engine_state" / "anchors.jsonl"
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=inside, repo_root=self.root)
        self.assertEqual(cm.exception.code, "STATE_INSIDE_REPO")
        self.assertFalse(inside.exists())
        with self.assertRaises(witness.AnchorError) as cm:
            witness.anchor_status(state_path=inside, repo_root=self.root)
        self.assertEqual(cm.exception.code, "STATE_INSIDE_REPO")

    def test_02_no_anchor_is_reported_not_assumed(self):
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "NO_ANCHOR")
        self.assertEqual(st["records"], 0)
        self.assertTrue(st["chain_ok"])
        self.assertFalse(self.state.exists())  # status must not create state

    def test_03_record_then_current_and_unchanged_is_noop(self):
        r1 = witness.record_anchor(state_path=self.state, repo_root=self.root, note="first")
        self.assertTrue(r1["recorded"])
        self.assertEqual(r1["seq"], 1)
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "CURRENT")
        self.assertEqual(st["changed"], [])
        self.assertEqual(st["regressed"], [])
        again = witness.record_anchor(state_path=self.state, repo_root=self.root)
        self.assertFalse(again["recorded"])
        self.assertEqual(again["reason"], "UNCHANGED")
        self.assertEqual(len(witness.load_chain(self.state)), 1)

    def test_04_material_digest_is_the_mutual_witness_canonical_digest(self):
        from Core.mutual_witness.canonical import digest
        m = witness.control_material(self.root)
        self.assertEqual(witness.material_digest(m), digest(m))
        self.assertEqual(m["schema"], witness.MATERIAL_SCHEMA)
        # the scope boundary is the pinned file list, not "everything"
        self.assertEqual(sorted(m["scope"]), sorted(witness.scope_files(self.root)))

    def test_05_scope_edit_shows_as_drift_and_new_anchor(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root)
        target = self.root / witness.SCOPE_FILES[0]
        target.write_text("# edited by someone else\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "DRIFTED")
        self.assertIn("scope." + witness.SCOPE_FILES[0], st["changed"])
        self.assertEqual(st["regressed"], [])
        r2 = witness.record_anchor(state_path=self.state, repo_root=self.root, note="after edit")
        self.assertEqual(r2["seq"], 2)
        recs = witness.load_chain(self.state)
        self.assertEqual(recs[1]["prev"], recs[0]["digest"])
        self.assertEqual(witness.anchor_status(state_path=self.state,
                                               repo_root=self.root)["anchored"], "CURRENT")

    def test_06_deleted_decision_row_is_regressed_and_refused(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root)
        con = sqlite3.connect(self.root / "engine_state" / "archaeology_ledger.db")
        con.execute("DELETE FROM decision WHERE id = (SELECT MAX(id) FROM decision)")
        con.commit()
        con.close()
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "REGRESSED")
        self.assertIn("decisions", st["regressed"])
        before = len(witness.load_chain(self.state))
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root)
        self.assertEqual(cm.exception.code, "REGRESSION")
        self.assertIn("decisions", cm.exception.detail)
        self.assertEqual(len(witness.load_chain(self.state)), before)

    def test_07_lexicon_shrink_is_regressed(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root)
        lex = self.root / "engine_state" / "lexicon.jsonl"
        lines = lex.read_text(encoding="utf-8").splitlines()
        lex.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "REGRESSED")
        self.assertIn("edges", st["regressed"])
        self.assertIn("lexicon.file_sha256", st["changed"])

    def test_08_chain_tamper_is_detected_not_ignored(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root, note="one")
        (self.root / "Knowledge" / "NOW.md").write_text("# state v2\n", encoding="utf-8")
        r2 = witness.record_anchor(state_path=self.state, repo_root=self.root, note="two")
        self.assertEqual(r2["seq"], 2)
        recs = witness.load_chain(self.state)
        recs[1]["note"] = "rewritten"
        self.state.write_text("\n".join(json.dumps(r, sort_keys=True) for r in recs) + "\n",
                              encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertFalse(st["chain_ok"])
        self.assertEqual(st["anchored"], "CHAIN_BROKEN")
        self.assertEqual(st["error"], "CHAIN_DIGEST:record 2")
        with self.assertRaises(witness.AnchorError):
            witness.record_anchor(state_path=self.state, repo_root=self.root)

    def test_09_truncated_head_is_detected(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root, note="one")
        sw = self.root / witness.SCOPE_FILES[0]
        sw.write_text("# v2\n", encoding="utf-8")
        witness.record_anchor(state_path=self.state, repo_root=self.root, note="two")
        recs = witness.load_chain(self.state)
        # attacker drops the first record to make seq restart at 1
        self.state.write_text(json.dumps(recs[1], sort_keys=True) + "\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        # seq 2 with prev set: CHAIN_SEQ fires before anything is trusted
        self.assertEqual(st["anchored"], "CHAIN_BROKEN")
        self.assertTrue(st["error"].startswith("CHAIN_SEQ"))

    def test_10_missing_ledger_is_explicit(self):
        (self.root / "engine_state" / "archaeology_ledger.db").unlink()
        m = witness.control_material(self.root)
        self.assertFalse(m["ledger"]["present"])
        self.assertEqual(witness.counters(m)["decisions"], 0)
        r = witness.record_anchor(state_path=self.state, repo_root=self.root)
        self.assertTrue(r["recorded"])
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "CURRENT")

    def test_11_state_file_append_preserves_prior_records(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root, note="one")
        raw1 = self.state.read_bytes()
        (self.root / "Knowledge" / "NOW.md").write_text("# state v2\n", encoding="utf-8")
        r2 = witness.record_anchor(state_path=self.state, repo_root=self.root, note="two")
        raw2 = self.state.read_bytes()
        self.assertTrue(raw2.startswith(raw1))
        self.assertEqual(r2["seq"], 2)
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "CURRENT")
        self.assertEqual(st["last_seq"], 2)

    def test_12_live_ledger_growth_is_current_not_drift(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root)
        con = sqlite3.connect(self.root / "engine_state" / "archaeology_ledger.db")
        con.execute("INSERT INTO event (kind) VALUES ('tick')")
        con.commit()
        con.close()
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "CURRENT")
        self.assertEqual(st["pinned_changed"], [])
        self.assertIn("ledger.event.rows", st["advanced"])
        self.assertEqual(st["regressed"], [])
        # a live system advances, so a new record is still allowed and chains
        r = witness.record_anchor(state_path=self.state, repo_root=self.root, note="after tick")
        self.assertTrue(r["recorded"])
        self.assertEqual(r["seq"], 2)


class OwnerSignatureTests(unittest.TestCase):
    """R025: the anchor chain carries the owner's Ed25519 signature."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo")
        self.state = Path(self.tmp.name) / "external" / "anchors.jsonl"

    def _key(self, name="owner"):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        key = Ed25519PrivateKey.generate()
        path = Path(self.tmp.name) / (name + ".ed25519")
        path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption()))
        return path

    def _advance(self):
        con = sqlite3.connect(self.root / "engine_state" / "archaeology_ledger.db")
        con.execute("INSERT INTO event (kind) VALUES ('tick')")
        con.commit()
        con.close()

    def test_13_signed_anchor_verifies_and_pins_public_key_only(self):
        r = witness.record_anchor(state_path=self.state, repo_root=self.root,
                                  note="signed", key_path=str(self._key()))
        self.assertTrue(r["recorded"])
        self.assertEqual(r["tier"], "owner_ed25519")
        self.assertTrue(r["signed"])
        self.assertTrue(r["key_pinned"])
        self.assertRegex(r["sig"], r"\A[0-9a-f]{128}\Z")
        rec = json.loads(self.state.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(set(rec["signer"]), {"key_id", "pub", "alg", "scheme"})
        self.assertRegex(rec["signer"]["pub"], r"\A[0-9a-f]{64}\Z")
        blob = self.state.read_text(encoding="utf-8")
        self.assertNotIn("PRIVATE KEY", blob)
        self.assertNotIn("openssh-key-v1", blob)
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["tier"], "owner_ed25519")
        self.assertTrue(st["chain_ok"])
        self.assertEqual(st["signed_records"], 1)
        self.assertEqual(st["unsigned_records"], 0)
        self.assertTrue(st["signer"]["sig_verified"])
        self.assertTrue(st["signer"]["trusted"])
        self.assertTrue(st["signer"]["pinned"])
        self.assertEqual(st["anchored"], "CURRENT")
        keys = witness.load_owner_keys(self.state)
        self.assertIn(rec["signer"]["key_id"], keys)

    def test_14_tampering_a_signed_record_breaks_the_signature(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root,
                              note="signed", key_path=str(self._key()))
        lines = self.state.read_text(encoding="utf-8").splitlines()
        rec = json.loads(lines[0])
        rec["note"] = "rewritten"
        rec["material"]["now_md_sha256"] = "0" * 64
        rec["material_digest"] = witness.material_digest(rec["material"])
        rec["digest"] = witness._record_digest(rec)
        self.state.write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertFalse(st["chain_ok"])
        self.assertEqual(st["anchored"], "CHAIN_BROKEN")
        self.assertTrue(st["error"].startswith("CHAIN_SIGNATURE"), st["error"])

    def test_15_record_signed_by_an_unpinned_key_is_refused(self):
        other = witness.load_owner_signer(self._key("intruder"))
        witness.record_anchor(state_path=self.state, repo_root=self.root,
                              note="signed", key_path=str(self._key()))
        # an attacker re-signs the whole record with their own key: hash chain
        # and embedded signature are self-consistent, but the pinned key differs
        rec = json.loads(self.state.read_text(encoding="utf-8").splitlines()[0])
        rec.pop("sig")
        rec["signer"] = {"key_id": other.key_id, "pub": other.pub_hex,
                         "alg": "ed25519", "scheme": witness.SIG_SCHEMA}
        rec["digest"] = witness._record_digest(rec)
        rec["sig"] = other.sign_object(witness.ANCHOR_DOMAIN, dict(rec))
        self.state.write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertFalse(st["chain_ok"])
        self.assertTrue(st["error"].startswith("CHAIN_UNTRUSTED_KEY"), st["error"])

    def test_16_signed_chain_refuses_unsigned_append(self):
        w = witness.load_owner_signer(self._key())
        witness.record_anchor(state_path=self.state, repo_root=self.root, signer=w)
        self._advance()
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root, note="downgrade")
        self.assertEqual(cm.exception.code, "UNSIGNED_AFTER_SIGNED")
        r = witness.record_anchor(state_path=self.state, repo_root=self.root, note="ok", signer=w)
        self.assertEqual(r["seq"], 2)
        self.assertTrue(r["signed"])
        # a hand-appended unsigned record after a signed one is also refused
        lines = self.state.read_text(encoding="utf-8").splitlines()
        signed_before = json.loads(lines[-1])
        forgot = json.loads(lines[0])
        forgot.pop("sig"); forgot.pop("signer")
        forgot["seq"] = 3; forgot["prev"] = signed_before["digest"]; forgot["tier"] = witness.TIER
        forgot["digest"] = witness._record_digest(forgot)
        with self.assertRaises(witness.AnchorError) as cm:
            witness.verify_chain([json.loads(lines[0]), signed_before, forgot])
        self.assertEqual(cm.exception.code, "CHAIN_UNSIGNED_AFTER_SIGNED")

    def test_17_legacy_unsigned_records_then_signed_is_allowed(self):
        witness.record_anchor(state_path=self.state, repo_root=self.root, note="legacy")
        self._advance()
        r = witness.record_anchor(state_path=self.state, repo_root=self.root, note="signed",
                                  signer=witness.load_owner_signer(self._key()))
        self.assertEqual(r["seq"], 2)
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertTrue(st["chain_ok"])
        self.assertEqual((st["signed_records"], st["unsigned_records"]), (1, 1))
        self.assertEqual(st["anchored"], "CURRENT")

    def test_18_key_loader_types_are_checked(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        good = witness.load_owner_signer(self._key())
        self.assertEqual(len(good.key_id), 32)
        rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        rpath = Path(self.tmp.name) / "rsa.key"
        rpath.write_bytes(rsa_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        with self.assertRaises(witness.AnchorError) as cm:
            witness.load_owner_signer(rpath)
        self.assertEqual(cm.exception.code, "KEY_NOT_ED25519")
        missing = Path(self.tmp.name) / "nope.key"
        with self.assertRaises(witness.AnchorError) as cm:
            witness.load_owner_signer(missing)
        self.assertEqual(cm.exception.code, "KEY_UNREADABLE")

    def test_19_export_writes_a_portable_attestation(self):
        with self.assertRaises(witness.AnchorError) as cm:
            witness.export_anchor(state_path=self.state, out_path=Path(self.tmp.name) / "a.json",
                                  repo_root=self.root)
        self.assertEqual(cm.exception.code, "NOTHING_SIGNED")
        witness.record_anchor(state_path=self.state, repo_root=self.root,
                              note="signed", signer=witness.load_owner_signer(self._key()))
        out = Path(self.tmp.name) / "offline" / "anchor.json"
        with self.assertRaises(witness.AnchorError) as cm:
            witness.export_anchor(state_path=self.state, out_path=self.root / "anchor.json",
                                  repo_root=self.root)
        self.assertEqual(cm.exception.code, "STATE_INSIDE_REPO")
        e = witness.export_anchor(state_path=self.state, out_path=out, repo_root=self.root)
        self.assertTrue(e["exported"])
        bundle = json.loads(out.read_text(encoding="utf-8"))
        rec = bundle["record"]
        unsigned = {k: v for k, v in rec.items() if k != "sig"}
        from Core.mutual_witness import crypto
        crypto.verify_object(bytes.fromhex(rec["signer"]["pub"]), witness.ANCHOR_DOMAIN,
                             unsigned, rec["sig"])
        self.assertEqual(rec["digest"], e["digest"])


    def test_20_regression_needs_owner_ratified_rebaseline(self):
        w = witness.load_owner_signer(self._key())
        witness.record_anchor(state_path=self.state, repo_root=self.root,
                              note="baseline", signer=w)
        lex = self.root / "engine_state" / "lexicon.jsonl"
        lex.write_text(json.dumps({"kind": "definition", "term": "t0"}) + "\n"
                       + json.dumps({"kind": "edge", "from": "a", "to": "b"}) + "\n",
                       encoding="utf-8")
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root,
                                  note="lost defs", signer=w)
        self.assertEqual(cm.exception.code, "REGRESSION")
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root,
                                  note="empty reason", signer=w, rebaseline="  ")
        self.assertEqual(cm.exception.code, "REGRESSION")
        r = witness.record_anchor(state_path=self.state, repo_root=self.root,
                                  note="destroyed then re-seeded", signer=w,
                                  rebaseline="concurrent session truncated the store; rebuilt from seed")
        self.assertTrue(r["recorded"])
        rec = witness.load_chain(self.state)[-1]
        self.assertEqual(rec["supersedes"]["seq"], 1)
        self.assertEqual(rec["supersedes"]["regressed"], ["definitions"])
        self.assertEqual(rec["supersedes"]["from"], {"definitions": 3})
        self.assertEqual(rec["supersedes"]["to"], {"definitions": 1})
        self.assertIn("rebuilt from seed", rec["supersedes"]["reason"])
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "CURRENT")
        self.assertTrue(st["chain_ok"])

    def test_21_rebaseline_without_regression_is_refused_and_reason_is_signed(self):
        w = witness.load_owner_signer(self._key())
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root,
                                  signer=w, rebaseline="nothing shrank")
        self.assertEqual(cm.exception.code, "NO_REGRESSION")
        self.assertFalse(self.state.exists())
        witness.record_anchor(state_path=self.state, repo_root=self.root, signer=w)
        lex = self.root / "engine_state" / "lexicon.jsonl"
        lex.write_text(json.dumps({"kind": "definition", "term": "t0"}) + "\n"
                       + json.dumps({"kind": "edge", "from": "a", "to": "b"}) + "\n",
                       encoding="utf-8")
        witness.record_anchor(state_path=self.state, repo_root=self.root, signer=w,
                              rebaseline="real reason")
        lines = self.state.read_text(encoding="utf-8").splitlines()
        rec = json.loads(lines[-1])
        rec["supersedes"]["reason"] = "rewritten"
        lines[-1] = json.dumps(rec, sort_keys=True)
        self.state.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(witness.AnchorError):
            witness.verify_chain(witness.load_chain(self.state))

    def test_22_rebaseline_is_not_a_blanket_waiver(self):
        w = witness.load_owner_signer(self._key())
        witness.record_anchor(state_path=self.state, repo_root=self.root, signer=w)
        lex = self.root / "engine_state" / "lexicon.jsonl"
        lex.write_text(json.dumps({"kind": "definition", "term": "t0"}) + "\n"
                       + json.dumps({"kind": "edge", "from": "a", "to": "b"}) + "\n",
                       encoding="utf-8")
        witness.record_anchor(state_path=self.state, repo_root=self.root, signer=w,
                              rebaseline="first loss accepted")
        lex.write_text(json.dumps({"kind": "edge", "from": "a", "to": "b"}) + "\n",
                       encoding="utf-8")
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root, signer=w,
                                  note="second loss")
        self.assertEqual(cm.exception.code, "REGRESSION")

    def test_23_receipts_are_bound_into_the_material(self):
        self.assertFalse(witness.control_material(self.root)["receipts"]["present"])
        rdir = self.root / "engine_state" / "mutual_witness" / "receipts"
        rdir.mkdir(parents=True)
        (rdir / "R1_RECEIPT.json").write_text('{"ok": true}\n', encoding="utf-8")
        witness.record_anchor(state_path=self.state, repo_root=self.root, note="bound")
        self.assertEqual(witness.anchor_status(state_path=self.state, repo_root=self.root)["anchored"],
                         "CURRENT")
        (rdir / "R1_RECEIPT.json").write_text('{"ok": false}\n', encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "DRIFTED")
        self.assertIn("receipts.files.R1_RECEIPT.json", st["pinned_changed"])

    def test_24_receipt_removal_and_addition_are_drift(self):
        rdir = self.root / "engine_state" / "mutual_witness" / "receipts"
        rdir.mkdir(parents=True)
        (rdir / "R1_RECEIPT.json").write_text('{"ok": true}\n', encoding="utf-8")
        witness.record_anchor(state_path=self.state, repo_root=self.root)
        (rdir / "R2_RECEIPT.json").write_text('{"ok": true}\n', encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "DRIFTED")
        self.assertIn("receipts.files.R2_RECEIPT.json", st["pinned_changed"])
        witness.record_anchor(state_path=self.state, repo_root=self.root, note="two")
        (rdir / "R1_RECEIPT.json").unlink()
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "DRIFTED")
        self.assertIn("receipts.files.R1_RECEIPT.json", st["pinned_changed"])


    def _milestone_receipt(self):
        from Core.mutual_witness.crypto import Signer
        from Core.mutual_witness.receipts import make_milestone_receipt
        art = self.root / "Knowledge" / "RECEIPT_ARTIFACT.md"
        art.write_text("pinned evidence\n", encoding="utf-8")
        signer = Signer.generate()
        receipt = make_milestone_receipt(
            "M-TEST", ["Knowledge/RECEIPT_ARTIFACT.md"], signer,
            issued_at="2026-12-24T00:00:00Z", note="test receipt",
            repo_root=str(self.root))
        rdir = self.root / "engine_state" / "mutual_witness" / "receipts"
        rdir.mkdir(parents=True, exist_ok=True)
        rpath = rdir / "M1_RECEIPT.json"
        rpath.write_text(json.dumps(receipt, sort_keys=True) + "\n", encoding="utf-8")
        return art, rpath

    def test_25_broken_receipt_refuses_reanchor_even_when_material_is_unchanged(self):
        art, rpath = self._milestone_receipt()
        r1 = witness.record_anchor(state_path=self.state, repo_root=self.root,
                                   note="valid receipts")
        self.assertEqual(r1["receipts_verified"], 1)
        art.write_text("changed evidence\n", encoding="utf-8")
        before = self.state.read_text(encoding="utf-8")
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root,
                                  note="should refuse")
        self.assertEqual(cm.exception.code, "RECEIPTS_INVALID")
        self.assertIn("M1_RECEIPT.json", cm.exception.detail)
        self.assertEqual(self.state.read_text(encoding="utf-8"), before)

    def test_26_tampered_or_malformed_receipt_blocks_anchoring(self):
        _art, rpath = self._milestone_receipt()
        rec = json.loads(rpath.read_text(encoding="utf-8"))
        rec["note"] = "rewritten after signature"
        rpath.write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root)
        self.assertEqual(cm.exception.code, "RECEIPTS_INVALID")
        self.assertFalse(self.state.exists())
        rpath.write_text("{not json\n", encoding="utf-8")
        with self.assertRaises(witness.AnchorError) as cm:
            witness.record_anchor(state_path=self.state, repo_root=self.root)
        self.assertEqual(cm.exception.code, "RECEIPTS_INVALID")
        self.assertFalse(self.state.exists())

    def test_27_status_detects_artifact_change_behind_an_unchanged_receipt(self):
        art, _rpath = self._milestone_receipt()
        witness.record_anchor(state_path=self.state, repo_root=self.root)
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "CURRENT")
        self.assertEqual(st["receipts_verified"], 1)
        self.assertEqual(st["receipts_invalid"], [])
        art.write_text("edited after anchoring\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "DRIFTED")
        self.assertTrue(st["chain_ok"])
        self.assertEqual(st["receipts_verified"], 0)
        self.assertEqual(len(st["receipts_invalid"]), 1)
        self.assertTrue(st["receipts_invalid"][0].startswith("M1_RECEIPT.json:"))

    def test_28_status_reports_tampered_and_malformed_receipts(self):
        _art, rpath = self._milestone_receipt()
        witness.record_anchor(state_path=self.state, repo_root=self.root)
        rec = json.loads(rpath.read_text(encoding="utf-8"))
        rec["note"] = "rewritten after anchoring"
        rpath.write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "DRIFTED")
        self.assertEqual(st["receipts_verified"], 0)
        self.assertTrue(st["receipts_invalid"][0].startswith("M1_RECEIPT.json:"))
        rpath.write_text("{bad json\n", encoding="utf-8")
        st = witness.anchor_status(state_path=self.state, repo_root=self.root)
        self.assertEqual(st["anchored"], "DRIFTED")
        self.assertEqual(st["receipts_invalid"],
                         ["M1_RECEIPT.json:JSONDecodeError"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
