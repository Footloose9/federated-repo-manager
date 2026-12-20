"""Bounded owner-local Windows process metadata observer corrective successor.

This is a noncanonical R002 L0 device-observation candidate for the semantic
target ``root_device_process_inventory``.  It never launches, terminates, injects
into, reads memory from, or otherwise controls a process.  It collects only
identity and resource counters available through bounded Windows query APIs.

Root authority, authenticated transport, remote parity and persistent replay
protection are deliberately outside this candidate's scope.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol


SCHEMA = "BG_ROOT_DEVICE_PROCESS_INVENTORY_R002"
MAX_ALLOWED_PROCESSES = 512
DEFAULT_MAX_PROCESSES = 256
DEFAULT_MAX_AGE_SECONDS = 10.0

# Existing first-party contracts reused as source references only.
SOURCE_CONTRACT_PINS = (
    {
        "label": "R041 native custody contract",
        "path": r"C:\Users\iamhu\Documents\Codex\2026-10-23\R041_ROOT_PORTAL_NATIVE_IMPLEMENTATION_R002_ISOLATED\candidate\tools\root_dev_native.py",
        "sha256": "36FF3565957F6294A85175F14D2628A0A1D55B2A0BEA41C04EF75CEC455C6463",
    },
    {
        "label": "M057 owned-process contract",
        "path": r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M058_FABRICA_ARTIFACT_CUSTODY_R001_ISOLATED\M057_PAYLOAD\m057_jobs_mcp.py",
        "sha256": "7B5A74D857F5520534C0779E5F6BF742567336BCD1D46298A68C1A6829E20599",
    },
)

PARENT_SOURCE_PIN = {
    "label": "R017 row-26 predecessor source",
    "path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\root_device_process_inventory_r001.py",
    "sha256": "5721D6FF7974CEA519DD08A720BC094CE8351EFA5CC20B09BD780BB8426045A8",
}


class Refused(ValueError):
    """Fail-closed candidate refusal."""


def _need(condition: bool, reason: str) -> None:
    if not condition:
        raise Refused(reason)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _parse_utc(value: str) -> float:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.timestamp()
    except (TypeError, ValueError) as exc:
        raise Refused("INVALID_OBSERVATION_TIMESTAMP") from exc


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "strict")).hexdigest().upper()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


if sys.platform == "win32":
    from ctypes import wintypes

    PROCESS_QUERY_INFORMATION = 0x0400
    PROCESS_VM_READ = 0x0010
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _psapi = ctypes.WinDLL("psapi", use_last_error=True)
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME)]
    _kernel32.GetProcessTimes.restype = wintypes.BOOL
    _advapi32.GetUserNameW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    _advapi32.GetUserNameW.restype = wintypes.BOOL
    _psapi.EnumProcesses.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    _psapi.EnumProcesses.restype = wintypes.BOOL
    _psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS_EX), wintypes.DWORD]
    _psapi.GetProcessMemoryInfo.restype = wintypes.BOOL


def _filetime_100ns(value: Any) -> int:
    return (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)


def current_windows_actor() -> str:
    """Return the local Windows username, never a Root-authenticated actor."""
    if sys.platform != "win32":
        return "NON_WINDOWS"
    size = ctypes.c_uint32(256)
    while size.value <= 32768:
        buffer = ctypes.create_unicode_buffer(size.value)
        if _advapi32.GetUserNameW(buffer, ctypes.byref(size)):
            return buffer.value
        if ctypes.get_last_error() != 122:  # ERROR_INSUFFICIENT_BUFFER
            break
        size = ctypes.c_uint32(size.value * 2)
    raise Refused("ACTOR_ID_UNAVAILABLE")


class Backend(Protocol):
    def enumerate_pids(self, max_items: int) -> list[int]: ...

    def observe(self, pid: int) -> dict[str, Any]: ...


class WindowsBackend:
    """Read-only Win32 process observation through short-lived query handles."""

    def enumerate_pids(self, max_items: int) -> list[int]:
        _need(sys.platform == "win32", "PLATFORM_UNAVAILABLE")
        _need(1 <= max_items <= MAX_ALLOWED_PROCESSES, "INVALID_RESOURCE_LIMIT")
        capacity = max(max_items + 64, 256)
        pids = (wintypes.DWORD * capacity)()
        needed = wintypes.DWORD()
        ok = _psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(needed))
        _need(bool(ok), "PROCESS_ENUMERATION_FAILED")
        count = int(needed.value // ctypes.sizeof(wintypes.DWORD))
        _need(count < capacity, "PROCESS_ENUMERATION_LIMIT")
        return sorted({int(pids[i]) for i in range(count) if int(pids[i]) > 0})

    def observe(self, pid: int) -> dict[str, Any]:
        _need(sys.platform == "win32", "PLATFORM_UNAVAILABLE")
        observed_at = _utc_now()
        access = PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_QUERY_INFORMATION | PROCESS_VM_READ
        handle = _kernel32.OpenProcess(access, False, int(pid))
        if not handle:
            return {
                "pid": int(pid),
                "status": "ACCESS_DENIED_OR_EXITED",
                "observed_at_utc": observed_at,
                "field_status": {
                    "creation_time_100ns": "UNAVAILABLE",
                    "executable_identity": "UNAVAILABLE",
                    "working_set_bytes": "UNAVAILABLE",
                    "private_bytes": "UNAVAILABLE",
                    "cpu_time_100ns": "UNAVAILABLE",
                },
            }
        try:
            record: dict[str, Any] = {"pid": int(pid), "status": "OK", "observed_at_utc": observed_at, "field_status": {}}
            creation = _FILETIME()
            exited = _FILETIME()
            kernel = _FILETIME()
            user = _FILETIME()
            if _kernel32.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)):
                record["creation_time_100ns"] = _filetime_100ns(creation)
                record["cpu_time_100ns"] = _filetime_100ns(kernel) + _filetime_100ns(user)
                record["field_status"]["creation_time_100ns"] = "OBSERVED"
                record["field_status"]["cpu_time_100ns"] = "OBSERVED"
            else:
                record["status"] = "PARTIAL"
                record["field_status"]["creation_time_100ns"] = "UNAVAILABLE"
                record["field_status"]["cpu_time_100ns"] = "UNAVAILABLE"

            buffer = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buffer))
            if _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                path = buffer.value[: int(size.value)]
                record["executable_identity"] = {
                    "path": path,
                    "path_sha256": _sha256_text(path.casefold()),
                    "hash_semantics": "CASEFOLDED_PATH_SHA256_NOT_BINARY_CONTENT_HASH",
                }
                record["field_status"]["executable_identity"] = "OBSERVED"
            else:
                record["status"] = "PARTIAL"
                record["field_status"]["executable_identity"] = "UNAVAILABLE"

            counters = _PROCESS_MEMORY_COUNTERS_EX()
            counters.cb = ctypes.sizeof(counters)
            if _psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), ctypes.sizeof(counters)):
                record["working_set_bytes"] = int(counters.WorkingSetSize)
                record["private_bytes"] = int(counters.PrivateUsage)
                record["field_status"]["working_set_bytes"] = "OBSERVED"
                record["field_status"]["private_bytes"] = "OBSERVED"
            else:
                record["status"] = "PARTIAL"
                record["field_status"]["working_set_bytes"] = "UNAVAILABLE"
                record["field_status"]["private_bytes"] = "UNAVAILABLE"
            return record
        finally:
            _kernel32.CloseHandle(handle)


def _identity(record: dict[str, Any]) -> tuple[Any, Any]:
    executable = record.get("executable_identity") or {}
    return record.get("creation_time_100ns"), executable.get("path_sha256")


def _identity_complete(record: dict[str, Any]) -> bool:
    field_status = record.get("field_status") or {}
    creation = record.get("creation_time_100ns")
    executable = record.get("executable_identity")
    return (
        field_status.get("creation_time_100ns") == "OBSERVED"
        and isinstance(creation, int)
        and creation > 0
        and field_status.get("executable_identity") == "OBSERVED"
        and isinstance(executable, dict)
        and isinstance(executable.get("path_sha256"), str)
        and bool(executable.get("path_sha256"))
    )


def _public_record(record: dict[str, Any], status: str | None = None) -> dict[str, Any]:
    allowed = {
        "pid",
        "status",
        "observed_at_utc",
        "field_status",
        "creation_time_100ns",
        "executable_identity",
        "working_set_bytes",
        "private_bytes",
        "cpu_time_100ns",
        "identity_stable",
    }
    out = {key: value for key, value in record.items() if key in allowed}
    if status is not None:
        out["status"] = status
    return out


class ProcessInventory:
    """Bounded process inventory with explicit local-only trust limitations."""

    def __init__(
        self,
        *,
        generation: str,
        actor_id: str | None = None,
        backend: Backend | None = None,
        max_processes: int = DEFAULT_MAX_PROCESSES,
        max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
    ) -> None:
        _need(isinstance(generation, str) and bool(generation) and len(generation) <= 128, "INVALID_SOURCE_GENERATION")
        _need(1 <= max_processes <= MAX_ALLOWED_PROCESSES, "INVALID_RESOURCE_LIMIT")
        _need(0.1 <= max_age_seconds <= 60.0, "INVALID_OBSERVATION_TTL")
        self.generation = generation
        self.actor_id = actor_id if actor_id is not None else current_windows_actor()
        _need(isinstance(self.actor_id, str) and bool(self.actor_id), "INVALID_ACTOR_SCOPE")
        self.backend = backend if backend is not None else WindowsBackend()
        self.max_processes = max_processes
        self.max_age_seconds = max_age_seconds
        self._seen_request_ids: set[str] = set()

    def inventory(self, *, request_id: str, generation: str, caller_actor: str) -> dict[str, Any]:
        _need(isinstance(request_id, str) and 1 <= len(request_id) <= 128, "INVALID_REQUEST_ID")
        _need(generation == self.generation, "STALE_SOURCE_GENERATION")
        _need(caller_actor == self.actor_id, "CALLER_SCOPE_MISMATCH")
        _need(request_id not in self._seen_request_ids, "REPLAY_REQUEST")
        self._seen_request_ids.add(request_id)

        pids = self.backend.enumerate_pids(self.max_processes)
        _need(len(pids) <= self.max_processes, "PROCESS_COUNT_LIMIT")
        records: list[dict[str, Any]] = []
        now = time.time()
        for pid in sorted(set(int(item) for item in pids)):
            first = self.backend.observe(pid)
            if first.get("status") == "ACCESS_DENIED_OR_EXITED":
                records.append(_public_record(first))
                continue
            second = self.backend.observe(pid)
            if second.get("status") == "ACCESS_DENIED_OR_EXITED":
                records.append(_public_record({"pid": pid, "field_status": {"identity": "UNAVAILABLE"}}, "PROCESS_CHURN_OR_INACCESSIBLE"))
                continue
            if not _identity_complete(first) or not _identity_complete(second):
                field_status = dict(second.get("field_status") or {})
                field_status["identity_binding"] = "INCOMPLETE"
                records.append(_public_record({"pid": pid, "field_status": field_status, "identity_stable": False}, "IDENTITY_INCOMPLETE"))
                continue
            if _identity(first) != _identity(second):
                records.append(_public_record({"pid": pid, "identity_stable": False}, "PID_REUSE_OR_CHURN"))
                continue
            try:
                age = now - _parse_utc(str(second["observed_at_utc"]))
            except (KeyError, Refused):
                records.append(_public_record({"pid": pid, "identity_stable": False}, "STALE_OR_INVALID_OBSERVATION"))
                continue
            if age < -1.0 or age > self.max_age_seconds:
                records.append(_public_record({"pid": pid, "identity_stable": True}, "STALE_OBSERVATION"))
                continue
            second["identity_stable"] = True
            records.append(_public_record(second))

        records.sort(key=lambda item: (int(item.get("pid", -1)), item.get("creation_time_100ns") or -1, (item.get("executable_identity") or {}).get("path_sha256") or ""))
        return {
            "schema": SCHEMA,
            "status": "PASS",
            "request_id": request_id,
            "actor_scope": self.actor_id,
            "actor_authentication": "WINDOWS_LOCAL_IDENTITY_ONLY_NOT_ROOT_AUTHENTICATED",
            "device_scope": "OWNER_LOCAL_WINDOWS_ONLY",
            "generation": self.generation,
            "generation_witness": "CONSTRUCTOR_SUPPLIED_NOT_INDEPENDENTLY_WITNESSED",
            "executable_identity_hash_semantics": "CASEFOLDED_PATH_SHA256_NOT_BINARY_CONTENT_HASH",
            "observed_at_utc": _utc_now(),
            "max_processes": self.max_processes,
            "items": records,
            "forbidden_fields_excluded": ["command_line", "environment", "credentials", "memory_content", "handles"],
            "replay_protection": "PROCESS_LOCAL_ONLY_NOT_DURABLE",
            "source_contract_pins": list(SOURCE_CONTRACT_PINS),
        }


def _main() -> int:
    parser = argparse.ArgumentParser(description="read-only owner-local process metadata probe")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--generation", default="cold-probe-generation")
    parser.add_argument("--request-id", default="cold-probe-request")
    parser.add_argument("--max-processes", type=int, default=DEFAULT_MAX_PROCESSES)
    args = parser.parse_args()
    if not args.probe:
        parser.error("--probe is required")
    actor = current_windows_actor()
    result = ProcessInventory(generation=args.generation, actor_id=actor, max_processes=args.max_processes).inventory(
        request_id=args.request_id, generation=args.generation, caller_actor=actor
    )
    sys.stdout.write(json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
