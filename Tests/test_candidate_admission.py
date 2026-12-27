"""Fail-closed candidate admission and its live effect-guard seam."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core import effect_guard
from Core.control_plane.candidate_admission import (
    CandidateAdmissionDenied,
    require_candidate_admission,
)
from Core.control_plane.candidate_quarantine import (
    append_quarantine_evidence,
    build_quarantine_evidence,
)
from Core.control_plane.transition_assurance import project_failure_learning

NOW = "2026-10-01T06:30:00Z"
TIME = {"observed_at_utc": "2026-10-01T06:00:00Z", "expires_at_utc": "2026-10-01T07:00:00Z"}


def provenance(candidate_ref="candidate:a", fingerprint="inputs:exact"):
    return {
        "candidate_ref": candidate_ref,
        "candidate_commit": "a" * 40,
        "candidate_tree": "b" * 40,
        "base_commit": "c" * 40,
        "worker_id": "worker:a",
        "session_id": "session:a",
        "lane_id": "lane:a",
        "input_fingerprint": fingerprint,
        "known_good_predecessor": "previous:known-good",
        "unlock_condition": "actual-identity-access",
        "safe_retry_boundary": "identity:service",
        "retry_policy": "REVALIDATE_AFTER_BOUND_UNLOCK",
        "dependency_state": {"artifact": "ACCESS_DENIED"},
        "evidence_refs": ["source:immutable", "attempt:fixture"],
    }


def validation(**overrides):
    p = provenance()
    value = {
        **TIME,
        "passed": True,
        "currentness": "EXACT_CURRENT",
        "evidence_refs": ["validation:exact"],
        "candidate_ref": p["candidate_ref"],
        "candidate_commit": p["candidate_commit"],
        "input_fingerprint": p["input_fingerprint"],
        "retry_boundary": p["safe_retry_boundary"],
        "condition": p["unlock_condition"],
    }
    value.update(overrides)
    return value


def promotable_event():
    return build_quarantine_evidence(
        provenance=provenance(), state="PROMOTABLE", validation=validation(), now_utc=NOW
    )


def failed_event():
    p = provenance()
    incident = {
        **{k: p[k] for k in (
            "candidate_ref", "input_fingerprint", "known_good_predecessor",
            "unlock_condition", "safe_retry_boundary", "evidence_refs")},
        "object_id": "incident:access",
        "failure_signature": "EXECUTION_ACCESS_DENIED",
        "attempt_ref": "attempt:a",
        "durable_ref": "artifact:receipt",
    }
    receipt = project_failure_learning(
        incident=incident,
        causal_edges=[{
            "cause": "execution:identity", "effect": incident["object_id"],
            "confidence": "PROVEN", "evidence_refs": ["evidence:actual-identity"],
        }],
        prevention={"now_utc": NOW},
    )
    return build_quarantine_evidence(
        provenance=provenance(), state="QUARANTINED_FAILED",
        failure_learning=receipt, now_utc=NOW,
    )


def request(root):
    return {
        "evidence_dir": str(root),
        "candidate_ref": "candidate:a",
        "input_fingerprint": "inputs:exact",
        "retry_boundary": "identity:service",
        "now_utc": NOW,
        "candidate_commit": "a" * 40,
        "candidate_tree": "b" * 40,
    }


class CandidateAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.result = append_quarantine_evidence(evidence_dir=self.root, event=promotable_event())
        self.assertEqual(self.result["status"], "PASS")

    def tearDown(self):
        self.folder.cleanup()

    def test_promotable_candidate_is_allowed_analysis_only(self):
        facets = require_candidate_admission(**request(self.root))
        self.assertEqual(facets["status"], "ALLOWED")
        self.assertEqual(facets["state"], "PROMOTABLE")
        self.assertEqual(facets["authority_effect"], "NONE")
        self.assertEqual(facets["control_plane_effect"], "ANALYSIS_ONLY")
        self.assertFalse(facets["mutation_performed"])

    def test_missing_evidence_is_blocked(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(CandidateAdmissionDenied) as ctx:
                require_candidate_admission(**request(empty))
        self.assertEqual(ctx.exception.reason, "candidate_evidence_no_evidence")

    def test_wrong_candidate_is_blocked(self):
        req = request(self.root)
        req["candidate_ref"] = "candidate:other"
        with self.assertRaises(CandidateAdmissionDenied) as ctx:
            require_candidate_admission(**req)
        self.assertTrue(ctx.exception.reason.startswith("candidate_evidence_"))

    def test_commit_mismatch_is_blocked(self):
        req = request(self.root)
        req["candidate_commit"] = "d" * 40
        with self.assertRaises(CandidateAdmissionDenied) as ctx:
            require_candidate_admission(**req)
        self.assertEqual(ctx.exception.reason, "candidate_commit_mismatch")

    def test_retry_boundary_mismatch_is_blocked(self):
        req = request(self.root)
        req["retry_boundary"] = "identity:caller"
        with self.assertRaises(CandidateAdmissionDenied) as ctx:
            require_candidate_admission(**req)
        self.assertEqual(ctx.exception.reason, "candidate_retry_boundary_mismatch")

    def test_failed_candidate_is_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            append_quarantine_evidence(evidence_dir=folder, event=failed_event())
            with self.assertRaises(CandidateAdmissionDenied) as ctx:
                require_candidate_admission(**request(folder))
        self.assertEqual(ctx.exception.reason, "candidate_state_not_promotable:QUARANTINED_FAILED")

    def test_tampered_evidence_is_blocked(self):
        path = next(self.root.glob("quarantine-*.json"))
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["state"] = "PROMOTED"
        path.write_text(json.dumps(obj), encoding="utf-8")
        with self.assertRaises(CandidateAdmissionDenied) as ctx:
            require_candidate_admission(**request(self.root))
        self.assertIn("EVIDENCE_DIGEST_INVALID", ctx.exception.reason)

    def test_duplicate_evidence_is_ambiguous_and_blocked(self):
        duplicate = build_quarantine_evidence(
            provenance=provenance(), state="STAGED", now_utc=NOW
        )
        append_quarantine_evidence(evidence_dir=self.root, event=duplicate)
        with self.assertRaises(CandidateAdmissionDenied) as ctx:
            require_candidate_admission(**request(self.root))
        self.assertEqual(ctx.exception.reason, "candidate_evidence_ambiguous")

    def test_exact_replay_append_is_idempotent_and_still_allowed(self):
        replay = append_quarantine_evidence(evidence_dir=self.root, event=promotable_event())
        self.assertEqual(replay["publication_state"], "ALREADY_PRESENT")
        self.assertEqual(len(list(self.root.glob("quarantine-*.json"))), 1)
        self.assertEqual(require_candidate_admission(**request(self.root))["status"], "ALLOWED")


class EffectGuardCandidateBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        append_quarantine_evidence(evidence_dir=self.root, event=promotable_event())
        self.engine = mock.Mock()
        self.engine.is_protected.return_value = True
        self.engine.decide.return_value = (
            True, "quorum_attestation_verified",
            {"IDENTITY": "witness", "round_digest": "r"},
        )
        self.modules = mock.patch.dict(
            sys.modules, {"engine_state": mock.Mock(protected_effect_engine=self.engine)}
        )
        self.modules.start()

    def tearDown(self):
        self.modules.stop()
        self.folder.cleanup()

    def test_allowed_candidate_reaches_witness_and_keeps_admission_facet(self):
        for action in ("execute.legacy_code", "apply.restoration_to_live"):
            facets = effect_guard.require_witness(
                action, "candidate:a", params_digest="d",
                candidate_admission=request(self.root),
            )
            self.assertEqual(facets["candidate_admission"]["status"], "ALLOWED")
            self.assertEqual(facets["IDENTITY"], "witness")
        self.assertEqual(self.engine.decide.call_count, 2)

    def test_missing_admission_denies_before_witness(self):
        with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
            effect_guard.require_witness("execute.legacy_code", "candidate:a", params_digest="d")
        self.assertEqual(ctx.exception.reason, "candidate_admission_required")
        self.engine.decide.assert_not_called()

    def test_failed_candidate_denies_before_witness(self):
        with tempfile.TemporaryDirectory() as folder:
            append_quarantine_evidence(evidence_dir=folder, event=failed_event())
            req = request(folder)
            with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
                effect_guard.require_witness(
                    "execute.legacy_code", "candidate:a",
                    params_digest="d", candidate_admission=req,
                )
        self.assertEqual(ctx.exception.reason, "candidate_state_not_promotable:QUARANTINED_FAILED")
        self.engine.decide.assert_not_called()

    def test_tampered_candidate_denies_before_witness(self):
        path = next(self.root.glob("quarantine-*.json"))
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["state"] = "PROMOTED"
        path.write_text(json.dumps(obj), encoding="utf-8")
        with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
            effect_guard.require_witness(
                "apply.restoration_to_live", "candidate:a",
                params_digest="d", candidate_admission=request(self.root),
            )
        self.assertIn("EVIDENCE_DIGEST_INVALID", ctx.exception.reason)
        self.engine.decide.assert_not_called()

    def test_unrelated_action_does_not_require_candidate_admission(self):
        facets = effect_guard.require_witness("delete.any", "plan:abc", params_digest="d")
        self.assertEqual(facets["IDENTITY"], "witness")
        self.assertNotIn("candidate_admission", facets)


if __name__ == "__main__":
    unittest.main()
