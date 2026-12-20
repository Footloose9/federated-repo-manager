"""Regression tests for honest Spartan observational handshakes.

The handshake must never invoke write-classified routes, must measure selected
source stability, must qualify route result integrity, and must not inject authority
fields, and must not depend on the historical bootstrap gate.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import spartan_full_adapter as adapter


def _seal(result: dict) -> dict:
    result["adapter_result_sha256"] = adapter.result_digest(result)
    return result


def _route_result(module: str, action: str, status: str = "PASS") -> dict:
    is_write = (module, action) in adapter.WRITE_ROUTES
    result = {
        "route": f"{module} {action}",
        "process_returncode": 0,
        "is_write_operation": is_write,
        "adapter_status": "SPARTAN_ROUTE_WRITE_COMPLETE" if is_write else "SPARTAN_ROUTE_READ_RESULT",
        "status": status,
    }
    return _seal(result)


class SpartanHandshakeTests(unittest.TestCase):
    def _owner(self, tmp: str) -> Path:
        owner = Path(tmp) / "SPARTAN_300_AGENTS.md"
        owner.write_text("# Original Root M001\n\nOwner direction.\n", encoding="utf-8")
        return owner

    def test_route_sets_are_valid_disjoint_and_handshake_is_read_only(self):
        valid = {(module, action) for module, actions in adapter.ALL_ROUTES.items() for action in actions}
        read = set(adapter.READ_ONLY_ROUTES)
        write = set(adapter.WRITE_ROUTES)
        self.assertTrue(read <= valid)
        self.assertTrue(write <= valid)
        self.assertFalse(read & write)
        self.assertEqual(read | write, valid)
        self.assertTrue(set(adapter.HANDSHAKE_ROUTES) <= read)
        self.assertFalse(set(adapter.HANDSHAKE_ROUTES) & write)
        self.assertNotIn(("source", "status"), read)

    def test_parse_result_does_not_inject_authority_defaults(self):
        parsed = adapter.parse_result('noise\n{"status":"PASS"}\n', "")
        self.assertEqual(parsed, {"status": "PASS"})
        self.assertNotIn("authority_effect", parsed)
        self.assertNotIn("native_root_accepted", parsed)

    def test_run_route_stamps_integrity_digest_and_reports_refusal(self):
        refused = subprocess.CompletedProcess([], 7, stdout='{"status":"FAIL_CLOSED"}\n', stderr="denied")
        with mock.patch.object(adapter, "build_command", return_value=["brain-code"]), \
             mock.patch.object(adapter.subprocess, "run", return_value=refused):
            result = adapter.run_route("models", "status")
        self.assertEqual(result["route"], "models status")
        self.assertEqual(result["process_returncode"], 7)
        self.assertEqual(result["adapter_status"], "SPARTAN_ROUTE_REFUSED")
        self.assertIs(result["is_write_operation"], False)
        self.assertEqual(result["adapter_result_sha256"], adapter.result_digest(result))
        self.assertNotIn("authority_effect", result)
        self.assertNotIn("native_root_accepted", result)

        completed = subprocess.CompletedProcess([], 0, stdout='{"status":"PASS"}\n', stderr="")
        with mock.patch.object(adapter, "build_command", return_value=["brain-code"]), \
             mock.patch.object(adapter.subprocess, "run", return_value=completed):
            write_result = adapter.run_route("models", "selftest")
        self.assertEqual(write_result["adapter_status"], "SPARTAN_ROUTE_WRITE_COMPLETE")
        self.assertIs(write_result["is_write_operation"], True)

    def test_handshake_invokes_only_read_only_routes_and_reports_actual_statuses(self):
        statuses = {
            "models status": "PASS",
            "worktree status": "PASS_REAL_CLONE_TWO_GIT_WORKTREES_PATCH_TEST_ROLLBACK",
            "custody status": "PASS_COLD_VERIFIED_ROOT_BATON_CUSTODY_R005",
            "reviewed status": "PASS_OWNER_LOCAL_REVIEWED_SOURCE_CUSTODY_R006",
            "qa status": "FAIL_CLOSED",
            "worker status": "ANY_CURRENT_STATUS",
        }
        calls = []

        def fake_run(module, action, **kwargs):
            self.assertIn((module, action), adapter.READ_ONLY_ROUTES)
            self.assertNotIn((module, action), adapter.WRITE_ROUTES)
            calls.append((module, action))
            return _route_result(module, action, statuses[f"{module} {action}"])

        with tempfile.TemporaryDirectory() as tmp:
            self._owner(tmp)
            with mock.patch.object(adapter, "run_route", side_effect=fake_run):
                hs = adapter.collect_handshake(root=Path(tmp))

        self.assertEqual(calls, list(adapter.HANDSHAKE_ROUTES))
        self.assertEqual(hs["schema"], adapter.HANDSHAKE_SCHEMA)
        self.assertEqual(hs["scope"], "READ_ONLY_OBSERVATION_NOT_WORK_ADMISSION")
        self.assertEqual(hs["status"], "PASS")
        self.assertEqual(hs["authority_effect"], "NONE")
        self.assertIs(hs["native_root_accepted"], False)
        self.assertEqual(hs["write_routes_invoked"], 0)
        self.assertEqual(hs["protected_effects"], 0)
        self.assertEqual(hs["route_statuses"], statuses)
        self.assertEqual(hs["route_dispositions"], {key: "OBSERVED" for key in statuses})
        self.assertEqual(hs["current_owner_source"]["status"], "VERIFIED_OWNER_LOCAL_SOURCE")
        self.assertEqual(hs["current_owner_source"]["historical_gate_dependency"], "NONE")
        self.assertTrue(hs["current_owner_source"]["stable_during_verification"])
        self.assertEqual(hs["selected_source_modified"], False)
        self.assertEqual(hs["selected_source_measurement"], "MEASURED")
        self.assertEqual(len(hs["selected_sources"]), 2)
        self.assertTrue(hs["observed_at_utc"].endswith("Z"))
        self.assertTrue(hs["completed_at_utc"].endswith("Z"))
        self.assertNotIn("root_mission_priority_gate", str(hs))

    def test_handshake_marks_unqualified_routes_on_detected_defects(self):
        def fake_run(module, action, **kwargs):
            result = _route_result(module, action, "PASS")
            key = f"{module} {action}"
            if key == "models status":
                result["process_returncode"] = 3
                result["adapter_status"] = "SPARTAN_ROUTE_REFUSED"
                return _seal(result)
            if key == "worktree status":
                result["adapter_result_sha256"] = "0" * 64
                return result
            if key == "custody status":
                result["status"] = ""
                return _seal(result)
            if key == "reviewed status":
                result["authority_effect"] = "PROTECTED_EFFECT"
                result["native_root_accepted"] = True
                return _seal(result)
            if key == "qa status":
                result["protected_effects"] = 2
                return _seal(result)
            return result

        with tempfile.TemporaryDirectory() as tmp:
            self._owner(tmp)
            with mock.patch.object(adapter, "run_route", side_effect=fake_run):
                hs = adapter.collect_handshake(root=Path(tmp))

        q = hs["route_qualifications"]
        self.assertEqual(hs["status"], "PARTIAL")
        self.assertIn("PROCESS_RETURNCODE_NONZERO", q["models status"]["reasons"])
        self.assertIn("SPARTAN_ROUTE_REFUSED", q["models status"]["reasons"])
        self.assertIn("ADAPTER_STATUS_NOT_READ_RESULT", q["models status"]["reasons"])
        self.assertIn("RESULT_DIGEST_MISMATCH", q["worktree status"]["reasons"])
        self.assertIn("RESULT_STATUS_MISSING", q["custody status"]["reasons"])
        self.assertIn("ROUTE_AUTHORITY_EFFECT_CLAIMED", q["reviewed status"]["reasons"])
        self.assertIn("ROUTE_NATIVE_ROOT_ACCEPTANCE_CLAIMED", q["reviewed status"]["reasons"])
        self.assertIn("ROUTE_REPORTED_PROTECTED_EFFECTS", q["qa status"]["reasons"])
        self.assertEqual(hs["route_dispositions"]["worker status"], "OBSERVED")
        self.assertEqual(hs["protected_effects"], 2)
        self.assertEqual(hs["write_routes_invoked"], 0)

    def test_handshake_measures_selected_source_modification(self):
        with tempfile.TemporaryDirectory() as tmp:
            owner = self._owner(tmp)

            def mutating_run(module, action, **kwargs):
                if (module, action) == ("models", "status"):
                    owner.write_text(owner.read_text(encoding="utf-8") + "changed mid-handshake\n", encoding="utf-8")
                return _route_result(module, action, "PASS")

            with mock.patch.object(adapter, "run_route", side_effect=mutating_run):
                hs = adapter.collect_handshake(root=Path(tmp))

        self.assertEqual(hs["status"], "PARTIAL")
        self.assertEqual(hs["selected_source_modified"], True)
        self.assertEqual(hs["selected_source_measurement"], "MEASURED")
        self.assertEqual(hs["current_owner_source"]["status"], "SOURCE_CHANGED_DURING_HANDSHAKE")
        self.assertIs(hs["current_owner_source"]["stable_during_verification"], False)
        owner_record = [s for s in hs["selected_sources"] if s["path"].endswith("SPARTAN_300_AGENTS.md")][0]
        self.assertNotEqual(owner_record["before_sha256"], owner_record["after_sha256"])

    def test_handshake_missing_owner_source_is_not_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(adapter, "run_route", side_effect=lambda m, a, **k: _route_result(m, a, "PASS")):
                hs = adapter.collect_handshake(root=Path(tmp))
        self.assertEqual(hs["status"], "PARTIAL")
        self.assertEqual(hs["current_owner_source"]["status"], "NOT_VERIFIED")
        self.assertIn("OWNER_SOURCE_UNREADABLE", hs["current_owner_source"]["reason"])
        self.assertIsNone(hs["selected_source_modified"])
        self.assertEqual(hs["selected_source_measurement"], "UNMEASURED")

    def test_handshake_route_exception_is_unavailable(self):
        def fake_run(module, action, **kwargs):
            if (module, action) == ("qa", "status"):
                raise RuntimeError("SPARTAN_STRUCTURED_RESULT_MISSING:no output")
            return _route_result(module, action, "PASS")

        with tempfile.TemporaryDirectory() as tmp:
            self._owner(tmp)
            with mock.patch.object(adapter, "run_route", side_effect=fake_run):
                hs = adapter.collect_handshake(root=Path(tmp))
        self.assertEqual(hs["route_dispositions"]["qa status"], "UNAVAILABLE")
        self.assertIn("ROUTE_EXCEPTION", hs["route_qualifications"]["qa status"]["reasons"])
        self.assertEqual(hs["status"], "PARTIAL")

    def test_spartan_handshake_cache_is_labeled_and_force_refreshes(self):
        from system import FabricaUltima

        calls = {"n": 0}

        def fake_handshake():
            calls["n"] += 1
            return {
                "status": "PASS",
                "observed_at_utc": "2026-12-20T00:00:00Z",
                "source_sha256": "A" * 64,
                "adapter_sha256": "B" * 64,
            }

        dummy = types.SimpleNamespace(spartan={
            "available": True,
            "handshake": fake_handshake,
            "_handshake_cached": None,
            "_handshake_cached_at": None,
        })
        first = FabricaUltima.spartan_handshake(dummy)
        second = FabricaUltima.spartan_handshake(dummy)
        third = FabricaUltima.spartan_handshake(dummy, force_refresh=True)

        self.assertEqual(calls["n"], 2)
        self.assertIs(first["cache"]["hit"], False)
        self.assertEqual(first["cache"]["validity"], "FRESH_OBSERVATION")
        self.assertTrue(first["cache"]["cached_at_utc"].endswith("Z"))
        self.assertEqual(first["cache"]["source_sha256"], "A" * 64)
        self.assertEqual(first["cache"]["adapter_sha256"], "B" * 64)
        self.assertIs(second["cache"]["hit"], True)
        self.assertEqual(second["cache"]["validity"], "CACHED_OBSERVATION_NOT_REFRESHED")
        self.assertEqual(second["cache"]["observed_at_utc"], "2026-12-20T00:00:00Z")
        self.assertEqual(second["cache"]["cached_at_utc"], first["cache"]["cached_at_utc"])
        self.assertIs(third["cache"]["hit"], False)


if __name__ == "__main__":
    unittest.main()
