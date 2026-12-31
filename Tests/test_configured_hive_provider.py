#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

from Core.coordination.configured_hive_provider import (
    ProviderExecutionPolicy,
    execute_configured_hive_capsule,
)
from Core.coordination.provider_connection_manager import build_provider_connection, upsert_provider


def capsule():
    return {
        "schema": "PB_LOCAL_HIVE_WORK_CAPSULE_V1",
        "status": "READY_FOR_PROVIDER_OR_LOCAL_EXECUTOR",
        "capsule_id": "CAPSULE:CONFIGURED:1",
        "hive_id": "HIVE:1",
        "cycle_id": "CYCLE:1",
        "slot_id": "SLOT:1",
        "slot_kind": "REASONING_PROVIDER_NEUTRAL",
        "worker_id": "WORKER:1",
        "session_id": "SESSION:1",
        "process_id": "PROCESS:1",
        "work_id": "WORK:1",
        "temporary_role": "GLOBAL_PORTFOLIO_WORKER",
        "service_function": "IMPLEMENTATION",
        "collision_scopes": ["SCOPE:1"],
        "context_envelope": {
            "schema": "PB_SESSION_CONTEXT_ENVELOPE_V1",
            "session_id": "SESSION:1",
            "process_id": "PROCESS:1",
            "work_id": "WORK:1",
            "domain_id": "PROJECT_BRAIN_PLATFORM",
            "context_refs": ["CTX:ONE"],
            "privacy_locality": "LOCAL_FIRST",
            "provider_runtime_constraints": {"required_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"]},
            "bounded": True,
            "authoritative": False,
        },
        "completion_criteria": ["produce bounded provider result"],
        "checkpoint_requirement": {"kind": "DURABLE_PROJECT_BRAIN_CHECKPOINT_OR_NO_DELTA", "required": True},
        "evidence_requirement": None,
        "source_state_ref": "STATE:1",
        "catalog_id": "CAT:1",
        "current_main_ref": "main@test",
        "available_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"],
        "execution_performed": False,
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def context_items():
    return [{
        "domain_id": "PROJECT_BRAIN_PLATFORM",
        "privacy_class": "PROJECT_PRIVATE",
        "source_ids": ["CTX:ONE"],
        "content": "bounded provider context",
    }]


class ConfiguredHiveProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.registry = self.root / "providers.json"
        self.adapter = self.root / "adapter.py"
        self.adapter.write_text(
            "import json,os,sys\n"
            "req=json.loads(sys.stdin.buffer.read().decode('utf-8'))\n"
            "refs=sorted({s for item in req.get('context',{}).get('items',[]) for s in item.get('source_ids',[])})\n"
            "out={'schema':'PB_JSON_STDIO_PROVIDER_RESPONSE_V1','status':'PASS','answer':'configured-provider-ok','provenance_refs':refs,'model_metadata':{'secret_present':bool(os.environ.get('PB_PROVIDER_SECRET'))},'authority_granted':False,'durable_mutation_performed':False}\n"
            "sys.stdout.write(json.dumps(out))\n",
            encoding="utf-8",
        )
        self.slow_adapter = self.root / "slow.py"
        self.slow_adapter.write_text(
            "import time; time.sleep(1)\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def _entry(self, *, enabled=True, secret_ref=None, budget=None, kind="STDIO_ADAPTER"):
        entry = build_provider_connection(
            provider_id="provider:test",
            kind=kind,
            display_name="Test Provider",
            endpoint_ref="COMMAND_REF:test",
            secret_ref=secret_ref,
            budget_policy=budget or {},
            enabled=enabled,
        )
        self.assertEqual("PB_PROVIDER_CONNECTION_V1", entry["schema"])
        upsert = upsert_provider(self.registry, entry=entry)
        self.assertEqual("PASS", upsert["status"])
        return entry

    def _command(self, ref):
        self.assertEqual("COMMAND_REF:test", ref)
        return (sys.executable, str(self.adapter))

    def test_enabled_configured_provider_executes_end_to_end(self):
        self._entry()
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:test",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=self._command,
        )
        self.assertEqual("READY_FOR_VALIDATION", out["status"])
        self.assertEqual(1, out["attempt_count"])
        self.assertTrue(out["execution_performed"])
        self.assertFalse(out["authority_granted"])
        self.assertEqual("configured-provider-ok", out["execution_result"]["answer"])
        self.assertEqual(["CTX:ONE"], out["execution_result"]["provenance_refs"])

    def test_disabled_provider_never_resolves_command_or_secret(self):
        self._entry(enabled=False, secret_ref="OS_SECRET_REF:test")
        command = Mock(side_effect=AssertionError("command must not resolve"))
        secret = Mock(side_effect=AssertionError("secret must not resolve"))
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:test",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=command,
            secret_resolver=secret,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("PROVIDER_NOT_ENABLED", out["reason"])
        command.assert_not_called()
        secret.assert_not_called()

    def test_absent_provider_fails_before_adapter_resolution(self):
        command = Mock(side_effect=AssertionError("command must not resolve"))
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:missing",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=command,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("PROVIDER_NOT_CONFIGURED", out["reason"])
        command.assert_not_called()

    def test_secret_is_resolved_only_inside_adapter_and_never_returned(self):
        secret_value = "TOP-SECRET-VALUE-DO-NOT-RETURN"
        self._entry(secret_ref="OS_SECRET_REF:test")
        secret = Mock(return_value=secret_value)
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:test",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=self._command,
            secret_resolver=secret,
        )
        self.assertEqual("READY_FOR_VALIDATION", out["status"])
        secret.assert_called_once_with("OS_SECRET_REF:test")
        activation = out["provider_activation"]
        self.assertTrue(activation["secret_ref_present"])
        self.assertTrue(activation["secret_resolved_inside_adapter_boundary"])
        self.assertFalse(activation["raw_secret_returned"])
        self.assertTrue(out["execution_result"]["model_metadata"]["secret_present"])
        self.assertNotIn(secret_value, json.dumps(out, sort_keys=True))
        self.assertNotIn(secret_value, self.registry.read_text(encoding="utf-8"))

    def test_budget_exhaustion_blocks_before_command_or_secret_resolution(self):
        self._entry(
            secret_ref="OS_SECRET_REF:test",
            budget={"max_requests_per_hour": 1, "max_cost_usd_per_day": 10},
        )
        command = Mock(side_effect=AssertionError("command must not resolve"))
        secret = Mock(side_effect=AssertionError("secret must not resolve"))
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:test",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=command,
            secret_resolver=secret,
            usage={"requests_last_hour": 1, "cost_usd_today": 0},
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("PROVIDER_REQUEST_BUDGET_EXCEEDED", out["reason"])
        command.assert_not_called()
        secret.assert_not_called()

    def test_timeout_retries_are_bounded_and_audited(self):
        self._entry()
        def slow_command(ref):
            return (sys.executable, str(self.slow_adapter))
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:test",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=slow_command,
            policy=ProviderExecutionPolicy(max_attempts=2, timeout_seconds=0.05),
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("PROVIDER_EXECUTION_RETRIES_EXHAUSTED", out["reason"])
        self.assertEqual(2, out["attempt_count"])
        self.assertEqual(2, len(out["attempts"]))
        self.assertTrue(all(row["reason"] == "PROVIDER_EXECUTION_FAILED" for row in out["attempts"]))

    def test_retry_is_stopped_by_request_budget(self):
        self._entry(budget={"max_requests_per_hour": 1})
        def slow_command(ref):
            return (sys.executable, str(self.slow_adapter))
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:test",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=slow_command,
            policy=ProviderExecutionPolicy(max_attempts=2, timeout_seconds=0.05),
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("PROVIDER_REQUEST_BUDGET_EXCEEDED", out["reason"])
        self.assertEqual(1, out["attempt_count"])

    def test_direct_api_kind_fails_closed_until_native_adapter_exists(self):
        self._entry(kind="DIRECT_API", secret_ref="OS_SECRET_REF:test")
        command = Mock(side_effect=AssertionError("command must not resolve"))
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id="provider:test",
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=command,
            secret_resolver=Mock(return_value="secret"),
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("PROVIDER_KIND_NOT_EXECUTABLE_BY_LOCAL_HIVE", out["reason"])
        command.assert_not_called()

    def test_default_selection_requires_exactly_one_enabled_provider(self):
        first = build_provider_connection(
            provider_id="provider:a", kind="STDIO_ADAPTER", display_name="A",
            endpoint_ref="COMMAND_REF:test", enabled=True,
        )
        second = build_provider_connection(
            provider_id="provider:b", kind="STDIO_ADAPTER", display_name="B",
            endpoint_ref="COMMAND_REF:test", enabled=True,
        )
        upsert_provider(self.registry, entry=first)
        upsert_provider(self.registry, entry=second)
        out = execute_configured_hive_capsule(
            registry_path=self.registry,
            provider_id=None,
            capsule=capsule(),
            subject_id="SUBJECT:1",
            context_items=context_items(),
            command_resolver=self._command,
        )
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("PROVIDER_SELECTION_AMBIGUOUS", out["reason"])


if __name__ == "__main__":
    unittest.main()
