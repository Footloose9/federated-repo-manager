"""Brain Code-first routing over the existing local capability inventory.

R001 records what is installed.  This successor adds the owner-directed
selection rule: Brain Code is the default coding surface, and Codex is only a
fallback when a caller supplies a concrete capability gap and a corresponding
Brain Code implementation target.  R196 adds one fixed, receipt-bound Brain
Code execution join; it never accepts an arbitrary command or path.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from datetime import datetime, timezone
from typing import Any, Mapping

from root_local_execution_capability_inventory_r001 import (
    BRAIN_CODE_ID,
    CODEX_ID,
    CapabilityInventoryRefused,
    discover,
)


SCHEMA = "BG_ROOT_LOCAL_EXECUTION_CAPABILITY_ROUTING_R002_V1"
INVENTORY_SOURCE = Path(__file__).with_name("root_local_execution_capability_inventory_r001.py")
INVENTORY_SOURCE_SHA256 = "61F51D7F262AB77374F60B046AC990A7E06541035FD835D05B98AD7C8AD2024A"
DEFAULT_CAPABILITY_ID = BRAIN_CODE_ID
BRAIN_COMMANDER_ID = "BRAIN_COMMANDER_ROOT_DEVICE_SURFACE"
DESKTOP_COMMANDER_ID = "DESKTOP_COMMANDER_EXTERNAL_FALLBACK_SURFACE"
DESKTOP_PARITY_REFERENCE = Path(
    r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\MRS5_ROOT_MCP_FILE_READ_R003_POST_RELEASE_20261031_V2\skills\root-operations\references\desktop-commander-parity.md"
)
DESKTOP_PARITY_REFERENCE_SHA256 = "10D418B14ECFA4EDDBC78F6FDBB44B3591425CECC7EB2D935552FD4848200C71"
BRAIN_CODE_LAUNCHER = Path(r"C:\Users\iamhu\.local\bin\brain-code.cmd")
BRAIN_CODE_LAUNCHER_SHA256 = "6962B613570E9E9A1710AC33623E7D82D38B8A5001AC6D48787B06DF4FE1CBFD"
BRAIN_CODE_ENTRYPOINT = Path(
    r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_HOME_R024_BRAIN_CODE_COMPLETE_TRANSITIVE_CLI_20261115_P6D8\R058_SELECTED_SOURCE_CLI_ENTRYPOINT.py"
)
BRAIN_CODE_ENTRYPOINT_SHA256 = "13CC89EEB424326C934121906FB8BA24195D2507532AF23C7231E1A80C60B7CD"
BRAIN_CODE_OPERATIONS = {
    "source_selftest": ("source", "selftest"),
    "worker_status": ("worker", "status"),
    "qa_status": ("qa", "status"),
    "worktree_status": ("worktree", "status"),
}
EXECUTION_RECEIPT_SCHEMA = "BG_ROOT_BRAIN_CODE_EXECUTION_RECEIPT_R001_V1"
SPARTAN_TERMINAL_SOURCE = Path('C:\\Users\\iamhu\\Documents\\ChatGPT\\Root Brain\\work\\ROOT_M001_FABRICA_R035_R026_ACTUAL_SPARTAN_RECEIPT_BINDING_20261126_Q8M4\\r035_spartan_native_first_route.py')
SPARTAN_TERMINAL_SOURCE_SHA256 = "4DD6958950F2B80F0A65FA27135E0BFC4680C62F61F643FB18CF7D7BEE9121B3"
SPARTAN_TERMINAL_ID = "BRAIN_TERMINAL_INSTALLED_GUI_ADAPTER"


class CapabilityRoutingRefused(RuntimeError):
    """A selection would violate Brain Code-first routing or scope."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise CapabilityRoutingRefused(reason)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _execution_id(value: Any) -> str:
    _require(
        isinstance(value, str)
        and re.fullmatch(r"ROOT_BRAIN_CODE:[A-Z0-9][A-Z0-9_.-]{2,80}", value)
        is not None,
        "BRAIN_CODE_EXECUTION_ID_INVALID",
    )
    return value


def _receipt_path(state_dir: Path, execution_id: str) -> Path:
    _require(state_dir.is_dir() and not state_dir.is_symlink(),
             "BRAIN_CODE_EXECUTION_STATE_DIR_INVALID")
    receipt_dir = state_dir / "brain-code-execution-receipts"
    if receipt_dir.exists():
        _require(receipt_dir.is_dir() and not receipt_dir.is_symlink(),
                 "BRAIN_CODE_EXECUTION_RECEIPT_DIR_INVALID")
    else:
        receipt_dir.mkdir()
    return receipt_dir / (execution_id.replace(":", "_") + ".json")


def _verify_brain_code_source() -> None:
    _require(BRAIN_CODE_LAUNCHER.is_file() and not BRAIN_CODE_LAUNCHER.is_symlink(),
             "BRAIN_CODE_LAUNCHER_MISSING_OR_REPARSE")
    _require(_sha256(BRAIN_CODE_LAUNCHER) == BRAIN_CODE_LAUNCHER_SHA256,
             "BRAIN_CODE_LAUNCHER_DRIFT")
    _require(BRAIN_CODE_ENTRYPOINT.is_file() and not BRAIN_CODE_ENTRYPOINT.is_symlink(),
             "BRAIN_CODE_ENTRYPOINT_MISSING_OR_REPARSE")
    _require(_sha256(BRAIN_CODE_ENTRYPOINT) == BRAIN_CODE_ENTRYPOINT_SHA256,
             "BRAIN_CODE_ENTRYPOINT_DRIFT")


def _write_receipt_once(path: Path, receipt: Mapping[str, Any]) -> str:
    body = dict(receipt)
    digest = hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest().upper()
    sealed = {**body, "receipt_sha256": digest}
    raw = (_canonical(sealed) + "\n").encode("utf-8")
    if path.exists():
        _require(not path.is_symlink() and path.read_bytes() == raw,
                 "BRAIN_CODE_EXECUTION_RECEIPT_CONFLICT")
        return digest
    with path.open("xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    return digest


def _capability_map(inventory: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    capabilities = inventory.get("capabilities")
    _require(isinstance(capabilities, list), "EXECUTION_CAPABILITIES_INVALID")
    result: dict[str, Mapping[str, Any]] = {}
    for item in capabilities:
        _require(isinstance(item, Mapping), "EXECUTION_CAPABILITY_INVALID")
        capability_id = item.get("capability_id")
        _require(isinstance(capability_id, str) and capability_id, "EXECUTION_CAPABILITY_ID_INVALID")
        _require(capability_id not in result, "EXECUTION_CAPABILITY_DUPLICATE")
        result[capability_id] = item
    return result


def _fallback_contract() -> dict[str, Any]:
    return {
        "automatic": False,
        "reason_required": True,
        "required_fields": [
            "requested_operation",
            "capability_gap",
            "brain_code_gap",
            "implementation_work_item",
        ],
        "reverse_engineer_into": BRAIN_CODE_ID,
        "fallback_does_not_promote_authority": True,
    }


def _device_routing() -> dict[str, Any]:
    """Describe the local L0 slice without pretending full parity exists."""
    parity_ref = {
        "path": str(DESKTOP_PARITY_REFERENCE),
        "sha256": DESKTOP_PARITY_REFERENCE_SHA256,
        "accepted_parity": "0/29",
    }
    return {
        "default_capability_id": BRAIN_COMMANDER_ID,
        "selected_capability_id": BRAIN_COMMANDER_ID,
        "selection_status": "BRAIN_COMMANDER_L0_CANDIDATE_AVAILABLE",
        "brain_commander_is_default": True,
        "brain_commander": {
            "capability_id": BRAIN_COMMANDER_ID,
            "availability": "OWNER_LOCAL_L0_READ_ONLY_CANDIDATE",
            "operations": ["root_device_inventory", "root_device_transport_actor"],
            "dispatchable": False,
            "authority_effect": "NONE",
            "accepted_parity": "0/29",
        },
        "desktop_commander_is_fallback_only": True,
        "desktop_commander": {
            "capability_id": DESKTOP_COMMANDER_ID,
            "availability": "EXTERNAL_CONNECTOR_FALLBACK",
            "dispatchable": False,
            "authority_effect": "NONE",
            "parity_reference": parity_ref,
        },
        "gap": {
            "gap_id": "BRAIN_COMMANDER_DEVICE_PARITY",
            "status": "OPEN",
            "required_equivalence": "29/29 independently accepted positive, negative, Windows and recovery operation outcomes",
            "reverse_engineer_from": DESKTOP_COMMANDER_ID,
            "implementation_target": BRAIN_COMMANDER_ID,
            "fallback_reason_required": True,
        },
        "dispatchable": False,
        "authority_effect": "NONE",
        "native_root_accepted": False,
    }



def _spartan_route_bytes():
    p=SPARTAN_TERMINAL_SOURCE
    try:
        a=p.lstat()
        _require(p.is_file() and not p.is_symlink() and not p.is_junction() and a.st_nlink==1 and not getattr(a,"st_file_attributes",0)&0x400,"SPARTAN_ROUTE_SOURCE_IDENTITY")
        b=p.read_bytes();z=p.lstat()
        _require((a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns)==(z.st_dev,z.st_ino,z.st_size,z.st_mtime_ns),"SPARTAN_ROUTE_SOURCE_MOVED")
    except OSError as exc:
        raise CapabilityRoutingRefused("SPARTAN_ROUTE_SOURCE_UNAVAILABLE") from exc
    _require(hashlib.sha256(b).hexdigest().upper()==SPARTAN_TERMINAL_SOURCE_SHA256,"SPARTAN_ROUTE_SOURCE_DRIFT")
    return b

def _spartan_terminal_routing():
    try:
        _spartan_route_bytes()
        status="EXACT_ROUTE_SOURCE_PRESENT_OBSERVATION_REQUIRED"
        hold=None
    except CapabilityRoutingRefused as exc:
        status="HOLD_EXACT_ROUTE_SOURCE"
        hold=str(exc)
    return {"domain":"terminal","capability_id":SPARTAN_TERMINAL_ID,
            "operation":"spartan_terminal_status","consumer_method":"root_local_execution_capability_read",
            "source_sha256":SPARTAN_TERMINAL_SOURCE_SHA256,"source_status":status,"hold":hold,
            "selected_runtime_available_not_proven_by_discovery":True,"read_only":True,
            "selection_is_not_dispatch":True,"dispatchable":False,"authority_effect":"NONE",
            "native_root_accepted":False,"external_fallback_allowed":False}

def read_spartan_terminal_status():
    # Only the existing fixed local status route, with its own full-path
    # source and receipt guards. No caller-controlled script/argument/env.
    import importlib.util,sys
    b=_spartan_route_bytes()
    spec=importlib.util.spec_from_file_location("_root_exact_spartan_r035",SPARTAN_TERMINAL_SOURCE)
    m=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=m
    try:
        exec(compile(b,str(SPARTAN_TERMINAL_SOURCE),"exec"),m.__dict__)
        result=m.route(m.request("spartan.terminal_status"),m.actual_source())
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as exc:
        raise CapabilityRoutingRefused("SPARTAN_FIXED_ROUTE_REFUSED:"+type(exc).__name__+":"+str(exc)[:150]) from exc
    finally:
        sys.modules.pop(spec.name,None)
    _require(_spartan_route_bytes()==b,"SPARTAN_ROUTE_POSTIMAGE")
    _require(result["goal"]=="spartan.terminal_status" and result["root_native_accepted"] is False
             and result["work_lease_issued"] is False and result["installed_or_dispatched"] is False
             and result["model_calls"]==0 and result["selected_original_source_changed"] is False,
             "SPARTAN_ROUTE_EFFECT_SCOPE")
    if result["status"]=="PASS_NATIVE_FIRST_READ_ONLY":
        o=result["current_terminal_observation"]
        _require(result["selected_existing_capability"]==SPARTAN_TERMINAL_ID
            and o["status"]=="PASS_REAL_SELECTED_TERMINAL_ONE_SHOT"
            and o["operation"]=="status" and o["actual_same_call_selected_read"] is True
            and o["evidence_mode"]=="FRESH_IN_PROCESS_READ_NOT_CACHED_ASSERTION"
            and o["receipt_validation_only"] is False and o["persisted_terminal_receipt"] is False
            and o["model_calls"]==0 and o["protected_effects"]==0 and o["native_root_accepted"] is False
            and o["independent_full_path_source_pins"]==m._R026_FULL_PATH_PINS,
            "SPARTAN_TERMINAL_OBSERVATION_UNQUALIFIED")
    else:
        _require(result["status"]=="HOLD_CURRENT_TERMINAL_OBSERVATION" and result["selected_path"]=="NO_OPERATION","SPARTAN_UNEXPECTED_ROUTE_STATUS")
    body={"schema":"BG_ROOT_R002_SPARTAN_FIXED_TERMINAL_OBSERVATION_V1",
          "status":result["status"],"source_sha256":SPARTAN_TERMINAL_SOURCE_SHA256,
          "route_decision":result,"actual_read":result["status"]=="PASS_NATIVE_FIRST_READ_ONLY",
          "dispatchable":False,"authority_effect":"NONE","native_root_accepted":False,
          "external_fallback_invoked":False}
    return dict(body,observation_sha256=hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest().upper())


def discover_routing() -> dict[str, Any]:
    """Return the current inventory plus Brain Code-first routing policy."""
    _require(INVENTORY_SOURCE.is_file() and not INVENTORY_SOURCE.is_symlink(),
             "EXECUTION_INVENTORY_SOURCE_MISSING")
    _require(_sha256(INVENTORY_SOURCE) == INVENTORY_SOURCE_SHA256,
             "EXECUTION_INVENTORY_SOURCE_DRIFT")
    try:
        inventory = discover()
    except CapabilityInventoryRefused as exc:
        raise CapabilityRoutingRefused(str(exc)) from exc
    capabilities = _capability_map(inventory)
    brain_detected = bool(capabilities.get(BRAIN_CODE_ID, {}).get("detected"))
    codex_detected = bool(capabilities.get(CODEX_ID, {}).get("detected"))
    routing = {
        "default_capability_id": DEFAULT_CAPABILITY_ID,
        "selected_capability_id": DEFAULT_CAPABILITY_ID if brain_detected else None,
        "selection_status": "DEFAULT_BRAIN_CODE_SELECTED" if brain_detected else "DEFAULT_UNAVAILABLE",
        "brain_code_is_default": True,
        "codex_is_fallback_only": True,
        "fallback_contract": _fallback_contract(),
        "execution_contract": {
            "selected_consumer_method": "root_local_execution_capability_execute",
            "cold_readback_method": "root_local_execution_capability_readback",
            "allowlisted_operations": sorted(BRAIN_CODE_OPERATIONS),
            "arbitrary_command_execution": False,
            "receipt_schema": EXECUTION_RECEIPT_SCHEMA,
        },
        "detected": {
            BRAIN_CODE_ID: brain_detected,
            CODEX_ID: codex_detected,
        },
        "dispatchable": False,
        "authority_effect": "NONE",
        "native_root_accepted": False,
    }
    return {
        **inventory,
        "schema": SCHEMA,
        "routing": routing,
        "device_routing": _device_routing(),
        "terminal_routing": _spartan_terminal_routing(),
        "inventory_source_sha256": INVENTORY_SOURCE_SHA256,
        "status": "PASS_OWNER_LOCAL_BRAIN_CODE_FIRST_ROUTING",
    }


def _required_fallback_reason(value: Any) -> dict[str, str]:
    _require(isinstance(value, Mapping), "FALLBACK_REASON_REQUIRED")
    required = (
        "requested_operation", "capability_gap", "brain_code_gap",
        "implementation_work_item",
    )
    _require(set(value) == set(required), "FALLBACK_REASON_FIELDS_INVALID")
    result: dict[str, str] = {}
    for key in required:
        item = value.get(key)
        _require(isinstance(item, str) and item.strip(),
                 "FALLBACK_REASON_VALUE_INVALID:" + key)
        result[key] = item.strip()
    return result


def select_capability(
    routing: Mapping[str, Any],
    *, domain: str = "coding", requested_capability: str | None = None,
    fallback_reason: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Select a local surface without launching or granting it authority."""
    if domain=="terminal":
        _require(requested_capability in (None,SPARTAN_TERMINAL_ID) and fallback_reason is None,
                 "SPARTAN_TERMINAL_SELECTION_SCOPE")
        current=_spartan_terminal_routing()
        _require(routing.get("terminal_routing")==current and current["source_status"]=="EXACT_ROUTE_SOURCE_PRESENT_OBSERVATION_REQUIRED",
                 "SPARTAN_TERMINAL_ROUTE_UNQUALIFIED")
        return {"schema":SCHEMA,"status":"SPARTAN_NATIVE_TERMINAL_READ_ROUTE_SELECTED",
                "domain":domain,"selected_capability_id":SPARTAN_TERMINAL_ID,
                "default_capability_id":SPARTAN_TERMINAL_ID,"read_only":True,
                "read_operation":current["operation"],"consumer_method":current["consumer_method"],
                "route_source_sha256":SPARTAN_TERMINAL_SOURCE_SHA256,
                "actual_read_performed":False,"dispatchable":False,"authority_effect":"NONE",
                "native_root_accepted":False}
    if domain == "root_device":
        selected = requested_capability or BRAIN_COMMANDER_ID
        _require(selected in {BRAIN_COMMANDER_ID, DESKTOP_COMMANDER_ID},
                 "ROOT_DEVICE_CAPABILITY_NOT_SELECTABLE")
        if selected == BRAIN_COMMANDER_ID:
            return {
                "schema": SCHEMA,
                "status": "BRAIN_COMMANDER_L0_CANDIDATE_SELECTED",
                "domain": domain,
                "selected_capability_id": BRAIN_COMMANDER_ID,
                "default_capability_id": BRAIN_COMMANDER_ID,
                "candidate_operations": [
                    "root_device_inventory", "root_device_transport_actor",
                ],
                "parity_acceptance": "0/29",
                "dispatchable": False,
                "authority_effect": "NONE",
                "native_root_accepted": False,
            }
        reason = _required_fallback_reason(fallback_reason)
        return {
            "schema": SCHEMA,
            "status": "EXPLICIT_DESKTOP_COMMANDER_FALLBACK_SELECTED",
            "domain": domain,
            "selected_capability_id": DESKTOP_COMMANDER_ID,
            "default_capability_id": BRAIN_COMMANDER_ID,
            "fallback_reason": reason,
            "brain_commander_implementation_target": reason["implementation_work_item"],
            "dispatchable": False,
            "authority_effect": "NONE",
            "native_root_accepted": False,
        }
    _require(domain == "coding", "EXECUTION_CAPABILITY_DOMAIN_INVALID")
    capabilities = _capability_map(routing)
    selected = requested_capability or DEFAULT_CAPABILITY_ID
    _require(selected in {BRAIN_CODE_ID, CODEX_ID}, "EXECUTION_CAPABILITY_NOT_SELECTABLE")
    _require(bool(capabilities.get(selected, {}).get("detected")),
             "EXECUTION_CAPABILITY_NOT_DETECTED:" + selected)
    if selected == CODEX_ID:
        reason = _required_fallback_reason(fallback_reason)
        return {
            "schema": SCHEMA,
            "status": "EXPLICIT_CODEX_FALLBACK_SELECTED",
            "selected_capability_id": CODEX_ID,
            "default_capability_id": DEFAULT_CAPABILITY_ID,
            "fallback_reason": reason,
            "brain_code_implementation_target": reason["implementation_work_item"],
            "dispatchable": False,
            "authority_effect": "NONE",
            "native_root_accepted": False,
        }
    _require(fallback_reason is None, "BRAIN_CODE_DEFAULT_CANNOT_CARRY_FALLBACK_REASON")
    return {
        "schema": SCHEMA,
        "status": "DEFAULT_BRAIN_CODE_SELECTED",
        "selected_capability_id": BRAIN_CODE_ID,
        "default_capability_id": DEFAULT_CAPABILITY_ID,
        "fallback_reason": None,
        "brain_code_implementation_target": None,
        "dispatchable": False,
        "authority_effect": "NONE",
        "native_root_accepted": False,
    }


def execute_brain_code(
    state_dir: Path, *, execution_id: str, operation: str,
) -> dict[str, Any]:
    """Run one fixed Brain Code read/verification operation through Root custody.

    This is an owner-local candidate execution join, not arbitrary command
    execution, a scheduler, a worker grant, or Root-native authority.
    """
    execution_id = _execution_id(execution_id)
    _require(operation in BRAIN_CODE_OPERATIONS,
             "BRAIN_CODE_OPERATION_NOT_ALLOWLISTED")
    routing = discover_routing()
    selection = select_capability(routing)
    _require(selection["selected_capability_id"] == BRAIN_CODE_ID,
             "BRAIN_CODE_DEFAULT_NOT_AVAILABLE")
    path = _receipt_path(state_dir, execution_id)
    request_digest = hashlib.sha256(_canonical({
        "execution_id": execution_id,
        "operation": operation,
        "selected_capability_id": BRAIN_CODE_ID,
    }).encode("utf-8")).hexdigest().upper()
    if path.exists():
        existing = read_brain_code_receipt(state_dir, execution_id)
        _require(existing["receipt"].get("request_sha256") == request_digest,
                 "BRAIN_CODE_EXECUTION_REPLAY_CONFLICT")
        return {
            "status": "OWNER_LOCAL_BRAIN_CODE_EXECUTION_IDEMPOTENT",
            "execution": existing["receipt"],
            "receipt_path": str(path.resolve()),
            "receipt_sha256": existing["receipt_sha256"],
            "receipt_sha256_kind": "PHYSICAL_FILE",
            "receipt_body_sha256": existing["receipt_body_sha256"],
            "receipt_file_sha256": existing["receipt_file_sha256"],
            "idempotent": True,
            "authority_effect": "NONE",
            "native_root_accepted": False,
        }
    _verify_brain_code_source()
    argv = BRAIN_CODE_OPERATIONS[operation]
    environment = {
        key: value for key, value in os.environ.items()
        if not (
            key.upper().endswith(("_API_KEY", "_SECRET", "_TOKEN", "_PASSWORD"))
            or key.upper().startswith(("OPENAI_", "ANTHROPIC_", "AWS_", "AZURE_"))
            or key.upper() in {"PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"}
        )
    }
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    started = datetime.now(timezone.utc).isoformat()
    stdout = b""
    stderr = b""
    returncode: int | None = None
    status = "BRAIN_CODE_EXECUTION_FAILED"
    try:
        process = subprocess.run(
            [os.environ.get("ComSpec", r"C:\Windows\System32\cmd.exe"),
             "/d", "/c", str(BRAIN_CODE_LAUNCHER), *argv],
            cwd=str(BRAIN_CODE_ENTRYPOINT.parent),
            env=environment,
            capture_output=True,
            timeout=90,
            check=False,
        )
        stdout = process.stdout or b""
        stderr = process.stderr or b""
        returncode = process.returncode
        status = (
            "OWNER_LOCAL_BRAIN_CODE_EXECUTION_COMPLETE"
            if returncode == 0 else "BRAIN_CODE_EXECUTION_NONZERO"
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or b""
        stderr = exc.stderr or b""
        status = "BRAIN_CODE_EXECUTION_TIMEOUT"
    except OSError as exc:
        stderr = (type(exc).__name__ + ":" + str(exc)).encode("utf-8", "replace")
        status = "BRAIN_CODE_EXECUTION_LAUNCH_REFUSED"
    _require(len(stdout) <= 262144 and len(stderr) <= 262144,
             "BRAIN_CODE_EXECUTION_OUTPUT_BUDGET_EXCEEDED")
    receipt = {
        "schema": EXECUTION_RECEIPT_SCHEMA,
        "status": status,
        "execution_id": execution_id,
        "operation": operation,
        "selected_capability_id": BRAIN_CODE_ID,
        "request_sha256": request_digest,
        "observed_utc": started,
        "launcher_path": str(BRAIN_CODE_LAUNCHER),
        "launcher_sha256": BRAIN_CODE_LAUNCHER_SHA256,
        "entrypoint_path": str(BRAIN_CODE_ENTRYPOINT),
        "entrypoint_sha256": BRAIN_CODE_ENTRYPOINT_SHA256,
        "argv": list(argv),
        "returncode": returncode,
        "stdout": stdout.decode("utf-8", "replace"),
        "stderr": stderr.decode("utf-8", "replace"),
        "stdout_sha256": hashlib.sha256(stdout).hexdigest().upper(),
        "stderr_sha256": hashlib.sha256(stderr).hexdigest().upper(),
        "authority_effect": "NONE",
        "native_root_accepted": False,
    }
    digest = _write_receipt_once(path, receipt)
    sealed = read_brain_code_receipt(state_dir, execution_id)
    _require(sealed["receipt_body_sha256"] == digest,
             "BRAIN_CODE_EXECUTION_BODY_READBACK_MISMATCH")
    return {
        "status": status,
        "execution": receipt,
        "receipt_path": str(path.resolve()),
        "receipt_sha256": digest,
        "receipt_sha256_kind": "CANONICAL_BODY",
        "receipt_body_sha256": sealed["receipt_body_sha256"],
        "receipt_file_sha256": sealed["receipt_file_sha256"],
        "idempotent": False,
        "authority_effect": "NONE",
        "native_root_accepted": False,
    }


def read_brain_code_receipt(state_dir: Path, execution_id: str) -> dict[str, Any]:
    """Cold-read and verify one Root-consumer Brain Code execution receipt."""
    execution_id = _execution_id(execution_id)
    path = _receipt_path(state_dir, execution_id)
    _require(path.is_file() and not path.is_symlink(),
             "BRAIN_CODE_EXECUTION_RECEIPT_MISSING")
    raw = path.read_bytes()
    try:
        receipt = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise CapabilityRoutingRefused("BRAIN_CODE_EXECUTION_RECEIPT_INVALID") from exc
    _require(isinstance(receipt, Mapping), "BRAIN_CODE_EXECUTION_RECEIPT_INVALID")
    recorded = receipt.get("receipt_sha256")
    body = {key: value for key, value in receipt.items() if key != "receipt_sha256"}
    expected = hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest().upper()
    _require(recorded == expected and receipt.get("execution_id") == execution_id,
             "BRAIN_CODE_EXECUTION_RECEIPT_DIGEST_INVALID")
    _require(receipt.get("authority_effect") == "NONE"
             and receipt.get("native_root_accepted") is False,
             "BRAIN_CODE_EXECUTION_RECEIPT_AUTHORITY_OVERCLAIM")
    return {
        "status": "COLD_OWNER_LOCAL_BRAIN_CODE_RECEIPT_VERIFIED",
        "execution": receipt,
        "receipt": receipt,
        "receipt_path": str(path.resolve()),
        "receipt_sha256": hashlib.sha256(raw).hexdigest().upper(),
        "receipt_sha256_kind": "PHYSICAL_FILE",
        "receipt_body_sha256": expected,
        "receipt_file_sha256": hashlib.sha256(raw).hexdigest().upper(),
        "cold_readback": True,
        "authority_effect": "NONE",
        "native_root_accepted": False,
    }

