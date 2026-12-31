# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/windows_host_resources.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
"""Windows physical/commit observation and marginal Hive execution admission.

No fixed 2 GiB Codex/worker floor. An executable workload is deferred only
when an explicit source-bound incremental estimate exceeds measured physical
or commit capacity. Unknown estimates permit at most one measured first run,
subject to existing authority/custody/provider gates.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import math
import sys
from typing import Any, Mapping, Sequence

OBS_SCHEMA = "PB_WINDOWS_HOST_RESOURCE_OBSERVATION_V1"
GATE_SCHEMA = "PB_HIVE_MEASURED_RESOURCE_ADMISSION_V1"
_MIB = 1024 * 1024


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _PerformanceInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("CommitTotal", ctypes.c_size_t),
        ("CommitLimit", ctypes.c_size_t),
        ("CommitPeak", ctypes.c_size_t),
        ("PhysicalTotal", ctypes.c_size_t),
        ("PhysicalAvailable", ctypes.c_size_t),
        ("SystemCache", ctypes.c_size_t),
        ("KernelTotal", ctypes.c_size_t),
        ("KernelPaged", ctypes.c_size_t),
        ("KernelNonpaged", ctypes.c_size_t),
        ("PageSize", ctypes.c_size_t),
        ("HandleCount", wintypes.DWORD),
        ("ProcessCount", wintypes.DWORD),
        ("ThreadCount", wintypes.DWORD),
    ]


def observe_windows_host_resources() -> dict[str, Any]:
    basis = {
        "schema": OBS_SCHEMA,
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY_PHYSICAL_RESOURCE_OBSERVATION",
        "processes_launched": 0,
        "absolute_worker_launch_floor_mib": None,
    }
    if sys.platform != "win32":
        return {**basis, "status": "UNAVAILABLE", "reason": "WINDOWS_HOST_REQUIRED"}
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GlobalMemoryStatusEx.argtypes = (ctypes.POINTER(_MemoryStatus),)
        kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
        psapi.GetPerformanceInfo.argtypes = (
            ctypes.POINTER(_PerformanceInfo), wintypes.DWORD
        )
        psapi.GetPerformanceInfo.restype = wintypes.BOOL
        mem = _MemoryStatus()
        mem.dwLength = ctypes.sizeof(mem)
        perf = _PerformanceInfo()
        perf.cb = ctypes.sizeof(perf)
        if not kernel.GlobalMemoryStatusEx(ctypes.byref(mem)):
            raise OSError("GLOBAL_MEMORY_STATUS_QUERY_FAILED")
        if not psapi.GetPerformanceInfo(ctypes.byref(perf), perf.cb):
            raise OSError("PERFORMANCE_INFO_QUERY_FAILED")
        if perf.PageSize == 0 or perf.CommitLimit == 0 or mem.ullTotalPhys == 0:
            raise OSError("RESOURCE_COUNTER_INVALID")
        available_mib = mem.ullAvailPhys / _MIB
        committed_mib = perf.CommitTotal * perf.PageSize / _MIB
        commit_limit_mib = perf.CommitLimit * perf.PageSize / _MIB
        if available_mib > mem.ullTotalPhys / _MIB or committed_mib > commit_limit_mib:
            raise OSError("HOST_RESOURCE_COUNTER_INCONSISTENT")
        return {
            **basis,
            "status": "PASS",
            "source": "WIN32_GLOBAL_MEMORY_STATUS_AND_PSAPI_PERFORMANCE_INFO",
            "observed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "total_physical_mib": round(mem.ullTotalPhys / _MIB, 2),
            "available_physical_mib": round(available_mib, 2),
            "system_committed_mib": round(committed_mib, 2),
            "system_commit_limit_mib": round(commit_limit_mib, 2),
            "system_commit_headroom_mib": round(commit_limit_mib - committed_mib, 2),
            "nonpaged_pool_mib": round(perf.KernelNonpaged * perf.PageSize / _MIB, 2),
            "pagefile_available_mib": round(mem.ullAvailPageFile / _MIB, 2),
            "memory_load_percent": mem.dwMemoryLoad,
        }
    except (OSError, AttributeError, OverflowError, ValueError):
        return {**basis, "status": "UNAVAILABLE", "reason": "WINDOWS_MEMORY_COUNTERS_UNAVAILABLE"}


def _forecast(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or value < 0:
        return None
    return value


def evaluate_hive_measured_resource_admission(
    observation: Mapping[str, Any],
    *,
    capsules: Sequence[Mapping[str, Any]],
    auto_execute: bool,
    provider_max_executions: int,
) -> dict[str, Any]:
    base = {
        "schema": GATE_SCHEMA,
        "authority_effect": "NONE",
        "execution_authority_granted": False,
        "claim_or_lease_created": False,
        "workload_launch_performed": False,
        "absolute_worker_launch_floor_mib": None,
    }
    if not isinstance(capsules, Sequence) or isinstance(capsules, (str, bytes)):
        return {**base, "status": "FAIL_CLOSED", "reason": "CAPSULES_NOT_SEQUENCE"}
    if not capsules or not auto_execute:
        return {
            **base,
            "status": "NO_EXECUTABLE_WORK" if not capsules else "PLANNING_ONLY_NO_PROVIDER_EXECUTION",
            "provider_max_executions_after_admission": 0,
            "resource_observation_status": observation.get("status"),
            "source_forecast_count": 0,
        }
    if observation.get("status") != "PASS":
        return {
            **base, "status": "DEFER_MEASUREMENT_UNAVAILABLE",
            "resource_observation_status": observation.get("status"),
            "provider_max_executions_after_admission": 0,
        }
    if (
        not isinstance(provider_max_executions, int)
        or isinstance(provider_max_executions, bool)
        or provider_max_executions < 0
    ):
        return {**base, "status": "FAIL_CLOSED", "reason": "PROVIDER_MAX_EXECUTIONS_INVALID"}
    memory = _forecast(observation.get("available_physical_mib"))
    commit = _forecast(observation.get("system_commit_headroom_mib"))
    if memory is None or commit is None:
        return {**base, "status": "DEFER_MEASUREMENT_INVALID",
                "provider_max_executions_after_admission": 0}
    # Keep forecasts aligned to the execution order, including unknown cells.
    forecasts: list[tuple[float, float] | None] = []
    unknown = 0
    for capsule in capsules:
        if not isinstance(capsule, Mapping):
            return {**base, "status": "FAIL_CLOSED", "reason": "CAPSULE_NOT_OBJECT"}
        estimate = capsule.get("resource_envelope")
        if estimate is None:
            unknown += 1
            forecasts.append(None)
            continue
        if not isinstance(estimate, Mapping) or estimate.get("source_state_ref") != capsule.get("source_state_ref"):
            return {**base, "status": "DEFER_UNQUALIFIED_RESOURCE_ENVELOPE",
                    "provider_max_executions_after_admission": 0}
        resident = _forecast(estimate.get("incremental_private_resident_mib"))
        committed = _forecast(estimate.get("incremental_system_commit_mib"))
        if resident is None or committed is None:
            return {**base, "status": "DEFER_UNQUALIFIED_RESOURCE_ENVELOPE",
                    "provider_max_executions_after_admission": 0}
        forecasts.append((resident, committed))
    # Existing execution runs at most the explicitly permitted count. For a
    # first unseen workload with no source-bound forecast, allow one measured
    # execution, not an arbitrary 2048 MiB memory veto or unbounded fleet.
    safe_count = min(provider_max_executions, len(capsules))
    if unknown:
        safe_count = min(safe_count, 1)
    # The persistent executor may skip an already-complete first capsule and
    # execute a later one. Bound resource demand by the worst-case eligible
    # capsules, not the first N array elements. Unknown demand is one-at-a-time,
    # before/after observed; known estimates still count conservatively.
    required_physical = sum(
        sorted((row[0] for row in forecasts if row is not None), reverse=True)[:safe_count]
    )
    required_commit = sum(
        sorted((row[1] for row in forecasts if row is not None), reverse=True)[:safe_count]
    )
    if (not safe_count or memory <= 0 or commit <= 0
            or required_physical > memory or required_commit > commit):
        return {
            **base, "status": "DEFER_MEASURED_CAPACITY_INSUFFICIENT",
            "available_physical_mib": memory,
            "system_commit_headroom_mib": commit,
            "expected_incremental_resident_mib": required_physical,
            "expected_incremental_commit_mib": required_commit,
            "provider_max_executions_after_admission": 0,
        }
    return {
        **base,
        "status": "ADMIT_MEASURED" if unknown == 0 else "ADMIT_ONE_REQUIRES_POST_EXECUTION_OBSERVATION",
        "available_physical_mib": memory,
        "system_commit_headroom_mib": commit,
        "expected_incremental_resident_mib": required_physical,
        "expected_incremental_commit_mib": required_commit,
        "source_forecast_count": len(forecasts),
        "unknown_forecast_count": unknown,
        "provider_max_executions_after_admission": safe_count,
    }
