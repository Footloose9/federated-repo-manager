"""Resource matching projection; never grants authority or custody."""
SCHEMA="PB_RESOURCE_FABRIC_MATCH_V1"
STAGES=("EXISTS","PRESENT","CURRENT","COMPATIBLE","CAPABLE","AUTHORIZED","SCHEDULER_ELIGIBLE","AVAILABLE","CLAIMABLE","OWNED_FOR_EXECUTION")
BLOCK={"PRESENT":"WORKER_BLOCKED","CURRENT":"STALE_RESOURCE","COMPATIBLE":"RESOURCE_INCOMPATIBLE","CAPABLE":"CAPABILITY_BLOCKED","AUTHORIZED":"AUTHORITY_BLOCKED","SCHEDULER_ELIGIBLE":"SCHEDULER_BLOCKED","AVAILABLE":"RESOURCE_UNAVAILABLE","CLAIMABLE":"COLLISION_BLOCKED","OWNED_FOR_EXECUTION":"EXECUTION_OWNERSHIP_REQUIRED"}
def _fail(r,**x):return {"schema":SCHEMA,"status":"FAIL_CLOSED","reason":r,**x,"authority_effect":"NONE","control_plane_effect":"ANALYSIS_ONLY"}
def match_resource(*,work,resource):
 if not isinstance(work,dict) or not isinstance(resource,dict):return _fail("WORK_AND_RESOURCE_REQUIRED")
 wid=work.get("work_id") or work.get("work_quantum");rid=resource.get("asset_id") or resource.get("resource_id")
 if not wid or not rid:return _fail("IDENTITY_REQUIRED")
 req=set(work.get("capability_requirements") or []);caps=set(resource.get("capabilities") or resource.get("supported_capabilities") or [])
 ae=resource.get("authority_evidence")
 authority_allow=(ae.get("schema")=="PB_EXECUTOR_AUTHORITY_EVIDENCE_V1" and ae.get("status")=="PASS" and ae.get("authorized") is True and ae.get("work_id")==wid and ae.get("worker_id")==rid) if isinstance(ae,dict) else resource.get("authority_state")=="ALLOW"
 c={"EXISTS":True,"PRESENT":resource.get("presence_state","PRESENT")=="PRESENT","CURRENT":resource.get("currentness_state","CURRENT")=="CURRENT","COMPATIBLE":resource.get("compatibility_state","COMPATIBLE")=="COMPATIBLE","CAPABLE":req<=caps,"AUTHORIZED":authority_allow,"SCHEDULER_ELIGIBLE":resource.get("scheduler_eligible") is True,"AVAILABLE":resource.get("availability_state")=="AVAILABLE","CLAIMABLE":resource.get("claimable") is True or resource.get("execution_owned") is True,"OWNED_FOR_EXECUTION":resource.get("execution_owned") is True}
 first=next((s for s in STAGES if not c[s]),None)
 return {"schema":SCHEMA,"status":"PASS","work_id":wid,"resource_id":rid,"checks":c,"match_state":"EXECUTABLE" if first is None else "BLOCKED","blocker":None if first is None else BLOCK.get(first,"RESOURCE_MISSING"),"blocked_stage":first,"claim_created":False,"lease_created":False,"scheduler_candidate_created":False,"authority_effect":"NONE","control_plane_effect":"ANALYSIS_ONLY"}
def derive_work_state(*,work,matches,dependency_ready=True,evidence_ready=True,human_gate=False,completed=False,recoverable=False):
 if completed:return "COMPLETED"
 if recoverable:return "RECOVERABLE"
 if human_gate:return "HUMAN_GATED"
 if not dependency_ready:return "DEPENDENCY_BLOCKED"
 if not evidence_ready:return "EVIDENCE_BLOCKED"
 b=[m.get("blocker") for m in matches if isinstance(m,dict) and m.get("blocker")]
 return b[0] if b else ("EXECUTABLE" if matches else "RESOURCE_BLOCKED")
