#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest

from Core.coordination.local_hive_execution_loop import _presence_check_in, execute_provider_capsules
from Core.coordination.worker_interface import EchoProvider

def capsule():
    return {
        "schema":"PB_LOCAL_HIVE_WORK_CAPSULE_V1",
        "status":"READY_FOR_PROVIDER_OR_LOCAL_EXECUTOR",
        "capsule_id":"CAP:1","work_id":"WORK:1","worker_id":"WORKER:1",
        "session_id":"SESSION:1","process_id":"PROCESS:1",
        "service_function":"IMPLEMENTATION",
        "supported_capabilities":["RETRIEVE"],
        "completion_criteria":["produce bounded result"],
        "context_envelope":{
            "schema":"PB_SESSION_CONTEXT_ENVELOPE_V1",
            "bounded":True,"authoritative":False,
            "work_id":"WORK:1","session_id":"SESSION:1","process_id":"PROCESS:1",
            "domain_id":"PROJECT_BRAIN_PLATFORM","context_refs":["CTX:1"],
        },
        "checkpoint_requirement":{"required":True},
        "authority_granted":False,"claim_created":False,"lease_created":False,
    }

class ExecutionLoopTests(unittest.TestCase):
    def test_presence_preserves_capsule_capabilities(self):
        check_in = _presence_check_in(capsule())
        self.assertEqual(["RETRIEVE"], check_in["supported_capabilities"])

    def test_executes_capsule_refreshes_presence_and_persists_result(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            out=execute_provider_capsules(
                capsules=[capsule()],
                provider=EchoProvider(),
                subject_id="SUBJECT:1",
                context_materializer=lambda c:[{
                    "domain_id":"PROJECT_BRAIN_PLATFORM",
                    "privacy_class":"PROJECT_PRIVATE",
                    "source_ids":["CTX:1"],
                    "content":"bounded evidence",
                }],
                result_dir=root/"results",
                worker_presence_store_path=root/"presence.sqlite",
            )
            self.assertEqual("PASS",out["status"])
            self.assertEqual(1,out["attempted_count"])
            self.assertEqual(1,out["ready_for_validation_count"])
            self.assertTrue(out["provider_calls_performed"])
            self.assertFalse(out["promotion_performed"])
            saved=json.loads(Path(out["results"][0]["result_path"]).read_text())
            self.assertEqual("READY_FOR_VALIDATION",saved["status"])
            self.assertIn("worker_presence_ref",saved)
            self.assertFalse(saved["authority_granted"])

    def test_materializer_failure_is_bounded_and_does_not_promote(self):
        with tempfile.TemporaryDirectory() as td:
            def fail(_):
                raise RuntimeError("no context")
            out=execute_provider_capsules(
                capsules=[capsule()], provider=EchoProvider(), subject_id="SUBJECT:1",
                context_materializer=fail, result_dir=Path(td)/"results",
            )
            self.assertEqual("DEGRADED",out["status"])
            self.assertEqual(1,out["attempted_count"])
            self.assertEqual(0,out["ready_for_validation_count"])
            self.assertFalse(out["promotion_performed"])
            self.assertFalse(out["authority_granted"])

if __name__=="__main__":
    unittest.main()
