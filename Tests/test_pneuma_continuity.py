"""Clean core and Pneuma integration tests; no donor imports or fixtures."""
import unittest
from Core.semantics import Change, Observation, compare, evidence_observation, EvidenceReference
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




class BoundEvidenceTransfer(unittest.TestCase):
    def test_changed_content_same_locator_and_size(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from Core.content_store import ContentStore, fingerprint
        with TemporaryDirectory() as td:
            p = Path(td) / 'report'
            store = ContentStore(Path(td) / 'objects')
            claim = Observation('sample', {'predicate': 'detected'})
            scope = {'sample': 'a'}
            p.write_bytes(b'yes')
            k1 = store.put(p)
            r1 = EvidenceReference(str(p), k1)
            a = evidence_observation(claim, scope, supporting=[r1])
            old_a = evidence_observation(claim, scope, supporting=[str(p)])
            p.write_bytes(b'not')
            k2 = store.put(p)
            r2 = EvidenceReference(str(p), k2)
            b = evidence_observation(claim, scope, supporting=[r2])
            old_b = evidence_observation(claim, scope, supporting=[str(p)])
            self.assertEqual(k1.size, k2.size)
            self.assertIs(observe(old_a, old_b).change, Change.UNCHANGED)
            self.assertIs(observe(a, b).change, Change.CHANGED)
            self.assertEqual(a.material['claim'], b.material['claim'])
            self.assertEqual(a.material['evidence_state'], b.material['evidence_state'])
            self.assertEqual(a.material['supporting'][0]['sha256'], k1.sha256)
            restored = store.restore(k1, Path(td) / 'restored')
            self.assertEqual(restored.read_bytes(), b'yes')
            self.assertEqual(fingerprint(restored), k1)
            self.assertIs(observe(b, b).change, Change.UNCHANGED)

    def test_attachment_qualification_is_material(self):
        from Core.content_store import ContentKey
        key = ContentKey('a' * 64, 3)
        claim = Observation('sample', {'predicate': 'detected'})
        scope = {'sample': 'a'}
        q = {'sample': 'a', 'method': 'direct'}
        r = EvidenceReference('report', key, qualification=q)
        a = evidence_observation(claim, scope, supporting=[r])
        q['sample'] = 'b'
        s = EvidenceReference('report', key, qualification=q)
        b = evidence_observation(claim, scope, supporting=[s])
        self.assertEqual(r.material['qualification']['sample'], 'a')
        self.assertIs(observe(a, b).change, Change.CHANGED)
        c = evidence_observation(claim, scope, supporting=[r, r],
                                 reporting={'title': 'renamed'})
        self.assertIs(observe(a, c).change, Change.UNCHANGED)

    def test_mixed_reference_identity_no_coercion(self):
        from Core.content_store import ContentKey
        r = EvidenceReference('report', ContentKey('b' * 64, 2))
        claim = Observation('subject', {'p': True})
        scope = {'context': 'fixture'}
        a = evidence_observation(claim, scope, supporting=[r, 'report', r])
        b = evidence_observation(claim, scope, supporting=['report', r])
        self.assertEqual(len(a.material['supporting']), 2)
        self.assertIs(observe(a, b).change, Change.UNCHANGED)




class InterpretationTransfer(unittest.TestCase):
    def bind(self, definition, context=None):
        from Core.semantics import interpretation_observation
        return interpretation_observation(
            Observation('recovery:file', {'predicate': 'recovered'}),
            {'recovered': definition},
            context or {'domain': 'archive', 'scope': 'fixture'})

    def test_definition_change_preserves_claim_and_old_binding(self):
        d1 = Observation('concept:recovered', {'definition': 'some bytes'})
        d2 = Observation('concept:recovered', {'definition': 'all bytes verified'})
        a, b = self.bind(d1), self.bind(d2)
        self.assertIs(observe(a, b).change, Change.CHANGED)
        self.assertEqual(a.material['claim'], b.material['claim'])
        self.assertEqual(a.material['definitions']['recovered']['material'],
                         {'definition': 'some bytes'})
        self.assertIs(observe(a, self.bind(d1)).change, Change.UNCHANGED)
        self.assertNotEqual(evidence_observation(a, {'scope': 'fixture'}, supporting=['partial']).subject,
                            evidence_observation(b, {'scope': 'fixture'}).subject)

    def test_reporting_and_context(self):
        d = Observation('concept:recovered', {'definition': 'bytes'})
        e = Observation(d.subject, d.material, reporting={'title': 'other'})
        self.assertIs(observe(self.bind(d), self.bind(e)).change, Change.UNCHANGED)
        self.assertIs(observe(self.bind(d), self.bind(d, {'domain': 'other'})).change,
                      Change.CHANGED)

    def test_unrelated_definition(self):
        d = Observation('concept:recovered', {'definition': 'bytes'})
        a = self.bind(d)
        other = Observation('concept:issuer', {'definition': 'account'})
        self.assertIs(observe(a, self.bind(d)).change, Change.UNCHANGED)
        self.assertNotEqual(a.material['definitions']['recovered']['concept'], other.subject)

    def test_proof_context(self):
        from Core.semantics import interpretation_observation
        c = Observation('proof:p', {'conclusion': 'x=1'})
        defs = {'domain': Observation('concept:real', {'definition': 'real numbers'})}
        a = interpretation_observation(c, defs, {'premises': ['x^2=1', 'x>=0']})
        b = interpretation_observation(c, defs, {'premises': ['x^2=1']})
        self.assertIs(observe(a, b).change, Change.CHANGED)
        self.assertNotEqual(evidence_observation(a, {'domain': 'math'}).subject,
                            evidence_observation(b, {'domain': 'math'}).subject)
        self.assertEqual((-1)**2, 1)
        self.assertNotEqual(-1, 1)

    def test_market_exact_identity(self):
        from Core.semantics import interpretation_observation
        d = Observation('concept:ask', {'definition': 'displayed ask, not execution'})
        c = Observation('market:ask', {'price': {'numerator': 5, 'denominator': 4}})
        scope = {'network': 'fixture', 'base': {'currency': 'USD', 'issuer': 'A'},
                 'quote': {'currency': 'EUR', 'issuer': 'B'}, 'ledger': 120}
        a = interpretation_observation(c, {'ask': d}, scope)
        scope['base']['issuer'] = 'C'
        b = interpretation_observation(c, {'ask': d}, scope)
        self.assertIs(observe(a, b).change, Change.CHANGED)
        self.assertEqual(a.material['context']['base']['issuer'], 'A')
        self.assertNotEqual(evidence_observation(a, {'kind': 'market'}).subject,
                            evidence_observation(b, {'kind': 'market'}).subject)

    def test_invalid_or_missing_bindings(self):
        from Core.semantics import interpretation_observation
        c = Observation('claim', {'text': 'p'})
        d = Observation('definition', {'text': 'meaning'})
        for defs, scope in [({}, {'x': 1}), ({'x': d}, {}), ({'x': 'latest'}, {'x': 1})]:
            with self.assertRaises((TypeError, ValueError)):
                interpretation_observation(c, defs, scope)


if __name__ == "__main__":
    unittest.main()
