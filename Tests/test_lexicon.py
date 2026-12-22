import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import lexicon
from Core.recomposition.cli import main as cli_main


def _sha(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class LexiconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.src = self.dir / "raw.txt"
        self.src.write_text("raw material family one", encoding="utf-8")
        self.core = self.dir / "core.txt"
        self.core.write_text("deterministic core rule", encoding="utf-8")
        self.store_path = self.dir / "lexicon.jsonl"
        self.store = lexicon.Store(self.store_path)

    def tearDown(self):
        self.tmp.cleanup()

    def _core(self):
        return {"file": str(self.core), "rule": "test rule", "sha256": _sha(str(self.core))}

    def _src(self):
        return [lexicon._pin_file(str(self.src))]

    def _define(self, term="ALPHA", statement="Alpha is the first test term.", **kw):
        kw.setdefault("sources", self._src())
        kw.setdefault("core", self._core())
        return lexicon.define(self.store, term, statement, **kw)

    def test_fingerprint_is_stable_and_payload_bound(self):
        a = self._define()
        self.assertEqual(a["fingerprint"], lexicon.definition_fingerprint(a))
        b = lexicon.make_definition("BETA", "Beta is the second test term.",
                                    sources=self._src(), core=self._core())
        self.assertEqual(b["fingerprint"], lexicon.definition_fingerprint(b))
        self.assertNotEqual(a["fingerprint"], b["fingerprint"])
        c = lexicon.make_definition("ALPHA", "Alpha is the first test term!",
                                    sources=self._src(), core=self._core())
        self.assertNotEqual(a["fingerprint"], c["fingerprint"])

    def test_unknown_predicate_fails_closed(self):
        with self.assertRaises(lexicon.UnknownPredicate):
            self._define(predicates=("MIGHT_BE_LIKE",))
        self.assertEqual(len(self.store.rows), 0)
        self.assertEqual(len(lexicon.PREDICATE_FAMILIES), 10)

    def test_bad_state_and_bad_proof_rejected(self):
        with self.assertRaises(ValueError):
            self._define(state="PROBABLY_TRUE")
        with self.assertRaises(ValueError):
            self._define(proof_status="PROVEN")
        with self.assertRaises(ValueError):
            lexicon.make_definition("GAMMA", "x", sources=[], core=self._core())
        with self.assertRaises(ValueError):
            lexicon.make_definition("GAMMA", "x", sources=[{"locator": "/x", "sha256": "zz"}],
                                    core=self._core())

    def test_define_is_append_only_and_refuses_duplicate(self):
        self._define()
        with self.assertRaises(ValueError):
            self._define(statement="A different meaning without supersession.")
        self.assertEqual(len(self.store.rows), 1)
        reopened = lexicon.Store(self.store_path, create=False)
        self.assertIn("ALPHA", reopened.definitions)

    def test_revise_supersedes_previous_fingerprint_and_keeps_history(self):
        old = self._define()
        new = lexicon.revise(self.store, "ALPHA", statement="Alpha is the first revised term.")
        self.assertEqual(new["revision"], 2)
        self.assertEqual(new["supersedes"], old["fingerprint"])
        self.assertNotEqual(new["fingerprint"], old["fingerprint"])
        self.assertEqual(len(self.store.rows), 2)
        self.assertEqual(self.store.rows[0]["statement"], old["statement"])
        self.assertEqual(self.store.definitions["ALPHA"]["fingerprint"], new["fingerprint"])
        # a no-op revision does not append
        same = lexicon.revise(self.store, "ALPHA", statement="Alpha is the first revised term.")
        self.assertEqual(same["fingerprint"], new["fingerprint"])
        self.assertEqual(len(self.store.rows), 2)

    def test_link_requires_known_terms_and_predicate(self):
        self._define("ALPHA")
        self._define("BETA", "Beta rests on alpha.")
        e = lexicon.link(self.store, "BETA", "DEPENDS_ON", "ALPHA", basis="test")
        self.assertEqual(e["subject_fingerprint"], self.store.definitions["BETA"]["fingerprint"])
        self.assertEqual(lexicon.dependents(self.store, "ALPHA"), ["BETA"])
        with self.assertRaises(lexicon.UnknownPredicate):
            lexicon.link(self.store, "BETA", "TRUSTS", "ALPHA")
        with self.assertRaises(ValueError):
            lexicon.link(self.store, "BETA", "DEPENDS_ON", "MISSING")

    def test_verify_detects_source_change_and_propagate_marks_unresolved(self):
        self._define()
        self.assertTrue(lexicon.verify(self.store)["ok"])
        self.src.write_text("raw material family one CHANGED", encoding="utf-8")
        rep = lexicon.verify(self.store)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["stale"][0]["reason"], "source_changed")
        self.assertEqual(rep["stale"][0]["term"], "ALPHA")
        out = lexicon.propagate(self.store)
        self.assertEqual(out["definitions_invalidated"][0]["term"], "ALPHA")
        cur = self.store.definitions["ALPHA"]
        self.assertEqual(cur["state"], "UNRESOLVED")
        self.assertEqual(cur["proof"]["status"], "INVALIDATED")
        self.assertEqual(cur["revision"], 2)
        n = len(self.store.rows)
        lexicon.propagate(self.store)  # idempotent on unchanged staleness
        self.assertEqual(len(self.store.rows), n)

    def test_edge_goes_stale_when_term_revised(self):
        self._define("ALPHA")
        self._define("BETA", "Beta rests on alpha.")
        lexicon.link(self.store, "BETA", "DEPENDS_ON", "ALPHA")
        lexicon.revise(self.store, "ALPHA", state="HYPOTHESIS")
        rep = lexicon.verify(self.store)
        self.assertEqual(len(rep["stale_edges"]), 1)
        self.assertFalse(rep["ok"])

    def test_tampered_row_is_detected(self):
        self._define()
        lines = self.store_path.read_text(encoding="utf-8").splitlines()
        row = json.loads(lines[0])
        row["statement"] = "Alpha was quietly rewritten."
        self.store_path.write_text(json.dumps(row) + "\n", encoding="utf-8")
        rep = lexicon.verify(lexicon.Store(self.store_path, create=False))
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["tampered"][0]["kind"], "definition")

    def test_translator_machine_human_and_unknown(self):
        self._define(predicates=("IS_A",))
        m = lexicon.to_machine(self.store, "alpha")
        self.assertEqual(m["status"], "CANDIDATE_INTERPRETATION")
        self.assertEqual(m["term"], "ALPHA")
        self.assertEqual(m["predicates"], ["IS_A"])
        self.assertEqual(m["contract"], "UD-R010/closed-1")
        h = lexicon.to_human(self.store, "ALPHA")
        self.assertIn("Alpha is the first test term.", h["text"])
        self.assertIn("state: SOURCE_ASSERTED", h["text"])
        u = lexicon.to_machine(self.store, "UNSEEN_THING")
        self.assertEqual(u["status"], "UNKNOWN")
        self.assertEqual(lexicon.to_human(self.store, "UNSEEN_THING")["status"], "UNKNOWN")

    def test_from_human_is_candidate_only(self):
        self._define()
        r = lexicon.from_human(self.store, "tell me about alpha")
        self.assertEqual(r["status"], "CANDIDATE_INTERPRETATION")
        self.assertEqual(r["candidates"][0]["term"], "ALPHA")
        self.assertEqual(r["semantic_equivalence"], "NOT_INFERRED")
        self.assertEqual(r["permission_effect"], "NONE")
        none = lexicon.from_human(self.store, "")
        self.assertEqual(none["status"], "UNKNOWN")
        self.assertEqual(none["candidates"], [])

    def test_seed_populates_owner_terms_and_verifies(self):
        out = lexicon.seed(self.store)
        self.assertEqual(out["definitions"], len(lexicon.SEED_TERMS))
        self.assertEqual(out["edges"], len(lexicon.SEED_LINKS))
        terms = self.store.definitions
        for t in ("TRUTH", "AUTHORITY", "INTEGRITY", "HIERARCHY_OF_VALUES",
                  "SOVEREIGN_HUMAN_PRINCIPLE", "FABRICA_ULTIMA",
                  "SMALL_CONCEPT_MODEL", "DEFINITION_FINGERPRINT",
                  "BACK_PROPAGATION", "FULL_GOD_MODE_BENCHMARK"):
            self.assertIn(t, terms)
        self.assertIn("only one unknowable truth", terms["TRUTH"]["statement"])
        self.assertEqual(terms["FULL_GOD_MODE_BENCHMARK"]["state"], "HYPOTHESIS")
        self.assertEqual(terms["FULL_GOD_MODE_BENCHMARK"]["proof"]["status"], "UNPROVEN")
        self.assertEqual(lexicon.dependents(self.store, "TRUTH"), ["INTEGRITY", "TRUTHS_EMANATE"])
        rep = lexicon.verify(self.store)
        self.assertTrue(rep["ok"], rep)
        again = lexicon.seed(self.store)
        self.assertEqual(again["added"], [])
        self.assertEqual(len(self.store.rows), len(lexicon.SEED_TERMS) + len(lexicon.SEED_LINKS))

    def test_seed_does_not_import_legacy_concept_store(self):
        self.assertFalse(hasattr(lexicon, "ConceptDictionary"))
        out = lexicon.seed(self.store)
        self.assertTrue(all(t.isupper() for t in out["added"] if not t.startswith("edge:")))

    def test_cli_lexicon_roundtrip(self):
        rc = cli_main(["--lexicon", str(self.store_path), "lexicon", "--action", "seed"])
        self.assertEqual(rc, 0)
        rc = cli_main(["--lexicon", str(self.store_path), "lexicon", "--action", "verify"])
        self.assertEqual(rc, 0)
        rc = cli_main(["--lexicon", str(self.store_path), "lexicon", "--action", "show",
                       "--term", "AUTHORITY"])
        self.assertEqual(rc, 0)
        rc = cli_main(["--lexicon", str(self.store_path), "lexicon", "--action", "translate",
                       "--term", "SMALL_CONCEPT_MODEL"])
        self.assertEqual(rc, 0)
        rc = cli_main(["--lexicon", str(self.store_path), "lexicon", "--action", "propagate"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
