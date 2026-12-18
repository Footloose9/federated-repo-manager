import unittest
from types import SimpleNamespace

from system import FabricaUltima


class SemanticMethodReadbackTests(unittest.TestCase):
    def test_response_format_alone_does_not_establish_method_use(self):
        system = FabricaUltima.__new__(FabricaUltima)
        fmt = system.semantic_proposal_response_format()
        key = SimpleNamespace(sha256="a" * 64, size=1)
        ref = {"sha256": key.sha256, "bytes": key.size}
        system.translate_language = lambda *a, **k: {"observation": SimpleNamespace(subject="test"), "content": key}
        system.semantic_inference_context = lambda *a, **k: {"payload": {}, "translation_ref": ref}
        system.recover_semantic_method = lambda *a, **k: {
            "qualified_lesson": {"lesson_ref": ref, "lesson_event": "lesson", "method": "test", "scope": "test"},
            "basis": "test", "response_format": fmt,
        }
        system._fingerprint_observation = lambda *a, **k: key
        system.assess_semantic_format_forecast = lambda *a, **k: None
        system.librarian = SimpleNamespace(index_observation=lambda *a, **k: None)
        events = []
        system.bus = SimpleNamespace(publish=events.append)
        completed = "COMPLETED_WITH_RESIDENT_READBACK"
        for status, identity, response_format, expected in (
            ("FAILED", True, fmt, False),
            (completed, None, fmt, False),
            (completed, False, fmt, False),
            (completed, 1, fmt, False),
            (completed, True, "wrong-format", False),
            (completed, True, fmt, True),
        ):
            with self.subTest(status=status, identity=identity, response_format=response_format):
                material = {"status": status, "response_format": response_format, "response": {"response": "{}"}}
                if identity is not None:
                    material["resident_identity_context_verified"] = identity
                system.reason_local = lambda *a, **k: {"observation": SimpleNamespace(material=material), "content": key}
                events.clear()
                system.reason_semantic("test")
                self.assertIs(events[-1].payload["method_used"], expected)
                self.assertEqual(events[-1].payload["prospective_effectiveness"], "NOT_ESTABLISHED")
