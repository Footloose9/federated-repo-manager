import json
import os
import tempfile
import unittest

from Core import gadfly_gate


class TestGadflyGate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self._tmp.name, "gadfly.jsonl")
        self._old = os.environ.get("GADFLY_LOG")
        os.environ["GADFLY_LOG"] = self.log

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GADFLY_LOG", None)
        else:
            os.environ["GADFLY_LOG"] = self._old
        self._tmp.cleanup()

    def _records(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(l) for l in fh if l.strip()]

    def test_total_deterministic_function_passes(self):
        v = gadfly_gate.challenge(lambda s: s.upper(), label="upper")
        self.assertTrue(v["ok"])
        self.assertEqual(v["hard"], [])
        self.assertEqual(self._records(), [])

    def test_raising_function_is_blocked_and_logged(self):
        def boom(s):
            if s == "":
                raise ValueError("empty input")
            return s[::-1]
        v = gadfly_gate.challenge(boom, label="boom")
        self.assertFalse(v["ok"])
        self.assertEqual(v["hard"][0]["kind"], "raised")
        recs = self._records()
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["label"], "boom")
        self.assertFalse(recs[0]["ok"])

    def test_none_output_and_nondeterminism_block(self):
        v1 = gadfly_gate.challenge(lambda s: None if s == "" else s, label="nontotal")
        self.assertFalse(v1["ok"])
        self.assertIn("returned_none", [h["kind"] for h in v1["hard"]])
        state = {"n": 0}

        def flaky(s):
            state["n"] += 1
            return s if state["n"] % 2 else s + "!"
        v2 = gadfly_gate.challenge(flaky, label="flaky")
        self.assertFalse(v2["ok"])
        self.assertIn("nondeterministic", [h["kind"] for h in v2["hard"]])

    def test_identity_is_soft_only(self):
        v = gadfly_gate.challenge(lambda s: s, label="identity")
        self.assertTrue(v["ok"])
        self.assertEqual([s["kind"] for s in v["soft"]], ["identity_collapse"])
        self.assertEqual(len(self._records()), 1)

    def test_gate_couples_to_real_acceptance_decision(self):
        """The live rule: an independently accepted morphism is still blocked
        by a hard gadfly counterexample."""
        import sys
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from Core import autonomous_integration as ai
        from Core.events import Capability
        from Core.mathematics.transfer_learning import (
            CapabilityMorphism, TransferDirection,
        )

        def cap(name):
            return Capability(name=name, faculty="test", description=name,
                              input_contract="core.input", output_contract="core.output",
                              requires=(), provides=(), version="1.0")

        def morphism(fn):
            return CapabilityMorphism(
                source_capability=cap("A"), target_capability=cap("B"),
                direction=TransferDirection.FORWARD, transfer_function=fn,
                fidelity=0.9, metadata={"auto_generated": True, "proven": False})

        tasks = []
        for raw in (root / "Core" / "events.py").read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if 24 <= len(line) <= 120 and "token" not in line.lower():
                tasks.append({"task_id": f"repo:events:{len(tasks)}", "input": line[:120]})
            if len(tasks) >= 5:
                break

        good = morphism(lambda x: x.upper())
        ok, _, _ = ai.independent_acceptance_check(good, task_evidence=tasks)
        self.assertTrue(ok)
        gv = gadfly_gate.challenge(good.transfer_function, label="good")
        self.assertTrue(ok and gv["ok"])

        def boom(s):
            if s == "":
                raise ValueError("empty input")
            return s.upper()

        bad = morphism(boom)
        ok2, _, _ = ai.independent_acceptance_check(bad, task_evidence=tasks)
        gv2 = gadfly_gate.challenge(bad.transfer_function, label="bad")
        self.assertTrue(ok2)  # independent check alone would accept
        self.assertFalse(gv2["ok"])  # gadfly blocks it
        self.assertFalse(ok2 and gv2["ok"])


if __name__ == "__main__":
    unittest.main()
