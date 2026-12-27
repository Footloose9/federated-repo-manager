import copy
from dataclasses import replace
import unittest

from Core.control_plane.trace_gap import (Binding, Context, Entity, Relationship, Observation,
                                Expectation, TraceRequest, inventory_digest, trace,
                                propose_reconciliation, from_work_landscape)
from Core.control_plane.portfolio_intent_liveness import project_portfolio_intent_liveness
from Core.control_plane.resource_fabric import match_resource


class TraceGapTests(unittest.TestCase):
    def setUp(self):
        self.b = Binding('main@'+'a'*40, 'EPOCH:21', 'b'*64, 'SOURCE:1', 'c'*64,
                         '2026-09-29T00:00:00Z', '2026-09-30T00:00:00Z')
        self.r = TraceRequest(('a',), 'DOWNSTREAM', self.b, '2026-09-29T12:00:00Z')
        self.nodes = tuple(Entity(x, 'TASK', 'source:'+x) for x in 'abcd')
        self.edges = tuple(self.edge(a,b) for a,b in [('a','b'),('b','c')])
        self.scope = Observation('scope', ('DEPENDS_ON',), tuple('abcd'), ('evidence:1',), self.b)
        self.exp = Expectation('expect:1', 'c', 'd', 'DEPENDS_ON', 'scope', 'invariant:1',
                               ('spec:immutable',), 'downstream evidence unavailable', self.b)

    def edge(self, a, b, **kw):
        return Relationship(a+b, 'DEPENDS_ON', a, b, ('evidence:'+a+b,), self.b, **kw)

    def run_trace(self, **kw):
        return trace(kw.pop('request', self.r), entities=kw.pop('entities', self.nodes),
                     relationships=kw.pop('relationships', self.edges),
                     observations=kw.pop('observations', (self.scope,)),
                     expectations=kw.pop('expectations', ()), **kw)

    def closed(self, edges=None):
        return replace(self.scope, exhaustive=True, closure_basis_ref='sealed:enumeration',
                       inventory_sha256=inventory_digest(self.nodes,self.edges if edges is None else edges))

    def classification(self, **kw):
        return self.run_trace(expectations=(self.exp,), **kw)['gaps'][0]['classification']

    def test_downstream_multihop(self):
        result=self.run_trace()
        self.assertEqual([x['object_id'] for x in result['entities']], list('abc'))
        self.assertEqual(len(result['relationships']),2)

    def test_upstream_multihop(self):
        result=self.run_trace(request=replace(self.r,roots=('c',),direction='UPSTREAM'))
        self.assertEqual([x['object_id'] for x in result['entities']],list('abc'))

    def test_direction_does_not_invent_relationships(self):
        self.assertEqual(len(self.run_trace(request=replace(self.r,direction='UPSTREAM'))['entities']),1)

    def test_deterministic_permutation(self):
        self.assertEqual(self.run_trace(),self.run_trace(entities=tuple(reversed(self.nodes)),
                                                        relationships=tuple(reversed(self.edges))))

    def test_duplicate_records_idempotent(self):
        self.assertEqual(self.run_trace(),self.run_trace(relationships=self.edges+self.edges))

    def test_contradictory_edge_identity(self):
        bad=replace(self.edges[0],to_object_id='d')
        self.assertEqual(self.run_trace(relationships=self.edges+(bad,))['status'],'FAIL_CLOSED')

    def test_contradictory_entity(self):
        self.assertEqual(self.run_trace(entities=self.nodes+(replace(self.nodes[0],object_type='WORKER'),))['status'],'FAIL_CLOSED')

    def test_cycle_terminates(self):
        result=self.run_trace(relationships=self.edges+(self.edge('c','a'),))
        self.assertEqual(result['coverage']['termination'],'QUEUE_EXHAUSTED')
        self.assertEqual(result['coverage']['revisit_count'],1)
        self.assertEqual(len(result['entities']),3)

    def test_depth_limit_evidence(self):
        c=self.run_trace(request=replace(self.r,max_depth=1))['coverage']
        self.assertEqual(c['termination'],'BOUND_REACHED')
        self.assertEqual(c['boundaries'],[{'edge_id':'bc','reason':'DEPTH_LIMIT'}])
        self.assertFalse(c['bounded_traversal_complete'])

    def test_node_limit_evidence(self):
        c=self.run_trace(request=replace(self.r,max_nodes=1))['coverage']
        self.assertEqual(c['boundaries'][0]['reason'],'NODE_LIMIT')

    def test_missing_edge_observed_not_proven(self):
        self.assertEqual(self.classification(),'OBSERVED_MISSING')

    def test_finite_inventory_proves_only_bounded_absence(self):
        result=self.run_trace(observations=(self.closed(),),expectations=(self.exp,))
        self.assertEqual(result['gaps'][0]['classification'],'PROVEN_MISSING')
        self.assertIn('PROOF_RELATIVE_TO_ATTESTED_FINITE_INVENTORY_ONLY',result['gaps'][0]['limitations'])
        self.assertFalse(result['coverage']['global_completeness_proven'])

    def test_inventory_change_invalidates_proof(self):
        result=self.run_trace(observations=(self.closed(),),relationships=self.edges+(self.edge('c','d'),))
        self.assertEqual(result['reason'],'CLOSURE_INVENTORY_MISMATCH')

    def test_no_search_expectation_inference(self):
        self.assertEqual(self.run_trace()['gaps'],[])
        self.assertEqual(self.run_trace()['coverage']['conclusion'],'NO_GAP_OBSERVED')

    def test_no_vacuous_material_gap_claim(self):
        self.assertEqual(self.run_trace(observations=(self.closed(),))['coverage']['conclusion'],'NO_GAP_OBSERVED')

    def test_provenance_required(self):
        self.assertEqual(self.run_trace(expectations=(replace(self.exp,basis_refs=()),))['status'],'FAIL_CLOSED')

    def test_expectation_provenance_preserved(self):
        g=self.run_trace(expectations=(self.exp,))['gaps'][0]
        self.assertEqual(g['expectation_basis'],['spec:immutable'])
        self.assertEqual(g['invariant_ref'],'invariant:1')
        self.assertFalse(g['derived_expectation_is_observed_fact'])

    def test_stale_edge_is_unresolved(self):
        stale=replace(self.edge('c','d'),binding=replace(self.b,source_sha256='d'*64))
        self.assertEqual(self.classification(relationships=self.edges+(stale,)),'UNRESOLVED')

    def test_stale_edge_not_traversed(self):
        stale=replace(self.edges[0],binding=replace(self.b,runtime_epoch_id='EPOCH:20'))
        result=self.run_trace(relationships=(stale,self.edges[1]))
        self.assertEqual(result['relationships'],[])
        self.assertEqual(result['unresolved_relationships'][0]['reason'],'STALE_RELATIONSHIP')

    def test_expired_request(self):
        self.assertEqual(self.run_trace(request=replace(self.r,now_utc=self.b.expires_at_utc))['reason'],'STALE_REQUEST')

    def test_future_request(self):
        self.assertEqual(self.run_trace(request=replace(self.r,now_utc='2026-09-28T00:00:00Z'))['reason'],'STALE_REQUEST')

    def test_each_currentness_component_invalidates(self):
        for field,value in [('canonical_main_ref','main@'+'f'*40),('store_sha256','e'*64),
                            ('runtime_epoch_id','EPOCH:22'),('source_ref','SOURCE:2'),
                            ('source_sha256','a'*64),('observed_at_utc','2026-09-29T01:00:00Z')]:
            with self.subTest(field=field):
                stale=replace(self.exp,binding=replace(self.b,**{field:value}))
                self.assertEqual(self.run_trace(expectations=(stale,))['gaps'][0]['classification'],'UNRESOLVED')

    def test_unobservable_gap_redacts_endpoints(self):
        invisible=replace(self.scope,scope_id='hidden',observable=False)
        exp=replace(self.exp,scope_id='hidden')
        result=self.run_trace(observations=(self.scope,invisible),expectations=(exp,))
        self.assertEqual(result['gaps'][0]['classification'],'UNOBSERVABLE')
        self.assertIsNone(result['gaps'][0]['expected'])

    def test_unobservable_root_fail_closed(self):
        self.assertEqual(self.run_trace(observations=(replace(self.scope,observable=False),))['reason'],'ROOT_NOT_OBSERVABLE')

    def test_missing_scope_unresolved(self):
        exp=replace(self.exp,scope_id='missing')
        self.assertEqual(self.run_trace(expectations=(exp,))['gaps'][0]['classification'],'UNRESOLVED')

    def test_not_applicable(self):
        result=self.run_trace(expectations=(replace(self.exp,applicable=False),))
        self.assertEqual(result['gaps'][0]['classification'],'NOT_APPLICABLE')
        self.assertEqual(propose_reconciliation(result)['steps'],[])

    def test_orphan_is_unresolved(self):
        result=self.run_trace(relationships=self.edges+(self.edge('c','orphan'),))
        self.assertEqual(result['unresolved_relationships'][0]['reason'],'ORPHANED_ENDPOINT')
        self.assertFalse(result['coverage']['bounded_traversal_complete'])

    def test_missing_root_evidence(self):
        result=self.run_trace(request=replace(self.r,roots=('d',)),entities=self.nodes[:3])
        self.assertEqual(result['coverage']['missing_root_count'],1)

    def test_partial_graph_never_false_complete(self):
        result=self.run_trace(expectations=(replace(self.exp,from_object_id='a',to_object_id='b'),))
        self.assertEqual(result['gaps'],[])
        self.assertEqual(result['coverage']['conclusion'],'NO_GAP_OBSERVED')
        self.assertFalse(result['coverage']['bounded_traversal_complete'])

    def test_closed_satisfied_explicit_expectation(self):
        result=self.run_trace(observations=(self.closed(),),expectations=(replace(self.exp,from_object_id='a',to_object_id='b'),))
        self.assertEqual(result['coverage']['conclusion'],'NO_MATERIAL_GAP_FOUND_WITHIN_EXPLICIT_EXPECTATIONS')

    def test_context_identity_never_silently_substitutes(self):
        context=Context('work:1','worker:1','session:1')
        for other in [Context('work:2','worker:1','session:1'),Context('work:1','worker:2','session:1'),
                      Context('work:1','worker:1','session:2'),Context()]:
            with self.subTest(other=other):
                edge=replace(self.edge('c','d'),context=other)
                result=self.run_trace(request=replace(self.r,context=context),relationships=(edge,),
                                      expectations=(replace(self.exp,context=context),))
                self.assertEqual(result['gaps'][0]['classification'],'UNRESOLVED')
                self.assertFalse(result['authorized'])

    def test_collision_preserved(self):
        result=self.run_trace(relationships=(replace(self.edges[0],collision_scopes=('COLLISION:1',)),))
        self.assertEqual(result['collision_scopes'],['COLLISION:1'])
        self.assertEqual(propose_reconciliation(result)['collision_scopes'],['COLLISION:1'])

    def test_stale_collision_and_unresolved_identity_preserved(self):
        edge=replace(self.edges[0],collision_scopes=('COLLISION:1',),binding=replace(self.b,runtime_epoch_id='old'))
        result=self.run_trace(relationships=(edge,))
        self.assertEqual(result['collision_scopes'],['COLLISION:1'])
        self.assertEqual(result['unresolved_relationships'][0]['edge_id'],'ab')
        self.assertEqual(result['unresolved_relationships'][0]['provenance_refs'],['evidence:ab'])

    def test_unobservable_edge_has_no_identity_disclosure(self):
        hidden=replace(self.edges[0],relation_type='HIDDEN',collision_scopes=('secret',))
        result=self.run_trace(relationships=(hidden,))
        self.assertEqual(result['unresolved_relationships'],[{'reason':'UNOBSERVABLE_OR_OUTSIDE_SCOPE'}])
        self.assertEqual(result['collision_scopes'],[])

    def test_bound_prevents_false_no_gap(self):
        exp=replace(self.exp,from_object_id='a',to_object_id='b')
        result=self.run_trace(request=replace(self.r,max_nodes=1),observations=(self.closed(),),expectations=(exp,))
        self.assertEqual(result['coverage']['conclusion'],'NO_GAP_OBSERVED')

    def test_no_inferred_new_worker_authority(self):
        edge=replace(self.edges[0],context=Context('work:1','old-worker','old-session'))
        result=self.run_trace(request=replace(self.r,context=Context('work:1','replacement','new-session')),
                              relationships=(edge,))
        self.assertEqual(result['relationships'],[])
        self.assertFalse(propose_reconciliation(result)['authorized'])

    def test_outputs_never_resource_authority(self):
        result=self.run_trace(expectations=(self.exp,))
        for value in [result,*result['gaps'],propose_reconciliation(result)]:
            self.assertFalse(value['authorized'])
            self.assertEqual(value['authority_effect'],'NONE')
            resource={'asset_id':'w','capabilities':[], 'authority_evidence':value}
            self.assertEqual(match_resource(work={'work_id':'x'},resource=resource)['blocked_stage'],'AUTHORIZED')

    def test_security_evidence_not_authority(self):
        e=replace(self.edges[0],relation_type='SECURITY_EVIDENCE',provenance_refs=('anomaly:1',))
        scope=replace(self.scope,relation_types=('SECURITY_EVIDENCE',))
        result=self.run_trace(relationships=(e,),observations=(scope,))
        self.assertEqual(result['gaps'],[])
        self.assertFalse(result['authorized'])

    def test_proposal_has_no_effects(self):
        p=propose_reconciliation(self.run_trace(expectations=(self.exp,)))
        self.assertEqual(p['permitted_effects'],[])
        for key in ['execution_created','claim_created','lease_created','authorized']:
            self.assertFalse(p[key])

    def test_proposal_rejects_tampering(self):
        result=self.run_trace()
        result['authorized']=True
        with self.assertRaises(ValueError):propose_reconciliation(result)

    def test_inputs_unchanged(self):
        original=copy.deepcopy((self.nodes,self.edges,self.scope,self.exp))
        self.run_trace(expectations=(self.exp,))
        self.assertEqual(original,(self.nodes,self.edges,self.scope,self.exp))

    def test_work_landscape_adapter(self):
        p={'schema':'PB_WORK_LANDSCAPE_PROJECTION_V1','status':'PASS','canonical_main_ref':self.b.canonical_main_ref,
           'nodes':[{'node_id':'a','node_kind':'TASK','source_ref':'s:a'},{'node_id':'b','node_kind':'LEASE','source_ref':'s:b'}],
           'edges':[{'edge_kind':'TASK_LEASE','from_id':'a','to_id':'b'}]}
        n,e,o=from_work_landscape(p,self.b)
        result=trace(self.r,entities=n,relationships=e,observations=o)
        self.assertEqual(len(result['relationships']),1)
        self.assertFalse(result['coverage']['finite_observation_closed'])
        with self.assertRaises(ValueError):from_work_landscape(p,replace(self.b,canonical_main_ref='main@'+'e'*40))

    def test_presence_hive_population_difference(self):
        registry={'schema':'PB_WORKER_PRESENCE_REGISTRY_V1','status':'PASS','workers':[],
                  'stale_workers':[{'worker_id':'worker:old','session_id':'session:old','expires_at_utc':'2026-09-28T00:00:00Z'}],
                  'worker_count':0}
        cp={'schema':'PB_SESSION_CLERICAL_PROJECTION_V1','status':'PASS','active_work_intents':[]}
        result=project_portfolio_intent_liveness(coordination_projection=cp,worker_registry=registry)
        self.assertEqual(result['stale_recovery_candidate_count'],0)
        cp['active_work_intents']=[{'work_id':'work:1','session_id':'session:old','event_id':'event:1'}]
        result=project_portfolio_intent_liveness(coordination_projection=cp,worker_registry=registry)
        self.assertEqual(result['stale_recovery_candidate_count'],1)
        cp['terminal_work']=[{'work_id':'work:1','state':'COMPLETE'}]
        result=project_portfolio_intent_liveness(coordination_projection=cp,worker_registry=registry)
        self.assertEqual(result['stale_recovery_candidate_count'],0)
        self.assertEqual(result['terminal_suppressed_count'],1)

    def test_malformed_limits_fail_closed(self):
        for r in [replace(self.r,max_nodes=True),replace(self.r,max_depth=-1),replace(self.r,direction='BOTH')]:
            self.assertEqual(self.run_trace(request=r)['status'],'FAIL_CLOSED')

    def test_invalid_time_fail_closed(self):
        self.assertEqual(self.run_trace(request=replace(self.r,now_utc='2026-09-29T12:00:00'))['status'],'FAIL_CLOSED')

    def test_incomplete_closure_rejected(self):
        self.assertEqual(self.run_trace(observations=(replace(self.closed(),limitations=('missing:page',)),))['status'],'FAIL_CLOSED')


if __name__ == '__main__':
    unittest.main()
