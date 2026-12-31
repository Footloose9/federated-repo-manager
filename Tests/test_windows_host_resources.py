"""Actual Hive execution admission uses marginal demand, not fixed free-RAM floor."""
from __future__ import annotations
import sys

from Core.coordination.windows_host_resources import (
    observe_windows_host_resources,
    evaluate_hive_measured_resource_admission as gate,
)


def observe(available=700, commit=1200):
    return {
        "schema": "PB_WINDOWS_HOST_RESOURCE_OBSERVATION_V1",
        "status": "PASS",
        "available_physical_mib": available,
        "system_commit_headroom_mib": commit,
    }


def capsule(name="WORK:A", forecast=(110, 200), ref="SRC:ONE"):
    c = {"work_id": name, "source_state_ref": ref}
    if forecast is not None:
        c["resource_envelope"] = {
            "source_state_ref": ref,
            "incremental_private_resident_mib": forecast[0],
            "incremental_system_commit_mib": forecast[1],
        }
    return c


def test_physical_700_mib_does_not_block_small_worker():
    r = gate(observe(), capsules=[capsule()], auto_execute=True, provider_max_executions=1)
    assert r["status"] == "ADMIT_MEASURED"
    assert r["provider_max_executions_after_admission"] == 1
    assert r["absolute_worker_launch_floor_mib"] is None
    assert r["workload_launch_performed"] is False


def test_real_marginal_physical_shortfall_defers():
    r = gate(observe(available=100), capsules=[capsule(forecast=(150, 200))],
             auto_execute=True, provider_max_executions=1)
    assert r["status"] == "DEFER_MEASURED_CAPACITY_INSUFFICIENT"
    assert r["provider_max_executions_after_admission"] == 0


def test_real_commit_shortfall_defers():
    r = gate(observe(commit=150), capsules=[capsule(forecast=(90, 160))],
             auto_execute=True, provider_max_executions=1)
    assert r["status"] == "DEFER_MEASURED_CAPACITY_INSUFFICIENT"


def test_no_work_is_not_provider_execution():
    r = gate(observe(), capsules=[], auto_execute=True, provider_max_executions=1)
    assert r["status"] == "NO_EXECUTABLE_WORK"
    assert r["provider_max_executions_after_admission"] == 0


def test_planning_only_is_never_transformed_into_executor_authority():
    r = gate(observe(), capsules=[capsule()], auto_execute=False, provider_max_executions=5)
    assert r["status"] == "PLANNING_ONLY_NO_PROVIDER_EXECUTION"
    assert r["provider_max_executions_after_admission"] == 0
    assert r["execution_authority_granted"] is False


def test_missing_measurements_fail_closed_only_for_actual_execution():
    r = gate({"status": "UNAVAILABLE"}, capsules=[capsule()], auto_execute=True,
             provider_max_executions=1)
    assert r["status"] == "DEFER_MEASUREMENT_UNAVAILABLE"
    assert r["provider_max_executions_after_admission"] == 0


def test_explicit_unbound_forecast_refuses():
    c = capsule()
    c["resource_envelope"]["source_state_ref"] = "FORGED:OTHER"
    r = gate(observe(), capsules=[c], auto_execute=True, provider_max_executions=1)
    assert r["status"] == "DEFER_UNQUALIFIED_RESOURCE_ENVELOPE"


def test_malformed_capacity_forecast_refuses():
    r = gate(observe(), capsules=[capsule(forecast=(-1, float("inf")))],
             auto_execute=True, provider_max_executions=1)
    assert r["status"] == "DEFER_UNQUALIFIED_RESOURCE_ENVELOPE"


def test_unknown_workload_uses_at_most_one_attempt_and_requires_after_check():
    r = gate(observe(available=700), capsules=[capsule(forecast=None),capsule("WORK:B",forecast=None)],
             auto_execute=True, provider_max_executions=6)
    assert r["status"] == "ADMIT_ONE_REQUIRES_POST_EXECUTION_OBSERVATION"
    assert r["provider_max_executions_after_admission"] == 1


def test_later_large_capsule_cannot_escape_budget_when_first_is_skipped():
    r = gate(observe(available=700), capsules=[capsule(forecast=None),
             capsule("WORK:B",forecast=(900,800))],
             auto_execute=True, provider_max_executions=2)
    assert r["provider_max_executions_after_admission"] == 0
    assert r["status"] == "DEFER_MEASURED_CAPACITY_INSUFFICIENT"
    assert r["expected_incremental_resident_mib"] == 900


def test_later_small_capsule_still_admits_at_700_mib():
    r = gate(observe(available=700), capsules=[capsule(forecast=None),
             capsule("WORK:B",forecast=(120,100))],
             auto_execute=True, provider_max_executions=2)
    assert r["provider_max_executions_after_admission"] == 1
    assert r["status"] == "ADMIT_ONE_REQUIRES_POST_EXECUTION_OBSERVATION"
    assert r["expected_incremental_resident_mib"] == 120


def test_two_forecast_capsules_budget_is_exact_sum():
    r = gate(observe(available=700), capsules=[
        capsule(forecast=(500,400)), capsule("WORK:B",forecast=(300,500))],
        auto_execute=True, provider_max_executions=2)
    assert r["status"] == "DEFER_MEASURED_CAPACITY_INSUFFICIENT"
    assert r["provider_max_executions_after_admission"] == 0


def test_one_capacity_slot_admits_one_without_blanket_cap():
    r = gate(observe(available=700), capsules=[
        capsule(forecast=(500,400)), capsule("WORK:B",forecast=(300,500))],
        auto_execute=True, provider_max_executions=1)
    assert r["status"] == "ADMIT_MEASURED"
    assert r["provider_max_executions_after_admission"] == 1


def test_windows_kernel_memory_read_available_live():
    if sys.platform != "win32":
        return
    r = observe_windows_host_resources()
    assert r["status"] == "PASS", r
    assert r["total_physical_mib"] > 0
    assert r["system_commit_headroom_mib"] > 0
    assert r["absolute_worker_launch_floor_mib"] is None
    assert r["processes_launched"] == 0
