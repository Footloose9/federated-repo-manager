#!/usr/bin/env python3
import unittest

from root_r038_privacy_scoped_source_integration_r001 import (
    FAIL_CLOSED,
    ROOT_PRIVACY,
    SHARED_PRIVACY,
    SOURCE_PINS,
    validate_private_scope,
    verify_source_pins,
)


class PrivacyScopedSourceIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.actor = "ACTOR:PROJECT_BRAIN_CONTROL_PLANE:001"
        self.subject = "SUBJECT:PROJECT_BRAIN_CONSCIOUSNESS:001"
        self.domain = "PROJECT_BRAIN_SELF_MODEL"
        self.grant = {
            "grant_id": "PB_GRANT:RETRIEVE:TEST",
            "actor_id": self.actor,
            "subject_id": self.subject,
            "domain_id": self.domain,
            "capability": "RETRIEVE",
            "status": "ACTIVE",
        }

    def test_existing_producer_pins_and_markers_pass(self):
        self.assertEqual("PASS", verify_source_pins()["status"])

    def test_shared_default_does_not_authorize_private_root(self):
        out = validate_private_scope(
            privacy_classes=SHARED_PRIVACY,
            authority_rows=[self.grant],
            actor_id=self.actor,
            subject_id=self.subject,
            domains=[self.domain],
        )
        self.assertEqual(FAIL_CLOSED, out["status"])
        self.assertEqual("PRIVATE_SCOPE_NOT_DECLARED", out["reason"])

    def test_explicit_private_scope_requires_current_grant(self):
        out = validate_private_scope(
            privacy_classes=ROOT_PRIVACY,
            authority_rows=[self.grant],
            actor_id=self.actor,
            subject_id=self.subject,
            domains=[self.domain],
        )
        self.assertEqual("PASS", out["status"])

    def test_wrong_subject_is_denied(self):
        out = validate_private_scope(
            privacy_classes=ROOT_PRIVACY,
            authority_rows=[self.grant],
            actor_id=self.actor,
            subject_id="SUBJECT:OTHER",
            domains=[self.domain],
        )
        self.assertEqual(FAIL_CLOSED, out["status"])
        self.assertEqual("PRIVATE_RETRIEVE_SCOPE_NOT_AUTHORIZED", out["reason"])

    def test_wrong_domain_is_denied(self):
        out = validate_private_scope(
            privacy_classes=ROOT_PRIVACY,
            authority_rows=[self.grant],
            actor_id=self.actor,
            subject_id=self.subject,
            domains=["PROJECT_BRAIN_OTHER"],
        )
        self.assertEqual(FAIL_CLOSED, out["status"])

    def test_revoked_grant_is_denied(self):
        revoked = dict(self.grant, status="REVOKED")
        out = validate_private_scope(
            privacy_classes=ROOT_PRIVACY,
            authority_rows=[revoked],
            actor_id=self.actor,
            subject_id=self.subject,
            domains=[self.domain],
        )
        self.assertEqual(FAIL_CLOSED, out["status"])

    def test_missing_domain_grant_is_denied(self):
        out = validate_private_scope(
            privacy_classes=ROOT_PRIVACY,
            authority_rows=[dict(self.grant, domain_id="PROJECT_BRAIN_OTHER")],
            actor_id=self.actor,
            subject_id=self.subject,
            domains=[self.domain],
        )
        self.assertEqual(FAIL_CLOSED, out["status"])

    def test_only_active_retrieve_grants_are_accepted(self):
        rows = [dict(self.grant, capability="EXPORT"), dict(self.grant, status="EXPIRED")]
        out = validate_private_scope(
            privacy_classes=ROOT_PRIVACY,
            authority_rows=rows,
            actor_id=self.actor,
            subject_id=self.subject,
            domains=[self.domain],
        )
        self.assertEqual(FAIL_CLOSED, out["status"])


if __name__ == "__main__":
    unittest.main()
