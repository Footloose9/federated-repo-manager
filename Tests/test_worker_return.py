import hashlib,json,tempfile,unittest
from pathlib import Path
from Core.coordination.worker_return import record_worker_return
from Core.coordination.frontier_authority import frontier_scoped_capability
from Core.coordination.sqlite_store import ProjectBrainStore

class WorkerReturnTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(); self.root=Path(self.t.name); self.sp=self.root/"brain.sqlite"
  self.s=ProjectBrainStore(self.sp); self.s.initialize()
  self.f={"object_id":"F","object_type":"FRONTIER_ITEM","subject_id":"S","domain_id":"D",
          "provenance":[{"source_type":"TEST","source_ref":"x"}],"privacy_class":"PRIVATE_ROOT",
          "epistemic_class":"MODEL_INFERENCE","frontier_kind":"LATENT_OPPORTUNITY","frontier_status":"OPEN",
          "statement":"x","goal_refs":[],"dependency_refs":[],"upstream_refs":[],"downstream_refs":[],
          "value_vector":{"goal_relevance":1,"dependency_leverage":1,"uncertainty_reduction":1,"decision_impact":1,
          "evidence_reliability":1,"uniqueness":1,"time_sensitivity":1,"conflict_resolution_value":1,
          "cross_domain_unlock_value":1,"human_only_information_advantage":0,"privacy_security_cost":0,
          "acquisition_computational_cost":0,"reversibility":1},"authority_requirement":None,
          "capability_requirements":["IMPLEMENT","VALIDATE"]}
  self.s.upsert_object(self.f); live=self.s.get_object("F")
  self.worker_id="PB_WORKER:RETURN:FIXTURE"
  self.session_id="PB_SESSION:RETURN:FIXTURE"
  self.process_id="PB_PROCESS:RETURN:FIXTURE"
  self.task_id="TASK:RETURN:FIXTURE"
  self.lease_id="LEASE:RETURN:FIXTURE"
  self.task={"object_id":self.task_id,"object_type":"TASK","subject_id":"S","domain_id":"D",
   "privacy_class":"PRIVATE_ROOT","epistemic_class":"DECISION","provenance":[{"source_type":"TEST","source_ref":"x"}],
   "task_status":"REGISTERED","frontier_id":"F","required_capability":"IMPLEMENT",
   "eligible_specialist_ids":[self.worker_id],
   "dispatch_lineage":{"worker_id":self.worker_id,"session_id":self.session_id,"process_id":self.process_id}}
  self.lease={"object_id":self.lease_id,"object_type":"LEASE","subject_id":"S","domain_id":"D",
   "privacy_class":"PRIVATE_ROOT","epistemic_class":"DECISION","provenance":[{"source_type":"TEST","source_ref":self.task_id}],
   "lease_class":"WORK_ITEM","lease_status":"ACTIVE","task_id":self.task_id,
   "specialist_id":self.worker_id,"required_capability":"IMPLEMENT",
   "execution_custody":True,"execution_authority":True,
   "acquired_at_utc":"2026-01-01T00:00:00Z","expires_at_utc":None,
   "lineage":{"frontier_id":"F"}}
  self.s.upsert_object(self.task);self.s.upsert_object(self.lease)
  self.task_state_version=1;self.lease_state_version=1
  cap=frontier_scoped_capability(subject_id="S",domain_id="D",frontier_id="F",frontier_state_version=live["_state_version"],semantic_capability="IMPLEMENT")
  self.s.register_authority_grant({"grant_id":"G","actor_id":"A","subject_id":"S","domain_id":"D","capability":cap,"authorized_by":"HUMAN_OWNER"},audit_event_id="AUDIT")
  self.s.register_authority_grant({"grant_id":"R","actor_id":"A","subject_id":"S","domain_id":"D","capability":"RETRIEVE","authorized_by":"HUMAN_OWNER"},audit_event_id="AUDIT:RETRIEVE")
  self.ev=self.root/"e.json"; self.ev.write_text('{"ok":true}',encoding="utf-8"); self.eh=hashlib.sha256(self.ev.read_bytes()).hexdigest()
  sh=hashlib.sha256(self.sp.read_bytes()).hexdigest()
  self.m={"schema":"PB_RUNTIME_EPOCH_MANIFEST_V1","runtime_epoch_id":"E","epoch_status":"CURRENT_RUNTIME_EPOCH",
   "activation_decision_ref":"H","canonical_main_ref":"main@"+"a"*40,"lineage_class":"FRESH_GENESIS",
   "brain_store":{"path":str(self.sp),"sha256":sh,"schema_version":2},
   "scope":{"actor_id":"A","subject_id":"S","domains":["D"]},
   "authority_binding":{"capability":"RETRIEVE","grant_refs":["R"],"authority_state_ref":"AS"},
   "scheduler_binding":{"binding_class":"CURRENT_OBSERVATION","path":"x","sha256":"0"*64,"source_version_ref":"OBS"},
   "claim_state":{"binding_class":"FRESH_GENESIS_BOUND","path":"x","sha256":"0"*64,"schema":"HF_TASK_CLAIM_STATE_V1","state_version":0},
   "evidence_refs":["H"],"limitations":[],"authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}
  self.mp=self.root/"manifest.json"; self.mp.write_text(json.dumps(self.m),encoding="utf-8")
  self.c={"schema":"PB_PORTFOLIO_READY_WORK_CATALOG_V1","observed_main_ref":self.m["canonical_main_ref"],
          "work_records":[{"work_id":"F","authority_state":"ALLOW","capability_requirements":["IMPLEMENT","VALIDATE"],
                           "collision_scope":["X"],"provenance_refs":["F@state_version:1"]}]}
 def tearDown(self): self.t.cleanup()
 def rr(self):
  return "PB_RUNTIME_EPOCH_CURRENT:"+hashlib.sha256(json.dumps(self.m,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
 def call(self,sha=None):
  return record_worker_return(current_manifest=self.m,current_manifest_path=self.mp,catalog=self.c,work_id="F",evidence_path=self.ev,
   expected_evidence_sha256=sha or self.eh,expected_current_runtime_epoch_ref=self.rr(),frontier_id="F",frontier_state_version=1,
   task_id=self.task_id,lease_id=self.lease_id,worker_id=self.worker_id,
   session_id=self.session_id,process_id=self.process_id,
   expected_task_state_version=self.task_state_version,expected_lease_state_version=self.lease_state_version)
 def test_emits_evidence_and_complete(self):
  out=self.call(); self.assertEqual("PASS",out["status"]); self.assertEqual(2,len(out["events_emitted"]))
  with self.s.connect() as c:
   types=[json.loads(x[0])["event_type"] for x in c.execute("SELECT payload_json FROM events").fetchall()]
  self.assertIn("EVIDENCE_PUBLISHED",types); self.assertIn("WORK_COMPLETE",types)
 def test_unrelated_store_drift_does_not_block_semantically_bound_return(self):
  self.s.record_event({"schema":"PB_SESSION_COORDINATION_EVENT_V1","event_id":"NOISE","event_type":"HEARTBEAT",
   "session_id":"S","process_id":"P","work_id":"OTHER","observed_main_ref":self.m["canonical_main_ref"],
   "emitted_at_utc":"2026-09-27T00:00:00Z","source_refs":["NOISE"],"collision_scopes":[],
   "related_refs":[],"summary":"noise","reselection_required":False,"authority_effect":"NONE",
   "control_plane_effect":"COORDINATION_ONLY"})
  self.assertNotEqual(self.m["brain_store"]["sha256"],hashlib.sha256(self.sp.read_bytes()).hexdigest())
  out=self.call(); self.assertEqual("PASS",out["status"])
 def test_validate_only_catalog_cannot_complete_without_implement(self):
  self.c["work_records"][0]["capability_requirements"]=["VALIDATE"]
  with self.s.connect() as c:
   c.execute("UPDATE authority_grants SET status='REVOKED' WHERE grant_id='G'")
  out=self.call(); self.assertEqual("FAIL_CLOSED",out["status"]); self.assertEqual("WORKER_RETURN_IMPLEMENT_CAPABILITY_REQUIRED",out["reason"])
  with self.s.connect() as c:
   self.assertEqual(0,c.execute("SELECT COUNT(*) FROM events").fetchone()[0])

 def test_revoked_exact_implement_grant_blocks_mutation(self):
  with self.s.connect() as c:
   c.execute("UPDATE authority_grants SET status='REVOKED' WHERE grant_id='G'")
  out=self.call(); self.assertEqual("FAIL_CLOSED",out["status"])
  self.assertEqual("REQUIRED_CAPABILITY_NOT_AUTHORIZED",out["reason"])
  with self.s.connect() as c:
   self.assertEqual(0,c.execute("SELECT COUNT(*) FROM events").fetchone()[0])

 def test_bad_evidence_hash_fails_without_completion(self):
  out=self.call("0"*64); self.assertEqual("FAIL_CLOSED",out["status"])
  with self.s.connect() as c:
   types=[json.loads(x[0])["event_type"] for x in c.execute("SELECT payload_json FROM events").fetchall()]
  self.assertNotIn("WORK_COMPLETE",types)
 def test_unrelated_authorized_frontier_cannot_complete_work(self):
  self.c["work_records"][0]["work_id"]="W_UNRELATED"
  out=record_worker_return(current_manifest=self.m,current_manifest_path=self.mp,catalog=self.c,work_id="W_UNRELATED",
   evidence_path=self.ev,expected_evidence_sha256=self.eh,expected_current_runtime_epoch_ref=self.rr(),
   frontier_id="F",frontier_state_version=1,
   task_id=self.task_id,lease_id=self.lease_id,worker_id=self.worker_id,
   session_id=self.session_id,process_id=self.process_id,
   expected_task_state_version=self.task_state_version,expected_lease_state_version=self.lease_state_version)
  self.assertEqual("FAIL_CLOSED",out["status"])
  self.assertEqual("WORK_FRONTIER_IDENTITY_MISMATCH",out["reason"])
  with self.s.connect() as c:
   self.assertEqual(0,c.execute("SELECT COUNT(*) FROM events").fetchone()[0])

 def _update(self, oid, changes):
  live=self.s.get_object(oid)
  updated={k:v for k,v in live.items() if not k.startswith("_")}
  updated.update(changes)
  result=self.s.upsert_object(updated,expected_state_version=live["_state_version"])
  if oid==self.task_id: self.task_state_version=result["state_version"]
  if oid==self.lease_id: self.lease_state_version=result["state_version"]

 def _assert_no_completed_event(self):
  with self.s.connect() as c:
   row=c.execute("SELECT COUNT(*) FROM events WHERE event_type='WORK_COMPLETE'").fetchone()
  self.assertEqual(0,row[0])

 def test_no_active_lease_cannot_complete(self):
  self._update(self.lease_id,{"lease_status":"STALE"})
  out=self.call()
  self.assertEqual("FAIL_CLOSED",out["status"])
  self.assertEqual("ACTIVE_WORK_ITEM_LEASE_REQUIRED",out["custody_reason"])
  self._assert_no_completed_event()

 def test_custody_false_denied_even_if_implement_grant_active(self):
  self._update(self.lease_id,{"execution_custody":False})
  out=self.call()
  self.assertEqual("EXPLICIT_EXECUTION_CUSTODY_REQUIRED",out["custody_reason"])
  self._assert_no_completed_event()

 def test_execution_authority_false_denied_even_if_grant_active(self):
  self._update(self.lease_id,{"execution_authority":False})
  out=self.call()
  self.assertEqual("EXPLICIT_EXECUTION_AUTHORITY_REQUIRED",out["custody_reason"])
  self._assert_no_completed_event()

 def test_forged_worker_identity_denied(self):
  self.worker_id="PB_WORKER:FORGED"
  out=self.call()
  self.assertEqual("WORKER_NOT_TASK_ELIGIBLE",out["custody_reason"])
  self._assert_no_completed_event()

 def test_stale_task_version_denied(self):
  self._update(self.task_id,{"dispatch_lineage":{**self.task["dispatch_lineage"],"process_id":"PB_PROCESS:NEW"}})
  self.task_state_version=1
  out=self.call()
  self.assertEqual("TASK_VERSION_STALE",out["custody_reason"])
  self._assert_no_completed_event()

 def test_stale_lease_version_denied(self):
  self._update(self.lease_id,{"expires_at_utc":"2099-01-01T00:00:00Z"})
  self.lease_state_version=1
  out=self.call()
  self.assertEqual("LEASE_VERSION_STALE",out["custody_reason"])
  self._assert_no_completed_event()

 def test_expired_lease_denied(self):
  self._update(self.lease_id,{"expires_at_utc":"2026-01-02T00:00:00Z"})
  out=self.call()
  self.assertEqual("LEASE_EXPIRED",out["custody_reason"])
  self._assert_no_completed_event()

 def test_completed_task_cannot_complete_twice(self):
  self._update(self.task_id,{"task_status":"COMPLETE"})
  out=self.call()
  self.assertEqual("TASK_NOT_EXECUTABLE_STATE",out["custody_reason"])
  self._assert_no_completed_event()

 def test_mismatched_session_denied(self):
  self.session_id="PB_SESSION:FORGED"
  out=self.call()
  self.assertEqual("TASK_DISPATCH_LINEAGE_MISMATCH",out["custody_reason"])
  self._assert_no_completed_event()

 def test_active_second_lease_collision_denied(self):
  other={**self.lease,"object_id":"LEASE:OTHER:FIXTURE","specialist_id":self.worker_id}
  self.s.upsert_object(other)
  out=self.call()
  self.assertEqual("EXACTLY_ONE_ACTIVE_WORK_ITEM_LEASE_REQUIRED",out["custody_reason"])
  self._assert_no_completed_event()

 def test_missing_task_denied(self):
  self.task_id="TASK:DOES_NOT_EXIST"
  out=self.call()
  self.assertEqual("TASK_NOT_BOUND",out["custody_reason"])
  self._assert_no_completed_event()

 def test_lease_required_capability_cannot_be_swapped(self):
  self._update(self.lease_id,{"required_capability":"OTHER_CAPABILITY"})
  out=self.call()
  self.assertEqual("LEASE_REQUIRED_CAPABILITY_MISMATCH",out["custody_reason"])
  self._assert_no_completed_event()

 def test_preexisting_other_worker_completion_denies_second_terminal(self):
  prior={"schema":"PB_SESSION_COORDINATION_EVENT_V1","event_id":"PB_COORD_EVENT:PRIOR_RETURN",
   "event_type":"WORK_COMPLETE","work_id":"F","session_id":"OTHER:SESSION",
   "process_id":"OTHER:PROCESS","observed_main_ref":self.m["canonical_main_ref"],
   "emitted_at_utc":"2026-10-29T01:00:00Z","source_refs":["OLD:EVIDENCE"],
   "related_refs":["F"],"collision_scopes":[],"summary":"prior completed work",
   "authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}
  with self.s.connect() as c:
   c.execute("INSERT INTO events(event_id,event_type,payload_json,created_at_utc) VALUES(?,?,?,?)",
    (prior["event_id"],"WORK_COMPLETE",json.dumps(prior,sort_keys=True,separators=(",",":")),prior["emitted_at_utc"]))
  out=self.call()
  self.assertEqual("FAIL_CLOSED",out["status"])
  self.assertEqual("WORK_ALREADY_COMPLETED_UNDER_DIFFERENT_RETURN",out["reason"])
  with self.s.connect() as c:
   self.assertEqual(1,c.execute("SELECT COUNT(*) FROM events WHERE event_type='WORK_COMPLETE'").fetchone()[0])
   self.assertEqual(0,c.execute("SELECT COUNT(*) FROM events WHERE event_type='EVIDENCE_PUBLISHED'").fetchone()[0])

if __name__=="__main__": unittest.main()
