"""Quorum tests for the four-vertex mutual-witness round (synthetic keys only)."""
import copy
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from Core.mutual_witness import checkpoint, crypto, registry
from Core.mutual_witness.errors import (
    ChallengeMismatch, CosignatureInvalid, CosignatureMissing, DuplicateVertex,
    ForkError, KeyWindowViolation, QuorumNotMet, RollbackError,
)
from Core.mutual_witness.quorum import make_bundle, verify_quorum
from Core.mutual_witness.state import LedgerState


class Fixture:
    def __init__(self, same_domain=False, threshold=3, min_hw=1, key_windows=None):
        self.root = crypto.Signer.generate()
        self.entries = [
            ("hw1", "d-hw", "hardware", "a" * 64),
            ("sw1", "d-a", "software", None),
            ("sw2", "d-b", "software", None),
        ]
        windows = key_windows or {}
        for v, dom, rt, ev in self.entries:
            self.__dict__[v] = crypto.Signer.generate()
        self.hw1 = crypto.Signer.generate()
        self.sw1 = crypto.Signer.generate()
        self.sw2 = crypto.Signer.generate()
        self.sw3 = crypto.Signer.generate()
        self.specs = [
            ("hw1", self.hw1, "d-hw", "hardware", "b" * 64),
            ("sw1", self.sw1, "d-a", "software", None),
            ("sw2", self.sw2, "d-b", "software", None),
            ("sw3", self.sw3, "d-a" if same_domain else "d-c", "software", None),
        ]
        reg_entries = []
        for vertex, signer, domain, root_type, evidence in self.specs:
            lo, hi = windows.get(vertex, (1, None))
            reg_entries.append(dict(signer=signer, vertex=vertex, fault_domain=domain,
                                    root_type=root_type, evidence_digest=evidence,
                                    valid_seq_from=lo, valid_seq_to=hi))
        raw = registry.build_registry(self.root, {"threshold": threshold,
                                                   "min_hardware_domains": min_hw},
                                      reg_entries)
        self.raw = raw
        self.reg = registry.parse_registry(raw, self.root.pub_raw)
        self.signers = {"hw1": self.hw1, "sw1": self.sw1, "sw2": self.sw2, "sw3": self.sw3}
        self.payload = {"kind": "test-round"}
        self.challenge = "c" * 64

    def round(self, state=None, seq=1, challenge=None, payload=None, omit=(), extra=None,
              stale_sig=False):
        challenge = challenge or self.challenge
        payload = payload if payload is not None else self.payload
        cps = {}
        for vertex, signer in self.signers.items():
            prev = state.head(vertex).digest if state is not None else None
            cps[vertex] = checkpoint.make_checkpoint(
                signer, vertex, seq, prev, payload, challenge,
                "2026-12-25T00:00:00Z")
        bundles = []
        for target in self.signers:
            cosigs = []
            for other, osigner in self.signers.items():
                if other == target or other in omit:
                    continue
                cs = checkpoint.make_cosignature(osigner, other, seq, cps[target],
                                                 challenge, "2026-12-25T00:00:00Z")
                if stale_sig and other == "sw1":
                    cs = dict(cs)
                    cs["issued_utc"] = "2026-12-24T00:00:00Z"
                cosigs.append(cs)
            if extra and target in extra:
                cosigs = extra[target]
            bundles.append(make_bundle(cps[target], payload, cosigs))
        return bundles, cps


class QuorumTests(unittest.TestCase):
    def test_approved_nominal_and_no_mutation_without_commit(self):
        fx = Fixture()
        bundles, _ = fx.round()
        state = LedgerState()
        r = verify_quorum(fx.reg, fx.challenge, bundles, state=state, commit=False)
        self.assertTrue(r.approved)
        self.assertEqual(r.vertices, ("hw1", "sw1", "sw2", "sw3"))
        self.assertEqual(r.hardware_domains, ("d-hw",))
        self.assertEqual(state.head("hw1").seq, 0)

    def test_commit_advances_all_heads(self):
        fx = Fixture()
        bundles, _ = fx.round()
        state = LedgerState()
        r = verify_quorum(fx.reg, fx.challenge, bundles, state=state, commit=True)
        self.assertTrue(r.approved)
        for v in fx.signers:
            self.assertEqual(state.head(v).seq, 1)

    def test_missing_cosignature_refused(self):
        fx = Fixture()
        bundles, cps = fx.round()
        # hw1's bundle gets no cosignatures at all
        bundles = [make_bundle(b["checkpoint"], b["payload"], [])
                   if b["checkpoint"]["vertex"] == "hw1" else b for b in bundles]
        with self.assertRaises(CosignatureMissing):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_same_domain_cosignature_is_ignored(self):
        fx = Fixture(same_domain=True)
        bundles, cps = fx.round()
        # sw1 only cosigned by sw3 (same parent domain d-a); others removed
        for b in bundles:
            if b["checkpoint"]["vertex"] == "sw1":
                b["cosignatures"] = [c for c in b["cosignatures"] if c["vertex"] == "sw3"]
        with self.assertRaises(CosignatureMissing):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_self_cosignature_refused(self):
        fx = Fixture()
        bundles, cps = fx.round()
        for b in bundles:
            if b["checkpoint"]["vertex"] == "hw1":
                cs = checkpoint.make_cosignature(fx.hw1, "hw1", 1, cps["hw1"],
                                                 fx.challenge, "2026-12-25T00:00:00Z")
                b["cosignatures"].append(cs)
        with self.assertRaises(CosignatureInvalid):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_phone_offline_three_vertex_round_still_meets_policy(self):
        fx = Fixture()
        bundles, _ = fx.round()
        bundles = [b for b in bundles if b["checkpoint"]["vertex"] != "sw3"]
        for b in bundles:
            b["cosignatures"] = [c for c in b["cosignatures"] if c["vertex"] != "sw3"]
        state = LedgerState()
        r = verify_quorum(fx.reg, fx.challenge, bundles, state=state, commit=True)
        self.assertTrue(r.approved)
        self.assertEqual(r.vertices, ("hw1", "sw1", "sw2"))
        self.assertEqual(r.hardware_domains, ("d-hw",))
        self.assertEqual(state.head("sw3").seq, 0)
        self.assertEqual(state.head("sw2").seq, 1)

    def test_threshold_unmet_refused(self):
        fx = Fixture(threshold=4, min_hw=1)
        # one bundle missing: only 3 of 4 distinct domains report this round
        bundles, _ = fx.round()
        bundles = [b for b in bundles if b["checkpoint"]["vertex"] != "sw3"]
        with self.assertRaises(QuorumNotMet):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_hardware_domain_required(self):
        fx = Fixture(threshold=3, min_hw=1)
        # drop the hardware bundle from the round: 3 software domains remain
        bundles, _ = fx.round()
        bundles = [b for b in bundles if b["checkpoint"]["vertex"] != "hw1"]
        with self.assertRaises(QuorumNotMet):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_replayed_round_refused(self):
        fx = Fixture()
        bundles, _ = fx.round()
        state = LedgerState()
        verify_quorum(fx.reg, fx.challenge, bundles, state=state, commit=True)
        with self.assertRaises(RollbackError):
            verify_quorum(fx.reg, fx.challenge, bundles, state=state, commit=False)

    def test_stale_rollback_seq_refused(self):
        fx = Fixture()
        old_state = LedgerState()
        verify_quorum(fx.reg, fx.challenge, fx.round()[0], state=old_state, commit=True)
        newer, _ = fx.round(state=old_state, seq=2)
        verify_quorum(fx.reg, fx.challenge, newer, state=old_state, commit=True)
        with self.assertRaises(RollbackError):
            verify_quorum(fx.reg, fx.challenge, fx.round(seq=1)[0], state=old_state)

    def test_fork_prev_mismatch_refused(self):
        fx = Fixture()
        state = LedgerState()
        verify_quorum(fx.reg, fx.challenge, fx.round()[0], state=state, commit=True)
        other = LedgerState()
        # build a competing round from an empty state at seq 3 (prev=None)
        fresh, _ = fx.round(seq=3)
        with self.assertRaises(ForkError):
            verify_quorum(fx.reg, fx.challenge, fresh, state=state)

    def test_challenge_mismatch_refused(self):
        fx = Fixture()
        bundles, _ = fx.round(challenge="d" * 64)
        with self.assertRaises(ChallengeMismatch):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_duplicate_vertex_refused(self):
        fx = Fixture()
        bundles, _ = fx.round()
        bundles = bundles + [copy.deepcopy(bundles[0])]
        with self.assertRaises(DuplicateVertex):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_key_outside_validity_window_refused(self):
        fx = Fixture(key_windows={"sw1": (1, 1)})
        bundles, _ = fx.round(seq=2)
        # state starts empty; prev=None and seq=2, but key window ends at 1
        state = LedgerState()
        with self.assertRaises(KeyWindowViolation):
            verify_quorum(fx.reg, fx.challenge, bundles, state=state)

    def test_modified_checkpoint_signature_refused(self):
        fx = Fixture()
        bundles, _ = fx.round()
        bundles[0]["checkpoint"]["issued_utc"] = "2026-12-25T00:00:01Z"
        from Core.mutual_witness.errors import SignatureInvalid
        with self.assertRaises(SignatureInvalid):
            verify_quorum(fx.reg, fx.challenge, bundles)

    def test_two_hardware_domains_require_neutral_vertex_pi5(self):
        # Phone optional only if the neutral vertex is live: a 2-hardware-domain
        # round without "pi5" is refused; a 3-hardware-domain round commits.
        def make(entries, threshold=3, min_hw=2):
            root = crypto.Signer.generate()
            signers = {v: crypto.Signer.generate() for v, _, _ in entries}
            reg = registry.parse_registry(registry.build_registry(root, {
                "threshold": threshold, "min_hardware_domains": min_hw}, [
                dict(signer=signers[v], vertex=v, fault_domain=d, root_type=rt,
                     evidence_digest=("e" * 64) if rt == "hardware" else None,
                     valid_seq_from=1, valid_seq_to=None)
                for v, d, rt in entries]), root.pub_raw)
            payload, ch = {"kind": "neutral-test"}, "c" * 64
            cps = {v: checkpoint.make_checkpoint(s, v, 1, None, payload, ch,
                                                 "2026-12-26T00:00:00Z")
                   for v, s in signers.items()}
            bundles = []
            for target in signers:
                cosigs = [checkpoint.make_cosignature(os_, o, 1, cps[target], ch,
                                                       "2026-12-26T00:00:00Z")
                          for o, os_ in signers.items() if o != target]
                bundles.append(make_bundle(cps[target], payload, cosigs))
            return reg, ch, bundles

        no_pi5 = [("laptop", "d-laptop", "hardware"),
                  ("laptop-tpm", "d-laptop-tpm", "hardware"),
                  ("phone", "d-phone", "software")]
        reg, ch, bundles = make(no_pi5)
        with self.assertRaisesRegex(QuorumNotMet, "neutral_witness_required:pi5"):
            verify_quorum(reg, ch, bundles)

        with_pi5 = [("laptop", "d-laptop", "hardware"),
                    ("laptop-tpm", "d-laptop-tpm", "hardware"),
                    ("pi5", "d-pi5-tpm", "hardware")]
        reg, ch, bundles = make(with_pi5)
        r = verify_quorum(reg, ch, bundles)
        self.assertTrue(r.approved)


if __name__ == "__main__":
    unittest.main()
