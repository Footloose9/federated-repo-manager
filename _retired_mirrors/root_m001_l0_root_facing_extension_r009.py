"""Original M001 R009: opt-in local L0 on the EXISTING Root-facing ingress.

Only an extra capability on RootFacingConsumer; no replacement core,
Registrar, queue, Executor, Librarian, scheduler or privileged Root MCP tool.
All 32 incumbent JSON-RPC methods are handled by the unchanged parent.
The selected committed R004 module owns the actual L0 state and lifecycle.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping

# Required for isolated python -I -B script --state ... invocation.
HERE=Path(__file__).resolve().parent
if sys.flags.isolated and str(HERE) not in sys.path:
    sys.path.insert(0,str(HERE))
import root_facing_consumer_adapter as original

BASE=HERE/"root_facing_consumer_adapter.py"
BASE_SHA="B9DFC3266BAA50658572AA1FDB33A381401FC5BF7D9966EA1445FEC3ED8CCDF5"
L0=HERE/"root_m001_l0_subprocess_librarian_r004.py"
L0_SHA="DC2E8101997261312BA9AE5C651C36676C27FA21079E0B8E3DF50568C45DD913"
METHOD="root_local_l0_skeleton_cycle"
EXACT_SCOPE="ROOT_M001_SELECTED_OWNER_LOCAL_L0_R004"
L0_SCHEMA="BG_ROOT_M001_L0_SELECTED_SOURCE_LIFECYCLE_R004_V1"
OUT_SCHEMA="BG_ORIGINAL_ROOT_M001_R009_EXISTING_INGRESS_L0_V1"

def require(ok:bool, reason:str)->None:
    if not ok:
        raise original.ConsumerRefused("R009_"+reason)
def sha(raw:bytes)->str:
    return hashlib.sha256(raw).hexdigest().upper()
def pinned(path:Path,digest:str)->bytes:
    require(path.is_file() and not path.is_symlink() and
            not getattr(path,"is_junction",lambda:False)() and
            path.stat().st_nlink==1,"SOURCE_NOT_EXACT_FLAT_"+path.name)
    before=path.stat()
    raw=path.read_bytes()
    after=path.stat()
    require(before.st_size==after.st_size==len(raw) and
            before.st_mtime_ns==after.st_mtime_ns and sha(raw)==digest,
            "SOURCE_SHA_DRIFT_"+path.name)
    return raw
def selected_source()->None:
    require(sys.flags.isolated and sys.dont_write_bytecode,
            "ISOLATED_SOURCE_PROCESS_REQUIRED")
    base=pinned(BASE,BASE_SHA)
    adapter=pinned(L0,L0_SHA)
    # Both exact sources must be current Git-committed bytes.
    for filename,expected in (("root_facing_consumer_adapter.py",base),
                              ("root_m001_l0_subprocess_librarian_r004.py",adapter)):
        p=subprocess.run(["git","-C",str(HERE.parent),"show","HEAD:src/"+filename],
             capture_output=True,stdin=subprocess.DEVNULL,timeout=25)
        require(p.returncode==0 and p.stdout==expected,
                "CURRENT_SELECTED_GIT_SOURCE_UNQUALIFIED_"+filename)
    require(pinned(BASE,BASE_SHA)==base and pinned(L0,L0_SHA)==adapter,
            "SOURCE_TORN_DURING_ADMISSION")

class RootFacingExistingL0R009(original.RootFacingConsumer):
    """Exact additive dispatch; never bypasses base consumer session/mission."""

    def handle(self, request:Mapping[str,Any])->dict[str,Any]|None:
        if request.get("method")=="initialize":
            selected_source()
            result=super().handle(request)
            require(result.get("root_native_acceptance") is False and
                    result.get("selected_live_runtime") is False and
                    METHOD not in result["methods"],
                    "BASE_ROOT_SESSION_METHODS_NOT_UNCHANGED")
            result["methods"]=[*result["methods"],METHOD]
            result["opt_in_existing_l0_ingress"]=True
            return result
        if request.get("method")!=METHOD:
            return super().handle(request)
        require(isinstance(request,Mapping),"METHOD_REQUEST_NOT_OBJECT")
        params=request.get("params") or {}
        require(isinstance(params,Mapping),"METHOD_PARAMS_NOT_OBJECT")
        self._auth(params)
        original.mission_admission()
        selected_source()
        op=params.get("operation")
        require(type(op) is str and op in
                ("inspect","verify","enqueue","run_next","reconcile"),
                "OPERATION_NOT_ALLOWLISTED")
        write=op in ("enqueue","run_next","reconcile")
        fields={"session_token","operation"}
        if write:
            fields.add("effect_scope")
            require(params.get("effect_scope")==EXACT_SCOPE,
                    "EXACT_OWNER_LOCAL_EFFECT_SCOPE_REQUIRED")
        if op=="enqueue":
            fields.update(("intent","relative_path","content"))
            require(all(type(params.get(k)) is str
                        for k in ("intent","relative_path","content")),
                    "ENQUEUE_STRING_FIELDS_REQUIRED")
            dest=Path(params["relative_path"])
            require(not dest.is_absolute() and ".." not in dest.parts
                    and 0<len(params["relative_path"])<240
                    and 0<len(params["content"].encode("utf-8"))<=512,
                    "EXISTING_R006_CONTENT_AND_DESTINATION_BOUNDS")
        require(set(params)==fields,
                "SESSION_OPERATION_FIELD_SET_INVALID")
        q={"schema":L0_SCHEMA,"operation":op}
        if op=="enqueue":
            q.update((k,params[k]) for k in ("intent","relative_path","content"))
        p=subprocess.run([sys.executable,"-I","-B",str(L0)],
                         input=json.dumps(q,sort_keys=True).encode("utf-8"),
                         capture_output=True,timeout=130)
        require(p.returncode==0 and not p.stderr
                and 0<len(p.stdout)<=4_194_304,
                "ORIGINAL_SELECTED_R004_LIFECYCLE_REFUSED")
        result=json.loads(p.stdout)
        require(type(result) is dict and
                result.get("root_native_accepted") is False and
                result.get("authority_effect")=="NONE" and
                str(result.get("status","")).startswith("PASS_R004_"),
                "ORIGINAL_SELECTED_L0_RESULT_UNQUALIFIED")
        selected_source()
        return {
            "schema":OUT_SCHEMA,
            "status":"PASS_R009_EXISTING_ROOT_FACING_L0_"+op.upper(),
            "consumer_id":original.CONSUMER_ID,
            "source_root_facing_SHA256":BASE_SHA,
            "source_root_l0_SHA256":L0_SHA,
            "existing_root_m001_l0_effect":result,
            "root_native_acceptance":False,
            "authority_effect":"NONE",
            "selected_R043_MCP_tool_catalog_changed":False,
            "native_root_tool_registered":False,
            "new_scheduler_or_control_plane":False
        }

def main()->int:
    # Only process-local substitution into existing JSON-RPC envelope.
    original.RootFacingConsumer=RootFacingExistingL0R009
    return original.main()

if __name__=="__main__":
    raise SystemExit(main())
