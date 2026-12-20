"""Probe exact current SourceStateBundle -> focus-memory compiler using R047 offer.

Read-only. Replace offer source ref only in ephemeral test view; do not treat
that replacement as an authorized data-plane provenance binding.
"""
import hashlib,json,sys,time
from copy import deepcopy
from pathlib import Path
P=Path(r"C:\Users\iamhu\OpenClaw\project-brain-control-plane")
sys.path.insert(0,str(P))
from src.retrieval.worker_focus_memory import compile_current_source_worker_focus_memory
from src.store.sqlite_store import ProjectBrainStore
W=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
E=W/"PB_R047_OWNER_LOCAL_LIVE_READY_WORK_CHECK_IN_R001"
R=Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json")
B=Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\PB_LOCAL_HIVE_CATALOG_BINDING.json")
load=lambda p:json.loads(Path(p).read_text(encoding="utf-8-sig"))
m=load(R);b=load(B);bundle=load(Path(b["currentness_observation_path"]))
checkin=load(E/"owner-local-claimless-check-in.json")
result=load(E/"native-check-in-result.json")
offer=result["portfolio_dispatch"]["offer"]
adapt=deepcopy(offer)
adapt["source_state_ref"]=bundle["source_state_ref"]
store=ProjectBrainStore(m["brain_store"]["path"])
view=compile_current_source_worker_focus_memory(
 store,dispatch_offer=adapt,worker_check_in=checkin,
 source_state_bundle=bundle,expected_canonical_main_ref=m["canonical_main_ref"],
 query="current strategic review frontier work graph and source provenance",
 anchor_object_ids=[offer["work_id"]],max_items=12,max_chars=10000,
 max_expanded_items=4
)
print(json.dumps({
 "status":view.get("status"),
 "reason":view.get("reason"),
 "source_composite_ref":offer.get("source_state_ref"),
 "source_bundle_ref":bundle.get("source_state_ref"),
 "view_ref":view.get("focus_view_ref"),
 "counts":view.get("counts"),
 "included_ids":[i.get("object_id") for i in view.get("items") or []],
 "scope_decision":view.get("retrieval_scope_decision"),
 "authority_created":view.get("retrieval_scope_created_by_compiler"),
 "store_mutation":view.get("source_mutation_performed"),
},sort_keys=True))
