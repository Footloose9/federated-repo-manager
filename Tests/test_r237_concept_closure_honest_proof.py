"""R237: concept resolution closure and independent acceptance proof."""
import _test_state  # noqa: F401
import sys
import tempfile
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import unittest
from Core import autonomous_integration as ai
from Core.concept_model import ConceptDictionary, EpistemicState, normalize_term
from Core.events import Capability
from Core.mathematics.transfer_learning import (
    CapabilityMorphism, TransferDirection,
)


def _cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="core.input", output_contract="core.output",
                      requires=(), provides=(), version="1.0")


def _morphism(fn, src="A", tgt="B"):
    return CapabilityMorphism(
        source_capability=_cap(src), target_capability=_cap(tgt),
        direction=TransferDirection.FORWARD, transfer_function=fn,
        fidelity=0.9, metadata={"auto_generated": True, "proven": False})


def _real_tasks():
    # Real estate inputs drawn from a repository source file (deterministic).
    p = ROOT / "Core" / "events.py"
    out = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if 24 <= len(line) <= 120 and "token" not in line.lower():
            out.append({"task_id": f"repo:events:{len(out)}", "input": line[:120]})
        if len(out) >= 4:
            break
    return out


class R237HonestProofTests(unittest.TestCase):
    def test_identity_is_not_independently_accepted(self):
        ok, fid, meta = ai.independent_acceptance_check(
            _morphism(lambda x: x), task_evidence=_real_tasks())
        self.assertFalse(ok)
        self.assertIsNone(fid)
        self.assertEqual(meta["acceptance_reason"], "identity_no_transform")

    def test_nontrivial_transform_is_accepted_on_task_evidence(self):
        ok, fid, meta = ai.independent_acceptance_check(
            _morphism(lambda x: x.upper()), task_evidence=_real_tasks())
        self.assertTrue(ok)
        self.assertGreaterEqual(fid, 0.55)
        self.assertEqual(meta["acceptance_scheme"],
                         "independent-acceptance-v2-task-grounded")
        self.assertNotEqual(meta["acceptance_reason"], "identity_no_transform")

    def test_nondeterministic_transform_is_rejected(self):
        state = {"n": 0}
        def flip(x):
            state["n"] += 1
            return f"x{state['n']}"
        ok, fid, meta = ai.independent_acceptance_check(
            _morphism(flip), task_evidence=_real_tasks())
        self.assertFalse(ok)
        self.assertIsNone(fid)
        self.assertEqual(meta["acceptance_reason"], "nondeterministic")

    def test_degenerate_transform_is_rejected(self):
        ok, fid, meta = ai.independent_acceptance_check(
            _morphism(lambda x: "same"), task_evidence=_real_tasks())
        self.assertFalse(ok)
        self.assertEqual(meta["acceptance_reason"], "degenerate_constant")
        self.assertIsNone(fid)


class R237ConceptResolutionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="r237spec_"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_unresolved_concept_resolves_from_explicit_record_sentence(self):
        cd = ConceptDictionary()
        cd.ingest_record("rec:1", "LedgerKeeper", "# Heading only\n")
        norm = normalize_term("LedgerKeeper")
        self.assertIsNone(cd.entries[norm].canonical)
        recs = {norm: ("rec:2", "Intro text without definition. LedgerKeeper is a deterministic append-only ledger component. More text.")}
        stats = cd.resolve_unresolved([norm], recs)
        ent = cd.entries[norm]
        self.assertEqual(stats["resolved"], 1)
        self.assertIsNotNone(ent.canonical)
        self.assertIn("deterministic append-only ledger", ent.canonical.text)
        self.assertEqual(ent.canonical.source_ref, "rec:2")
        self.assertEqual(ent.state, EpistemicState.SOURCE_ASSERTED.value)
        self.assertEqual(ent.resolution, "resolved_from_record")
        self.assertEqual(ent.resolution_attempts, 1)

    def test_unresolved_without_evidence_is_closed_not_fabricated(self):
        cd = ConceptDictionary()
        cd.ingest_record("rec:1", "MysteryThing", "# Heading only\n")
        norm = normalize_term("MysteryThing")
        stats = cd.resolve_unresolved([norm], {norm: ("rec:1", "# Heading only\nNo definition here.")})
        ent = cd.entries[norm]
        self.assertEqual(stats["closed"], 1)
        self.assertIsNone(ent.canonical)
        self.assertEqual(ent.state, EpistemicState.UNRESOLVED.value)
        self.assertEqual(ent.resolution, "closed_insufficient_evidence")
        # Terminal dispositions are not re-attempted.
        stats2 = cd.resolve_unresolved([norm], {})
        self.assertEqual(stats2["attempted"], 0)
        self.assertEqual(ent.resolution_attempts, 1)

    def test_resolution_fields_round_trip(self):
        cd = ConceptDictionary()
        cd.ingest_record("rec:1", "MysteryThing", "# Heading only\n")
        norm = normalize_term("MysteryThing")
        cd.resolve_unresolved([norm], {})
        restored = ConceptDictionary.from_dict(cd.to_dict())
        self.assertEqual(restored.entries[norm].resolution, "closed_insufficient_evidence")
        self.assertEqual(restored.entries[norm].resolution_attempts, 1)


class R237ProofPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="r237spec_"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_independently_accepted_endpoint_is_not_pruned_as_dead(self):
        import types
        from Core.persistence_manager import PersistenceManager
        pm = PersistenceManager(str(self.root))
        src = _cap("src")
        synth = Capability(
            name="src_pair_synthesisdead", faculty="FabricaUltima",
            description="synthesis", input_contract="unified",
            output_contract="unified", requires=("src",), provides=("src_pair_synthesisdead",),
            version="1.0")
        m = CapabilityMorphism(
            source_capability=src, target_capability=synth,
            direction=TransferDirection.FORWARD,
            transfer_function=lambda x: "x" + str(x),
            fidelity=0.9,
            metadata={"proven": True, "provenance": "independent-acceptance",
                      "acceptance_state": "accepted"})
        engine = types.SimpleNamespace(
            transfer_engine=types.SimpleNamespace(
                capability_index={"src": src, synth.name: synth},
                morphisms={"src": [m]}),
            _meta_learner=None)
        pruned_caps, pruned_morphs = pm._prune_dead_synthesis(engine)
        self.assertIn(synth.name, engine.transfer_engine.capability_index)
        self.assertIn(synth.name, [x.target_capability.name for x in engine.transfer_engine.morphisms["src"]])
        self.assertEqual(pruned_caps, 0)
        self.assertEqual(pruned_morphs, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
