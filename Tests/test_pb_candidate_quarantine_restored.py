import copy
import json
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from Core.control_plane.candidate_quarantine import build_quarantine_evidence, append_quarantine_evidence, discover_quarantine
from Core.control_plane.transition_assurance import project_failure_learning

NOW='2026-10-01T06:30:00Z'
TIME={'observed_at_utc':'2026-10-01T06:00:00Z','expires_at_utc':'2026-10-01T07:00:00Z'}

def provenance():
    return {'candidate_ref':'candidate:a','candidate_commit':'a'*40,'candidate_tree':'b'*40,'base_commit':'c'*40,
            'worker_id':'worker:a','session_id':'session:a','lane_id':'lane:a','input_fingerprint':'inputs:exact',
            'known_good_predecessor':'previous:known-good','unlock_condition':'actual-identity-access',
            'safe_retry_boundary':'identity:service','retry_policy':'REVALIDATE_AFTER_BOUND_UNLOCK','dependency_state':{'artifact':'ACCESS_DENIED'},'evidence_refs':['source:immutable','attempt:fixture']}

def receipt(confidence='PROVEN'):
    p=provenance()
    incident={**{k:p[k] for k in ('candidate_ref','input_fingerprint','known_good_predecessor','unlock_condition','safe_retry_boundary','evidence_refs')},
              'object_id':'incident:access','failure_signature':'EXECUTION_ACCESS_DENIED','attempt_ref':'attempt:a','durable_ref':'artifact:receipt'}
    return project_failure_learning(incident=incident,causal_edges=[{'cause':'execution:identity','effect':incident['object_id'],
                    'confidence':confidence,'evidence_refs':['evidence:actual-identity']}],prevention={'now_utc':NOW})

def failed():
    return build_quarantine_evidence(provenance=provenance(),state='QUARANTINED_FAILED',failure_learning=receipt(),now_utc=NOW)

def unlock():
    p=provenance()
    return {**TIME,'passed':True,'currentness':'EXACT_CURRENT','evidence_refs':['unlock:mechanical'],
            'candidate_ref':p['candidate_ref'],'candidate_commit':p['candidate_commit'],'input_fingerprint':p['input_fingerprint'],
            'retry_boundary':p['safe_retry_boundary'],'condition':p['unlock_condition']}

class CandidateQuarantineTests(unittest.TestCase):
    def setUp(self):self.folder=tempfile.TemporaryDirectory();self.root=Path(self.folder.name)
    def tearDown(self):self.folder.cleanup()
    def append(self,event=None):return append_quarantine_evidence(evidence_dir=self.root,event=event or failed())
    def discover(self,**kw):return discover_quarantine(evidence_dir=self.root,**kw)
    def test_failed_candidate_survives_session(self):
        r=self.append();self.assertTrue(r['durability_verified']);d=self.discover(candidate_ref='candidate:a')
        self.assertEqual(d['tips'][0]['failure_learning']['incident']['failure_signature'],'EXECUTION_ACCESS_DENIED')
    def test_failed_input_rediscovery_cross_branch(self):
        self.append();d=self.discover(input_fingerprint='inputs:exact',retry_boundary='identity:service')
        self.assertEqual(d['retry_recommendations'][0]['retry_state'],'SUPPRESS_IDENTICAL_FAILED_ATTEMPT')
    def test_exact_duplicate_append_idempotent(self):
        self.append();r=self.append();self.assertEqual(r['publication_state'],'ALREADY_PRESENT');self.assertEqual(len(list(self.root.glob('quarantine-*.json'))),1)
    def test_concurrent_duplicate_append(self):
        with ThreadPoolExecutor(4) as pool:results=list(pool.map(lambda _:self.append(),range(8)))
        self.assertTrue(all(x['status']=='PASS' for x in results));self.assertEqual(len(self.discover()['events']),1)
    def test_tampered_bytes_discovery_fails(self):
        self.append();path=next(self.root.glob('quarantine-*.json'));obj=json.loads(path.read_text());obj['state']='PROMOTABLE';path.write_text(json.dumps(obj))
        self.assertEqual(self.discover()['status'],'FAIL_CLOSED')
    def test_tampered_learning_rejected(self):
        r=receipt();r['incident']['failure_signature']='changed';e=build_quarantine_evidence(provenance=provenance(),state='QUARANTINED_FAILED',failure_learning=r,now_utc=NOW)
        self.assertEqual(e['status'],'FAIL_CLOSED')
    def test_missing_worker_provenance_rejected(self):
        p=provenance();del p['worker_id'];self.assertEqual(build_quarantine_evidence(provenance=p,state='STAGED',now_utc=NOW)['status'],'FAIL_CLOSED')
    def test_wrong_candidate_learning_rejected(self):
        p=provenance();p['candidate_ref']='candidate:other';self.assertEqual(build_quarantine_evidence(provenance=p,state='QUARANTINED_FAILED',failure_learning=receipt(),now_utc=NOW)['status'],'FAIL_CLOSED')
    def test_unknown_cause_preserved_without_proven_rule(self):
        e=build_quarantine_evidence(provenance=provenance(),state='QUARANTINED_FAILED',failure_learning=receipt('UNKNOWN'),now_utc=NOW)
        self.assertEqual(e['status'],'PASS');self.assertFalse(e['failure_learning']['prevention_candidate_validated'])
    def test_unlock_only_requests_revalidation(self):
        self.append();d=self.discover(retry_boundary='identity:service',now_utc=NOW,unlock_evidence=unlock())
        self.assertEqual(d['retry_recommendations'][0]['retry_state'],'REVALIDATION_REQUIRED');self.assertEqual(d['tips'][0]['state'],'QUARANTINED_FAILED')
    def test_expired_unlock_does_not_unlock(self):
        self.append();u=unlock();u['expires_at_utc']=NOW;d=self.discover(retry_boundary='identity:service',now_utc=NOW,unlock_evidence=u)
        self.assertEqual(d['retry_recommendations'][0]['retry_state'],'SUPPRESS_IDENTICAL_FAILED_ATTEMPT')
    def test_wrong_identity_boundary_does_not_unlock(self):
        self.append();u=unlock();u['retry_boundary']='identity:caller';d=self.discover(retry_boundary='identity:service',now_utc=NOW,unlock_evidence=u)
        self.assertEqual(d['retry_recommendations'][0]['retry_state'],'SUPPRESS_IDENTICAL_FAILED_ATTEMPT')
    def test_validated_success_requires_bound_unlock(self):
        f=failed();self.append(f);v=unlock();v['condition']='unrelated'
        e=build_quarantine_evidence(provenance=provenance(),state='VALIDATED',predecessor_ref=f['event_ref'],validation=v,now_utc=NOW)
        self.assertEqual(self.append(e)['reason'],'FAILED_CANDIDATE_UNLOCK_UNPROVEN')
    def test_current_unlock_and_validation_append(self):
        f=failed();self.append(f);e=build_quarantine_evidence(provenance=provenance(),state='VALIDATED',predecessor_ref=f['event_ref'],validation=unlock(),now_utc=NOW)
        self.assertEqual(self.append(e)['status'],'PASS');self.assertEqual(self.discover()['tips'][0]['state'],'VALIDATED')
    def test_zero_validation_not_promotable(self):
        e=build_quarantine_evidence(provenance=provenance(),state='PROMOTABLE',validation={},now_utc=NOW);self.assertEqual(e['status'],'FAIL_CLOSED')
    def test_missing_predecessor_append_rejected(self):
        e=build_quarantine_evidence(provenance=provenance(),state='STAGED',predecessor_ref='PB_QUARANTINE_EVIDENCE:'+'0'*64,now_utc=NOW)
        self.assertEqual(self.append(e)['status'],'FAIL_CLOSED')
    def test_two_roots_are_ambiguous(self):
        self.append();e=build_quarantine_evidence(provenance=provenance(),state='STAGED',now_utc=NOW);self.append(e)
        self.assertEqual(self.discover()['discovery_state'],'AMBIGUOUS')
    def test_terminal_superseded_cannot_unlock(self):
        e=build_quarantine_evidence(provenance=provenance(),state='SEMANTICALLY_SUPERSEDED',now_utc=NOW);self.append(e)
        successor=build_quarantine_evidence(provenance=provenance(),state='STAGED',predecessor_ref=e['event_ref'],now_utc=NOW)
        self.assertEqual(self.append(successor)['status'],'FAIL_CLOSED')
    def test_absent_failure_not_inferred(self):self.assertEqual(self.discover()['discovery_state'],'NO_EVIDENCE')
    def test_wrong_retry_boundary_has_no_suppression(self):
        self.append();self.assertEqual(self.discover(retry_boundary='new:boundary')['retry_recommendations'],[])
    def test_evidence_only_no_rule_or_authority(self):
        self.append();r=self.discover();self.assertEqual(r['authority_effect'],'NONE');self.assertFalse(r['rule_installed']);self.assertFalse(r['cleanup_authorized'])
    def test_other_evidence_files_ignored(self):
        (self.root/'receipt.json').write_text('{}');self.assertEqual(self.discover()['discovery_state'],'NO_EVIDENCE')
    def test_publication_metadata_does_not_mask_durable_failure(self):
        self.append();(self.root/'quarantine-publication.json').write_text(json.dumps({'schema':'PB_LOCAL_QUARANTINE_PUBLICATION_RECEIPT_V1','status':'PASS'}))
        r=self.discover(input_fingerprint='inputs:exact',retry_boundary='identity:service')
        self.assertEqual(r['discovery_state'],'DISCOVERED');self.assertEqual(r['retry_recommendations'][0]['retry_state'],'SUPPRESS_IDENTICAL_FAILED_ATTEMPT')
    def test_filename_digest_mismatch_rejected(self):
        self.append();path=next(self.root.glob('quarantine-*.json'));path.rename(self.root/('quarantine-'+'0'*64+'.json'));self.assertEqual(self.discover()['status'],'FAIL_CLOSED')
    def test_legacy_marker_remains_ambiguous_not_upgraded(self):
        (self.root/'PB_CANDIDATE_QUARANTINED.json').write_text(json.dumps({'schema':'PB_CANDIDATE_QUARANTINE_V1','status':'QUARANTINED','receipt_ref':'legacy:receipt'}))
        r=self.discover();self.assertEqual(r['discovery_state'],'AMBIGUOUS');self.assertEqual(r['retry_recommendations'],[])
    def test_invalid_recording_time_rejected(self):
        self.assertEqual(build_quarantine_evidence(provenance=provenance(),state='STAGED',now_utc='yesterday')['status'],'FAIL_CLOSED')
    def test_malformed_causal_receipt_rejected(self):
        self.assertEqual(build_quarantine_evidence(provenance=provenance(),state='QUARANTINED_FAILED',failure_learning={'incident':[]},now_utc=NOW)['status'],'FAIL_CLOSED')
    def test_input_not_mutated(self):
        p=provenance();before=copy.deepcopy(p);build_quarantine_evidence(provenance=p,state='STAGED',now_utc=NOW);self.assertEqual(p,before)

if __name__=='__main__':unittest.main()
