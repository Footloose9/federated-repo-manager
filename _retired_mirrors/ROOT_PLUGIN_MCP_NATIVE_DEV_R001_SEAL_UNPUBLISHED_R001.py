"""Independent prepublication checkpoint; never claim a plugin release update."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import time
import zipfile

W=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
E=W/"ROOT_PLUGIN_MCP_NATIVE_DEV_R001_EVIDENCE"
SRC=W/"ROOT_PLUGIN_MCP_NATIVE_DEV_R001_ISOLATED"
M055=W/"ROOT_M055_AUTHENTICATED_PIPE_FILE_WRITE_R002"
RUNTIME=Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json")
HB=Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\state\PB_LOCAL_HIVE_HEARTBEAT_CURRENT.json")
CHECKPOINT=E/"ROOT_PROJECT_CHECKPOINT_MCP_NATIVE_OWNER_LOCAL_DEV_V030_UNPUBLISHED_R001_20261030.json"
def sha(p):
 for i in range(12):
  try:return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
  except OSError:
   if i==11:raise
   time.sleep(.2)
def load(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
assert not CHECKPOINT.exists()
full=E/"blueprint-genesis-root-connector-v0.3.0.zip"
delta=E/"blueprint-genesis-root-connector-v0.3.0-delta.zip"
small=E/"blueprint-genesis-root-connector-v0.3.0-small.zip"
canary=E/"native-mcp-positive-canary-receipt.json"
package_receipt=E/"candidate-package-checkpoint-v0.3.0.json"
assert sha(full)=="C2A4A4F76CA74E52C5CED5EBCFB9CDCF5CF9B4DBECD6A4509636E5A2C7F5577A"
assert sha(delta)=="1FD2F6193D129D49930688801152BFBC54BB707B0B887586A9197F4D569F36FE"
assert sha(small)=="B5878145643E5F8DD716356F51B10DC9E0870467B8444E25E950EB398E947D99"
assert sha(canary)=="1E1D3E47B0E4EC9302ED69F3E92693A454F6F96F443DF74B6F4D2F2966DA0708"
assert sha(package_receipt)=="0E37FC49394C686C17162792E6461C94CD0700768E8AABC4A271C60630453132"
assert sha(M055/"ROOT_PROJECT_CHECKPOINT_M055_AUTHENTICATED_PIPE_FILE_WRITE_R002_20261030.json")=="6382C582A81CFEA9AAC152F44A5F965DED6F63A5AB02727D1626616B70C06E92"
assert load(SRC/"plugin.json")["version"]=="0.3.0"
assert load(SRC/"plugin.json")["name"]=="blueprint-genesis-root-connector"
with zipfile.ZipFile(full) as z:
 assert len(z.namelist())==16
 assert "server/owner_local_dev_m055.py" in z.namelist()
 assert "server/root_mcp_stdio.py" in z.namelist()
 assert "skills/root-operations/references/owner-local-native-dev.md" in z.namelist()
m=load(RUNTIME)
before=sha(m["brain_store"]["path"])
assert before==m["brain_store"]["sha256"].upper()
hb=load(HB)
assert hb["plan_status"]=="PASS" and hb["capsule_count"]>=1
assert hb["provider_calls_performed"] is False
assert sha(m["brain_store"]["path"])==before
state={
 "schema":"ROOT_PROJECT_CHECKPOINT_MCP_NATIVE_OWNER_LOCAL_DEV_V030_R001",
 "status":"LOCAL_8_TOOL_MCP_DEV_WRITE_VERIFIED_PLUGIN_RELEASE_NOT_PUBLISHED",
 "time_utc":datetime.now(timezone.utc).isoformat(),
 "existing_root_connector_plugin_id":"Plugin_a1ecd398fbd081919e05eb41d44315de",
 "previous_release_version":"0.2.3",
 "previous_release_id":"pluginrel_6ae4139853f08191a34cc34f5b5cff46",
 "new_candidate_version":"0.3.0",
 "new_candidate_plugin_root":str(SRC),
 "full_archive_path":str(full),
 "full_archive_sha256":sha(full),
 "delta_archive_path":str(delta),
 "delta_archive_sha256":sha(delta),
 "minimal_update_archive_path":str(small),
 "minimal_update_archive_sha256":sha(small),
 "source_module_sha256":sha(SRC/"server"/"root_mcp_stdio.py"),
 "broker_adapter_sha256":sha(SRC/"server"/"owner_local_dev_m055.py"),
 "m055_checkpoint_sha256":sha(M055/"ROOT_PROJECT_CHECKPOINT_M055_AUTHENTICATED_PIPE_FILE_WRITE_R002_20261030.json"),
 "real_native_canary_sha256":sha(canary),
 "package_qualification_sha256":sha(package_receipt),
 "local_stdio_tool_count":8,
 "sovereign_root_read_only_tools":4,
 "new_scoped_owner_local_development_tools":[
   "root_dev_broker_status","root_dev_workspace_create",
   "root_dev_file_write","root_dev_file_verify"
 ],
 "unit_tests":"32/32_PASS",
 "real_workspace_create":"PASS",
 "real_revision_checked_two_writes":"PASS",
 "real_cold_hash_readback":"PASS",
 "stale_revision_denied":True,
 "path_escape_denied":True,
 "pb_epoch":m["runtime_epoch_id"],
 "pb_store_sha256":before,
 "pb_store_modified":False,
 "hive_running_cycle_observed":hb["cycle_sequence"],
 "hive_capsule_count":hb["capsule_count"],
 "provider_calls_performed":False,
 "root_authority_effect":"NONE",
 "root_crypto_currentness":"NOT_ESTABLISHED",
 "remote_caller_cryptographic_auth":"NOT_ESTABLISHED",
 "vendor_29_operation_parity":"0/29",
 "plugin_publish_attempt":{
  "status":"BLOCKED_HOST_UPLOADED_ARCHIVE_FILE_REFERENCE_UNAVAILABLE",
  "windows_absolute_path_rejected":"backend expects authenticated file object",
  "container_path_rejected":"UNREGISTERED_FILE_REFERENCE",
  "release_updated":False
 },
 "do_not_claim":"A local working v0.3.0 MCP candidate is NOT a published/connected plugin release.",
 "next_action":"Publish exact v0.3.0 ZIP from an authenticated desktop file-upload surface; verify new release ID, fresh tool registry and cross-client owner-local caller binding before claiming remote support.",
}
CHECKPOINT.write_bytes((json.dumps(state,indent=2,sort_keys=True)+"\n").encode("utf-8"))
assert load(CHECKPOINT)==state
print(json.dumps({
 "status":state["status"],"checkpoint":str(CHECKPOINT),
 "checkpoint_sha256":sha(CHECKPOINT),
 "full_package_sha256":sha(full),
 "local_methods":len(state["new_scoped_owner_local_development_tools"])+4,
 "pb_store_sha256":before,
 "package_publish":False,
},sort_keys=True))
