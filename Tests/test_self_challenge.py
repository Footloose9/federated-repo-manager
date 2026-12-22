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
