"""Clean core and Pneuma integration tests; no donor imports or fixtures."""
import unittest
from Core.semantics import Change, Observation, compare
from Faculties.pneuma_continuity import observe


class CleanSemantics(unittest.TestCase):
    def test_baseline_is_not_prior_change(self):
        o = Observation("work", {"state": "ready"})
        self.assertIs(compare(None, o), Change.BASELINE)
        self.assertTrue(observe(None, o).evaluation_needed)

    def test_material_change(self):
        a = Observation("work", {"state": "ready"})
        b = Observation("work", {"state": "complete"})
        self.assertIs(observe(a, b).change, Change.CHANGED)
        self.assertTrue(observe(a, b).evaluation_needed)

    def test_replay(self):
        o = Observation("work", {"state": "ready"})
        self.assertFalse(observe(o, o).evaluation_needed)

    def test_reporting_and_provenance_are_not_material_change(self):
        a = Observation("work", {"ready": True}, source="one", reporting={"time": 1})
        b = Observation("work", {"ready": True}, source="two", reporting={"time": 2})
        self.assertIs(observe(a, b).change, Change.UNCHANGED)
        self.assertEqual(a.material_fingerprint, b.material_fingerprint)
        self.assertNotEqual(a.source, b.source)

    def test_reordered_object_keys(self):
        a = Observation("work", {"a": 1, "b": {"x": 2, "y": 3}})
        b = Observation("work", {"b": {"y": 3, "x": 2}, "a": 1})
        self.assertIs(compare(a, b), Change.UNCHANGED)
        self.assertEqual(a.material_fingerprint, b.material_fingerprint)

    def test_array_order_retained(self):
        a = Observation("work", {"items": [1, 2]})
        b = Observation("work", {"items": [2, 1]})
        self.assertIs(compare(a, b), Change.CHANGED)

    def test_boolean_distinct_from_integer(self):
        a = Observation("work", {"value": True})
        b = Observation("work", {"value": 1})
        self.assertIs(compare(a, b), Change.CHANGED)

    def test_null_false_missing_distinct(self):
        values = [Observation("work", v) for v in ({}, {"value": None}, {"value": False})]
        for index, a in enumerate(values):
            for b in values[index + 1:]:
                self.assertIs(compare(a, b), Change.CHANGED)

    def test_unknown_source_is_not_missing_observation(self):
        o = Observation("work", {})
        self.assertIsNone(o.source)
        self.assertIs(compare(None, o), Change.BASELINE)

    def test_subject_separation(self):
        a = Observation("a", {"ready": True})
        b = Observation("b", {"ready": True})
        self.assertNotEqual(a.material_fingerprint, b.material_fingerprint)
        with self.assertRaises(ValueError):
            compare(a, b)

    def test_immutable_snapshot(self):
        data = {"values": [1]}
        o = Observation("work", data)
        fingerprint = o.material_fingerprint
        data["values"].append(2)
        o.material["values"].append(3)
        self.assertEqual(o.material, {"values": [1]})
        self.assertEqual(fingerprint, o.material_fingerprint)

    def test_nonfinite_values_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(TypeError):
                Observation("work", {"value": value})

    def test_no_implicit_key_coercion(self):
        with self.assertRaises(TypeError):
            Observation("work", {1: "value"})

    def test_no_implicit_object_coercion(self):
        with self.assertRaises(TypeError):
            Observation("work", {"value": object()})

    def test_consumer_uses_core_contract(self):
        result = observe(None, Observation("work", {"state": "ready"}))
        self.assertEqual(result.material_fingerprint,
                         Observation("work", {"state": "ready"}).material_fingerprint)
        self.assertFalse(hasattr(result, "authority"))
        self.assertFalse(hasattr(result, "permission"))

    def test_report_can_be_material_when_producer_says_so(self):
        a = Observation("work", {"time_sensitive_value": 1})
        b = Observation("work", {"time_sensitive_value": 2})
        self.assertIs(observe(a, b).change, Change.CHANGED)


if __name__ == "__main__":
    unittest.main()
