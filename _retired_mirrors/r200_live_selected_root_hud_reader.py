#!/usr/bin/env python3
"""Root R200 source-closed LIVE read-only selected log -> existing HUD adapter.

No captured snapshot requirement, selected file mutation, PB/Root Store effect,
new MCP method, scheduler, background daemon, actor assertion, or write.
"""
from __future__ import annotations
import hashlib,importlib.util,json,sys
from pathlib import Path
W=Path(__file__).resolve().parent
VIEW=W/"r200_selected_root_hud_log_readonly_overlay.py"
VIEW_SHA="342A7831D9A3ABFE00E5F8153A5071B39F977F888728A87F732BFE0E52DD7362"
class Hold(RuntimeError):pass
def sha(b):return hashlib.sha256(b).hexdigest().upper()
def need(v,s):
 if not v:raise Hold(s)
def load():
 need(VIEW.is_file() and not VIEW.is_symlink() and
      not VIEW.is_junction(),"SELECTED_OVERLAY_SOURCE_MISSING")
 src=VIEW.read_bytes()
 need(sha(src)==VIEW_SHA,"SELECTED_OVERLAY_SOURCE_PIN_CHANGED")
 spec=importlib.util.spec_from_file_location("r200_source_closed_live_overlay",VIEW)
 need(spec and spec.loader,"SELECTED_OVERLAY_IMPORT_UNAVAILABLE")
 mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod
 spec.loader.exec_module(mod)
 return mod
def build():
 v=load()
 m=v.load_selected()
 src_log=v.normal_file(v.LOG,m.MAX_LOG_BYTES)
 src_hud=v.normal_file(v.HUD,150000)
 receipts=v.restricted_receipts(m,src_log,v.RECEIPT_DIR)
 data=v.strict_view(m,src_log,src_hud,receipts)
 need(v.normal_file(v.LOG,m.MAX_LOG_BYTES)==src_log
      and v.normal_file(v.HUD,150000)==src_hud
      and v.restricted_receipts(m,src_log,v.RECEIPT_DIR)==receipts,
      "LIVE_SELECTED_COORDINATION_INPUT_RACED")
 need(sha(v.normal_file(v.STAGEB,20000000))==v.PINS["stageb"],
      "M001_STAGEB_CHANGED")
 need(data["selected_root_coordination_log_view"]["Root_native_accepted"] is False,
      "FALSE_ROOT_NATIVE_ACCEPTANCE")
 return data
def concise(data):
 root=data["selected_root_coordination_log_view"]
 return {
  "schema":"BG_ORIGINAL_ROOT_R200_CONNECTED_LOCAL_READONLY_COORDINATION_HUD_RESULT_V1",
  "status":"PASS_OWNER_LOCAL_HUD_LOG_DUAL_READ_WITH_CAUSAL_EVIDENCE",
  "source_kind":"EXISTING_SELECTED_ROOT_COORDINATION_LOG_AND_HUD",
  "HUD_work_items":data["summary"]["work_item_count"],
  "HUD_unresolved_manual_handoffs":data["summary"]["manual_handoff_required_count"],
  "HUD_original_graph_source_authority":data["brain_view"]["source_authority"],
  "selected_log_sha256":root["selected_root_log_sha256"],
  "base_hud_sha256":root["selected_hud_base_sha256"],
  "total_coordination_events":root["total_selected_log_event_count"],
  "receipt_verified_events":root["receipt_qualified_event_count"],
  "legacy_unqualified_events":root["unqualified_legacy_event_count"],
  "R197_verified_result_visible":root["R197_causal_event_available"],
  "verified_results":[{
       "work_id":x["work_id"],"event_id":x["event_id"],
       "event_type":x["event_type"],
       "checkpoint_ref":x["checkpoint_ref"],
       "causal_receipt_sha256":x["causal_receipt_sha256"],
       "next_steps":x["next_steps"],
       "collision_scope":x["collision_scope"],
       "authority_effect":"NONE"}
       for x in root["receipt_qualified_events"]
       if x["event_type"]=="RESULT_PUBLICATION"],
  "unqualified_events":root["unqualified_legacy_event_stubs"],
  "Root_M001_authority":"NONE",
  "Root_cryptographic_currentness":"NOT_ESTABLISHED",
  "PB_currentness_is_not_Root_currentness":True,
  "all_workers_consume_selected_log":False,
  "native_root_accepted":False,
  "protected_or_selected_file_mutation":False,
  "authority_effect":"NONE"}
def main():
 need(len(sys.argv)==2 and sys.argv[1] in ("--summary","--view"),"MODE")
 full=build()
 result=concise(full) if sys.argv[1]=="--summary" else full
 print(json.dumps(result,sort_keys=True,ensure_ascii=True,allow_nan=False))
if __name__=="__main__":
 try:main()
 except Exception as e:
  print(json.dumps({"status":"R200_LIVE_SELECTED_HUD_READ_HOLD",
  "reason":type(e).__name__+":"+str(e)[:280],
  "authority_effect":"NONE"},sort_keys=True),file=sys.stderr)
  raise SystemExit(2)
