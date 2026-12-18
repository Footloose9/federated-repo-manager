"""Tests for PPD faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.ppd import PPD, WorkItem, SelectionResult, create_ppd


class TestPPD(unittest.TestCase):
    """PPD contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.ppd = create_ppd(self.bus)

    def test_prioritize(self):
        frontier = ["sub1", "sub2", "sub3"]
        items = self.ppd.prioritize(frontier)

        self.assertEqual(len(items), 3)
        # Earlier in list = higher priority
        self.assertEqual(items[0].subject, "sub1")
        self.assertEqual(items[0].priority, 3)
        self.assertEqual(items[2].subject, "sub3")
        self.assertEqual(items[2].priority, 1)

    def test_select_no_protected(self):
        items = [
            WorkItem("sub1", "eligible", 3, "r"),
            WorkItem("sub2", "eligible", 2, "r"),
            WorkItem("sub3", "eligible", 1, "r"),
        ]
        result = self.ppd.select(items, max_selected=2)

        self.assertEqual(len(result.selected), 2)
        self.assertEqual(result.selected[0].subject, "sub1")
        self.assertEqual(result.selected[1].subject, "sub2")
        self.assertEqual(len(result.deferred), 1)
        self.assertEqual(result.deferred[0].subject, "sub3")

    def test_select_with_protected(self):
        items = [
            WorkItem("sub1", "eligible", 3, "r"),
            WorkItem("sub2", "eligible", 2, "r"),
            WorkItem("sub3", "eligible", 1, "r"),
        ]
        result = self.ppd.select(items, max_selected=2, protected_subjects=["sub3"])

        self.assertEqual(len(result.selected), 2)
        # Protected should be included
        selected_subjects = [s.subject for s in result.selected]
        self.assertIn("sub3", selected_subjects)
        # And one more by priority
        self.assertEqual(len(result.protected), 1)

    def test_protected_effect_does_not_take_reversible_capacity(self):
        effect = WorkItem("same_effect", "eligible", 100, "execute_reversible_work",
                          {"effect_scope": "PROTECTED_EFFECT", "mode": "ENGINEERING"})
        alias = WorkItem("same_effect", "eligible", 101, "engineering_fallback")
        held = WorkItem("held", "deferred", 200, "blocked_prerequisite")
        independent = WorkItem("independent", "eligible", 1, "owner_local_reversible")
        result = self.ppd.select([effect, alias, held, independent], max_selected=1,
                                 protected_subjects=["same_effect", "held"])
        self.assertEqual([i.subject for i in result.selected], ["independent"])
        self.assertCountEqual([i.subject for i in result.deferred], ["same_effect", "same_effect", "held"])
        self.assertEqual(result.protected, [])

    def test_select_event_published(self):
        items = [WorkItem("sub1", "eligible", 1, "r")]
        self.ppd.select(items)

        events = self.bus.history(kind=EventKind.SELECTED)
        self.assertEqual(len(events), 1)
        self.assertIn("selected", events[0].payload)
        self.assertIn("deferred", events[0].payload)

    def test_defer(self):
        items = [
            WorkItem("sub1", "eligible", 3, "r"),
            WorkItem("sub2", "eligible", 2, "r"),
        ]
        deferred = self.ppd.defer(items, "low_priority")

        self.assertEqual(len(deferred), 2)
        for d in deferred:
            self.assertEqual(d.kind, "deferred")
            self.assertEqual(d.reason, "low_priority")


if __name__ == "__main__":
    unittest.main()
