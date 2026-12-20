"""Read-only R006 tests against existing R041 receipt fixtures."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import threading
import unittest
from pathlib import Path

import root_job_receipt_read_r006 as r006

FIXTURE_ROOT = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\R041_ROOT_PORTAL_NATIVE_IMPLEMENTATION_R002_ISOLATED\fixtures-run8")
COMPLETED_DB = FIXTURE_ROOT / "test_cross_process_cas_exactlycurrent" / "control" / "developer-grants.sqlite"
PENDING_DB = FIXTURE_ROOT / "test_crash_intent_blocks_freshcurrent" / "control" / "developer-grants.sqlite"
FAILED_DB = FIXTURE_ROOT / "test_effect_failure_keeps_recocurrent" / "control" / "developer-grants.sqlite"


def first_operation(path: Path, event_name: str = "INTENT") -> tuple[str, dict[str, str], int | None]:
    with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
        events = [json.loads(row[0]) for row in connection.execute("select body from receipts order by seq")]
    intent = next(event for event in events if event.get("event") == event_name)
    caller = intent.get("caller") or {}
    grant_id = intent.get("grant_id")
    grant = next((event.get("grant") for event in events if event.get("event") == "GRANT_ISSUED" and event.get("grant", {}).get("id") == grant_id), {})
    return intent["operation"], caller, grant.get("generation")


class RootJobReceiptReadR006Tests(unittest.TestCase):
    def setUp(self):
        self.db_sha = r006.sha256_file(COMPLETED_DB)
        self.head_sha = r006.sha256_file(COMPLETED_DB.parent / "state-head.json")

    def test_completed_read_returns_digest_but_not_payload(self):
        call_id, caller, generation = first_operation(COMPLETED_DB)
        result = r006.read_job_receipt(COMPLETED_DB, call_id=call_id, caller_identity=caller, expected_source_generation=generation, include_payload=True)
        self.assertEqual(result["status"], "COMPLETED")
        self.assertTrue(result["result_digest"])
        self.assertIsNone(result["result_payload"])
        self.assertEqual(result["payload_status"], "UNAVAILABLE_RESULT_PAYLOAD")
        self.assertTrue(result["audit_chain_verified"])
        self.assertFalse(result["audit_head_mac_verified"])

    def test_pending_and_failed_states_are_distinguished(self):
        pending_id, pending_caller, pending_generation = first_operation(PENDING_DB)
        pending = r006.read_job_receipt(PENDING_DB, call_id=pending_id, caller_identity=pending_caller, expected_source_generation=pending_generation)
        self.assertEqual(pending["status"], "PENDING")
        failed_id, failed_caller, failed_generation = first_operation(FAILED_DB)
        failed = r006.read_job_receipt(FAILED_DB, call_id=failed_id, caller_identity=failed_caller, expected_source_generation=failed_generation)
        self.assertEqual(failed["status"], "FAILED")
        self.assertEqual(failed["error_classification"], "EFFECT_UNCERTAIN")

    def test_unknown_wrong_caller_generation_and_unavailable_fail_closed(self):
        call_id, caller, generation = first_operation(COMPLETED_DB)
        unknown = r006.read_job_receipt(COMPLETED_DB, call_id="does-not-exist")
        self.assertEqual(unknown["status"], "FAIL_CLOSED")
        self.assertEqual(unknown["reason"], "UNKNOWN_CALL_ID")
        wrong = dict(caller, session="wrong-session")
        self.assertEqual(r006.read_job_receipt(COMPLETED_DB, call_id=call_id, caller_identity=wrong)["reason"], "CALLER_OWNERSHIP_MISMATCH")
        self.assertEqual(r006.read_job_receipt(COMPLETED_DB, call_id=call_id, expected_source_generation=generation + 1)["reason"], "SOURCE_GENERATION_MISMATCH")
        unavailable = r006.read_job_receipt(COMPLETED_DB.parent / "missing.sqlite", call_id=call_id)
        self.assertEqual(unavailable["reason"], "RECEIPT_STORE_UNAVAILABLE")

    def test_concurrent_reads_are_idempotent_and_read_only(self):
        call_id, caller, generation = first_operation(COMPLETED_DB)
        results = []
        lock = threading.Lock()

        def read_once():
            value = r006.read_job_receipt(COMPLETED_DB, call_id=call_id, caller_identity=caller, expected_source_generation=generation)
            with lock:
                results.append(value)

        threads = [threading.Thread(target=read_once) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(results), 4)
        self.assertTrue(all(value["status"] == "COMPLETED" for value in results))
        self.assertEqual({value["result_digest"] for value in results}, {results[0]["result_digest"]})
        self.assertEqual(r006.sha256_file(COMPLETED_DB), self.db_sha)
        self.assertEqual(r006.sha256_file(COMPLETED_DB.parent / "state-head.json"), self.head_sha)

    def test_cold_process_reproduces_read_without_store_mutation(self):
        call_id, caller, generation = first_operation(COMPLETED_DB)
        code = (
            "import json,sys; "
            f"sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); "
            "from pathlib import Path; "
            "import root_job_receipt_read_r006 as m; "
            f"value=m.read_job_receipt(Path({str(COMPLETED_DB)!r}), "
            f"call_id={call_id!r}, caller_identity={caller!r}, "
            f"expected_source_generation={generation!r}); "
            "print(json.dumps(value, sort_keys=True))"
        )
        completed = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", code],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        value = json.loads(completed.stdout)
        self.assertEqual(value["status"], "COMPLETED")
        self.assertEqual(value["payload_status"], "UNAVAILABLE_RESULT_PAYLOAD")
        self.assertEqual(r006.sha256_file(COMPLETED_DB), self.db_sha)
        self.assertEqual(r006.sha256_file(COMPLETED_DB.parent / "state-head.json"), self.head_sha)

    def test_source_pin_is_exact_and_no_authority_effect(self):
        identity = r006.source_identity()
        self.assertEqual(identity["sha256"], r006.R041_SOURCE_SHA256)
        call_id, caller, generation = first_operation(COMPLETED_DB)
        result = r006.read_job_receipt(COMPLETED_DB, call_id=call_id, caller_identity=caller, expected_source_generation=generation)
        self.assertEqual(result["authority_effect"], "NONE")
        self.assertEqual(result["control_plane_effect"], "READ_ONLY")


if __name__ == "__main__":
    unittest.main(verbosity=2)
