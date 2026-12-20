from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import root_job_session_list_r001 as target


WORK = Path(__file__).resolve().parent
FIXTURE_ROOT = WORK / "row25-fixture-parent"
SCOPE = {
    "actor_id": "actor:synthetic-owner",
    "device_id": "device:launchpad-fixture",
    "transport_id": "transport:local-stdio-fixture",
    "purpose": "row25-session-metadata",
}
NOW = 1_800_000_000_000_000_000
GENERATION = 17


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def request(request_id: str = "REQ-ROW25-001") -> dict:
    return {"request_id": request_id, "caller_scope": dict(SCOPE), "generation": GENERATION, "max_age_ns": 300_000_000_000}


def snapshot(*, observations=None, events=None, owned_jobs=None, observed_at=NOW - 1_000_000_000, generation=GENERATION, scope=None):
    return {
        "schema": target.SOURCE_SCHEMA,
        "generation": generation,
        "caller_scope": dict(SCOPE if scope is None else scope),
        "observed_at_ns": observed_at,
        "events": list(events if events is not None else []),
        "observations": list(observations if observations is not None else []),
        "owned_jobs": list(owned_jobs if owned_jobs is not None else []),
    }


def m057_event(kind: str, utc: int, **extra):
    return {"schema": target.M057_SCHEMA, "utc_ns": utc, "event": kind, **extra}


def observation(session_id="S-A", pid=4012, creation=987654321, state="WAITING", observed=NOW - 500_000_000, scope=None):
    return {
        "event": "SESSION_OBSERVATION_V1",
        "session_id": session_id,
        "pid": pid,
        "creation_time_ns": creation,
        "executable_identity": "opaque:fixture-image-identity-001",
        "state": state,
        "observed_at_ns": observed,
        "runtime_ms": 250,
        "generation": GENERATION,
        "caller_scope": dict(SCOPE if scope is None else scope),
    }


def job(job_id="0123456789abcdef01234567", pid=4012):
    return {
        "job_id": job_id,
        "workload": "delayed_probe",
        "pid_observed": pid,
        "running": True,
        "exit_code": None,
        "started_ns": NOW - 5_000_000_000,
        "ended_ns": None,
        "timed_out": False,
    }


class Row25Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FIXTURE_ROOT.mkdir(exist_ok=True)
        cls.owner_name = subprocess.check_output(["whoami"], text=True).strip()
        cls.fixture_dir = Path(tempfile.mkdtemp(prefix="row25-", dir=str(FIXTURE_ROOT)))
        subprocess.run(
            ["icacls", str(cls.fixture_dir), "/inheritance:r", "/grant:r", f"{cls.owner_name}:(OI)(CI)F", "SYSTEM:(OI)(CI)F", "BUILTIN\\Administrators:(OI)(CI)F"],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.source_path = cls.fixture_dir / "session-source.json"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.fixture_dir, ignore_errors=True)

    def write_source(self, value):
        raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.source_path.write_bytes(raw)
        subprocess.run(
            ["icacls", str(self.source_path), "/inheritance:r", "/grant:r", f"{self.owner_name}:F", "SYSTEM:F", "BUILTIN\\Administrators:F"],
            check=True,
            capture_output=True,
            text=True,
        )
        return digest_bytes(raw)

    def invoke(self, value, request_id="REQ-ROW25-001", now=NOW):
        digest = self.write_source(value)
        return target.list_sessions_from_source(str(self.source_path), digest, request(request_id), now_ns=now)

    def test_m057_unbound_start_stop_never_form_active_session(self):
        out = self.invoke(snapshot(events=[
            m057_event("LOCAL_SESSION_STARTED", NOW - 3_000_000_000, session="opaque-start"),
            m057_event("LOCAL_SESSION_STOPPED", NOW - 1_000_000_000, job_count=1),
        ]), request_id="REQ-ROW25-000")
        self.assertEqual(out["observed_sessions"], [])
        self.assertEqual(out["historical_receipts"]["session_binding"], "M057_START_ONLY;STOP_UNBOUND")
        self.assertIn("M057_SESSION_STOP_HAS_NO_SESSION_ID_AND_CANNOT_CLOSE_A_SESSION", out["unknowns"])

    def test_complete_observation_and_owned_job_are_separate(self):
        out = self.invoke(snapshot(observations=[observation()], owned_jobs=[job()]))
        self.assertEqual(out["observed_sessions"][0]["identity_complete"], True)
        self.assertEqual(out["owned_job_metadata"][0]["scope"], "CURRENT_M057_SESSION_OWNED_JOBS_ONLY")
        rendered = json.dumps(out).lower()
        self.assertNotIn("stdout", rendered)
        self.assertNotIn("stderr", rendered)
        self.assertNotIn("cmd.exe", rendered)

    def test_incomplete_identity_fails_closed(self):
        bad = observation()
        bad.pop("creation_time_ns")
        with self.assertRaises(target.Refused):
            self.invoke(snapshot(observations=[bad]))

    def test_pid_reuse_or_identity_change_fails_closed(self):
        changed = observation(session_id="S-A", creation=987654322)
        with self.assertRaises(target.Refused):
            self.invoke(snapshot(observations=[observation(), changed]))

    def test_scope_and_generation_mismatch_fail_closed(self):
        with self.assertRaises(target.Refused):
            self.invoke(snapshot(scope={**SCOPE, "device_id": "device:other"}), request_id="REQ-ROW25-002")
        with self.assertRaises(target.Refused):
            self.invoke(snapshot(generation=18), request_id="REQ-ROW25-003")

    def test_stale_observation_fails_closed(self):
        with self.assertRaises(target.Refused):
            self.invoke(snapshot(observations=[observation(observed=NOW - 301_000_000_000)]), request_id="REQ-ROW25-004")

    def test_deterministic_order_and_duplicate_job_refusal(self):
        out = self.invoke(snapshot(observations=[observation("S-Z", 2), observation("S-A", 1)], owned_jobs=[job("fedcba9876543210fedcba98", 2), job()]), request_id="REQ-ROW25-005")
        self.assertEqual([x["session_id"] for x in out["observed_sessions"]], ["S-A", "S-Z"])
        self.assertEqual([x["job_id"] for x in out["owned_job_metadata"]], sorted(x["job_id"] for x in out["owned_job_metadata"]))
        with self.assertRaises(target.Refused):
            self.invoke(snapshot(owned_jobs=[job(), job()]), request_id="REQ-ROW25-006")

    def test_replay_and_malformed_raw_fields_fail_closed(self):
        value = snapshot(observations=[observation()])
        self.invoke(value, request_id="REQ-ROW25-007")
        with self.assertRaises(target.Refused):
            self.invoke(value, request_id="REQ-ROW25-007")
        malformed = observation()
        malformed["raw_output"] = "must-not-enter-contract"
        with self.assertRaises(target.Refused):
            self.invoke(snapshot(observations=[malformed]), request_id="REQ-ROW25-008")

    def test_source_digest_and_remote_path_refuse(self):
        value = snapshot()
        digest = self.write_source(value)
        with self.assertRaises(target.Refused):
            target.list_sessions_from_source(str(self.source_path), "0" * 64, request("REQ-ROW25-009"), now_ns=NOW)
        with self.assertRaises(target.Refused):
            target.list_sessions_from_source(r"\\server\share\session-source.json", digest, request("REQ-ROW25-010"), now_ns=NOW)

    def test_cold_process_recovery_is_deterministic(self):
        value = snapshot(observations=[observation()], events=[m057_event("LOCAL_SESSION_STARTED", NOW - 1_000_000_000, session="opaque-start")])
        digest = self.write_source(value)
        code = (
            "import json,sys; from pathlib import Path; "
            "sys.path.insert(0,sys.argv[1]); import root_job_session_list_r001 as m; "
            "scope=" + repr(SCOPE) + "; req={'request_id':'REQ-COLD-001','caller_scope':scope,'generation':17,'max_age_ns':300000000000}; "
            "out=m.list_sessions_from_source(sys.argv[2],sys.argv[3],req,now_ns=1800000000000000000); "
            "print(json.dumps({'schema':out['schema'],'sessions':out['observed_sessions'],'receipts':out['historical_receipts']},sort_keys=True))"
        )
        completed = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code, str(WORK), str(self.source_path), digest], capture_output=True, text=True, check=True)
        data = json.loads(completed.stdout)
        self.assertEqual(data["schema"], target.SCHEMA)
        self.assertEqual(data["sessions"][0]["session_id"], "S-A")

    def test_source_pins_and_no_authority_effect(self):
        pins = target.verify_source_pins()
        self.assertTrue(all(item["match"] for item in pins.values()))
        out = self.invoke(snapshot(observations=[observation()]), request_id="REQ-ROW25-011")
        self.assertFalse(out["vendor_parity_qualified"])
        self.assertIn("CALLER_IS_OWNER_LOCAL_SCOPE_ASSERTION_NOT_ROOT_AUTHENTICATION", out["unknowns"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
