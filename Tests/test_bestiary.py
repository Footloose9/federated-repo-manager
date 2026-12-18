"""Tests for Bestiary faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.bestiary import (
    Bestiary, DefectClass, QualificationResult, TestResult, Qualification, create_bestiary
)


class TestBestiary(unittest.TestCase):
    """Bestiary contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.bestiary = create_bestiary(self.bus)

    def test_qualify_all_pass(self):
        test_results = [
            TestResult("test1", True),
            TestResult("test2", True),
        ]
        qual = self.bestiary.qualify("subject1", test_results)

        self.assertEqual(qual.result, QualificationResult.PASS)
        self.assertEqual(qual.subject, "subject1")
        self.assertEqual(len(qual.defects), 0)

        events = self.bus.history(kind=EventKind.QUALIFIED)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].payload["result"], "pass")

    def test_qualify_with_minor_defect(self):
        test_results = [
            TestResult("test1", True),
            TestResult("test2", False, {"defect_class": "minor"}),
        ]
        qual = self.bestiary.qualify("subject1", test_results)

        self.assertEqual(qual.result, QualificationResult.CONDITIONAL)
        self.assertEqual(len(qual.defects), 1)
        self.assertEqual(qual.defects[0], DefectClass.MINOR)

    def test_qualify_with_major_defect(self):
        test_results = [
            TestResult("test1", True),
            TestResult("test2", False, {"defect_class": "major"}),
        ]
        qual = self.bestiary.qualify("subject1", test_results)

        self.assertEqual(qual.result, QualificationResult.FAIL)
        self.assertEqual(qual.defects[0], DefectClass.MAJOR)

    def test_qualify_with_critical_defect(self):
        test_results = [
            TestResult("test1", True),
            TestResult("test2", False, {"defect_class": "critical"}),
        ]
        qual = self.bestiary.qualify("subject1", test_results)

        self.assertEqual(qual.result, QualificationResult.FAIL)
        self.assertEqual(qual.defects[0], DefectClass.CRITICAL)

    def test_qualify_critical_threshold(self):
        test_results = [
            TestResult("test1", True),
            TestResult("test2", False, {"defect_class": "major"}),
        ]
        # With CRITICAL threshold, MAJOR is conditional
        qual = self.bestiary.qualify("subject1", test_results, defect_threshold=DefectClass.CRITICAL)

        self.assertEqual(qual.result, QualificationResult.CONDITIONAL)

    def test_classify_defect(self):
        qual = self.bestiary.classify_defect("subject1", DefectClass.MAJOR, "Something broke")

        self.assertEqual(qual.result, QualificationResult.FAIL)
        self.assertEqual(qual.defects[0], DefectClass.MAJOR)
        self.assertEqual(qual.test_results[0].details["description"], "Something broke")


if __name__ == "__main__":
    unittest.main()
