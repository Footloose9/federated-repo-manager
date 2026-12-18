"""Tests for Cyclops faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.cyclops import Cyclops, VerificationResult, create_cyclops


class TestCyclops(unittest.TestCase):
    """Cyclops contract tests."""

    def setUp(self):
        self.bus = EventBus()
        # Mock reader that returns fixed data
        self.reader_data = {
            "subject1": {"status": "ok", "value": 42},
            "subject2": {"status": "error", "value": 0},
        }
        self.reader = lambda s: self.reader_data.get(s, {})
        self.cyclops = create_cyclops(self.bus, self.reader)

    def test_verify_match(self):
        result = self.cyclops.verify("subject1", {"status": "ok", "value": 42})

        self.assertTrue(result.verified)
        self.assertEqual(result.subject, "subject1")
        self.assertEqual(result.expected, {"status": "ok", "value": 42})
        self.assertEqual(result.actual, {"status": "ok", "value": 42})

        # Check event
        events = self.bus.history(kind=EventKind.VERIFIED)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0].payload["verified"])

    def test_verify_mismatch(self):
        result = self.cyclops.verify("subject1", {"status": "ok", "value": 99})

        self.assertFalse(result.verified)
        self.assertIsNotNone(result.details)
        self.assertEqual(len(result.details["mismatch_keys"]), 1)
        self.assertEqual(result.details["mismatch_keys"][0]["key"], "value")
        self.assertEqual(result.details["mismatch_keys"][0]["expected"], 99)
        self.assertEqual(result.details["mismatch_keys"][0]["actual"], 42)

        # Check event
        events = self.bus.history(kind=EventKind.VERIFIED)
        self.assertFalse(events[0].payload["verified"])

    def test_verify_missing_subject(self):
        result = self.cyclops.verify("missing_subject", {"status": "ok"})

        self.assertFalse(result.verified)
        self.assertEqual(result.actual, {})

    def test_verify_with_transform(self):
        # Transform adds a computed field
        def add_computed(d):
            return {**d, "computed": d.get("value", 0) * 2}

        result = self.cyclops.verify_with_transform(
            "subject1",
            {"status": "ok", "value": 42, "computed": 84},
            add_computed
        )

        self.assertTrue(result.verified)
        self.assertEqual(result.actual["computed"], 84)

    def test_set_reader(self):
        new_data = {"subject1": {"new": "data"}}
        self.cyclops.set_reader(lambda s: new_data.get(s, {}))

        result = self.cyclops.verify("subject1", {"new": "data"})
        self.assertTrue(result.verified)

    def test_verify_extra_keys_in_actual(self):
        result = self.cyclops.verify("subject1", {"status": "ok"})

        # Actual has extra keys not in expected - should still mismatch
        self.assertFalse(result.verified)
        # The details should show the mismatch
        self.assertIsNotNone(result.details)


if __name__ == "__main__":
    unittest.main()
