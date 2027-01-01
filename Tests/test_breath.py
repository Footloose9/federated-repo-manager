"""R328 breath formalization tests: Pneuma observe + Anima checkpoint bound into BreathSession."""
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition.breath import BreathSession, SUBJECT
from Core.semantics import Change


class TestBreath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.state = root / "state"
        self.lib = root / "lib"
        self.state.mkdir()
        self.lib.mkdir()
        (self.lib / "_content.csv").write_text("sha256,canonical_path,size,title\n", encoding="utf-8")
        (self.lib / "_provenance.csv").write_text("sha256,old_path,old_name\n", encoding="utf-8")
        (self.lib / "_deleted.csv").write_text("sha256,deleted_path,kept_path,bytes,ts\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_baseline_then_unchanged_after_commit_and_restore(self):
        s1 = BreathSession(state_dir=self.state, lib_dir=self.lib)
        cont, cur = s1.observe()
        self.assertIs(cont.change, Change.BASELINE)
        self.assertTrue(cont.evaluation_needed)
        out = s1.commit(cont, cur)
        self.assertEqual(out["change"], "baseline")
        self.assertEqual(out["events"], 1)
        self.assertTrue((self.state / "breathe_state.json").is_file())

        # a new session restores the Anima checkpoint (event chain) and observes no material change
        s2 = BreathSession(state_dir=self.state, lib_dir=self.lib)
        self.assertEqual(s2.restored_events, 1)
        cont2, cur2 = s2.observe()
        self.assertIs(cont2.change, Change.UNCHANGED)
        self.assertFalse(cont2.evaluation_needed)
        out2 = s2.commit(cont2, cur2)
        self.assertEqual(out2["events"], 2)

    def test_material_change_is_seen_by_pneuma(self):
        s = BreathSession(state_dir=self.state, lib_dir=self.lib)
        cont, cur = s.observe()
        s.commit(cont, cur)
        with (self.lib / "_deleted.csv").open("a", encoding="utf-8") as fh:
            fh.write("a" * 64 + ",x,y,1,1\n")
        cont2, cur2 = s.observe()
        self.assertIs(cont2.change, Change.CHANGED)
        self.assertTrue(cont2.evaluation_needed)

    def test_checkpoint_payload_matches_state(self):
        s = BreathSession(state_dir=self.state, lib_dir=self.lib)
        cont, cur = s.observe()
        out = s.commit(cont, cur)
        state = json.loads((self.state / "breathe_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["checkpoint"], out["checkpoint"])
        self.assertEqual(state["observation"]["source"], "Core.recomposition.breath")
        self.assertEqual(state["last_change"], Change.BASELINE.value)
        # the stored observation is exactly the material that was observed
        self.assertEqual(state["observation"]["material"], cur.material)


if __name__ == "__main__":
    unittest.main()
