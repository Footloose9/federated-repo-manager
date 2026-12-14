"""Clean core and Pneuma integration tests; no donor imports or fixtures."""
import unittest
from Core.semantics import Change, Observation, compare, evidence_observation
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




class ScopedEvidenceTransfer(unittest.TestCase):
    def setUp(self):
        self.claim = Observation('archive:example', {'predicate': 'payload_present'})
        self.scope = {'volume': 'F', 'generation': 'fixture-1'}

    def assess(self, pos=(), neg=(), **kwargs):
        return evidence_observation(self.claim, self.scope, supporting=pos,
                                    opposing=neg, **kwargs)

    def test_four_states(self):
        for pos, neg, expected in [
            ((), (), 'unknown'), (('s',), (), 'support_only'),
            ((), ('r',), 'opposition_only'), (('s',), ('r',), 'conflict'),
        ]:
            self.assertEqual(self.assess(pos, neg).material['evidence_state'], expected)

    def test_evidence_change_is_not_change_of_claim(self):
        a, b = self.assess(('s',)), self.assess(('s',), ('r',))
        self.assertIs(observe(a, b).change, Change.CHANGED)
        self.assertEqual(a.material['claim'], b.material['claim'])

    def test_same_polarity_new_reference(self):
        self.assertIs(observe(self.assess(('s',)), self.assess(('s', 't'))).change,
                      Change.CHANGED)

    def test_replay_order_duplicate_and_reporting(self):
        a = self.assess(('t', 's', 's'), source='one', reporting={'count': 3})
        b = self.assess(('s', 't'), source='two', reporting={'count': 2})
        self.assertIs(observe(a, b).change, Change.UNCHANGED)

    def test_retraction_is_unknown_not_refutation(self):
        a, b = self.assess(('s',)), self.assess()
        self.assertIs(observe(a, b).change, Change.CHANGED)
        self.assertEqual(b.material['evidence_state'], 'unknown')

    def test_scope_and_claim_separation(self):
        a = self.assess(('s',))
        for b in (
            evidence_observation(self.claim, {'volume': 'C'}, supporting=('s',)),
            evidence_observation(Observation(self.claim.subject, {'predicate': 'other'}),
                                 self.scope, supporting=('s',)),
        ):
            with self.assertRaises(ValueError):
                compare(a, b)

    def test_invalid_inputs(self):
        for value in ('s', [''], [None], [1]):
            with self.assertRaises((TypeError, ValueError)):
                self.assess(value)
        with self.assertRaises(ValueError):
            evidence_observation(self.claim, {})

    def test_immutable_and_no_authority(self):
        s = ['s']
        a = self.assess(s)
        s.append('t')
        self.scope['volume'] = 'R'
        self.assertEqual(a.material['supporting'], ['s'])
        self.assertEqual(a.material['scope']['volume'], 'F')
        for field in ('authority', 'permission', 'truth', 'proof_valid'):
            self.assertNotIn(field, a.material)

    def test_conflicting_reference_retained(self):
        self.assertEqual(self.assess(('r',), ('r',)).material['evidence_state'], 'conflict')


if __name__ == "__main__":
    unittest.main()
