import unittest

from Faculties.ariadne import Ariadne


class RankedDependencyFrontierTests(unittest.TestCase):
    def test_rank_counts_distinct_transitive_blocked_descendants(self):
        nodes = [dict(id=k, satisfied=False, review=True) for k in ('a', 'b', 'c', 'd')]
        nodes[1]['base_priority'] = 8
        requirements = [dict(kind='ALL_OF', target=k, inputs=ids)
                        for k, ids in [('c', ['a']), ('d', ['a', 'c'])]]
        projection = Ariadne.project_dependencies(None, nodes, requirements)
        self.assertEqual(projection['ranked_review_candidates'], [
            dict(id='a', priority_score=10, blocked_descendant_count=2),
            dict(id='b', priority_score=8, blocked_descendant_count=0),
        ])
        self.assertEqual(projection['unmet_prerequisite_frontier']['d'], ['a'])
        self.assertEqual(projection['authority_effect'], 'NONE')

    def test_satisfied_alternative_creates_no_blocker(self):
        nodes = [dict(id='a', satisfied=False, review=True),
                 dict(id='b', satisfied=True, review=True, evidence_ref='test-evidence'),
                 dict(id='c', satisfied=False, review=True)]
        projection = Ariadne.project_dependencies(None, nodes, [
            dict(kind='ANY_OF', target='c', inputs=['a', 'b'])])
        self.assertEqual(projection['unmet_prerequisite_frontier']['c'], [])
        self.assertEqual(projection['ranked_review_candidates'][0]['blocked_descendant_count'], 0)
