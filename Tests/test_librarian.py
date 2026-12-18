"""Tests for Librarian faculty."""
import tempfile
import unittest
from Core.semantics import Observation, EvidenceState
from Core.content_store import ContentStore
from Core.events import Event, EventKind, EventBus
from Faculties.librarian import Librarian, IndexEntry, RetrievalResult, create_librarian


class TestLibrarian(unittest.TestCase):
    """Librarian contract tests."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = ContentStore(self.tmpdir)
        self.bus = EventBus()
        self.librarian = create_librarian(self.store, self.bus)

    def _make_observation(self, subject: str, material: dict | None = None) -> Observation:
        if material is None:
            material = {"claim": "test_claim", "scope": {}, "claim_subject": "test",
                        "supporting": [], "opposing": [], "evidence_state": "support_only"}
        return Observation(subject, material)

    def _store_observation(self, obs: Observation):
        """Helper to store an observation and return the ContentKey."""
        import json
        from pathlib import Path
        with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".json") as f:
            json.dump({"subject": obs.subject, "material": obs.material}, f)
            temp_path = Path(f.name)
        key = self.store.put(temp_path)
        temp_path.unlink()
        return key

    def test_qualify_without_evidence_is_unverified(self):
        result = self.librarian.verify_qualified_equivalence(
            self._make_observation("first", {"value": 1}),
            self._make_observation("second", {"value": 2}),
        )
        self.assertIs(result["qualified"], False)
        self.assertEqual(result["reason"], "qualification_evidence_unavailable")
        self.assertEqual(result["details"]["state"], "unverified")

    def test_qualify_does_not_treat_matching_claims_as_proof(self):
        result = self.librarian.verify_qualified_equivalence(
            self._make_observation("first", {"value": 1}),
            self._make_observation("second", {"value": 1}),
            lineage_a=["asserted"], lineage_b=["asserted"],
            producer_contract_a={"asserted": True},
            producer_contract_b={"asserted": True}, gadfly_suite=object(),
        )
        self.assertIs(result["qualified"], False)
        self.assertEqual(result["details"]["unverified_gates"],
                         ["structural", "causal", "producer", "adversarial"])

    def test_index_observation(self):
        obs = self._make_observation("test_subject", {"claim": "claim1", "evidence_state": "support_only"})
        key = self._store_observation(obs)

        entry = self.librarian.index_observation(obs, key)

        self.assertIsInstance(entry, IndexEntry)
        self.assertEqual(entry.subject, "test_subject")
        self.assertEqual(entry.claim, "claim1")
        self.assertEqual(entry.evidence_state, EvidenceState.SUPPORT_ONLY)

        # Check event was published
        events = self.bus.history(kind=EventKind.INDEXED)
        self.assertEqual(len(events), 1)

    def test_recover_by_subject(self):
        obs1 = self._make_observation("test_subject", {"claim": "claim1", "evidence_state": "support_only"})
        obs2 = self._make_observation("test_subject", {"claim": "claim2", "evidence_state": "opposition_only"})
        obs3 = self._make_observation("other_subject", {"claim": "claim3", "evidence_state": "mixed"})

        for obs in [obs1, obs2, obs3]:
            key = self._store_observation(obs)
            self.librarian.index_observation(obs, key)

        recovered = self.librarian.recover_by_subject("test_subject")
        self.assertEqual(len(recovered), 2)
        self.assertEqual(recovered[0].claim, "claim1")
        self.assertEqual(recovered[1].claim, "claim2")

        # Check event
        events = self.bus.history(kind=EventKind.RECOVERED, subject="test_subject")
        self.assertEqual(len(events), 1)

    def test_recover_by_fingerprint(self):
        obs = self._make_observation("test_subject", {"claim": "claim1", "evidence_state": "support_only"})
        key = self._store_observation(obs)

        entry = self.librarian.index_observation(obs, key)
        recovered = self.librarian.recover_by_fingerprint(obs.material_fingerprint)

        self.assertIsNotNone(recovered)
        self.assertEqual(recovered.material_fingerprint, obs.material_fingerprint)

    def test_restore_observation(self):
        obs = self._make_observation("test_subject", {"claim": "claim1", "evidence_state": "support_only"})
        key = self._store_observation(obs)

        self.librarian.index_observation(obs, key)
        restored = self.librarian.restore_observation(key)

        self.assertIsNotNone(restored)
        self.assertEqual(restored.subject, "test_subject")
        self.assertEqual(restored.material["claim"], "claim1")

    def test_query_by_claim_text(self):
        obs1 = self._make_observation("s1", {"claim": "the quick brown fox", "evidence_state": "support_only"})
        obs2 = self._make_observation("s2", {"claim": "the lazy dog", "evidence_state": "support_only"})
        obs3 = self._make_observation("s3", {"claim": "something else", "evidence_state": "support_only"})

        for obs in [obs1, obs2, obs3]:
            key = self._store_observation(obs)
            self.librarian.index_observation(obs, key)

        result = self.librarian.query("fox")
        self.assertEqual(result.total_matches, 1)
        self.assertEqual(result.entries[0].claim, "the quick brown fox")

        result = self.librarian.query("the")
        self.assertEqual(result.total_matches, 2)

    def test_query_by_evidence_state(self):
        obs1 = self._make_observation("s1", {"claim": "claim1", "evidence_state": "support_only"})
        obs2 = self._make_observation("s2", {"claim": "claim2", "evidence_state": "opposition_only"})
        obs3 = self._make_observation("s3", {"claim": "claim3", "evidence_state": "mixed"})

        for obs in [obs1, obs2, obs3]:
            key = self._store_observation(obs)
            self.librarian.index_observation(obs, key)

        result = self.librarian.query("", evidence_state=EvidenceState.SUPPORT_ONLY)
        self.assertEqual(result.total_matches, 1)
        self.assertEqual(result.entries[0].evidence_state, EvidenceState.SUPPORT_ONLY)

    def test_get_frontier(self):
        obs1 = self._make_observation("s1", {"claim": "claim1", "evidence_state": "support_only"})
        obs2 = self._make_observation("s2", {"claim": "claim2", "evidence_state": "support_only"})
        obs3 = self._make_observation("s3", {"claim": "claim3", "evidence_state": "support_only"})

        for obs in [obs1, obs2, obs3]:
            key = self._store_observation(obs)
            self.librarian.index_observation(obs, key)

        frontier = self.librarian.get_frontier(limit=2)
        self.assertEqual(len(frontier), 2)
        # Should be most recent first (obs3, obs2)
        self.assertEqual(frontier[0].claim, "claim3")
        self.assertEqual(frontier[1].claim, "claim2")


if __name__ == "__main__":
    unittest.main()
