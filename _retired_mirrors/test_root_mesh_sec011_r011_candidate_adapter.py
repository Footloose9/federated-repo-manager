from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from root_mesh_signed_delta_candidate_adapter_r001 import CandidateOfflineDeltaReceiver
from root_mesh_signed_delta_poc_r001 import build_envelope, make_identity


class Sec011CandidateAdapterR011Tests(unittest.TestCase):
    def setUp(self):
        self.sender_key, self.sender = make_identity()
        _, self.receiver = make_identity()
        self.now = 1_700_000_000

    def _make(self, receiver: CandidateOfflineDeltaReceiver):
        return build_envelope(
            self.sender_key,
            origin_peer=self.sender,
            destination_peer=self.receiver,
            predecessor_head=receiver.head,
            delta={"kind": "RESULT_HASH", "value": "candidate-adapter", "authority_effect": "NONE"},
            created_at=self.now,
            expires_at=self.now + 300,
            envelope_nonce="r011-candidate-adapter",
        )

    def test_valid_envelope_delegates_to_unchanged_receiver(self):
        with tempfile.TemporaryDirectory() as temp:
            receiver = CandidateOfflineDeltaReceiver(Path(temp) / "receiver.json", self.receiver)
            envelope = self._make(receiver)
            result = receiver.deliver(envelope, now=self.now)
            self.assertEqual(result["status"], "APPLIED_NONCANONICAL_TEST_STATE")
            self.assertEqual(receiver.state.get("authority_effect"), None)

    def test_malformed_authorization_is_rejected_without_head_change(self):
        with tempfile.TemporaryDirectory() as temp:
            receiver = CandidateOfflineDeltaReceiver(Path(temp) / "receiver.json", self.receiver)
            envelope = self._make(receiver)
            envelope["authorization"] = []
            initial_head = receiver.head
            result = receiver.deliver(envelope, now=self.now)
            self.assertEqual(result["reason"], "MALFORMED_AUTHORIZATION")
            self.assertEqual(receiver.head, initial_head)

    def test_malformed_container_is_rejected_without_state_change(self):
        with tempfile.TemporaryDirectory() as temp:
            receiver = CandidateOfflineDeltaReceiver(Path(temp) / "receiver.json", self.receiver)
            initial_head = receiver.head
            result = receiver.deliver(None, now=self.now)
            self.assertEqual(result["reason"], "MALFORMED_ENVELOPE")
            self.assertEqual(receiver.head, initial_head)


if __name__ == "__main__":
    unittest.main()
