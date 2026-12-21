"""R239: task-grounded independent acceptance; trivial adapters cannot qualify."""
import _test_state  # noqa: F401
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Core import autonomous_integration as ai
from Core.events import Capability
from Core.mathematics.transfer_learning import (
    CapabilityMorphism, TransferDirection,
)


def _cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="core.input", output_contract="core.output",
                      requires=(), provides=(), version="1.0")


def _morphism(fn, src="A", tgt="B", metadata=None):
    return CapabilityMorphism(
        source_capability=_cap(src), target_capability=_cap(tgt),
        direction=TransferDirection.FORWARD, transfer_function=fn,
        fidelity=0.9, metadata=metadata or {"auto_generated": True, "proven": False})


def _tasks():
    p = ROOT / "Core" / "events.py"
    out = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if 24 <= len(line) <= 120 and "token" not in line.lower():
            out.append({"task_id": f"repo:events:{len(out)}", "input": line[:120]})
        if len(out) >= 5:
            break
    return out


class R239TaskGroundedTests(unittest.TestCase):
    def test_no_task_evidence_means_no_proof_and_retains_zero_evidence(self):
        ok, fid, meta = ai.independent_acceptance_check(_morphism(lambda x: x.upper()))
        self.assertFalse(ok)
        self.assertIsNone(fid)
        self.assertEqual(meta["acceptance_reason"], "no_task_evidence")
        self.assertEqual(meta["task_evidence_count"], 0)
        self.assertNotIn("accepted_task_evidence", meta)

    def test_fixed_probe_strings_are_no_longer_builtin_evidence(self):
        # Previously the five fixed text probes were the sole evidence.
        self.assertFalse(hasattr(ai, "_INDEPENDENT_PROBES"))
        tasks = [{"task_id": f"probe:{i}", "input": s} for i, s in enumerate(
            ("axiom::alpha-19", "ledger / 0x52", "line-one\nline-two"))]
        ok, _, meta = ai.independent_acceptance_check(
            _morphism(lambda x: f"B_adapter(A({x}))"), task_evidence=tasks)
        self.assertFalse(ok)
        self.assertEqual(meta["acceptance_reason"], "trivial_wrapper_only")

    def test_trivial_nonidentity_adapter_is_rejected(self):
        fn = lambda x: f"B_adapter(A({x}))"
        tasks = _tasks()
        ok, fid, meta = ai.independent_acceptance_check(
            _morphism(fn), task_evidence=tasks)
        self.assertFalse(ok)
        self.assertIsNone(fid)
        self.assertEqual(meta["acceptance_reason"], "trivial_wrapper_only")
        self.assertEqual(meta["task_evidence_count"], len(tasks))
        self.assertIn("task_evidence_digest", meta)

    def test_suffix_only_adapter_is_rejected_as_wrapper(self):
        tasks = _tasks()
        ok, fid, meta = ai.independent_acceptance_check(
            _morphism(lambda x: x + " [synthetic]"), task_evidence=tasks)
        self.assertFalse(ok)
        self.assertEqual(meta["acceptance_reason"], "trivial_wrapper_only")

    def test_meaningful_unary_transform_earns_measured_fidelity(self):
        tasks = _tasks()
        ok, fid, meta = ai.independent_acceptance_check(
            _morphism(lambda x: x.upper()), task_evidence=tasks)
        self.assertTrue(ok, meta)
        self.assertGreaterEqual(fid, 0.55)
        self.assertEqual(meta["acceptance_scheme"],
                         "independent-acceptance-v2-task-grounded")
        self.assertGreaterEqual(len(meta["accepted_task_evidence"]), 3)
        self.assertEqual(meta["task_evidence_digest"],
                         ai._evidence_digest(tasks))

    def test_acceptance_stamps_provenance_and_rejection_is_terminal(self):
        tasks = _tasks()
        good = ai.accept_for_registration(
            _morphism(lambda x: x.lower()), cycle=7, task_evidence=tasks)
        self.assertTrue(good.proven)
        self.assertEqual(good.metadata["acceptance_state"], "accepted")
        self.assertEqual(good.metadata["provenance"], "independent-acceptance")
        self.assertEqual(good.fidelity, ai.independent_acceptance_check(
            good, cycle=7, task_evidence=tasks)[1])
        bad = ai.accept_for_registration(
            _morphism(lambda x: f"B_adapter(A({x}))"), cycle=7, task_evidence=tasks)
        self.assertFalse(bad.proven)
        self.assertEqual(bad.metadata["acceptance_state"], "rejected")
        self.assertNotIn("accepted_task_evidence", bad.metadata)

    def test_persisted_task_evidence_is_required_for_revalidation(self):
        tasks = _tasks()
        good = ai.accept_for_registration(
            _morphism(lambda x: x.upper()), cycle=1, task_evidence=tasks)
        ok, fid, meta = ai.independent_acceptance_check(good, cycle=2)
        self.assertTrue(ok, meta)
        self.assertEqual(fid, good.fidelity)
        bare = _morphism(lambda x: x.upper(), metadata={"proven": True,
                                                       "acceptance_state": "accepted"})
        ok2, _, meta2 = ai.independent_acceptance_check(bare, cycle=2)
        self.assertFalse(ok2)
        self.assertEqual(meta2["acceptance_reason"], "no_task_evidence")

    def test_store_extractor_is_deterministic_and_skips_credentials(self):
        store = {
            "a": {"body": "Deterministic ledger verifies every transfer receipt.\n"},
            "b": {"body": "CapabilityRegistry records requires and provides fields.\n"},
            "c": {"body": "api_key = abcdefghijklmnopqrstuvwxyz012345\n"
                           "MorphismBuilder synthesizes bounded candidate transforms.\n"},
            "d": {"body": "short\n"},
        }
        a = ai.task_evidence_from_assimilation_store(store, limit=5)
        b = ai.task_evidence_from_assimilation_store(
            {k: store[k] for k in reversed(list(store))}, limit=5)
        self.assertEqual(a, b)
        self.assertGreaterEqual(len(a), 3)
        joined = " ".join(t["input"].lower() for t in a)
        self.assertNotIn("api_key", joined)
        for t in a:
            self.assertTrue(t["task_id"].startswith("estate:"))
            self.assertTrue(t["input"])

    def test_constant_affix_detector_requires_consistent_wrapper(self):
        pairs = [("abc", "B(A(abc))"), ("def", "B(A(def))"), ("ghi", "B(A(ghi))")]
        self.assertTrue(ai._constant_affix_wrapper(pairs))
        self.assertFalse(ai._constant_affix_wrapper(
            [("abc", "ABC"), ("def", "DEF"), ("ghi", "GHI")]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
