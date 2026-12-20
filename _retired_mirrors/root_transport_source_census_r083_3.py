"""R083 C01 read-only Root transport source census, strictly non-authoritative.

Verifies source bytes for independently observed legacy transport releases.
The host launches root_mcp_stdio.py by relative name: Windows process-name
matching MUST NEVER be represented as verified script-path/cwd binding.
No credentials, CLI arguments, private keys, Root or PB Store access.
"""
from __future__ import annotations
import hashlib,json,subprocess,os,re
from pathlib import Path
from typing import Any

import root_transport_process_argument_r089 as host

SCHEMA="BG_ROOT_R083_C01_LOCAL_TRANSPORT_SOURCE_PROVENANCE_V1"
RELEASES=Path(r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases")
SCRIPT="server/root_mcp_stdio.py"
EXPECTED={
 "root-mcp-v030-c2a4a4f76ca74e52":"D350595A0EDAB3109BED06B3D39BEEF0F9BF394686C4EEDBAE05D8847B6B8AE1",
 "root-mcp-v030-proto1125-r001":"96795439E0F8563240718BAC055A7D9BA7EE2DE1430F6DC607E598A67597C74C",
 "root-mcp-v030-tunnelmeta-r002":"18BBC2A11069D0E6DDAAE280997008DBBD690176B9F6D40EF05E376805FCBF16",
 "root-mcp-v032-r012-nospacestage":"E641A350A9BB93C0E886043A75B7CE3E71A1AEADD25F09E24366506AB7745BFA",
 "root-mcp-v032-r015-meta-compat":"959E92E4D4A2BFDF655970BB74D5E7E2F4836A119B47FC0E3C667E674438480F",
 "root-mcp-v034-r027-pb-local-integration":"383F970F6D888518C0178DA216126262C321467D0FBC12C9AB2BF55C1AA57365",
 "root-mcp-v035-r005-context-candidate":"E085345E0CA08C8506AD5D55E700F929749F1F6AB356A5F73C15380336B428CC",
 "root-mcp-v035-r006-ingress-repair":"E7B015BB062BD6D6DE6AD3D8D3B378FBB71DA5F11B78E222D8688F93A81B880B",
 "root-mcp-v035-r043-discovery-compat":"C27635E36C97473E315F42F971F46C8B1C192C470FBCC4610D563CAD082B7387",
 "root-mcp-v037-r027-async-pb-owner-local-candidate":"D186CAB043A692BABC02E42BF1F8AE426266C0ED11F19E9E652F289AA313AAE0",
 "root-mcp-v039-r051-r033-ownerlocal-stage-20261108-k9n2":"B4E8F1DDBC7AA76AAE8D47229908F31315842CBAD33F4E21BB438DAFFFEF91D2",
 "root-mcp-v040-r120-preauth-failclosed-20261108":"285BE640B809ED231987BD40CF2FE450879F8DCEDC479AD43992CBDFFA9F0D22",
 "root-mcp-v040-r121-causal-preauth-stage-20261108-e4t7":"3CDA11FD876717E126ED3E96CD8713508CB168551C5319E4B62FC8DAF5BD592F",
 "root-mcp-v041-r018-49b2286-35tool":"D417F5E5513E055C2E7FE5626B89420503013F997BF092BA43886079A0FBDB3F",
 "root-mcp-v041-r018-routebound-808f1b-35tool":"D417F5E5513E055C2E7FE5626B89420503013F997BF092BA43886079A0FBDB3F",
}
QUARANTINED_RELEASES={
 "root-mcp-v041-r018-routebound-808f1b-35tool":{
  "manifest_sha256":"883DCFE3AEF84CC5A1CE546E554DBCC1B325C679E69514B152053CDEF9AF5F03",
  "embedded_manifest_sha256":"EDC9C32D1E6868902E8E7B837C53CA1835F77E540D9E62CB63B86F7C8EF162B5",
  "server_sha256":"D417F5E5513E055C2E7FE5626B89420503013F997BF092BA43886079A0FBDB3F",
  "reason":"RELEASE_MANIFEST_NOT_PINNED_BY_IMMUTABLE_ENTRYPOINT",
 }
}
READ_ADAPTER=RELEASES/"root-mcp-v032-r015-meta-compat/server/root_mcp_file_read.py"
READ_ADAPTER_SHA="B61C449FFECC21E47E595E797B814E65FC3B71D941B9496657DB21FA782E8977"
HOST_ARGUMENT_SOURCE=Path(__file__).resolve().parent/"root_transport_process_argument_r089.py"
HOST_ARGUMENT_SHA="A4A774DFFC8EF5B529E9DF50C2A526F98F20BB0A8BB7AC93674716EE65AC779B"
BASE_SERVER="root-mcp-v030-tunnelmeta-r002"
REPORTED_R043="root-mcp-v035-r043-discovery-compat"
EXPECTED_BASELINE_SHA="AF157A042BB2A8FD827FC3D97C0716D2C30F59AB8BB777EB507AC74C17A5A8A9"

class ProvenanceRefused(RuntimeError):
    pass

def _need(v:bool,code:str)->None:
    if not v:raise ProvenanceRefused(code)

def _digest(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

def _checked_source(path:Path,digest:str)->dict[str,Any]:
    _need(path.is_file() and not path.is_symlink() and path.stat().st_size<300000,
          "R083_C01_SOURCE_MISSING_SYMLINK_OR_OVERSIZE")
    current=_digest(path)
    _need(current==digest,"R083_C01_SOURCE_SHA256_CHANGED")
    return {"source_sha256":current,"size_bytes":path.stat().st_size}

def _unreviewed_release_observations(names:list[str])->list[dict[str,Any]]:
    """Untrusted extra files may be observed, NEVER admitted as trusted."""
    out=[]
    for name in names:
        _need(re.fullmatch(r"root-mcp-[A-Za-z0-9._-]{1,100}",name) is not None,
              "R083_UNREVIEWED_RELEASE_NAME_INVALID")
        root=RELEASES/name
        source=root/SCRIPT
        _need(root.is_dir() and not root.is_symlink()
              and not getattr(root,"is_junction",lambda:False)()
              and source.parent.is_dir() and not source.parent.is_symlink()
              and source.is_file() and not source.is_symlink()
              and not getattr(source,"is_junction",lambda:False)()
              and source.stat().st_size<=300000
              and source.stat().st_nlink==1,
              "R083_UNREVIEWED_SOURCE_NOT_REGULAR")
        before=source.stat()
        raw=source.read_bytes()
        after=source.stat()
        _need(len(raw)==before.st_size==after.st_size
              and before.st_mtime_ns==after.st_mtime_ns,
              "R083_UNREVIEWED_SOURCE_TORN_OBSERVATION")
        out.append({
            "release":name,
            "status":"HOLD_UNREVIEWED_RELEASE_SOURCE_NOT_ADMITTED",
            "source_class":"UNREVIEWED_QUARANTINED_SOURCE_NOT_SELECTED",
            "observed_untrusted_sha256":hashlib.sha256(raw).hexdigest().upper(),
            "source_sha256_admitted":False,
            "manifest_present_unverified":(root/"release-manifest.json").is_file(),
            "host_selected":False,
            "native_root_accepted":False,
            "authority_effect":"NONE"})
    return out


def _windows_named_processes() ->list[dict[str,Any]]:
    # Windows WMI is an untrusted *observation*, never a native caller identity.
    # Neither raw CommandLine nor environment/arguments are returned.
    ps=r"""
$ErrorActionPreference='Stop'
$all=@(Get-CimInstance Win32_Process -ErrorAction Stop)
$byId=@{};foreach($one in $all){$byId[[int]$one.ProcessId]=$one}
$p=@(foreach($one in $all){
 if($one.Name -notin @('python.exe','pythonw.exe') -or $null -eq $one.CommandLine){continue}
 $cmd=[string]$one.CommandLine
 if($cmd.IndexOf('root_mcp_stdio.py',[StringComparison]::OrdinalIgnoreCase) -lt 0 -and
    $cmd.IndexOf('r041b_r016_39tool_readonly_successor.py',[StringComparison]::OrdinalIgnoreCase) -lt 0){continue}
 $parent=$byId[[int]$one.ParentProcessId]
 if(-not $parent){throw 'R083_MATCHING_PROCESS_PARENT_UNAVAILABLE'}
 if($parent.Name -ine 'tunnel-client.exe'){continue}
 [pscustomobject]@{pid=[int]$one.ProcessId;process_name=[string]$one.Name;
  start_utc=$one.CreationDate.ToUniversalTime().ToString('o');
  parent_pid=[int]$parent.ProcessId;parent_image=[string]$parent.Name;
  parent_start_utc=$parent.CreationDate.ToUniversalTime().ToString('o')}
})
$p=@($p|Sort-Object pid)
@{processes=$p;count=$p.Count} |ConvertTo-Json -Compress -Depth 4
"""
    try:
        result=subprocess.run(
            ["powershell.exe","-NoProfile","-NonInteractive","-WindowStyle","Hidden","-Command",ps],
            capture_output=True,text=True,encoding="utf-8",timeout=12,check=True,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        _need(len(result.stdout)<12000,"R083_C01_WINDOWS_PROCESS_OUTPUT_OVERSIZE")
        raw=json.loads(result.stdout)
    except (OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired,
            json.JSONDecodeError,UnicodeError) as exc:
        raise ProvenanceRefused("R083_C01_WINDOWS_PROCESS_OBSERVATION_UNAVAILABLE") from exc
    _need(isinstance(raw,dict) and isinstance(raw.get("processes"),list)
          and raw.get("count")==len(raw["processes"]) and len(raw["processes"])<=32,
          "R083_C01_WINDOWS_PROCESS_RESPONSE_INVALID")
    for p in raw["processes"]:
        _need(isinstance(p,dict) and isinstance(p.get("pid"),int)
              and p["pid"]>0 and p.get("process_name") in ("python.exe","pythonw.exe")
              and isinstance(p.get("start_utc"),str) and len(p["start_utc"])<=45
              and type(p.get("parent_pid")) is int and p["parent_pid"]>0
              and p.get("parent_image")=="tunnel-client.exe"
              and isinstance(p.get("parent_start_utc"),str) and len(p["parent_start_utc"])<=45,
              "R083_C01_WINDOWS_PROCESS_ITEM_INVALID")
    return raw["processes"]


def _quarantined_release_observation()->list[dict[str,Any]]:
    out=[]
    for release,known in sorted(QUARANTINED_RELEASES.items()):
        _need(release in EXPECTED and EXPECTED[release]==known["server_sha256"],
              "R083_QUARANTINE_RELEASE_ALLOWLIST_DRIFT")
        root=RELEASES/release
        manifest=root/"release-manifest.json"
        entry=root/SCRIPT
        _need(root.is_dir() and not root.is_symlink()
              and manifest.is_file() and not manifest.is_symlink()
              and entry.is_file() and not entry.is_symlink()
              and manifest.stat().st_size<200000 and entry.stat().st_size<200000,
              "R083_QUARANTINE_PATH_OR_SIZE_UNQUALIFIED")
        _need(_digest(manifest)==known["manifest_sha256"]
              and _digest(entry)==known["server_sha256"],
              "R083_QUARANTINE_MANIFEST_OR_ENTRYPOINT_SHA_DRIFT")
        try:doc=json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError,ValueError,UnicodeError) as exc:
            raise ProvenanceRefused("R083_QUARANTINE_MANIFEST_PARSE_REFUSED") from exc
        _need(doc.get("status")=="STAGED_ROUTE_BOUND_NO_SELECTION"
              and doc.get("installed_selected") is False
              and doc.get("host_accepted") is False
              and doc.get("native_authority_accepted") is False
              and doc.get("entrypoint_sha256")==known["server_sha256"]
              and doc.get("expected_tools")==35,
              "R083_QUARANTINE_AUTHORITY_OR_RELEASE_STATUS_CHANGED")
        source=entry.read_bytes()
        marker=("MANIFEST_SHA256="+chr(34)+known["embedded_manifest_sha256"]+chr(34)).encode()
        _need(marker in source and
              known["manifest_sha256"]!=known["embedded_manifest_sha256"],
              "R083_QUARANTINE_SERVER_MANIFEST_PIN_STATE_CHANGED")
        _need(not (root/"candidate_state").exists(),
              "R083_QUARANTINE_CANDIDATE_STATE_CHANGED")
        out.append({"release":release,
                    "status":"HOLD_SOURCE_ADMISSION_REFUSED",
                    "reason":known["reason"],
                    "observed_server_sha256":known["server_sha256"],
                    "observed_manifest_sha256":known["manifest_sha256"],
                    "server_embedded_manifest_sha256":known["embedded_manifest_sha256"],
                    "host_selected":False,
                    "native_root_accepted":False,
                    "authority_effect":"NONE"})
    return out

def read_provenance()->dict[str,Any]:
    _need(RELEASES.is_dir() and not RELEASES.is_symlink(),
          "R083_C01_RELEASE_ROOT_MISSING")
    # Trust ONLY the immutable 15 known pins; extra releases remain held.
    baseline=hashlib.sha256(json.dumps(
        EXPECTED,sort_keys=True,separators=(",",":")).encode()).hexdigest().upper()
    _need(baseline==EXPECTED_BASELINE_SHA,
          "R083_C01_TRUSTED_15_BASELINE_CHANGED")
    found=sorted(path.parent.parent.name for path in RELEASES.glob("*/server/root_mcp_stdio.py"))
    _need(len(found)==len(set(found))
          and set(EXPECTED).issubset(set(found)),
          "R083_C01_MISSING_OR_DUPLICATE_PINNED_RELEASE")
    unknown=sorted(set(found)-set(EXPECTED))
    _need(len(unknown)<=25,"R083_C01_UNREVIEWED_RELEASE_CENSUS_OVER_CAP")
    unreviewed=_unreviewed_release_observations(unknown)
    quarantine=_quarantined_release_observation()
    quarantine.extend(unreviewed)
    entries=[]
    for release,sha in sorted(EXPECTED.items()):
        path=RELEASES/release/SCRIPT
        result=_checked_source(path,sha)
        entries.append({"release":release,
                        "source_class":(
                            "STAGED_ROUTE_PACKAGE_QUARANTINED_NOT_ADMITTED"
                            if release in QUARANTINED_RELEASES else
                            "STAGED_NOT_LIVE_SELECTED_CANDIDATE"
                            if release in ("root-mcp-v039-r051-r033-ownerlocal-stage-20261108-k9n2",
                                           "root-mcp-v040-r120-preauth-failclosed-20261108",
                                           "root-mcp-v040-r121-causal-preauth-stage-20261108-e4t7",
                                           "root-mcp-v041-r018-49b2286-35tool")
                            else "HISTORICAL_LOCAL_RELEASE_CANDIDATE"
                        ),
                        **result})
    adapter=_checked_source(READ_ADAPTER,READ_ADAPTER_SHA)
    current_named=_windows_named_processes()
    _checked_source(HOST_ARGUMENT_SOURCE,HOST_ARGUMENT_SHA)
    try:
        host_argument=host.read_host_observations(current_named,RELEASES,EXPECTED)
    except host.HostArgumentRefused as exc:
        raise ProvenanceRefused("R089_C01_HOST_SCRIPT_ARGUMENT_REFUSED") from exc
    _need(host_argument.get("root_native_accepted") is False
          and host_argument.get("cryptographic_execution_source_binding") == "NOT_ESTABLISHED",
          "R089_C01_FALSE_HOST_AUTHORITY_CLAIM")
    # Host WMI exposes an absolute script argument with forward slashes. Its
    # current on-disk file hash is real evidence, but neither immutable
    # in-memory executed bytes nor authenticated launch ancestry is established.
    return {"schema":SCHEMA,
      "status":"PASS_PINNED_RELEASE_SOURCE_CENSUS_AMBIGUOUS_PROCESS_BINDING",
      "release_server_candidates":entries,
      "distinct_server_candidate_hashes":len(set(EXPECTED.values())),
      "pin_declared_base_server_sha256":EXPECTED[BASE_SERVER],
      "pin_declared_file_read_adapter_sha256":adapter["source_sha256"],
      "reported_r043_server_candidate_sha256":EXPECTED[REPORTED_R043],
      "observed_python_processes_named_root_mcp_stdio":current_named,
      "process_census_scope":"TUNNEL_CLIENT_CHILDREN_LEGACY_OR_EXACT_CURRENT_SUCCESSOR",
      "host_observed_absolute_script_argument":host_argument,
      "host_argument_observer_source_sha256":HOST_ARGUMENT_SHA,
      "observed_path_pinned_current_release":host_argument.get("host_source_path_verified") is True,
      "historical_executed_python_code_attested":False,
      "process_script_argument_path_qualified":False,
      "script_running_directory_qualified":False,
      "local_process_to_source_binding":"NOT_ESTABLISHED",
      "quarantined_release_count":len(quarantine),
      "known_quarantined_release_count":len(QUARANTINED_RELEASES),
      "unreviewed_release_count":len(unreviewed),
      "unreviewed_releases":unreviewed,
      "unreviewed_release_trust_adopted":False,
      "quarantined_releases":quarantine,
      "release_packages_all_admitted":False,
      "release_quarantine_class":"STAGED_ROUTEBOUND_SOURCE_ADMISSION_REFUSED",
      "release_source_bytes_verified":True,
      "connected_mcp_version_read_live_by_this_method":False,
      "native_issuer_custody_verified":False,
      "independent_witness_high_water_verified":False,
      "root_mission_owner":"ORIGINAL_ROOT_M001",
      "PB":"TYPED_SUBORDINATE_CONSTITUENT",
      "Root_auth":"NONE",
      "root_native_accepted":False,
      "execution_or_lease_granted":False,
      "authority_effect":"NONE",
      "next_evidence":"REVIEW_AUTHENTICATED_STDIO_LAUNCH_CWD_OR_DIRECT_RUNNING_MODULE_CODE_IDENTITY"}
