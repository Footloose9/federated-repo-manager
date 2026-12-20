"""Tests for Scheduler faculty."""
import unittest
from datetime import datetime, timedelta
from Core.events import Event, EventKind, EventBus
from Faculties.scheduler import Scheduler, ScheduledWork, ScheduleResult, create_scheduler


class TestScheduler(unittest.TestCase):
    """Scheduler contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.scheduler = create_scheduler(self.bus)

    def test_schedule(self):
        when = datetime(2024, 1, 1, 12, 0, 0)
        result = self.scheduler.schedule("work1", "subject1", when, priority=5)
        self.assertTrue(result.success)
        self.assertEqual(result.work_id, "work1")

        work = self.scheduler.get("work1")
        self.assertIsNotNone(work)
        self.assertEqual(work.subject, "subject1")
        self.assertEqual(work.priority, 5)

    def test_schedule_duplicate_fails(self):
        when = datetime(2024, 1, 1, 12, 0, 0)
        self.scheduler.schedule("work1", "subject1", when)
        result = self.scheduler.schedule("work1", "subject2", when)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.conflict)

    def test_schedule_after(self):
        base = datetime(2024, 1, 1, 12, 0, 0)
        result = self.scheduler.schedule_after("work1", "subject1", base, timedelta(hours=1))
        self.assertTrue(result.success)
        self.assertEqual(result.scheduled_for, base + timedelta(hours=1))

    def test_cancel(self):
        when = datetime(2024, 1, 1, 12, 0, 0)
        self.scheduler.schedule("work1", "subject1", when)
        result = self.scheduler.cancel("work1")
        self.assertTrue(result)
        self.assertIsNone(self.scheduler.get("work1"))

        # Cancel non-existent
        result = self.scheduler.cancel("nonexistent")
        self.assertFalse(result)

    def test_reschedule(self):
        when1 = datetime(2024, 1, 1, 12, 0, 0)
        when2 = datetime(2024, 1, 1, 14, 0, 0)
        self.scheduler.schedule("work1", "subject1", when1)
        result = self.scheduler.reschedule("work1", when2)
        self.assertTrue(result.success)
        self.assertEqual(result.scheduled_for, when2)

        work = self.scheduler.get("work1")
        self.assertEqual(work.scheduled_for, when2)

    def test_reschedule_nonexistent_fails(self):
        when = datetime(2024, 1, 1, 12, 0, 0)
        result = self.scheduler.reschedule("nonexistent", when)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.conflict)

    def test_due_now(self):
        now = datetime(2024, 1, 1, 12, 0, 0)
        past = now - timedelta(hours=1)
        future = now + timedelta(hours=1)

        self.scheduler.schedule("work1", "s1", past)
        self.scheduler.schedule("work2", "s2", now)
        self.scheduler.schedule("work3", "s3", future)

        due = self.scheduler.due_now(now)
        self.assertEqual(len(due), 2)
        # Should be sorted by priority desc, then time
        self.assertEqual(due[0].work_id, "work1")  # Both same priority, past first

    def test_due_now_priority_sort(self):
        now = datetime(2024, 1, 1, 12, 0, 0)
        past = now - timedelta(hours=1)

        self.scheduler.schedule("low", "s1", past, priority=1)
        self.scheduler.schedule("high", "s2", past, priority=10)

        due = self.scheduler.due_now(now)
        self.assertEqual(due[0].work_id, "high")
        self.assertEqual(due[1].work_id, "low")

    def test_upcoming(self):
        base = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(5):
            self.scheduler.schedule(f"work{i}", f"s{i}", base + timedelta(hours=i))

        upcoming = self.scheduler.upcoming(3)
        self.assertEqual(len(upcoming), 3)
        self.assertEqual(upcoming[0].work_id, "work0")
        self.assertEqual(upcoming[2].work_id, "work2")


if __name__ == "__main__":
    unittest.main()
