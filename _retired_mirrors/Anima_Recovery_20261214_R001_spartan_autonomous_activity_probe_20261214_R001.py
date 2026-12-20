import pathlib,sys,json,tempfile
from Core.content_store import ContentStore,ContentKey
from Core.events import EventKind,Event
from Core.semantics import Observation
from Core.autonomous_integration import create_autonomous_engine
from system import create_system
s=ContentStore(pathlib.Path(sys.argv[1]))
prior=ContentKey('15bd6166de4e3e5debb020789a58811693eb387026b9c9264a8f2a5f66e23c74',38854)
n=create_system(str(s.root),resume_from=prior);assert n.resume_result['success']
fixture=json.loads(s.verify(ContentKey('dd48fec22e1b005ccea9ec1d69a9e3aaa767e49cf45f2daab4a848aa70983fd3',33208)).read_bytes())
items=fixture['state']['metadata']['items']
def key(name):return ContentKey(items[name]['sha256'],items[name]['bytes'])
o=n.librarian.restore_observation(key('conflict'))
with tempfile.TemporaryDirectory() as tmp:
 e=create_autonomous_engine([],str(pathlib.Path(tmp)/'activity.jsonl'),native=n)
 checks={'no_startup_replay':e.cycle_count==0}
 def index(obs,k):n.librarian.index_observation(obs,k)
 index(o,key('conflict'))
 checks['automatic_cycle']=e.cycle_count==1
 r=e.history[-1];checks['matching_task_selected']=[x['subject'] for x in r.evidence['selected']]==['same_task']
 triggers=[ev for ev in n.bus.history(kind=EventKind.INDEXED) if ev.event_id==r.evidence['trigger_event_id']]
 checks['exact_trigger_join']=len(triggers)==1 and r.evidence['trigger_content_ref']=={'sha256':key('conflict').sha256,'bytes':key('conflict').size}
 index(o,key('conflict'));checks['exact_replay_no_cycle']=e.cycle_count==1
 other=Observation('independent_non_evidence',{'claim':'fixture'});index(other,n._fingerprint_observation(other))
 checks['unrelated_no_cycle']=e.cycle_count==1
 index(n.librarian.restore_observation(key('wrong_scope')),key('wrong_scope'));checks['wrong_scope_no_cycle']=e.cycle_count==1
 alternate=Observation(o.subject,o.material,source='new_provenance_fixture',reporting={'fixture':True})
 alt=n._fingerprint_observation(alternate);index(alternate,alt)
 checks['distinct_provenance_processed']=e.cycle_count==2 and alt!=key('conflict') and e.history[-1].evidence['trigger_content_ref']['sha256']==alt.sha256
 cp=e.history[-1].evidence['checkpoint'];cold=create_system(str(s.root),resume_from=ContentKey(cp['sha256'],cp['bytes']))
 f=create_autonomous_engine([],str(pathlib.Path(tmp)/'cold.jsonl'),native=cold)
 cold.librarian.index_observation(alternate,alt);checks['cold_replay_no_cycle']=f.cycle_count==0
 cold.librarian.index_observation(cold.librarian.restore_observation(key('unknown')),key('unknown'))
 checks['cold_new_evidence_automatic']=f.cycle_count==1
 try:create_autonomous_engine([],str(pathlib.Path(tmp)/'duplicate.jsonl'),native=cold)
 except ValueError:checks['duplicate_binding_rejected']=True
 else:checks['duplicate_binding_rejected']=False
 bad=Event(EventKind.INDEXED,'bad',{'subject':'bad','content_ref':{'sha256':'0'*64,'bytes':0}},'librarian');cold.bus.publish(bad)
 checks['failure_observed']=any(x.causal_parent==bad.event_id and x.subject=='autonomous_activity_failure' for x in cold.bus.history(kind=EventKind.OBSERVED))
 checks['no_applied_effects']=not cold.bus.history(kind=EventKind.APPLIED)
 checks['no_false_attainment']=all(not x.treasures_acquired and not x.monsters_slain and x.excelsior_fidelity is None for x in e.history+f.history)
 print(json.dumps(dict(checks=checks,first_checkpoint=cp,cold_checkpoint=f.history[-1].evidence['checkpoint'],cycles=[e.cycle_count,f.cycle_count])))
