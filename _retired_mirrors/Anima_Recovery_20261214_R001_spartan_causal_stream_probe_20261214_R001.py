import pathlib,sys,json,tempfile
from Core.content_store import ContentStore,ContentKey
from Core.events import Event,EventKind
from Core.semantics import Observation
from system import create_system
from Core.autonomous_integration import create_autonomous_engine
s=ContentStore(pathlib.Path(sys.argv[1]))
prior=ContentKey('15bd6166de4e3e5debb020789a58811693eb387026b9c9264a8f2a5f66e23c74',38854)
fix=ContentKey('dd48fec22e1b005ccea9ec1d69a9e3aaa767e49cf45f2daab4a848aa70983fd3',33208)
items=json.loads(s.verify(fix).read_bytes())['state']['metadata']['items']
def k(name):return ContentKey(items[name]['sha256'],items[name]['bytes'])
with tempfile.TemporaryDirectory() as tmp:
 n=create_system(str(s.root),resume_from=prior);assert n.resume_result['success']
 e=create_autonomous_engine([],str(pathlib.Path(tmp)/'fixture.jsonl'),native=n,feedback_model=None)
 checks={};deltas=[]
 def add(native,name,stream=None,parent=None):
  o=native.librarian.restore_observation(k(name));assert o is not None
  native.librarian.index_observation(o,k(name),causal_stream=stream,predecessor_event_id=parent)
  return native.bus.history(kind=EventKind.INDEXED)[-1]
 parent=None
 for name in ('conflict','unknown','conflict','conflict'):
  count=e.cycle_count;parent=add(n,name,'controlled_stream',parent.event_id if parent else None);deltas.append(e.cycle_count-count)
 checks['explicit_recurrence'] = deltas==[1,1,1,0]
 subject=parent.payload['subject']
 checks['unique_head']=n.ariadne.project_observation_stream(subject,'controlled_stream')['heads']==[parent.event_id]
 count=e.cycle_count;n.bus.publish(parent);checks['unchanged_occurrence_replay']=e.cycle_count==count
 changed=[x for x in n.bus.history(kind=EventKind.INDEXED) if x.payload.get('causal_stream')=='controlled_stream'][2]
 n.bus.publish(changed);checks['stale_occurrence_replay']=e.cycle_count==count
 add(n,'conflict');checks['archive_replay']=e.cycle_count==count
 branch=add(n,'unknown','controlled_stream',changed.event_id)
 checks['competing_heads']=n.ariadne.project_observation_stream(subject,'controlled_stream')['status']=='COMPETING_HEADS' and e.cycle_count==count
 add(n,'conflict','orphan_stream','missing_occurrence')
 checks['orphan_scoped']=n.ariadne.project_observation_stream(subject,'orphan_stream')['status']=='UNRESOLVED' and e.cycle_count==count
 fresh=add(n,'unknown','independent_stream')
 checks['independent_stream_progress']=e.cycle_count==count+1
 cp=n.save_session('causal_stream_fixture')
 cold=create_system(str(s.root),resume_from=cp);assert cold.resume_result['success']
 f=create_autonomous_engine([],str(pathlib.Path(tmp)/'cold.jsonl'),native=cold,feedback_model=None)
 checks['cold_projection']=cold.ariadne.project_observation_stream(subject,'controlled_stream')==n.ariadne.project_observation_stream(subject,'controlled_stream')
 cold.bus.publish(fresh);checks['cold_exact_replay']=f.cycle_count==0
 add(cold,'conflict','independent_stream',fresh.event_id)
 checks['cold_recurrence']=f.cycle_count==1
 checks['no_effects']=not cold.bus.history(kind=EventKind.APPLIED)
 checks['no_inference']=not any(x.subject=='local_feedback_intent' for x in cold.bus.history(kind=EventKind.RETAINED))
 print(json.dumps(dict(checks=checks,deltas=deltas,checkpoint=dict(sha256=cp.sha256,bytes=cp.size))))
