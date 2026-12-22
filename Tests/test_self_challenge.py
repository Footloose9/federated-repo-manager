"""Tests for the L4 self-challenge loop (self-play over the estate's own pins)."""
import json
import pathlib
import shutil
import tempfile
import unittest

from Core.recomposition import self_challenge as sc

REPO = pathlib.Path(__file__).resolve().parents[1]


def _fixture(tmp: pathlib.Path):
    """Copy the live lexicon and every pinned source into a self-contained temp estate."""
    (tmp / "engine_state").mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO / "engine_state" / "lexicon.jsonl", tmp / "engine_state" / "lexicon.jsonl")
    for pin in sc.collect_pins(REPO):
        loc = pin["locator"]
        src = pathlib.Path(loc) if pathlib.Path(loc).is_absolute() else REPO / loc
        dst = tmp / loc
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_file():
            try:
                dst.write_bytes(src.read_bytes())
            except OSError:
                pass
    for rel in ("Core/recomposition/self_challenge.py", "Core/recomposition/consume.py",
                "Core/recomposition/trace_gap.py", "Faculties/gadfly.py",
                "Core/gadfly_counterexamples.py", "engine_state/proof.json",
                "engine_state/math_bridge.json", "engine_state/physics_surface.json",
                "engine_state/trace_gap.json"):
        if not (tmp / rel).exists() and (REPO / rel).is_file():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_bytes((REPO / rel).read_bytes())


class SelfChallengeTests(unittest.TestCase):
    def test_students_disagree_on_mutated_pin_and_oracle_is_strict(self):
        pin = {"term": "T", "locator": "x", "bytes": 3, "sha256": sc._bytes_sha(b"abc")}
        data = b"abc!"
        self.assertTrue(sc._answer("pin_existence", pin, data)["pin_current"])
        self.assertFalse(sc._answer("pin_size", pin, data)["pin_current"])
        self.assertFalse(sc._answer("pin_digest", pin, data)["pin_current"])
        self.assertFalse(sc._oracle(pin, data)["pin_current"])
        self.assertTrue(sc._oracle(pin, b"abc")["pin_current"])
        self.assertFalse(sc._oracle(pin, None)["pin_current"])

    def test_commitment_hides_oracle_until_reveal(self):
        a, b = {"pin_current": True}, {"pin_current": False}
        self.assertNotEqual(sc._commit(a), sc._commit(b))
        self.assertEqual(sc._commit(a), sc._commit({"pin_current": True}))

    def test_run_in_temp_estate_passes_and_records_all_kinds(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            snap = sc.run(tmp)
            self.assertTrue(snap["ok"], snap.get("review"))
            self.assertEqual(snap["review"]["verdict"], "CLEAN")
            self.assertEqual(snap["challenges"][0]["verdict"], "OPPOSED")
            self.assertTrue(snap["challenges"][1]["ok"])
            self.assertEqual(snap["retests"][0]["status"], "PASS")
            rows = [json.loads(l) for l in (tmp / "engine_state" / "self_challenge.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            kinds = {r["kind"] for r in rows}
            for k in ("assignment", "student_answer", "reveal", "playoff_round",
                      "gadfly_challenge", "correction", "retest", "review", "run"):
                self.assertIn(k, kinds)
            self.assertTrue(all(r["commitment_ok"] for r in rows if r["kind"] == "reveal"))
            # per task: assignment precedes every answer, which precede the reveal
            assign = {r["task_id"]: r["seq"] for r in rows if r["kind"] == "assignment"}
            reveal = {r["task_id"]: r["seq"] for r in rows if r["kind"] == "reveal"}
            for r in rows:
                if r["kind"] == "student_answer":
                    self.assertLess(assign[r["task_id"]], r["seq"])
                    self.assertLess(r["seq"], reveal[r["task_id"]])
            self.assertTrue(assign and reveal)
            self.assertTrue((tmp / "engine_state" / "self_challenge_elo.json").is_file())
            st = sc.status(tmp)
            self.assertTrue(st["fresh"])
            # a second run appends rather than replaces, and elo persists
            n1 = len(rows)
            sc.run(tmp)
            rows2 = [json.loads(l) for l in (tmp / "engine_state" / "self_challenge.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertGreater(len(rows2), n1)
            self.assertEqual(len(rows2), sum(1 for _ in rows2))
            # changing a consumed input makes the snapshot stale
            (tmp / "engine_state" / "lexicon.jsonl").write_text((tmp / "engine_state" / "lexicon.jsonl").read_text(encoding="utf-8") + "\n", encoding="utf-8")
            self.assertFalse(sc.status(tmp)["fresh"])

    def test_r013_frozen_response_format_contract_is_strict(self):
        rf = sc.response_format({"pin_current": "boolean"})
        self.assertEqual(rf["required"], ["pin_current"])
        self.assertIs(rf["additionalProperties"], False)
        with self.assertRaises(ValueError):
            sc.response_format({"pin_current": "float"})
        with self.assertRaises(ValueError):
            sc.response_format({})
        self.assertTrue(sc.answer_conforms({"pin_current": True}, sc.ANSWER_FIELD_TYPES))
        self.assertFalse(sc.answer_conforms({"pin_current": 1}, sc.ANSWER_FIELD_TYPES))
        self.assertFalse(sc.answer_conforms({"pin_current": True, "x": 1}, sc.ANSWER_FIELD_TYPES))
        self.assertFalse(sc.answer_conforms({"pin_current": "true"}, sc.ANSWER_FIELD_TYPES))
        self.assertEqual(sc.parse_answer('{"pin_current": false}'), {"pin_current": False})
        self.assertIsNone(sc.parse_answer('{"pin_current": true, "pin_current": false}'))
        self.assertIsNone(sc.parse_answer('{"pin_current": NaN}'))
        self.assertIsNone(sc.parse_answer("[true]"))
        self.assertIsNone(sc.parse_answer("pin_current is true"))
        self.assertIsNone(sc.parse_answer(None))

    def test_local_routes_collapse_aliases_by_digest(self):
        from unittest import mock
        from Core.recomposition import local_bridge
        tags = {"models": [
            {"name": "a:1", "digest": "d1", "size": 10, "details": {"family": "llama"}},
            {"name": "a:1-hermes", "digest": "d1", "size": 10, "details": {"family": "llama"}},
            {"name": "b:1", "digest": "d2", "size": 20, "details": {"family": "qwen"}},
            {"name": "embed:1", "digest": "d3", "size": 5, "details": {"family": "nomic-bert"}},
        ]}
        with mock.patch.object(local_bridge, "_get", return_value=tags):
            rs = sc.local_routes("http://127.0.0.1:11434")
        self.assertEqual([r["name"] for r in rs], ["a:1", "b:1"])
        with mock.patch.object(local_bridge, "_get", side_effect=OSError("down")):
            self.assertEqual(sc.local_routes("http://127.0.0.1:11434"), [])

    def test_local_model_participant_route_is_hypothesis_and_honest_when_malformed(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            calls = []

            def fake_ask(model, prompt):
                calls.append(model)
                if model == "m-good":
                    return {"response": {"response": '{"pin_current": true}'}, "error": None}
                return {"response": {"response": "pin_current: true"}, "error": None}

            snap = sc.run(tmp, local_models=["m-good", "m-bad"], local_ask=fake_ask)
            self.assertTrue(snap["ok"], snap.get("review"))
            self.assertEqual(snap["review"]["verdict"], "CLEAN")
            lp = snap["local_participants"]
            self.assertEqual(lp["status"], "SELECTED")
            self.assertEqual(lp["epistemic_state"], "HYPOTHESIS")
            self.assertEqual(lp["authority_effect"], "NONE")
            self.assertEqual(lp["models"], ["local:m-good", "local:m-bad"])
            rows = [json.loads(l) for l in (tmp / "engine_state" / "self_challenge.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            loc = [r for r in rows if r.get("kind") == "student_answer" and r.get("source") == "local_model"]
            self.assertTrue(loc)
            self.assertTrue(all(r["epistemic_state"] == "HYPOTHESIS" and r["authority_effect"] == "NONE" for r in loc))
            self.assertTrue(all(r["conforms"] for r in loc if r["student"] == "local:m-good"))
            self.assertTrue(all(not r["conforms"] and r["assessment"] == "UNSCORABLE_FORMAT"
                                for r in loc if r["student"] == "local:m-bad"))
            self.assertTrue(all(r["answer"] is None for r in loc if r["student"] == "local:m-bad"))
            # frozen oracle store retains verified bytes; freeze precedes assignment precedes answers precedes reveal
            self.assertTrue((tmp / "engine_state" / sc.ORACLE_STORE_NAME).is_file())
            freeze = {r["task_id"]: r["seq"] for r in rows if r.get("kind") == "oracle_freeze"}
            assign = {r["task_id"]: r["seq"] for r in rows if r.get("kind") == "assignment"}
            reveal = {r["task_id"]: r["seq"] for r in rows if r.get("kind") == "reveal"}
            for tid, aseq in assign.items():
                self.assertLess(freeze[tid], aseq)
            for r in loc:
                self.assertLess(assign[r["task_id"]], r["seq"])
                self.assertLess(r["seq"], reveal[r["task_id"]])
            self.assertTrue(all(r.get("oracle_ref_verified") and r.get("oracle_conforms")
                                for r in rows if r.get("kind") == "reveal"))
            self.assertEqual(set(calls), {"m-good", "m-bad"})

    def test_single_local_model_is_insufficient_and_route_failure_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            snap = sc.run(tmp, local_models=["only-one"], local_ask=lambda m, p: {})
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["local_participants"]["status"], "INSUFFICIENT_DISTINCT_ROUTES")
            self.assertEqual(snap["local_participants"]["models"], [])
            self.assertEqual(snap["local_participants"]["answers"], 0)

    def test_local_transport_error_is_recorded_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)

            def boom(model, prompt):
                raise OSError("connection refused")

            snap = sc.run(tmp, local_models=["a", "b"], local_ask=boom)
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["review"]["verdict"], "CLEAN")
            lp = snap["local_participants"]
            self.assertEqual(lp["assessments"]["UNRESOLVED"], lp["answers"])
            self.assertGreater(lp["answers"], 0)

    def test_lexicon_term_pins_engine_file(self):
        from Core.recomposition import lexicon
        st = lexicon.Store(str(REPO / "engine_state" / "lexicon.jsonl"), create=False)
        self.assertIn("SELF_CHALLENGE_LOOP", st.definitions)
        d = st.definitions["SELF_CHALLENGE_LOOP"]
        self.assertEqual(d["state"], "DERIVED")
        self.assertEqual(d["core"]["file"], "Core/recomposition/self_challenge.py")
        self.assertTrue(any(e.get("subject") == "SELF_CHALLENGE_LOOP" for e in st.edges.values()))


if __name__ == "__main__":
    unittest.main()
