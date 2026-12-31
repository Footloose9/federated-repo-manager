#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from Core.coordination.local_hive_service import _atomic_json, run_local_hive_service_cycle
from Core.coordination.sqlite_store import ProjectBrainStore


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def work():
    return {
        "work_id": "W1",
        "domain_id": "PROJECT_BRAIN_PLATFORM",
        "readiness": "READY",
        "dependency_state": "SATISFIED",
        "authority_state": "ALLOW",
        "authority_refs": ["AUTH:TEST"],
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": ["IMPLEMENT"],
        "context_refs": ["CTX:W1"],
        "completion_criteria": ["complete W1"],
        "checkpoint_requirement": {"kind": "TEST", "required": True},
        "selection_vector": {"dimensions": ["priority"], "values": [100]},
        "privacy_locality": "LOCAL_FIRST",
        "provider_runtime_constraints": {
            "required_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"]
        },
        "collision_scope": ["SCOPE_A"],
        "temporary_role": "GLOBAL_PORTFOLIO_WORKER",
        "service_function": "IMPLEMENTATION",
        "work_quantum": "W1",
    }


class LocalHiveServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "brain.sqlite"
        ProjectBrainStore(self.db).initialize()

        self.claims = self.root / "claims.json"
        self.scheduler = self.root / "scheduler.json"
        write_json(
            self.claims,
            {"schema": "HF_TASK_CLAIM_STATE_V1", "state_version": 0, "tasks": []},
        )
        write_json(
            self.scheduler,
            {"schema": "PB_CURRENT_SCHEDULER_OBSERVATION_V1", "status": "PASS"},
        )

        self.manifest = self.root / "runtime.json"
        write_json(
            self.manifest,
            {
                "schema": "PB_RUNTIME_EPOCH_MANIFEST_V1",
                "runtime_epoch_id": "PB_RUNTIME_EPOCH:TEST",
                "epoch_status": "CURRENT_RUNTIME_EPOCH",
                "lineage_class": "FRESH_GENESIS",
                "canonical_main_ref": "main@test",
                "brain_store": {
                    "path": str(self.db.resolve()),
                    "sha256": sha(self.db),
                    "schema_version": 2,
                },
                "claim_state": {
                    "path": str(self.claims.resolve()),
                    "sha256": sha(self.claims),
                    "schema": "HF_TASK_CLAIM_STATE_V1",
                    "state_version": 0,
                    "binding_class": "FRESH_GENESIS_BOUND",
                },
                "scheduler_binding": {
                    "binding_class": "CURRENT_OBSERVATION",
                    "path": str(self.scheduler.resolve()),
                    "sha256": sha(self.scheduler),
                    "source_version_ref": "PB_CURRENT_SCHEDULER_OBSERVATION:TEST",
                },
                "scope": {
                    "actor_id": "PB_ACTOR:TEST",
                    "subject_id": "PB_SUBJECT:TEST",
                    "domains": ["PROJECT_BRAIN_PLATFORM"],
                },
                "authority_binding": {
                    "capability": "RETRIEVE",
                    "grant_refs": ["GRANT:TEST"],
                    "authority_state_ref": "AUTHORITY:TEST",
                },
                "evidence_refs": ["EVIDENCE:TEST"],
                "activation_decision_ref": "ACTIVATION:TEST",
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            },
        )

        self.catalog = self.root / "catalog.json"
        write_json(
            self.catalog,
            {
                "schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
                "status": "ACTIVE_CURRENT_PROJECTION",
                "catalog_id": "CAT:TEST",
                "observed_main_ref": "main@test",
                "source_state_ref": "STATE:TEST",
                "work_records": [work()],
            },
        )

        self.slots = self.root / "slots.json"
        write_json(
            self.slots,
            {
                "schema": "PB_LOCAL_HIVE_SLOT_SET_V1",
                "worker_slots": [
                    {
                        "schema": "PB_LOCAL_HIVE_WORKER_SLOT_V1",
                        "slot_id": "R1",
                        "slot_kind": "REASONING_PROVIDER_NEUTRAL",
                        "domain_scope": ["PROJECT_BRAIN_PLATFORM"],
                        "supported_capabilities": ["IMPLEMENT"],
                        "available_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"],
                        "privacy_locality": "LOCAL_FIRST",
                    }
                ],
            },
        )
        self.state_dir = self.root / "state"

    def tearDown(self):
        self.temp.cleanup()

    def run_cycle(self):
        return run_local_hive_service_cycle(
            hive_id="H1",
            runtime_manifest_path=self.manifest,
            catalog_path=self.catalog,
            slots_path=self.slots,
            state_dir=self.state_dir,
            current_main_ref="main@test",
            max_active_slots=1,
        )

    def test_cycle_writes_plan_heartbeat_state_and_capsule(self):
        out = self.run_cycle()
        self.assertEqual("PASS", out["status"])
        self.assertEqual(1, out["capsule_count"])
        self.assertTrue(Path(out["plan_path"]).is_file())
        self.assertTrue(Path(out["heartbeat_path"]).is_file())
        self.assertTrue(Path(out["state_path"]).is_file())
        self.assertTrue(Path(out["intent_liveness_path"]).is_file())
        self.assertFalse(out["liveness_reconciliation_required"])
        self.assertEqual(1, len(list((self.state_dir / "outbox").glob("*.json"))))
        self.assertFalse(out["provider_calls_performed"])
        self.assertFalse(out["durable_work_intents_emitted"])

    def test_repeated_cycle_deduplicates_same_work_capsule(self):
        first = self.run_cycle()
        second = self.run_cycle()
        self.assertEqual(1, first["capsule_count"])
        self.assertEqual(1, second["capsule_count"])
        self.assertEqual(2, second["cycle_sequence"])
        files = list((self.state_dir / "outbox").glob("*.json"))
        self.assertEqual(1, len(files))

    def test_sidecar_presence_registry_does_not_mutate_brain_store(self):
        sidecar = self.root / "worker-presence.sqlite"
        before = sha(self.db)
        out = run_local_hive_service_cycle(
            hive_id="H1",
            runtime_manifest_path=self.manifest,
            catalog_path=self.catalog,
            slots_path=self.slots,
            state_dir=self.state_dir,
            current_main_ref="main@test",
            max_active_slots=1,
            worker_presence_store_path=sidecar,
        )
        after = sha(self.db)
        self.assertEqual("PASS", out["status"])
        self.assertEqual(before, after)
        self.assertEqual(
            "UNIVERSAL_PROJECTION",
            out["worker_presence_registry_source"],
        )
        self.assertTrue(sidecar.is_file())
        self.assertTrue(Path(out["universal_worker_presence_path"]).is_file())

    def test_measured_resource_shortfall_suppresses_provider_before_work_intent(self):
        current = json.loads(self.catalog.read_text(encoding="utf-8"))
        current["work_records"][0]["resource_envelope"] = {
            "source_state_ref": "STATE:TEST",
            "incremental_private_resident_mib": 180,
            "incremental_system_commit_mib": 220,
        }
        write_json(self.catalog, current)
        before = sha(self.db)
        with (
            patch("Core.coordination.local_hive_service.observe_windows_host_resources",
                  return_value={"schema": "PB_WINDOWS_HOST_RESOURCE_OBSERVATION_V1",
                                "status": "PASS", "available_physical_mib": 80,
                                "system_commit_headroom_mib": 120}),
            patch("Core.coordination.local_hive_service.execute_persistent_hive_capsules") as executor,
        ):
            result = run_local_hive_service_cycle(
                hive_id="H1", runtime_manifest_path=self.manifest,
                catalog_path=self.catalog, slots_path=self.slots,
                state_dir=self.state_dir, current_main_ref="main@test",
                worker_presence_store_path=self.root/"presence.sqlite",
                auto_execute=True, provider_registry_path=self.root/"provider-registry.json",
                provider_repo_root=self.root, provider_max_executions=2,
            )
            executor.assert_not_called()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["resource_admission_status"], "DEFER_MEASURED_CAPACITY_INSUFFICIENT")
        self.assertEqual(result["execution_status"], "DEFERRED_MEASURED_RESOURCE_ADMISSION")
        self.assertFalse(result["provider_calls_performed"])
        evidence = json.loads((self.state_dir/"PB_LOCAL_HIVE_RESOURCE_ADMISSION_CURRENT.json").read_text())
        self.assertEqual(evidence["admission"]["provider_max_executions_after_admission"], 0)
        self.assertEqual(before, sha(self.db))

    def test_700_mib_can_enter_real_executor_route_for_small_forecast(self):
        current = json.loads(self.catalog.read_text(encoding="utf-8"))
        current["work_records"][0]["resource_envelope"] = {
            "source_state_ref": "STATE:TEST",
            "incremental_private_resident_mib": 100,
            "incremental_system_commit_mib": 180,
        }
        write_json(self.catalog, current)
        observed = {"schema": "PB_WINDOWS_HOST_RESOURCE_OBSERVATION_V1",
                    "status": "PASS", "available_physical_mib": 700,
                    "system_commit_headroom_mib": 900}
        no_effect_execution = {"schema": "PB_PERSISTENT_HIVE_EXECUTION_CYCLE_V1",
                               "status": "NO_WORK", "attempted_count": 0,
                               "completed_count": 0,
                               "durable_work_intents_emitted": False,
                               "provider_calls_performed": False}
        before = sha(self.db)
        with (
            patch("Core.coordination.local_hive_service.observe_windows_host_resources",
                  return_value=observed),
            patch("Core.coordination.local_hive_service.execute_persistent_hive_capsules",
                  return_value=no_effect_execution) as executor,
        ):
            result = run_local_hive_service_cycle(
                hive_id="H1", runtime_manifest_path=self.manifest,
                catalog_path=self.catalog, slots_path=self.slots,
                state_dir=self.state_dir, current_main_ref="main@test",
                worker_presence_store_path=self.root/"presence.sqlite",
                auto_execute=True, provider_registry_path=self.root/"provider-registry.json",
                provider_repo_root=self.root, provider_max_executions=1,
            )
        executor.assert_called_once()
        self.assertEqual(executor.call_args.kwargs["max_executions"], 1)
        self.assertEqual(result["resource_admission_status"], "ADMIT_MEASURED")
        self.assertEqual(result["host_available_physical_mib"], 700)
        self.assertEqual(before, sha(self.db))

    def test_planning_only_emits_live_resource_telemetry_without_dispatch(self):
        result = self.run_cycle()
        evidence = json.loads((self.state_dir/"PB_LOCAL_HIVE_RESOURCE_ADMISSION_CURRENT.json").read_text())
        self.assertEqual(result["resource_admission_status"], "PLANNING_ONLY_NO_PROVIDER_EXECUTION")
        self.assertEqual(evidence["admission"]["provider_max_executions_after_admission"], 0)
        self.assertFalse(evidence["provider_calls_performed"])

    def test_atomic_json_falls_back_when_windows_replace_is_denied(self):
        target = self.root / "atomic.json"
        target.write_text("{}\n", encoding="utf-8")
        with patch("Core.coordination.local_hive_service.os.replace", side_effect=PermissionError("locked")):
            _atomic_json(target, {"status": "PASS", "value": 7})
        self.assertEqual(
            {"status": "PASS", "value": 7},
            json.loads(target.read_text(encoding="utf-8")),
        )
        self.assertFalse(target.with_name(target.name + ".tmp").exists())

    def test_hosted_presence_feed_projects_into_universal_registry(self):
        sidecar = self.root / "worker-presence.sqlite"
        hosted = self.root / "hosted-presence.json"
        write_json(
            hosted,
            {
                "schema": "PB_HOSTED_WORKER_PRESENCE_FEED_V1",
                "attestations": [{
                    "schema": "PB_HOSTED_WORKER_PRESENCE_ATTESTATION_V1",
                    "status": "VERIFIED_BY_ADAPTER",
                    "worker_id": "WORKER:HOSTED",
                    "session_id": "SESSION:HOSTED",
                    "process_id": "PROCESS:HOSTED",
                    "subject_id": "SUBJECT:HOSTED",
                    "domain_id": "PROJECT_BRAIN_PLATFORM",
                    "domain_scope": ["PROJECT_BRAIN_PLATFORM"],
                    "supported_capabilities": ["IMPLEMENT"],
                    "heartbeat_at_utc": "2099-01-01T00:00:00Z",
                    "expires_at_utc": "2099-01-01T00:10:00Z",
                    "adapter_verification_ref": "ADAPTER:HOSTED:VERIFY:1",
                    "source_class": "HOSTED_CHAT_ADAPTER",
                }],
            },
        )
        out = run_local_hive_service_cycle(
            hive_id="H1",
            runtime_manifest_path=self.manifest,
            catalog_path=self.catalog,
            slots_path=self.slots,
            state_dir=self.state_dir,
            current_main_ref="main@test",
            max_active_slots=1,
            worker_presence_store_path=sidecar,
            hosted_presence_attestations_path=hosted,
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual(1, out["universal_active_worker_count"])
        projected = json.loads(
            Path(out["universal_worker_presence_path"]).read_text(encoding="utf-8")
        )
        self.assertEqual("WORKER:HOSTED", projected["workers"][0]["worker_id"])


if __name__ == "__main__":
    unittest.main()
