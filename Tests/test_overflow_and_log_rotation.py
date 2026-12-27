"""Regression tests for the watchdog overflow path and the self_drive log bound.

Context: the watcher's scheduler log reached 385 MB from repeated
"buffer overflow while watching" warnings, and each lost-event batch was
dropped because EstateEventHandler never implemented on_events_lost.
"""

import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace

from Core import event_daemon as ed
from Core.self_drive import RotatingLogFile


class _FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class TestEventsLostCoalescer(unittest.TestCase):
    def test_one_warning_per_window_carries_the_suppressed_count(self):
        clock = _FakeClock()
        coalescer = ed.EventsLostCoalescer(cooldown_seconds=60, clock=clock)
        logger = logging.getLogger("test.watchdog.overflow.coalescer")
        records = []

        class Collect(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = Collect()
        logger.setLevel(logging.WARNING)
        logger.propagate = False
        logger.addHandler(handler)
        logger.addFilter(coalescer)
        try:
            for _ in range(5):
                logger.warning("buffer overflow while watching %s", "Root Brain")
            self.assertEqual(len(records), 1)
            self.assertEqual(coalescer.total, 5)

            clock.now = 61
            logger.warning("buffer overflow while watching %s", "Root Brain")
            self.assertEqual(len(records), 2)
            self.assertIn("4 more watchdog overflow warning(s) suppressed", records[1])
        finally:
            logger.removeHandler(handler)
            logger.removeFilter(coalescer)


class TestEventsLostRescan(unittest.TestCase):
    def test_lost_batch_queues_one_rescan_through_the_delivery_thread(self):
        with TemporaryDirectory() as d:
            delivered = Event()
            got = []

            def consume(paths):
                got.append(set(paths))
                delivered.set()

            h = ed.EstateEventHandler(consume, [d])
            h.start()
            try:
                h.on_events_lost(SimpleNamespace(src_path=d))
                self.assertTrue(delivered.wait(15), "rescan was never delivered")
            finally:
                h.close()
            self.assertEqual(got, [{ed.RESCAN_SENTINEL}])

    def test_watchdog_dispatch_reaches_on_events_lost(self):
        try:
            from watchdog.events import EventsLostEvent
        except ImportError:
            self.skipTest("watchdog is not installed")

        class Recording(ed.EstateEventHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.lost = []

            def on_events_lost(self, event):
                self.lost.append(event)
                super().on_events_lost(event)

        with TemporaryDirectory() as d:
            delivered = Event()
            seen = []

            def consume(paths):
                seen.extend(paths)
                delivered.set()

            h = Recording(consume, [d])
            h.start()
            try:
                h.dispatch(EventsLostEvent(d, is_directory=True))
                self.assertEqual(len(h.lost), 1)
                self.assertTrue(delivered.wait(15), "rescan was never delivered")
            finally:
                h.close()
            self.assertIn(ed.RESCAN_SENTINEL, seen)


class TestRotatingLogFile(unittest.TestCase):
    def test_writes_roll_over_at_the_cap_and_keep_backups(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "scheduler.log"
            log = RotatingLogFile(path, max_bytes=10, backups=2)
            for _ in range(4):
                log.write("1234\n")
            log.close()

            self.assertEqual(path.read_text(encoding="utf-8"), "1234\n1234\n")
            backup = path.with_name(path.name + ".1")
            self.assertTrue(backup.exists())
            self.assertEqual(backup.read_text(encoding="utf-8"), "1234\n1234\n")

    def test_existing_oversized_file_rolls_before_the_first_write(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "scheduler.log"
            path.write_text("x" * 25, encoding="utf-8")
            log = RotatingLogFile(path, max_bytes=10, backups=1)
            log.write("fresh\n")
            log.close()

            self.assertEqual(path.read_text(encoding="utf-8"), "fresh\n")
            backup = path.with_name(path.name + ".1")
            self.assertEqual(backup.read_text(encoding="utf-8"), "x" * 25)

    def test_zero_max_bytes_disables_rotation(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "scheduler.log"
            log = RotatingLogFile(path, max_bytes=0, backups=2)
            log.write("a" * 50)
            log.close()
            self.assertFalse(path.with_name(path.name + ".1").exists())
            self.assertEqual(len(path.read_text(encoding="utf-8")), 50)


if __name__ == "__main__":
    unittest.main()
