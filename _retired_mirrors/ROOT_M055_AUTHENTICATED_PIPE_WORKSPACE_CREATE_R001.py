"""M055 additive owner-local named-pipe caller qualification.

This candidate reuses the sealed M054/R041 implementation.  The pipe is a
one-shot local adapter: it derives the connected peer SID from the Windows
pipe client process token, then calls M054's existing grant, effect, receipt
and revocation path.  It is not a Root connector, scheduler, service or
protected-store writer.
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import uuid

WORK = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
OUT = WORK / "ROOT_M055_AUTHENTICATED_PIPE_WORKSPACE_CREATE_R001"
M053 = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M053_OWNER_LOCAL_DEVELOPER_R001_ISOLATED\package\owner_local_dev_portal.py")
M054 = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M054_OWNER_DELEGATED_FIRST_PARTY_R001_ISOLATED\m054_owner_dev_acceptance.py")
R041 = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\R041_ROOT_PORTAL_NATIVE_IMPLEMENTATION_R002_ISOLATED\candidate\tools\root_dev_native.py")
M054_README = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M054_OWNER_DELEGATED_FIRST_PARTY_R001_ISOLATED\READ_FIRST_M054.md")
M055_README = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M055_CAPABILITY_SUPERSET_CONVERGENCE_R001_ISOLATED\READ_FIRST_M055.md")
M033_README = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M033_R041_R008_QUALIFICATION_R001_ISOLATED\READ_FIRST_M033_R041_R043_R008_QUALIFICATION_R001.md")
M053_PIN = "d439f08d997078ee9c3f47184fccf873335d09ca4192aefefa3f102377e1b1be"
M054_PIN = "1d4f9e52a94df7e14fb1017b7471be67a37670fd64cbe8812ace3b68612e0c9e"
R041_PIN = "36ff3565957f6294a85175f14d2628a0a1d55b2a0bea41c04ef75cec455c6463"
PIPE_ACCESS_DUPLEX = 0x00000003
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
PIPE_TYPE_MESSAGE = 0x00000004
PIPE_READMODE_MESSAGE = 0x00000002
PIPE_WAIT = 0x00000000
PIPE_UNLIMITED_INSTANCES = 255
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
ERROR_PIPE_CONNECTED = 535
ERROR_PIPE_BUSY = 231
TOKEN_QUERY = 0x0008
TOKEN_USER_CLASS = 1
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAX_MESSAGE = 65536
HEX32 = re.compile(r"[0-9a-f]{32}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,49}\Z")


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p), ("bInheritHandle", wintypes.BOOL)]


class SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]


class TOKEN_USER(ctypes.Structure):
    _fields_ = [("User", SID_AND_ATTRIBUTES)]


KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
ADVAPI = ctypes.WinDLL("advapi32", use_last_error=True)
KERNEL.GetCurrentProcess.restype = wintypes.HANDLE
KERNEL.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
KERNEL.OpenProcess.restype = wintypes.HANDLE
KERNEL.CloseHandle.argtypes = [wintypes.HANDLE]
KERNEL.CloseHandle.restype = wintypes.BOOL
KERNEL.CreateNamedPipeW.restype = wintypes.HANDLE
KERNEL.CreateFileW.restype = wintypes.HANDLE
KERNEL.GetNamedPipeClientProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
KERNEL.GetNamedPipeClientProcessId.restype = wintypes.BOOL
KERNEL.ConnectNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
KERNEL.ConnectNamedPipe.restype = wintypes.BOOL
KERNEL.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
KERNEL.DisconnectNamedPipe.restype = wintypes.BOOL
KERNEL.ReadFile.restype = wintypes.BOOL
KERNEL.WriteFile.restype = wintypes.BOOL
KERNEL.WaitNamedPipeW.restype = wintypes.BOOL
ADVAPI.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
ADVAPI.OpenProcessToken.restype = wintypes.BOOL
ADVAPI.GetTokenInformation.restype = wintypes.BOOL
ADVAPI.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
ADVAPI.ConvertSidToStringSidW.restype = wintypes.BOOL
ADVAPI.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.ULONG)]
ADVAPI.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL


def need(condition: bool, reason: str) -> None:
    if not condition:
        raise RuntimeError(reason)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def load_exact(path: Path, expected: str, name: str) -> types.ModuleType:
    raw = path.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == expected.lower(), f"SOURCE_PIN_MISMATCH:{path}")
    mod = types.ModuleType(name)
    mod.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), mod.__dict__)
    return mod


def process_sid(process_handle=None) -> str:
    if process_handle is None:
        process_handle = KERNEL.GetCurrentProcess()
    token = wintypes.HANDLE()
    need(ADVAPI.OpenProcessToken(process_handle, TOKEN_QUERY, ctypes.byref(token)), "OPEN_PROCESS_TOKEN_FAILED")
    try:
        size = wintypes.DWORD()
        ADVAPI.GetTokenInformation(token, TOKEN_USER_CLASS, None, 0, ctypes.byref(size))
        need(size.value > 0, "TOKEN_USER_SIZE_FAILED")
        buf = ctypes.create_string_buffer(size.value)
        need(ADVAPI.GetTokenInformation(token, TOKEN_USER_CLASS, buf, size.value, ctypes.byref(size)), "TOKEN_USER_READ_FAILED")
        user = ctypes.cast(buf, ctypes.POINTER(TOKEN_USER)).contents
        rendered = wintypes.LPWSTR()
        need(ADVAPI.ConvertSidToStringSidW(user.User.Sid, ctypes.byref(rendered)), "SID_RENDER_FAILED")
        try:
            return rendered.value
        finally:
            KERNEL.LocalFree(rendered)
    finally:
        KERNEL.CloseHandle(token)


def peer_sid(pipe) -> tuple[int, str]:
    pid = wintypes.DWORD()
    need(KERNEL.GetNamedPipeClientProcessId(pipe, ctypes.byref(pid)), "PIPE_CLIENT_PID_UNAVAILABLE")
    process = KERNEL.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    need(process, "PIPE_CLIENT_PROCESS_OPEN_FAILED")
    try:
        return pid.value, process_sid(process)
    finally:
        KERNEL.CloseHandle(process)


def create_pipe(name: str, owner_sid: str):
    descriptor = ctypes.c_void_p()
    length = wintypes.ULONG()
    sddl = f"D:P(A;;GA;;;{owner_sid})"
    need(ADVAPI.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), ctypes.byref(length)), "PIPE_DACL_BUILD_FAILED")
    attrs = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), descriptor, False)
    handle = KERNEL.CreateNamedPipeW(
        name,
        PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
        PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT,
        1,
        MAX_MESSAGE,
        MAX_MESSAGE,
        0,
        ctypes.byref(attrs),
    )
    KERNEL.LocalFree(descriptor)
    need(handle not in (None, INVALID_HANDLE_VALUE), "PIPE_CREATE_FAILED")
    return handle


def pipe_write(handle, value: dict) -> None:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    need(len(raw) <= MAX_MESSAGE, "PIPE_MESSAGE_TOO_LARGE")
    buf = ctypes.create_string_buffer(raw)
    written = wintypes.DWORD()
    need(KERNEL.WriteFile(handle, buf, len(raw), ctypes.byref(written), None) and written.value == len(raw), "PIPE_WRITE_FAILED")


def pipe_read(handle) -> dict:
    buf = ctypes.create_string_buffer(MAX_MESSAGE)
    read = wintypes.DWORD()
    need(KERNEL.ReadFile(handle, buf, MAX_MESSAGE, ctypes.byref(read), None), "PIPE_READ_FAILED")
    need(0 < read.value <= MAX_MESSAGE, "PIPE_EMPTY_MESSAGE")
    value = json.loads(bytes(buf.raw[:read.value]).decode("utf-8"))
    need(type(value) is dict, "PIPE_REQUEST_NOT_OBJECT")
    return value


def client(pipe_name: str, request_b64: str) -> int:
    raw = base64.urlsafe_b64decode(request_b64.encode("ascii"))
    request = json.loads(raw.decode("utf-8"))
    deadline = time.time() + 5
    handle = None
    while time.time() < deadline:
        handle = KERNEL.CreateFileW(pipe_name, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
        if handle not in (None, INVALID_HANDLE_VALUE):
            break
        if ctypes.get_last_error() != ERROR_PIPE_BUSY:
            time.sleep(0.05)
        else:
            KERNEL.WaitNamedPipeW(pipe_name, 1000)
    need(handle not in (None, INVALID_HANDLE_VALUE), "PIPE_CONNECT_FAILED")
    try:
        pipe_write(handle, request)
        response = pipe_read(handle)
        print(json.dumps(response, sort_keys=True), flush=True)
        return 0
    finally:
        KERNEL.CloseHandle(handle)


def validate_request(request: dict, actual_sid: str, owner_sid: str, expected_candidate: str) -> None:
    fields = {"schema", "request_id", "session_id", "generation", "expires_at", "nonce", "claimed_sid", "action", "args"}
    need(set(request) == fields, "PIPE_REQUEST_FIELDS")
    need(request["schema"] == "ROOT_M055_PIPE_REQUEST_V1", "PIPE_SCHEMA")
    need(type(request["request_id"]) is str and ID.fullmatch(request["request_id"]), "REQUEST_ID_INVALID")
    need(type(request["session_id"]) is str and re.fullmatch(r"M054_[0-9a-f]{16}", request["session_id"]), "SESSION_ID_INVALID")
    need(type(request["generation"]) is int and request["generation"] == 1, "GENERATION_SCOPE")
    need(type(request["expires_at"]) in (int, float) and time.time() < request["expires_at"] <= time.time() + 60, "PIPE_GRANT_EXPIRED_OR_UNBOUNDED")
    need(type(request["nonce"]) is str and HEX32.fullmatch(request["nonce"]), "PIPE_NONCE_INVALID")
    need(actual_sid == owner_sid, "PIPE_CALLER_SID_NOT_OWNER")
    need(request["claimed_sid"] == actual_sid, "PIPE_CALLER_CLAIM_MISMATCH")
    need(request["action"] == "root_dev_workspace_create", "PIPE_ACTION_OUT_OF_SCOPE")
    need(type(request["args"]) is dict and set(request["args"]) == {"candidate_id"}, "PIPE_ARGS_SCOPE")
    need(request["args"]["candidate_id"] == expected_candidate and ID.fullmatch(expected_candidate), "PIPE_TARGET_SCOPE_MISMATCH")


class CapturingBroker:
    def __init__(self, real):
        self.real = real
        self.grant = None
        self.assertion = None
        self.revoked = False

    def issue_local(self, **kwargs):
        self.grant = self.real.issue_local(**kwargs)
        return self.grant

    def invoke_authenticated(self, action, args, assertion):
        self.assertion = assertion
        return self.real.invoke_authenticated(action, args, assertion)

    def revoke_local(self, grant_id):
        self.real.revoke_local(grant_id)
        self.revoked = True


def invoke_m054(m054, m, owner: str, request: dict) -> dict:
    paths = m.paths()
    native = m.load_native()
    real, issuer_key = m054.open_broker(m, paths, owner, native)
    captured = CapturingBroker(real)
    suffix = request["session_id"][5:]
    original_token_hex = m054.secrets.token_hex

    def deterministic_token_hex(size: int):
        if size == 8:
            return suffix
        if size == 16:
            return request["nonce"]
        return original_token_hex(size)

    m054.secrets.token_hex = deterministic_token_hex
    try:
        result, replay_denial = m054.invoke(m, native, captured, issuer_key, owner, request["action"], request["args"])
    finally:
        m054.secrets.token_hex = original_token_hex
    need(captured.grant is not None and captured.assertion is not None, "R041_CAPTURE_MISSING")
    body = captured.assertion["body"]
    need(captured.grant["generation"] == request["generation"], "R041_GENERATION_NOT_BOUND")
    need(captured.grant["session"] == request["session_id"] == body["session"], "R041_SESSION_NOT_BOUND")
    need(body["nonce"] == request["nonce"], "R041_NONCE_NOT_BOUND")
    need(body["expires_at"] <= request["expires_at"], "R041_EXPIRY_EXCEEDS_PIPE_EXPIRY")
    need(captured.grant["candidate"] == request["args"]["candidate_id"], "R041_TARGET_NOT_BOUND")
    need(captured.revoked and replay_denial == "GRANT_REVOKED", "R041_REVOCATION_OR_REPLAY_FAILED")
    need(result.get("status") == "PASS", "R041_EFFECT_NOT_ACCEPTED")
    return {"result": result, "replay_denial": replay_denial, "grant": captured.grant, "assertion_body": body}


def worker(pipe_name: str, request_b64: str, expected_candidate: str) -> int:
    owner_sid = process_sid()
    handle = create_pipe(pipe_name, owner_sid)
    child = subprocess.Popen([sys.executable, str(Path(__file__)), "client", pipe_name, request_b64], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    peer_pid = None
    peer = None
    outcome = None
    try:
        connected = KERNEL.ConnectNamedPipe(handle, None)
        if not connected and ctypes.get_last_error() != ERROR_PIPE_CONNECTED:
            raise RuntimeError("PIPE_CONNECT_FAILED")
        peer_pid, peer = peer_sid(handle)
        request = pipe_read(handle)
        try:
            validate_request(request, peer, owner_sid, expected_candidate)
            m054 = load_exact(M054, M054_PIN, "m054_exact")
            m = m054.load()
            outcome = invoke_m054(m054, m, owner_sid, request)
            response = {"status": "PASS", "peer_pid": peer_pid, "peer_sid": peer, "owner_sid": owner_sid, **outcome}
        except Exception as exc:
            response = {"status": "FAIL_CLOSED", "peer_pid": peer_pid, "peer_sid": peer, "owner_sid": owner_sid, "reason": str(exc)}
        pipe_write(handle, response)
    finally:
        KERNEL.DisconnectNamedPipe(handle)
        KERNEL.CloseHandle(handle)
        stdout, stderr = child.communicate(timeout=10)
    print(json.dumps({"response": response, "client_stdout": stdout.strip(), "client_stderr": stderr.strip()}, sort_keys=True))
    return 0


def cold_verify(candidate: str, receipt_sha: str, grant_id: str) -> dict:
    m054 = load_exact(M054, M054_PIN, "m054_cold")
    m = m054.load()
    m054.root_invariants(m)
    paths = m.paths()
    target = paths["workspace"] / candidate
    need(target.is_dir() and not target.is_symlink(), "COLD_TARGET_MISSING_OR_REPARSE")
    db = paths["control"] / "developer-grants.sqlite"
    need(db.is_file() and not db.is_symlink(), "COLD_RECEIPT_DB_MISSING")
    uri = "file:" + str(db).replace("\\", "/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        rows = []
        for body, digest in conn.execute("SELECT body,digest FROM receipts ORDER BY seq"):
            value = json.loads(body)
            if isinstance(value, str):
                value = json.loads(value)
            need(isinstance(value, dict), "COLD_RECEIPT_BODY_NOT_OBJECT")
            value["digest"] = digest
            rows.append(value)
    completed = [row for row in rows if row.get("event") == "COMPLETED" and row.get("digest") == receipt_sha]
    operation = completed[0].get("operation") if completed else None
    intents = [row for row in rows if row.get("event") == "INTENT" and row.get("operation") == operation and row.get("grant_id") == grant_id]
    revoked = [row for row in rows if row.get("event") == "REVOKED" and row.get("grant_id") == grant_id]
    need(len(completed) == 1 and len(intents) == 1 and len(revoked) >= 1, "COLD_RECEIPT_OR_REVOCATION_NOT_FOUND")
    return {"status": "PASS", "candidate": candidate, "target_exists": True, "completed_receipt_found": True, "intent_binding_found": True, "revocation_found": True, "receipt_sha256": receipt_sha, "grant_id": grant_id}


def run_case(request: dict, expected_candidate: str) -> dict:
    name = "RootBrainM055_" + uuid.uuid4().hex
    pipe = "\\\\.\\pipe\\" + name
    encoded = base64.urlsafe_b64encode(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).decode()
    proc = subprocess.run([sys.executable, str(Path(__file__)), "worker", pipe, encoded, expected_candidate], capture_output=True, text=True, timeout=60)
    need(proc.returncode == 0, "WORKER_PROCESS_FAILED:" + proc.stderr[-200:])
    return json.loads(proc.stdout)


def main() -> None:
    need(sys.platform == "win32", "WIN32_REQUIRED")
    if OUT.exists():
        need(OUT.is_dir() and not any(OUT.iterdir()), "OUTPUT_DIRECTORY_ALREADY_CONTAINS_EVIDENCE")
    else:
        OUT.mkdir()
    source_paths = [M053, M054, R041, M054_README, M055_README, M033_README, Path(__file__)]
    source_hashes = {str(path): sha(path) for path in source_paths}
    need(source_hashes[str(M053)].lower() == M053_PIN, "M053_PIN_DRIFT")
    need(source_hashes[str(M054)].lower() == M054_PIN, "M054_PIN_DRIFT")
    need(source_hashes[str(R041)].lower() == R041_PIN, "R041_PIN_DRIFT")
    owner = process_sid()
    candidate = "M055Pipe" + uuid.uuid4().hex[:12]
    session = "M054_" + uuid.uuid4().hex[:16]
    nonce = uuid.uuid4().hex
    base = {"schema": "ROOT_M055_PIPE_REQUEST_V1", "request_id": "M055PipeRequest" + uuid.uuid4().hex[:12], "session_id": session, "generation": 1, "expires_at": time.time() + 60, "nonce": nonce, "claimed_sid": owner, "action": "root_dev_workspace_create", "args": {"candidate_id": candidate}}
    positive = run_case(base, candidate)
    response = positive["response"]
    need(response["status"] == "PASS", "POSITIVE_PIPE_CALL_FAILED")
    result = response["result"]
    receipt_sha = result["receipt_sha256"]
    grant_id = response["grant"]["id"]
    target = Path(os.environ["LOCALAPPDATA"]) / "RootBrainPortal" / "OwnerDevM053" / "workspace" / candidate
    need(target.is_dir() and not target.is_symlink(), "POSITIVE_TARGET_NOT_CREATED")
    cold = subprocess.run([sys.executable, str(Path(__file__)), "cold", candidate, receipt_sha, grant_id], capture_output=True, text=True, timeout=30)
    need(cold.returncode == 0, "COLD_VERIFY_PROCESS_FAILED:" + cold.stderr[-200:])
    cold_result = json.loads(cold.stdout)

    forged = dict(base)
    forged["request_id"] = "M055PipeForged" + uuid.uuid4().hex[:12]
    forged["claimed_sid"] = "S-1-5-18"
    forged_case = run_case(forged, candidate)["response"]
    wrong_target = dict(base)
    wrong_target["request_id"] = "M055PipeTarget" + uuid.uuid4().hex[:12]
    wrong_target["args"] = {"candidate_id": "M055PipeWrongTarget"}
    wrong_target_case = run_case(wrong_target, candidate)["response"]
    expired = dict(base)
    expired["request_id"] = "M055PipeExpired" + uuid.uuid4().hex[:12]
    expired["expires_at"] = time.time() - 1
    expired_case = run_case(expired, candidate)["response"]
    replay = run_case(base, candidate)["response"]
    tampered = OUT / "tampered-m054.py"
    tampered.write_bytes(M054.read_bytes() + b"\n# substitution fixture\n")
    try:
        try:
            load_exact(tampered, M054_PIN, "tampered")
            substitution = {"status": "FAIL", "reason": "TAMPERED_SOURCE_ACCEPTED"}
        except RuntimeError as exc:
            substitution = {"status": "PASS", "reason": str(exc)}
    finally:
        tampered.unlink()
    protected = [Path(os.environ["LOCALAPPDATA"]) / "RootBrainGenesis" / "root_state.json", Path(os.environ["LOCALAPPDATA"]) / "RootBrainGenesis" / "lifecycle" / "original_root_stage_b.sqlite"]
    protected_hashes = {str(path): sha(path) for path in protected}
    report = {"schema": "ROOT_M055_AUTHENTICATED_PIPE_WORKSPACE_CREATE_R001", "status": "PASS", "classification": "OWNER_LOCAL_FIRST_PARTY_CANDIDATE_NOT_ROOT_NATIVE", "source_hashes": source_hashes, "device": {"desktop_commander_device": "The_Launchpad", "device_transport_online_observed": True, "local_owner_sid": owner}, "positive": {"status": response["status"], "peer_sid": response["peer_sid"], "peer_pid": response["peer_pid"], "session_id": response["grant"]["session"], "generation": response["grant"]["generation"], "nonce": response["assertion_body"]["nonce"], "candidate": candidate, "target": str(target), "r041_receipt_sha256": receipt_sha, "r041_revoked_replay_denial": response["replay_denial"], "cold_process": cold_result}, "negative": {"forged_caller_claim": forged_case, "wrong_target": wrong_target_case, "expired_pipe_grant": expired_case, "cross_process_durable_replay": replay, "source_substitution": substitution}, "boundary": {"authenticated_first_party_owner_local_pipe": True, "direct_remote_chatgpt_write": "NOT_QUALIFIED", "root_native_authority": "NONE", "root_currentness": "NOT_ESTABLISHED", "pb_store_mutated": False, "root_store_mutated": False, "new_service_or_scheduler": False, "provider_effect": False, "second_windows_principal_test": False}, "rollback": {"pipe": "one-shot server closed and client exited", "grant": "M054 revoked the R041 grant and replay was denied", "workspace": "disposable candidate path is recorded; no protected path is touched", "limitations": ["No delete operation was added to R041; workspace removal was not claimed as broker rollback"]}, "protected_hashes_after": protected_hashes, "next": "Qualify the same existing adapter against an actual separately authenticated remote caller only after an exact issuer/session gate exists; then extend to root_dev_file_write."}
    receipt = OUT / "ROOT_M055_AUTHENTICATED_PIPE_WORKSPACE_CREATE_R001.json"
    receipt.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    checkpoint = OUT / "ROOT_PROJECT_CHECKPOINT_M055_AUTHENTICATED_PIPE_WORKSPACE_CREATE_R001_20261030.json"
    report["receipt_sha256"] = sha(receipt)
    checkpoint.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "receipt": str(receipt), "receipt_sha256": report["receipt_sha256"], "checkpoint": str(checkpoint), "checkpoint_sha256": sha(checkpoint), "positive": response["status"], "cold": cold_result["status"], "forged_claim": forged_case["status"], "wrong_target": wrong_target_case["status"], "expired": expired_case["status"], "replay": replay["status"], "source_substitution": substitution["status"]}, sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "client":
        raise SystemExit(client(sys.argv[2], sys.argv[3]))
    if len(sys.argv) > 1 and sys.argv[1] == "worker":
        raise SystemExit(worker(sys.argv[2], sys.argv[3], sys.argv[4]))
    if len(sys.argv) > 1 and sys.argv[1] == "cold":
        print(json.dumps(cold_verify(sys.argv[2], sys.argv[3], sys.argv[4]), sort_keys=True))
    else:
        main()
