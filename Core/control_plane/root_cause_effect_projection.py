from __future__ import annotations
import hashlib,json
from collections import deque
from typing import Any,Mapping,Sequence
SCHEMA="PB_ROOT_CAUSE_EFFECT_PROJECTION_V1"
CONFIDENCE={"PROVEN","STRONGLY_SUPPORTED_HYPOTHESIS","CORRELATION","UNKNOWN"}
def _stable(v:Any)->str:
 raw=json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False)
 return "PB_ROOT_CAUSE_EFFECT_PROJECTION:"+hashlib.sha256(raw.encode()).hexdigest()
def project_root_cause_effect(*,symptom:Mapping[str,Any],causal_edges:Sequence[Mapping[str,Any]],dependency_edges:Sequence[Mapping[str,Any]]=(),remediations:Sequence[Mapping[str,Any]]=())->dict[str,Any]:
 sid=symptom.get("object_id")
 if not isinstance(sid,str) or not sid:return _fail("SYMPTOM_ID_MISSING")
 nodes={sid}; incoming={}; outgoing={}
 normalized=[]
 for e in causal_edges:
  a=e.get("cause"); b=e.get("effect"); c=e.get("confidence")
  if not isinstance(a,str) or not a or not isinstance(b,str) or not b:return _fail("CAUSAL_EDGE_ID_INVALID")
  if c not in CONFIDENCE:return _fail("CAUSAL_CONFIDENCE_INVALID",edge=dict(e))
  if a==b:return _fail("CAUSAL_SELF_LOOP",edge=dict(e))
  row={"cause":a,"effect":b,"confidence":c,"evidence_refs":sorted(set(e.get("evidence_refs") or []))}
  normalized.append(row); nodes|={a,b}; incoming.setdefault(b,[]).append(row); outgoing.setdefault(a,[]).append(row)
 # Proven causal edges must be acyclic; hypotheses/correlations never silently become proof.
 indeg={n:0 for n in nodes}
 for e in normalized:
  if e["confidence"]=="PROVEN":indeg[e["effect"]]+=1
 q=deque(sorted(n for n,d in indeg.items() if d==0)); seen=0
 while q:
  n=q.popleft(); seen+=1
  for e in outgoing.get(n,[]):
   if e["confidence"]!="PROVEN":continue
   indeg[e["effect"]]-=1
   if indeg[e["effect"]]==0:q.append(e["effect"])
 if seen!=len(nodes):return _fail("PROVEN_CAUSAL_CYCLE")
 ancestors=set(); frontier=[sid]
 while frontier:
  cur=frontier.pop()
  for e in incoming.get(cur,[]):
   if e["confidence"]!="PROVEN":continue
   if e["cause"] not in ancestors:ancestors.add(e["cause"]); frontier.append(e["cause"])
 roots=sorted(n for n in ancestors if not any(e["confidence"]=="PROVEN" for e in incoming.get(n,[])))
 hypotheses=sorted({e["cause"] for e in normalized if e["effect"]==sid and e["confidence"]=="STRONGLY_SUPPORTED_HYPOTHESIS"})
 correlations=sorted({e["cause"] for e in normalized if e["effect"]==sid and e["confidence"]=="CORRELATION"})
 dep_out={}
 for e in dependency_edges:
  a=e.get("upstream"); b=e.get("downstream")
  if not isinstance(a,str) or not a or not isinstance(b,str) or not b:return _fail("DEPENDENCY_EDGE_INVALID")
  dep_out.setdefault(a,[]).append({"downstream":b,"relation":e.get("relation") or "DEPENDENCY","evidence_refs":sorted(set(e.get("evidence_refs") or []))})
 affected=set(); dq=deque([sid,*roots])
 while dq:
  n=dq.popleft()
  for e in dep_out.get(n,[]):
   if e["downstream"] not in affected:affected.add(e["downstream"]); dq.append(e["downstream"])
 rem=[]
 for r in remediations:
  targets=sorted(set(r.get("targets") or []))
  unlocks=sorted(set(r.get("unlocks") or []))
  rem.append({"remediation_id":r.get("remediation_id"),"targets":targets,"unlocks":unlocks,"verification_refs":sorted(set(r.get("verification_refs") or [])),"authority_required":bool(r.get("authority_required",True))})
 basis={"symptom":dict(symptom),"causal_edges":sorted(normalized,key=lambda x:(x["cause"],x["effect"],x["confidence"])),"root_causes":roots,"strong_hypotheses":hypotheses,"correlations":correlations,"affected_objects":sorted(affected),"remediations":sorted(rem,key=lambda x:str(x["remediation_id"]))}
 return {"schema":SCHEMA,"status":"PASS","projection_ref":_stable(basis),**basis,"causal_claim_policy":{"PROVEN":"requires evidence-backed directed causal edge","STRONGLY_SUPPORTED_HYPOTHESIS":"candidate cause; not promoted to fact","CORRELATION":"association only","UNKNOWN":"insufficient causal evidence"},"authority_granted":False,"authority_effect":"NONE","control_plane_effect":"ANALYSIS_ONLY","mutation_performed":False}
def _fail(reason:str,**extra:Any)->dict[str,Any]:
 return {"schema":SCHEMA,"status":"FAIL_CLOSED","reason":reason,**extra,"authority_granted":False,"authority_effect":"NONE","control_plane_effect":"ANALYSIS_ONLY","mutation_performed":False}
