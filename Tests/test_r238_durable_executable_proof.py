"""R238: durable declarative transfer specifications and post-restart acceptance."""
import _test_state  # noqa: F401
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Core.events import Capability
from Core.mathematics.transfer_learning import (
    CapabilityMorphism, TransferDirection, TransferEngine,
)


def _cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="core.input", output_contract="core.output",
                      requires=(), provides=(), version="1.0")


def _accepted_template_morphism(src, tgt):
    from Core.mathematics.transfer_spec import op_bundle
    fn, spec = op_bundle("upper")
    return CapabilityMorphism(
        source_capability=src, target_capability=tgt,
        direction=TransferDirection.FORWARD, transfer_function=fn,
        fidelity=0.9,
        metadata={"provenance": "independent-acceptance",
                  "acceptance_state": "accepted", "proven": True,
                  "transfer_spec": spec})


class R238TransferSpecTests(unittest.TestCase):
    def test_declarative_ops_compile_and_round_trip(self):
        from Core.mathematics.transfer_spec import op_bundle, compile_spec
        fn, spec = op_bundle("upper")
        restored = compile_spec(json.loads(json.dumps(spec)))
        self.assertEqual(restored("abc"), fn("abc"))
        self.assertEqual(restored("abc"), "ABC")
        self.assertIsNone(compile_spec({"scheme": "fu-transfer-spec-v1", "kind": "op", "op": "__import__"}))

    def test_declarative_template_round_trips_and_rejects_malformed(self):
        from Core.mathematics.transfer_spec import template_bundle, compile_spec
        fn, spec = template_bundle("P(", ")S")
        json_spec = json.loads(json.dumps(spec))
        restored = compile_spec(json_spec)
        self.assertIsNotNone(restored)
        for probe in ("x", "", "multi\nline"):
            self.assertEqual(restored(probe), fn(probe))
        for bad in (None, {}, {"scheme": "nope"}, {"scheme": "fu-transfer-spec-v1", "kind": "eval", "code": "1"},
                    {"scheme": "fu-transfer-spec-v1", "kind": "template", "prefix": 3, "suffix": ""}):
            self.assertIsNone(compile_spec(bad))


class R238RestartProofTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="r238spec_"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _engine(self, morphs):
        te = TransferEngine()
        for m in morphs:
            te.register_capability(m.source_capability)
            te.register_capability(m.target_capability)
            te.register_morphism(m)
        import types
        return types.SimpleNamespace(transfer_engine=te, cycle_count=1)

    def test_accepted_template_survives_save_and_new_process_load(self):
        from Core.persistence_manager import PersistenceManager
        src, tgt = _cap("A"), _cap("B")
        m = _accepted_template_morphism(src, tgt)
        from Core import autonomous_integration as ai
        tasks = [
            {"task_id": "estate:r238-a", "input": "def register_capability(self, cap):"},
            {"task_id": "estate:r238-b", "input": "class CapabilityRegistrationRecord:"},
            {"task_id": "estate:r238-c", "input": "return deterministic_acceptance(out)"},
        ]
        ok, fid, meta = ai.independent_acceptance_check(m, task_evidence=tasks)
        self.assertTrue(ok, meta)
        m = CapabilityMorphism(source_capability=src, target_capability=tgt,
                               direction=TransferDirection.FORWARD,
                               transfer_function=m.transfer_function,
                               fidelity=fid,
                               metadata={**m.metadata, **meta,
                                         "acceptance_state": "accepted",
                                         "proven": True})
        pm = PersistenceManager(str(self.root))
        self.assertTrue(pm._save_heavy(self._engine([m])))
        code = (
            "import json, sys, types;"
            f"sys.path.insert(0, {str(ROOT)!r});"
            "from Core.persistence_manager import PersistenceManager;"
            "from Core.mathematics.transfer_learning import TransferEngine;"
            "from Core import autonomous_integration as ai;"
            "te=TransferEngine();"
            f"eng=types.SimpleNamespace(transfer_engine=te, cycle_count=1);"
            f"ok=PersistenceManager({str(self.root)!r}).load_engine_state(eng);"
            "ms=[m for v in te.morphisms.values() for m in v];"
            "m=ms[0];"
            "a=ai.independent_acceptance_check(m);"
            "print(json.dumps({'loaded': ok, 'n': len(ms), 'proven': m.proven,"
            "'state': m.metadata.get('acceptance_state'),"
            "'rehydration': m.metadata.get('rehydration_status'),"
            "'out': m.transfer_function('probe'), 'accept_ok': a[0], 'fid': a[1]}))"
        )
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, cwd=str(ROOT), env=env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1000:])
        payload = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertTrue(payload["loaded"])
        self.assertEqual(payload["n"], 1)
        self.assertEqual(payload["out"], "PROBE")
        self.assertTrue(payload["accept_ok"])
        self.assertEqual(payload["fid"], fid)
        self.assertTrue(payload["proven"])
        self.assertEqual(payload["state"], "accepted")
        self.assertEqual(payload["rehydration"], "rehydrated")

    def test_legacy_accepted_morphism_without_spec_is_permanently_rejected(self):
        from Core.persistence_manager import PersistenceManager
        src, tgt = _cap("A"), _cap("B")
        legacy = CapabilityMorphism(
            source_capability=src, target_capability=tgt,
            direction=TransferDirection.FORWARD, transfer_function=lambda x: x,
            fidelity=0.9,
            metadata={"provenance": "independent-acceptance",
                      "acceptance_state": "accepted", "proven": True})
        pm = PersistenceManager(str(self.root))
        self.assertTrue(pm._save_heavy(self._engine([legacy])))
        te = TransferEngine()
        import types
        eng = types.SimpleNamespace(transfer_engine=te, cycle_count=1)
        self.assertTrue(pm.load_engine_state(eng))
        ms = [m for v in te.morphisms.values() for m in v]
        self.assertEqual(len(ms), 1)
        m = ms[0]
        self.assertFalse(m.proven)
        self.assertEqual(m.metadata.get("acceptance_state"), "rejected")
        self.assertEqual(m.metadata.get("rehydration_status"), "unrehydratable")
        self.assertEqual(m.metadata.get("acceptance_reason"), "no_recoverable_spec")

    def test_generated_morphism_carries_a_declarative_spec(self):
        from Core import autonomous_integration as ai
        registered = []

        class _Reg:
            def find_morphisms(self, s, t):
                return []
            def register_morphism(self, m):
                registered.append(m)

        mb = object.__new__(ai.MorphismBuilder)
        mb.engine = _Reg()
        mb._try_register_morphism(_cap("GenA"), _cap("GenB"),
                                  TransferDirection.FORWARD, 0.55)
        self.assertEqual(len(registered), 1)
        m = registered[0]
        self.assertFalse(m.proven)
        from Core.mathematics.transfer_spec import compile_spec
        restored = compile_spec(m.metadata.get("transfer_spec"))
        self.assertIsNotNone(restored)
        self.assertEqual(restored("X"), "GenB_adapter(GenA(X))")
        self.assertEqual(restored("X"), m.transfer_function("X"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
