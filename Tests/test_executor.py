"""Tests for Executor faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.executor import Executor, Transaction, ApplyResult, create_executor


class TestExecutor(unittest.TestCase):
    """Executor contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.writer_called = []
        def writer(t):
            self.writer_called.append(t)
            return {"success": True, "data": "ok"}
        self.executor = create_executor(self.bus, writer)

    def test_apply_success(self):
        tx = Transaction("sub1", "update", {"field": "value"})
        result = self.executor.apply(tx)

        self.assertTrue(result.success)
        self.assertEqual(result.subject, "sub1")
        self.assertEqual(result.transaction, tx)
        self.assertEqual(result.result, {"success": True, "data": "ok"})

        events = self.bus.history(kind=EventKind.APPLIED)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0].payload["success"])

    def test_apply_failure(self):
        def failing_writer(t):
            raise ValueError("Write failed")

        self.executor.set_writer(failing_writer)
        tx = Transaction("sub1", "update", {"field": "value"})
        result = self.executor.apply(tx)

        self.assertFalse(result.success)
        self.assertEqual(result.error, "Write failed")

        events = self.bus.history(kind=EventKind.APPLIED)
        self.assertFalse(events[0].payload["success"])

    def test_apply_batch(self):
        txs = [
            Transaction("sub1", "update", {"a": 1}),
            Transaction("sub2", "update", {"b": 2}),
        ]
        results = self.executor.apply_batch(txs)

        self.assertEqual(len(results), 2)
        self.assertTrue(all(r.success for r in results))

    def test_set_writer(self):
        new_called = []
        def new_writer(t):
            new_called.append(t)
            return {"success": True}
        self.executor.set_writer(new_writer)

        tx = Transaction("sub1", "update", {"field": "value"})
        self.executor.apply(tx)

        self.assertEqual(len(new_called), 1)
        self.assertEqual(len(self.writer_called), 0)  # Old writer not called


if __name__ == "__main__":
    unittest.main()
