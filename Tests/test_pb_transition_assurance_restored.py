import copy
import json
import unittest
from Core.control_plane.transition_assurance import evaluate_transition, project_failure_learning, evaluate_failed_retry, compatibility_generation

CONTEXT = dict(operation_class='SERVICE_PROMOTION', runtime_epoch_id='epoch', canonical_main_ref='main@base',
               closure_verified=True, binding_refs={'store_ref':'store'}, now_utc='2026-10-01T12:00:00Z', currentness='EXACT_CURRENT',observed_at_utc='2026-10-01T00:00:00Z',expires_at_utc='2026-10-02T00:00:00Z', collision_free=True, evidence_refs=['closure'])

def proof(subject='x', generation='new', passed=True, **extra):
    return dict(subject_id=subject, generation_ref=generation, passed=passed, operation_class='SERVICE_PROMOTION',
                runtime_epoch_id='epoch', canonical_main_ref='main@base', currentness='EXACT_CURRENT',observed_at_utc='2026-10-01T00:00:00Z',expires_at_utc='2026-10-02T00:00:00Z',
                binding_refs={'store_ref':'store','execution_identity_ref':'svc:'+subject}, authoritative_basis=True, evidence_refs=['proof:' + subject], **extra)

def component(cid='x', **extra):
    return dict(component_id=cid, active_generation='old', target_generation='new', state='STAGED',
                binding_refs={'execution_identity_ref':'svc:'+cid}, required_checks=['execution_access', 'schema'], checks={'execution_access': proof(cid), 'schema': proof(cid)},
                probe=proof(cid), rollback_ref='known-good:' + cid, rollback_proof=dict(predecessor_ref='known-good:'+cid,available=True,known_good=True,compatible=True,subject_id=cid,currentness='EXACT_CURRENT',observed_at_utc='2026-10-01T00:00:00Z',expires_at_utc='2026-10-02T00:00:00Z',evidence_refs=['predecessor:'+cid]), **extra)

class TransitionTests(unittest.TestCase):
    def run_transition(self, rows=None, **extra):
        return evaluate_transition(transition_id='t', components=rows if rows is not None else [component()],
                                   operation_context=extra.pop('operation_context', {**CONTEXT,'required_components':[r['component_id'] for r in (rows if rows is not None else [component()]) ]}), **extra)

    def test_empty_closure(self):
        self.assertEqual('FAIL_CLOSED', self.run_transition([])['status'])

    def test_state_and_booleans_cannot_promote(self):
        row = {'component_id': 'x', 'state': 'PROMOTABLE', 'checks': {'acl': True}}
        self.assertFalse(self.run_transition([row], human_gate_required=True)['look_ahead']['gate_presentable'])
        self.assertEqual([], self.run_transition([row])['rollback_scope'])

    def test_gate_after_bound_closure_and_probe(self):
        self.assertEqual('READY_FOR_HUMAN_GATE', self.run_transition(human_gate_required=True)['status'])

    def test_acl_before_cutover_no_production_rollback(self):
        row = component(); row['checks']['execution_access']['passed'] = False
        result = self.run_transition([row])
        self.assertEqual('QUARANTINED_FAILED', result['components'][0]['state'])
        self.assertEqual('NO_PRODUCTION_ROLLBACK', result['rollback_kind'])
        self.assertFalse(result['look_ahead']['gate_presentable'])

    def test_missing_required_predicate(self):
        row = component(); del row['checks']['schema']
        self.assertEqual('QUARANTINED', self.run_transition([row])['status'])

    def test_missing_probe_stops_at_validated(self):
        row = component(); del row['probe']
        self.assertEqual('VALIDATED', self.run_transition([row])['components'][0]['state'])

    def test_canary_failure(self):
        row = component(); row['probe']['passed'] = False
        self.assertEqual('CANARY_FAILED', self.run_transition([row])['components'][0]['state'])

    def test_wrong_subject_operation_epoch_main_generation_stale(self):
        for key, bad in [('subject_id', 'alien'), ('operation_class', 'RETRIEVE'), ('runtime_epoch_id', 'past'),
                         ('canonical_main_ref', 'main@past'), ('generation_ref', 'past'), ('currentness', 'REBASE_REQUIRED'),
                         ('authoritative_basis', False), ('evidence_refs', [])]:
            with self.subTest(key=key):
                row = component(); row['checks']['schema'][key] = bad
                self.assertEqual('QUARANTINED', self.run_transition([row])['status'])

    def test_collision_and_provenance_ambiguity(self):
        for extra in [{'collision_free': False}, {'currentness': 'AMBIGUOUS'}, {'evidence_refs': []}, {'closure_verified': False}]:
            self.assertFalse(self.run_transition(operation_context={**CONTEXT, **extra})['look_ahead']['gate_presentable'])

    def test_downstream_lookahead(self):
        a, b, c = component('a'), component('b'), component('c')
        a['checks']['schema']['passed'] = False
        out = self.run_transition([a, b, c], dependencies=[{'upstream': 'a', 'downstream': 'b'}])
        self.assertEqual(['a', 'b'], out['look_ahead']['non_human_blockers'])
        self.assertEqual('DEPENDENCY_BLOCKED', out['components'][1]['state'])

    def test_component_rollback_not_epoch_even_singleton(self):
        row = component(); row['active_generation'] = 'new'; row['checks']['schema']['passed'] = False
        out = self.run_transition([row])
        self.assertEqual('COMPONENT_ROLLBACK', out['rollback_kind'])
        self.assertFalse(out['whole_epoch_rollback_required'])

    def test_dependency_closure_rollback(self):
        a, b, other = component('a'), component('b'), component('other')
        for row in [a, b, other]: row['active_generation'] = 'new'
        a['checks']['schema']['passed'] = False
        out = self.run_transition([a, b, other], dependencies=[{'upstream': 'a', 'downstream': 'b'}] * 2)
        self.assertEqual(['a', 'b'], out['rollback_scope'])
        self.assertEqual('DEPENDENCY_CLOSURE_ROLLBACK', out['rollback_kind'])
        self.assertTrue(out['rollback_plan_validated'])

    def test_predecessor_incompatible_or_unproven_blocks_rollback(self):
        for key in ['known_good','compatible']:
            row=component();row['active_generation']='new';row['checks']['schema']['passed']=False
            row['rollback_proof'][key]=False
            self.assertFalse(self.run_transition([row])['rollback_plan_validated'])

    def test_predecessor_missing_blocks_rollback(self):
        row = component(); row['active_generation'] = 'new'; row['checks']['schema']['passed'] = False; del row['rollback_ref']
        self.assertFalse(self.run_transition([row])['rollback_plan_validated'])

    def test_epoch_scope_requires_explicit_evidence(self):
        row = component(); row['active_generation'] = 'new'; row['checks']['schema']['passed'] = False
        row['violated_invariant'] = dict(scope='RUNTIME_OR_EPOCH', affected_components=['x'], evidence_refs=['invariant'])
        self.assertTrue(self.run_transition([row])['whole_epoch_rollback_required'])
        del row['violated_invariant']['evidence_refs']
        self.assertFalse(self.run_transition([row])['whole_epoch_rollback_required'])

    def test_mixed_generation_requires_relevant_compatibility(self):
        a, b = component('a'), component('b'); b['active_generation'] = 'older'
        generation=compatibility_generation(components=[a,b],runtime_epoch_id='epoch')
        compatibility = dict(generation_ref=generation, required_checks=['api'], checks={'api': proof('t', generation)})
        self.assertEqual('MIXED_GENERATION_SAFE', self.run_transition([a,b], compatibility=compatibility)['mixed_generation_state'])
        compatibility['checks']['api']['passed'] = False
        self.assertEqual('MIXED_GENERATION_UNSAFE', self.run_transition([a,b], compatibility=compatibility)['mixed_generation_state'])
        self.assertEqual('MIXED_GENERATION_UNSAFE', self.run_transition([a,b])['mixed_generation_state'])

    def test_mixed_degraded_hides_gate(self):
        a,b=component('a'),component('b'); b['active_generation']='older'
        generation=compatibility_generation(components=[a,b],runtime_epoch_id='epoch')
        compatibility=dict(generation_ref=generation,required_checks=['api'],checks={'api':proof('t',generation)},optional_checks={'performance':proof('t',generation,False)})
        out=self.run_transition([a,b],compatibility=compatibility)
        self.assertEqual('MIXED_GENERATION_DEGRADED',out['mixed_generation_state'])
        self.assertFalse(out['look_ahead']['gate_presentable'])

    def test_cycle_unknown_dependency_duplicate_component(self):
        self.assertEqual('FAIL_CLOSED',self.run_transition([component(),component()])['status'])
        self.assertEqual('FAIL_CLOSED',self.run_transition(dependencies=[{'upstream':'missing','downstream':'x'}])['status'])
        self.assertEqual('FAIL_CLOSED',self.run_transition(dependencies=[{'upstream':'x','downstream':'x'}])['status'])

    def test_hash_covers_probe_and_binding(self):
        a=self.run_transition(); row=component();row['probe']['evidence_refs']=['different']
        self.assertNotEqual(a['assurance_ref'],self.run_transition([row])['assurance_ref'])
        self.assertEqual('NONE',a['authority_effect']);self.assertFalse(a['mutation_performed'])

    def test_postconditions_needed_for_converged(self):
        row=component();row['active_generation']='new';row['postcondition_verified']=True
        self.assertEqual('PROMOTED',self.run_transition([row])['components'][0]['state'])
        row.update(postcondition_checks=['health'],postconditions={'health':proof()})
        self.assertEqual('CONVERGED',self.run_transition([row])['components'][0]['state'])

class LearningTests(unittest.TestCase):
    def receipt(self, confidence='PROVEN'):
        incident=dict(object_id='incident',candidate_ref='candidate',input_fingerprint='hash',failure_signature='ACCESS_DENIED',
                      attempt_ref='attempt',durable_ref='fixture',known_good_predecessor='previous',safe_retry_boundary='execution_identity',
                      unlock_condition='execution_access_passes',evidence_refs=['failure'],dependencies=['launcher'])
        prevention=dict(violated_invariant='EXECUTABLE_BY_SERVICE_IDENTITY',missing_precondition='identity_probe',rule_ref='rule',
                        preflight_requirement='execution_access',regression_fixture_ref='fixture',validation_ref='test')
        prevention['now_utc']='2026-10-01T12:00:00Z'
        prevention['validation']=dict(passed=True,candidate_ref='candidate',input_fingerprint='hash',regression_fixture_ref='fixture',rule_ref='rule',currentness='EXACT_CURRENT',observed_at_utc='2026-10-01T00:00:00Z',expires_at_utc='2026-10-02T00:00:00Z',evidence_refs=['test'])
        return project_failure_learning(incident=incident,causal_edges=[dict(cause='execution_identity',effect='incident',confidence=confidence,evidence_refs=['causal'])],prevention=prevention)

    def test_persistence_roundtrip_retains_candidate_attempt_signature_retry(self):
        receipt=json.loads(json.dumps(self.receipt()))
        self.assertEqual('ACCESS_DENIED',receipt['incident']['failure_signature'])
        self.assertEqual('attempt',receipt['incident']['attempt_ref'])
        self.assertFalse(receipt['durability_verified']);self.assertFalse(receipt['rule_installed'])

    def test_epistemic_distinction(self):
        self.assertTrue(self.receipt()['prevention_candidate_validated'])
        for confidence in ['CORRELATION','UNKNOWN','STRONGLY_SUPPORTED_HYPOTHESIS']:
            self.assertFalse(self.receipt(confidence)['prevention_candidate_validated'])

    def test_duplicate_failure_suppression_and_unlock(self):
        receipt=self.receipt()
        args=dict(now_utc='2026-10-01T12:00:00Z',receipt=receipt,candidate_ref='candidate',input_fingerprint='hash',retry_boundary='execution_identity')
        self.assertEqual('SUPPRESS_IDENTICAL_FAILED_ATTEMPT',evaluate_failed_retry(**args)['retry_state'])
        self.assertEqual('REVALIDATION_REQUIRED',evaluate_failed_retry(**{**args,'input_fingerprint':'changed'})['retry_state'])
        unlock=dict(condition='execution_access_passes',passed=True,currentness='EXACT_CURRENT',observed_at_utc='2026-10-01T00:00:00Z',expires_at_utc='2026-10-02T00:00:00Z',evidence_refs=['fresh'],candidate_ref='candidate',retry_boundary='execution_identity')
        self.assertEqual('REVALIDATION_REQUIRED',evaluate_failed_retry(**args,unlock_evidence=unlock)['retry_state'])
        unlock['currentness']='REBASE_REQUIRED'
        self.assertEqual('SUPPRESS_IDENTICAL_FAILED_ATTEMPT',evaluate_failed_retry(**args,unlock_evidence=unlock)['retry_state'])



class AdversarialTests(unittest.TestCase):
    run_transition = TransitionTests.run_transition
    def test_expired_future_and_naive_evidence(self):
        for field,bad in [('expires_at_utc','2026-10-01T11:00:00Z'),('observed_at_utc','2026-10-01T13:00:00Z'),('observed_at_utc','2026-10-01T00:00:00')]:
            row=component();row['checks']['schema'][field]=bad
            self.assertFalse(self.run_transition([row])['look_ahead']['gate_presentable'])

    def test_wrong_execution_identity_and_store_before_cutover(self):
        for key in ['execution_identity_ref','store_ref']:
            row=component();row['checks']['execution_access']['binding_refs'][key]='WRONG'
            self.assertFalse(self.run_transition([row])['look_ahead']['gate_presentable'])

    def test_changed_generation_vector_invalidates_compatibility(self):
        a,b=component('a'),component('b');b['active_generation']='older'
        generation=compatibility_generation(components=[a,b],runtime_epoch_id='epoch')
        b['active_generation']='different'
        out=self.run_transition([a,b],compatibility=dict(required_checks=['api'],checks={'api':proof('t',generation)}))
        self.assertEqual('MIXED_GENERATION_UNSAFE',out['mixed_generation_state'])

    def test_missing_component_from_declared_closure(self):
        out=self.run_transition(operation_context={**CONTEXT,'required_components':['x','downstream']})
        self.assertFalse(out['look_ahead']['gate_presentable'])

    def test_historical_assurance_receipt_is_diagnostic_only(self):
        from pathlib import Path
        fixture=json.loads((Path(__file__).parents[1]/'fixtures'/'transition_assurance_historical_watcher.json').read_text())
        out=evaluate_transition(transition_id=fixture['receipt']['transition_id'],components=fixture['receipt']['components'])
        self.assertEqual('QUARANTINED',out['status'])
        self.assertFalse(out['look_ahead']['gate_presentable'])

class FailureReceiptTests(unittest.TestCase):
    receipt = LearningTests.receipt
    def test_tampered_receipt_cannot_suppress(self):
        receipt=self.receipt();receipt['incident']['failure_signature']='changed'
        self.assertEqual('FAIL_CLOSED',evaluate_failed_retry(receipt=receipt,candidate_ref='candidate',input_fingerprint='hash',retry_boundary='execution_identity')['status'])

    def test_unproven_causal_edge_or_expired_validation(self):
        receipt=self.receipt();receipt['causal']['causal_edges'][0]['evidence_refs']=[]
        out=project_failure_learning(incident=receipt['incident'],causal_edges=receipt['causal']['causal_edges'],prevention=receipt['prevention'])
        self.assertFalse(out['prevention_candidate_validated'])
        receipt=self.receipt();receipt['prevention']['validation']['expires_at_utc']='2026-10-01T01:00:00Z'
        out=project_failure_learning(incident=receipt['incident'],causal_edges=receipt['causal']['causal_edges'],prevention=receipt['prevention'])
        self.assertFalse(out['prevention_candidate_validated'])

    def test_failure_evidence_persisted_in_disposable_file(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'failure.json';path.write_text(json.dumps(self.receipt()))
            receipt=json.loads(path.read_text())
        self.assertEqual('execution_access_passes',receipt['incident']['unlock_condition'])
        self.assertEqual('previous',receipt['incident']['known_good_predecessor'])
        self.assertEqual('NONE',receipt['authority_effect'])

if __name__=='__main__':unittest.main()
