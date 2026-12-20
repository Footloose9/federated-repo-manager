"""Independent post-publication stdio client test for the installed Root MCP v0.3.0.

Runs the exact cached published server, not a source-tree import or mock.
Only creates a disposable owner-local M054PortalMCP candidate and canary file.
Does not modify Root/PB Store, plugin installation, active Codex workers, or Hive.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

HOME=Path(r"C:\Users\iamhu")
ROOT=HOME/"Documents"/"ChatGPT"/"Root Brain"/"work"
CACHE=HOME/".codex"/"plugins"/"cache"/"workspace-shared-with-me"/"blueprint-genesis-root-connector"/"0.3.0"
ENTRY=CACHE/"server"/"root_mcp_stdio.py"
OUTPUT=ROOT/"ROOT_MCP_V030_POSTPUBLICATION_STDIO_R001"
MANIFEST=HOME/"OpenClaw"/"project-brain-runtime"/"fresh-genesis-v1"/"PB_RUNTIME_EPOCH_CURRENT.json"
HIVE=HOME/"OpenClaw"/"project-brain-local-services"/"hive"/"state"/"PB_LOCAL_HIVE_HEARTBEAT_CURRENT.json"
ADOPT=ROOT/"ROOT_PROJECT_CHECKPOINT_MCP_NATIVE_OWNER_LOCAL_DEV_V030_UPDATE_ADOPTION_R001_20261030.json"
CANARY1="Root MCP 0.3.0 published fresh stdio client native candidate R001\n"
CANARY2="Root MCP 0.3.0 second revision compare and swap R001\n"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def expect(value, reason):
    if not value:
        raise AssertionError(reason)


expect(not OUTPUT.exists(), "PRIOR_RECEIPT_EXISTS_NO_OVERWRITE")
expect(read(CACHE/"plugin.json").get("version")=="0.3.0", "PLUGIN_CACHE_NOT_0_3_0")
expect(sha(ADOPT)=="4CA5D6CCB7299454DE0537500BEC0063123BDEDC76636BF1A08BBB097367C375","CURRENT_ADOPTION_HASH_CHANGED")
expect(ENTRY.is_file(), "PUBLISHED_PLUGIN_STDIO_SERVER_MISSING")
start_manifest=sha(MANIFEST)
manifest=read(MANIFEST)
store=Path(manifest["brain_store"]["path"])
start_store=sha(store)
expect(start_store==manifest["brain_store"]["sha256"].upper(),"PRE_EFFECT_STORE_HASH_MISMATCH")
hive=read(HIVE)
expect(hive["plan_status"]=="PASS" and hive["provider_calls_performed"] is False,"HIVE_NOT_HEALTHY")
env=dict(os.environ)
env["PYTHONDONTWRITEBYTECODE"]="1"
# The exact mcp.json adapter loads the verified server directly in stdio.
process=subprocess.Popen(
    [r"C:\Python312\python.exe", "-B", "-u", str(ENTRY)],
    cwd=str(CACHE),
    env=env,
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    text=True, encoding="utf-8", bufsize=1,
)
history=[]
next_id=1


def rpc(method,params):
    global next_id
    rid=next_id
    next_id+=1
    packet={"jsonrpc":"2.0","id":rid,"method":method,"params":params}
    process.stdin.write(json.dumps(packet,separators=(",",":"))+"\n")
    process.stdin.flush()
    line=process.stdout.readline()
    if not line:
        raise AssertionError("PUBLISHED_MCP_SESSION_EOF:"+method)
    resp=json.loads(line)
    expect(resp.get("id")==rid,"MCP_SESSION_ID_MISMATCH")
    expect("result" in resp,"MCP_ERROR_RESPONSE:"+str(resp.get("error")))
    history.append({"id":rid,"method":method,"tool":params.get("name") if isinstance(params,dict) else None})
    return resp["result"]


def tool(name,args=None,successful=True):
    r=rpc("tools/call",{"name":name,"arguments":args or {}})
    if successful:
        expect(r.get("isError") is not True,"MCP_TOOL_UNEXPECTED_FAIL:"+name+":"+str(r.get("content")))
        return r["structuredContent"]
    expect(r.get("isError") is True,"MCP_TOOL_FAIL_CLOSED_NOT_ENFORCED:"+name)
    return r


try:
    init=rpc("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"root-postrelease-ownerlocal-smoke","version":"1"}})
    expect("result" not in init,"NESTED_MCP_RESPONSE_WRONG")
    listing=rpc("tools/list",{})
    names=[x["name"] for x in listing["tools"]]
    required=[
        "root_bounded_status","root_existing_event_readiness",
        "root_observation_continuity","root_transport_profile",
        "root_dev_broker_status","root_dev_workspace_create",
        "root_dev_file_write","root_dev_file_verify",
    ]
    expect(sorted(names)==sorted(required),"PUBLISHED_CACHE_NOT_EIGHT_TOOLS")
    status=tool("root_dev_broker_status")
    expect(status["status"]=="QUALIFIED_OWNER_LOCAL_CANDIDATE_WORKSPACE_ONLY","M055_BROKER_NOT_QUALIFIED")
    profile=tool("root_transport_profile")
    expect(profile["root_native_protected_write_authority"] is False, "UNEXPECTED_ROOT_AUTH_PROMOTION")
    expect(profile["remote_mcp_caller_identity_cryptographic"] is False,"UNEXPECTED_REMOTE_AUTH_CLAIM")
    expect(profile["desktop_commander_replacement_for_remote_device_control"] is False,"UNEXPECTED_VENDOR_PARITY_CLAIM")
    root_status=tool("root_bounded_status")
    expect(root_status["status"]=="LOCAL_GENESIS_RECORDED_BOUNDED","M001_BOUNDED_STATUS_CHANGED")
    expect(root_status["control_plane_effect"]=="READ_ONLY","M001_ROOT_EFFECT_CHANGED")
    created=tool("root_dev_workspace_create")
    expect(created["status"]=="PASS","M055_CREATE_WORKSPACE_FAILED")
    candidate=created["candidate_id"]
    expect(candidate.startswith("M054PortalMCP") and len(candidate)==29,"CANDIDATE_NAME_WRONG")
    initial=tool("root_dev_file_write",{
        "candidate_id":candidate,"filename":"published-mcp-canary.txt",
        "text":CANARY1,"expected_sha256":"ABSENT",
    })
    expect(initial["status"]=="PASS" and initial["cold_readback"]=="PASS","M055_FIRST_WRITE_FAILED")
    digest1=hashlib.sha256(CANARY1.encode()).hexdigest()
    expect(initial["sha256"]==digest1,"M055_FIRST_WRITE_SHA_DIFF")
    check1=tool("root_dev_file_verify",{
        "candidate_id":candidate,"filename":"published-mcp-canary.txt","expected_sha256":digest1,
    })
    expect(check1["status"]=="PASS" and check1["content_disclosed"] is False,"M055_VERIFY_FAILED")
    updated=tool("root_dev_file_write",{
        "candidate_id":candidate,"filename":"published-mcp-canary.txt",
        "text":CANARY2,"expected_sha256":digest1,
    })
    digest2=hashlib.sha256(CANARY2.encode()).hexdigest()
    expect(updated["status"]=="PASS" and updated["sha256"]==digest2,"M055_CAS_WRITE_FAILED")
    check2=tool("root_dev_file_verify",{
        "candidate_id":candidate,"filename":"published-mcp-canary.txt","expected_sha256":digest2,
    })
    expect(check2["status"]=="PASS" and check2["sha256"]==digest2,"M055_FINAL_COLD_READ_FAILED")
    stale=tool("root_dev_file_write",{
        "candidate_id":candidate,"filename":"published-mcp-canary.txt",
        "text":"REPLAY_SHOULD_NOT_WIN","expected_sha256":digest1,
    },successful=False)
    escape=tool("root_dev_file_write",{
        "candidate_id":candidate,"filename":"../root.json",
        "text":"NEVER_WRITE","expected_sha256":"ABSENT",
    },successful=False)
    forbidden=tool("root_write_store",{},successful=False)
    protected_after=sha(store)
    expect(protected_after==start_store and sha(MANIFEST)==start_manifest,"PROTECTED_PB_STATE_CHANGED")
finally:
    process.stdin.close()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.terminate()
        process.wait(timeout=5)
    # Client owns this one-shot server. No new persistent process remains.

expect(process.returncode==0,"MCP_PEER_PROCESS_NOT_CLEAN")
OUTPUT.mkdir()
final_path=Path(os.environ["LOCALAPPDATA"])/"RootBrainPortal"/"OwnerDevM053"/"workspace"/candidate/"published-mcp-canary.txt"
expect(final_path.is_file() and sha(final_path)==digest2.upper(),"PHYSICAL_OWNER_LOCAL_COLD_READ_MISMATCH")
receipt={
 "schema":"BG_ROOT_MCP_V030_PUBLISHED_LOCAL_STDIO_OWNER_CLIENT_R001",
 "status":"PASS_FRESH_PUBLISHED_CACHE_STDIO_EIGHT_TOOLS_NATIVE_CREATE_REVISE_VERIFY",
 "observed_at_utc":datetime.now(timezone.utc).isoformat(),
 "plugin":"blueprint-genesis-root-connector",
 "published_version":"0.3.0",
 "known_adoption_release_id":"pluginrel_6ae41c5c43308191ab6a435f96041f1e",
 "verified_adoption_sha256":sha(ADOPT),
 "server_path":str(ENTRY),
 "server_sha256":sha(ENTRY),
 "broker_adapter_sha256":sha(CACHE/"server"/"owner_local_dev_m055.py"),
 "local_mcp_protocol_version":"2025-06-18",
 "fresh_tools_list":names,
 "fresh_stdio_root_status":root_status["status"],
 "m055_broker_status":status["status"],
 "created_candidate_id":candidate,
 "first_write_sha256":digest1.upper(),
 "final_write_sha256":digest2.upper(),
 "physical_cold_sha256":sha(final_path),
 "stale_compare_and_swap_refused":stale.get("isError") is True,
 "path_traversal_refused":escape.get("isError") is True,
 "root_protected_write_tool_refused":forbidden.get("isError") is True,
 "m055_creator_replay_security":"NATIVE_BROKER",
 "mcp_calls":history,
 "owner_local_candidate_only":True,
 "windows_owner_local_execution_qualified":True,
 "remote_chatgpt_caller_cryptographic_identity":"NOT_QUALIFIED",
 "chatgpt_current_session_root_methods":4,
 "protected_root_effect":"NONE",
 "pb_store_before_sha256":start_store,
 "pb_store_after_sha256":protected_after,
 "pb_store_unchanged":True,
 "pb_hive_cycle_at_start":hive["cycle_sequence"],
 "pb_hive_provider_calls_at_start":False,
 "desktop_commander_retired":False,
 "new_service_persisted":False,
}
path=OUTPUT/"post-publication-local-stdio-receipt.json"
path.write_bytes((json.dumps(receipt,sort_keys=True,indent=2)+"\n").encode("utf-8"))
expect(read(path)==receipt,"COLD_RECEIPT_MISMATCH")
print(json.dumps({
 "status":receipt["status"],
 "checkpoint":str(path),
 "checkpoint_sha256":sha(path),
 "candidate_id":candidate,
 "published_cache_server_sha256":sha(ENTRY),
 "local_native_tool_count":len(names),
 "chat_session_root_tool_count":receipt["chatgpt_current_session_root_methods"],
 "protected_store_unchanged":True,
},sort_keys=True))
