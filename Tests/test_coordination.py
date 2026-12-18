"""Tests for the clean integration loop and shared contracts."""
import tempfile
import unittest
from Core.semantics import Observation, EvidenceState, Change
from Core.content_store import ContentStore
from Core.events import Event, EventKind, EventBus, Capability, CapabilityRegistry
from Faculties.pneuma_continuity import observe as pneuma_observe
from Faculties.scm_slm import learn_from_transition
from Faculties.coordination import (
    IntegrationContext, run_integration_loop, stage_observe,
    stage_understand, stage_challenge, stage_retain,
    event_bus, capability_registry,
)


class TestEventBus(unittest.TestCase):
    """Event bus contract tests."""

    def test_publish_and_subscribe(self):
        bus = EventBus()
        received = []

        def handler(event):
            received.append(event)

        bus.subscribe(EventKind.OBSERVED, handler)
        evt = Event(kind=EventKind.OBSERVED, subject="test", payload={}, source_faculty="test")
        bus.publish(evt)

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].kind, EventKind.OBSERVED)
        self.assertEqual(received[0].subject, "test")

    def test_history_filter_by_kind(self):
        bus = EventBus()
        bus.publish(Event(kind=EventKind.OBSERVED, subject="a", payload={}, source_faculty="f1"))
        bus.publish(Event(kind=EventKind.UNDERSTOOD, subject="b", payload={}, source_faculty="f2"))
        bus.publish(Event(kind=EventKind.OBSERVED, subject="c", payload={}, source_faculty="f3"))

        observed = bus.history(kind=EventKind.OBSERVED)
        self.assertEqual(len(observed), 2)

    def test_history_filter_by_subject(self):
        bus = EventBus()
        bus.publish(Event(kind=EventKind.OBSERVED, subject="x", payload={}, source_faculty="f1"))
        bus.publish(Event(kind=EventKind.UNDERSTOOD, subject="x", payload={}, source_faculty="f2"))
        bus.publish(Event(kind=EventKind.OBSERVED, subject="y", payload={}, source_faculty="f3"))

        subject_x = bus.history(subject="x")
        self.assertEqual(len(subject_x), 2)


class TestCapabilityRegistry(unittest.TestCase):
    """Capability registry contract tests."""

    def test_register_and_find(self):
        reg = CapabilityRegistry()
        cap = Capability(
            name="test_cap",
            faculty="test_faculty",
            input_contract="Input",
            output_contract="Output",
            description="Test capability",
        )
        reg.register(cap)

        found = reg.get("test_faculty", "test_cap")
        self.assertIsNotNone(found)
        self.assertEqual(found.name, "test_cap")

    def test_find_by_input_contract(self):
        reg = CapabilityRegistry()
        cap1 = Capability(name="a", faculty="f1", input_contract="X", output_contract="Y", description="")
        cap2 = Capability(name="b", faculty="f2", input_contract="X", output_contract="Z", description="")
        cap3 = Capability(name="c", faculty="f3", input_contract="W", output_contract="Y", description="")
        reg.register(cap1)
        reg.register(cap2)
        reg.register(cap3)

        by_input = reg.find_by_input("X")
        self.assertEqual(len(by_input), 2)

        by_output = reg.find_by_output("Y")
        self.assertEqual(len(by_output), 2)


class TestIntegrationLoop(unittest.TestCase):
    """Integration loop contract tests."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = ContentStore(self.tmpdir)
        self.bus = EventBus()
        self.reg = CapabilityRegistry()
        self.ctx = IntegrationContext(
            content_store=self.store,
            event_bus=self.bus,
            capability_registry=self.reg,
            state={},
        )

    def _make_observation(self, subject: str, material: dict | None = None) -> Observation:
        # Use lowercase evidence_state values matching EvidenceState enum
        if material is None:
            material = {"claim": "test_claim", "scope": {}, "claim_subject": "test",
                        "supporting": [], "opposing": [], "evidence_state": "support_only"}
        return Observation(subject, material)

    def test_stage_observe_publishes_event(self):
        obs = self._make_observation("test_subject")
        evt = stage_observe(self.ctx, obs)

        self.assertEqual(evt.kind, EventKind.OBSERVED)
        self.assertEqual(evt.source_faculty, "core")
        history = self.bus.history(kind=EventKind.OBSERVED)
        self.assertEqual(len(history), 1)

    def test_stage_understand_emits_continuation(self):
        # Same subject for comparison
        prev = self._make_observation("test_subject")
        curr = self._make_observation("test_subject", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": ["new_ref"], "opposing": [], "evidence_state": "support_only"
        })

        continuation, evt = stage_understand(self.ctx, curr, prev)

        self.assertIsInstance(continuation.change, Change)
        self.assertTrue(continuation.evaluation_needed)
        self.assertEqual(evt.kind, EventKind.UNDERSTOOD)
        self.assertEqual(evt.source_faculty, "pneuma")

    def test_stage_challenge_detects_contradiction(self):
        # Same subject for contradiction detection
        prev = self._make_observation("test_subject", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": ["ref1"], "opposing": [], "evidence_state": "support_only"
        })
        curr = self._make_observation("test_subject", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": [], "opposing": ["ref2"], "evidence_state": "opposition_only"
        })

        events = stage_challenge(self.ctx, curr, prev)

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].kind, EventKind.CHALLENGED)
        self.assertEqual(events[0].source_faculty, "scm_slm")
        self.assertIn("first_state", events[0].payload)
        self.assertIn("second_state", events[0].payload)

    def test_stage_challenge_no_contradiction(self):
        prev = self._make_observation("test_subject")
        curr = self._make_observation("test_subject")

        events = stage_challenge(self.ctx, curr, prev)

        self.assertEqual(len(events), 0)

    def test_stage_retain_emits_event(self):
        prev = self._make_observation("test_subject", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": ["ref1"], "opposing": [], "evidence_state": "support_only"
        })
        curr = self._make_observation("test_subject", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": [], "opposing": ["ref2"], "evidence_state": "opposition_only"
        })

        learning = learn_from_transition(prev, curr)
        self.assertIsNotNone(learning)

        evt = stage_retain(self.ctx, learning)

        self.assertEqual(evt.kind, EventKind.RETAINED)
        self.assertEqual(evt.source_faculty, "scm_slm")
        self.assertIn("transition", evt.payload)

    def test_run_integration_loop_full_cycle(self):
        obs1 = self._make_observation("test_subject_1")
        obs2 = self._make_observation("test_subject_2", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": ["new_ref"], "opposing": [], "evidence_state": "support_only"
        })

        events = run_integration_loop(self.ctx, [obs1, obs2], eligible_work=["work1"])

        # Should have events for each stage
        kinds = {e.kind for e in events}
        self.assertIn(EventKind.OBSERVED, kinds)
        self.assertIn(EventKind.UNDERSTOOD, kinds)
        self.assertIn(EventKind.SELECTED, kinds)
        self.assertIn(EventKind.CONTINUED, kinds)

        # Two observations = 2 OBSERVED, 2 UNDERSTOOD, 1 SELECTED, 1 CONTINUED
        observed = [e for e in events if e.kind == EventKind.OBSERVED]
        self.assertEqual(len(observed), 2)

    def test_run_integration_loop_with_contradiction(self):
        # Same subject for contradiction
        obs1 = self._make_observation("test_subject", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": ["ref1"], "opposing": [], "evidence_state": "support_only"
        })
        obs2 = self._make_observation("test_subject", material={
            "claim": "test_claim", "scope": {}, "claim_subject": "test",
            "supporting": [], "opposing": ["ref2"], "evidence_state": "opposition_only"
        })

        events = run_integration_loop(self.ctx, [obs1, obs2])

        kinds = {e.kind for e in events}
        self.assertIn(EventKind.CHALLENGED, kinds)
        self.assertIn(EventKind.RETAINED, kinds)


class TestGlobalInstances(unittest.TestCase):
    """Test that global event bus and registry are populated."""

    def test_global_event_bus_exists(self):
        self.assertIsNotNone(event_bus)

    def test_global_capability_registry_populated(self):
        caps = capability_registry.all()
        self.assertGreater(len(caps), 0)

        # Core capabilities should be registered
        names = {(c.faculty, c.name) for c in caps}
        self.assertIn(("core", "observe"), names)
        self.assertIn(("pneuma", "continuity"), names)
        self.assertIn(("scm_slm", "detect_contradiction"), names)


if __name__ == "__main__":
    unittest.main()
