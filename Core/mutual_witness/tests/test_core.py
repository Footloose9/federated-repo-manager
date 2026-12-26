"""Adversarial suite for the M1 core. Plain pytest functions, also runnable
directly: python Core/mutual_witness/tests/test_core.py

Every test here corresponds to a defect found in R021/R022 or to a property
the design claims. If the old witness-cube code were dropped in behind this
API, tests 2, 3, 4, 5, 11, 12 and 16 fail.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from Core.mutual_witness import (  # noqa: E402
    LedgerState, Signer, build_registry, canonical_bytes, checkpoint_digest,
    digest, make_bundle, make_checkpoint, make_cosignature, parse_registry,
    verify_checkpoint, verify_cosignature, verify_quorum,
)
from Core.mutual_witness.errors import (  # noqa: E402
    CanonicalError, ChallengeMismatch, CosignatureInvalid, CosignatureMissing,
    DuplicateVertex, ForkError, KeyWindowViolation, QuorumNotMet,
    RegistryInvalid, RollbackError, SignatureInvalid, TypeValidationError,
    UnknownKey,
)

UTC = "2026-12-24T02:00:00Z"
HW_EVID = "a" * 64
CH1 = "11" * 16
CH2 = "22" * 16
ROOT = Signer.generate()


def make_world(policy=None, n_hw=1, n_sw=1):
    policy = policy or {"threshold": n_hw + n_sw, "min_hardware_domains": n_hw}
    entries, signers = [], {}
    for i in range(n_hw):
        s = Signer.generate()
        signers["hw%d" % i] = s
        entries.append(dict(signer=s, vertex="hw%d" % i, fault_domain="dom:hw%d" % i,
                            root_type="hardware", evidence_digest=HW_EVID))
    for i in range(n_sw):
        s = Signer.generate()
        signers["sw%d" % i] = s
        entries.append(dict(signer=s, vertex="sw%d" % i, fault_domain="dom:sw%d" % i,
                            root_type="software", evidence_digest="b" * 64))
    for e in entries:
        e.update(valid_seq_from=1, valid_seq_to=None, supersedes=None)
    raw = build_registry(ROOT, policy, entries)
    return signers, parse_registry(raw, ROOT.pub_raw), raw


def make_round(signers, state, challenge, payloads=None, omit_cosign_for=None,
               seqs=None):
    cps = {}
    for v in sorted(signers):
        seq = (seqs or {}).get(v, state.head(v).seq + 1)
        payload = (payloads or {}).get(v, {"vertex": v, "seq": seq})
        cp = make_checkpoint(signers[v], v, seq, state.head(v).digest, payload,
                             challenge, UTC)
        cps[v] = (cp, payload)
    bundles = []
    for v, (cp, payload) in cps.items():
        cs = []
        if v != omit_cosign_for:
            for ov, (ocp, _) in cps.items():
                if ov == v:
                    continue
                cs.append(make_cosignature(signers[ov], ov, ocp["seq"], cp,
                                           challenge, UTC))
        bundles.append(make_bundle(cp, payload, cs))
    return bundles, cps


def raises(exc, fn, *a, **kw):
    try:
        fn(*a, **kw)
    except exc:
        return True
    raise AssertionError("expected %s" % exc.__name__)


# --------------------------------------------------------------------------
def test_canonical_json():
    assert canonical_bytes({"b": 1, "a": [True, None, "x"]}) == b'{"a":[true,null,"x"],"b":1}'
    assert digest({"a": 1}) == digest({"a": 1})
    assert len(digest({"a": 1})) == 64 and digest({"a": 1}) == digest({"a": 1}).lower()
    raises(CanonicalError, canonical_bytes, {"x": 1.5})
    raises(CanonicalError, canonical_bytes, {"x": 2 ** 53})
    raises(CanonicalError, canonical_bytes, {1: "x"})
    raises(CanonicalError, canonical_bytes, {"é": 1})
    raises(CanonicalError, canonical_bytes, {"x": object()})


def test_verify_side_type_validation():
    signers, reg, _ = make_world()
    cp = make_checkpoint(signers["hw0"], "hw0", 1, None, {"a": 1}, CH1, UTC)
    verify_checkpoint(reg, cp, {"a": 1})

    def mutated(**kw):
        m = dict(cp)
        m.update(kw)
        return m

    raises(TypeValidationError, verify_checkpoint, reg, mutated(seq=True))
    raises(TypeValidationError, verify_checkpoint, reg, mutated(seq="1"))
    raises(TypeValidationError, verify_checkpoint, reg, mutated(seq=0))
    raises(TypeValidationError, verify_checkpoint, reg, mutated(prev="A" * 64))
    raises(TypeValidationError, verify_checkpoint, reg, mutated(key_id=cp["key_id"].upper()))
    raises(TypeValidationError, verify_checkpoint, reg, mutated(issued_utc="2026-12-24 02:00:00"))
    raises(TypeValidationError, verify_checkpoint, reg, mutated(challenge="zz"))
    raises(TypeValidationError, verify_checkpoint, reg, mutated(fault_domain="dom:hw1"))
    m = dict(cp)
    del m["prev"]
    raises(TypeValidationError, verify_checkpoint, reg, m)
    raises(SignatureInvalid, verify_checkpoint, reg, mutated(sig="0" * 128))


def test_signature_domain_separation():
    signers, reg, raw = make_world()
    unsigned = {k: v for k, v in raw.items() if k != "sig"}
    forged = dict(unsigned)
    forged["sig"] = ROOT.sign_object("checkpoint", unsigned)
    raises(RegistryInvalid, parse_registry, forged, ROOT.pub_raw)
    cp = make_checkpoint(signers["hw0"], "hw0", 1, None, {"a": 1}, CH1, UTC)
    other = {
        "schema": "mw/registry/v1", "policy": reg.unsigned["policy"],
        "witnesses": reg.unsigned["witnesses"], "sig": cp["sig"]}
    raises(RegistryInvalid, parse_registry, other, ROOT.pub_raw)
    cs = make_cosignature(signers["hw0"], "hw0", 1, cp, CH1, UTC)
    swapped = dict(cp)
    swapped["sig"] = cs["sig"]
    raises(SignatureInvalid, verify_checkpoint, reg, swapped)


def test_happy_round_and_state_advance():
    signers, reg, _ = make_world()
    state = LedgerState()
    bundles, _ = make_round(signers, state, CH1)
    r = verify_quorum(reg, CH1, bundles, state=state, commit=True)
    assert r.approved and r.vertices == ("hw0", "sw0")
    assert r.hardware_domains == ("dom:hw0",)
    assert state.head("hw0").seq == 1 and len(state.head("hw0").digest) == 64
    bundles2, _ = make_round(signers, state, CH2)
    verify_quorum(reg, CH2, bundles2, state=state, commit=True)
    assert state.head("sw0").seq == 2
    # replay of the very first round against the advanced state
    raises(RollbackError, verify_quorum, reg, CH1, bundles, state)


def test_self_asserted_domain_is_refused():
    # three keys, two of them in the *same* fault domain; only the root-
    # signed registry decides domains. A round of just the two co-located
    # keys cannot reach threshold, no matter how they cosign each other.
    policy = {"threshold": 2, "min_hardware_domains": 1}
    a, b, c = Signer.generate(), Signer.generate(), Signer.generate()
    entries = [
        dict(signer=a, vertex="a", fault_domain="dom:same", root_type="software",
             evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None),
        dict(signer=b, vertex="b", fault_domain="dom:same", root_type="software",
             evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None),
        dict(signer=c, vertex="c", fault_domain="dom:hw", root_type="hardware",
             evidence_digest=HW_EVID, valid_seq_from=1, valid_seq_to=None, supersedes=None),
    ]
    reg = parse_registry(build_registry(ROOT, policy, entries), ROOT.pub_raw)
    st = LedgerState()
    pair = {"a": a, "b": b}
    bundles, _ = make_round(pair, st, CH1)
    raises(QuorumNotMet, verify_quorum, reg, CH1, bundles)
    allb, _ = make_round({"a": a, "b": b, "c": c}, st, CH1)
    r = verify_quorum(reg, CH1, allb)
    assert r.domains == ("dom:hw", "dom:same")


def test_same_domain_cosignature_refused():
    policy = {"threshold": 2, "min_hardware_domains": 1}
    a, b, c = Signer.generate(), Signer.generate(), Signer.generate()
    entries = [
        dict(signer=a, vertex="a", fault_domain="dom:same", root_type="software",
             evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None),
        dict(signer=b, vertex="b", fault_domain="dom:same", root_type="software",
             evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None),
        dict(signer=c, vertex="c", fault_domain="dom:hw", root_type="hardware",
             evidence_digest=HW_EVID, valid_seq_from=1, valid_seq_to=None, supersedes=None),
    ]
    reg = parse_registry(build_registry(ROOT, policy, entries), ROOT.pub_raw)
    st = LedgerState()
    bundles, cps = make_round({"a": a, "b": b, "c": c}, st, CH1)
    # a's only cosignature comes from b (same domain); c is in the round but
    # did not cosign a. Same-domain cosignatures are ignored, so a has none.
    for bnd in bundles:
        if bnd["checkpoint"]["vertex"] == "a":
            bnd["cosignatures"] = [cs for cs in bnd["cosignatures"]
                                   if cs["vertex"] == "b"]
    raises(CosignatureMissing, verify_quorum, reg, CH1, bundles)
    # ...but when c also cosigns a, the round is good: b's is simply not counted
    bundles, cps = make_round({"a": a, "b": b, "c": c}, st, CH1)
    assert verify_quorum(reg, CH1, bundles).domains == ("dom:hw", "dom:same")


def test_missing_and_self_cosignature_refused():
    signers, reg, _ = make_world()
    st = LedgerState()
    bundles, cps = make_round(signers, st, CH1, omit_cosign_for="hw0")
    raises(CosignatureMissing, verify_quorum, reg, CH1, bundles)
    bundles, cps = make_round(signers, st, CH1)
    cp = cps["hw0"][0]
    for bnd in bundles:
        if bnd["checkpoint"]["vertex"] == "hw0":
            bnd["cosignatures"] = [make_cosignature(
                signers["hw0"], "hw0", cp["seq"], cp, CH1, UTC)]
    raises(CosignatureInvalid, verify_quorum, reg, CH1, bundles)


def test_cosignature_must_name_exact_checkpoint():
    signers, reg, _ = make_world()
    st = LedgerState()
    bundles, cps = make_round(signers, st, CH1)
    cp_real = cps["hw0"][0]
    cp_alt = make_checkpoint(signers["hw0"], "hw0", 1, None, {"other": 1}, CH1, UTC)
    assert checkpoint_digest(cp_alt) != checkpoint_digest(cp_real)
    for bnd in bundles:
        if bnd["checkpoint"]["vertex"] == "hw0":
            bnd["cosignatures"] = [make_cosignature(
                signers["sw0"], "sw0", 1, cp_alt, CH1, UTC)]
    raises(CosignatureInvalid, verify_quorum, reg, CH1, bundles)


def test_cosigner_own_seq_must_match_round():
    signers, reg, _ = make_world()
    st = LedgerState()
    bundles, cps = make_round(signers, st, CH1)
    for bnd in bundles:
        if bnd["checkpoint"]["vertex"] == "hw0":
            bnd["cosignatures"] = [make_cosignature(
                signers["sw0"], "sw0", 7, cps["hw0"][0], CH1, UTC)]
    raises(CosignatureInvalid, verify_quorum, reg, CH1, bundles)


def test_challenge_freshness():
    signers, reg, _ = make_world()
    st = LedgerState()
    bundles1, _ = make_round(signers, st, CH1)
    raises(ChallengeMismatch, verify_quorum, reg, CH2, bundles1)
    # fresh checkpoints but a stale cosignature
    bundles2, cps = make_round(signers, st, CH2)
    old_cs = make_cosignature(signers["sw0"], "sw0", cps["hw0"][0]["seq"],
                              cps["hw0"][0], CH1, UTC)
    for bnd in bundles2:
        if bnd["checkpoint"]["vertex"] == "hw0":
            bnd["cosignatures"] = [old_cs]
    raises(ChallengeMismatch, verify_quorum, reg, CH2, bundles2)


def test_fork_rollback_prev_mismatch():
    signers, reg, _ = make_world()
    st = LedgerState()
    b1, _ = make_round(signers, st, CH1)
    verify_quorum(reg, CH1, b1, state=st, commit=True)
    b2, _ = make_round(signers, st, CH2)
    verify_quorum(reg, CH2, b2, state=st, commit=True)

    # rollback: a perfectly valid seq-1 round, replayed
    b_roll, _ = make_round(signers, LedgerState(), CH1)
    raises(RollbackError, verify_quorum, reg, CH1, b_roll, state=st)
    # fork: same seq as head, different content (re-signs)
    b_fork, _ = make_round(signers, st, CH2, payloads={"hw0": {"fork": True}},
                           seqs={"hw0": 2})
    # make prev point at head digest for seq-2 fork to pass continuity
    raises(ForkError, verify_quorum, reg, CH2, b_fork, state=st)
    # prev mismatch: seq 3 claiming a wrong predecessor
    cp = make_checkpoint(signers["hw0"], "hw0", 3, "c" * 64, {"x": 1}, CH1, UTC)
    raises(ForkError, st.check_extends, "hw0", cp, checkpoint_digest(cp))


def test_no_partial_commit_on_failure():
    signers, reg, _ = make_world()
    st = LedgerState()
    bundles, cps = make_round(signers, st, CH1)
    for bnd in bundles:
        if bnd["checkpoint"]["vertex"] == "sw0":
            bnd["cosignatures"] = []
    raises(CosignatureMissing, verify_quorum, reg, CH1, bundles, state=st, commit=True)
    assert st.head("hw0").seq == 0 and st.head("sw0").seq == 0


def test_hardware_floor():
    policy = {"threshold": 2, "min_hardware_domains": 1}
    a, b, c, d = (Signer.generate() for _ in range(4))
    entries = [
        dict(signer=a, vertex="swA", fault_domain="dom:swA", root_type="software",
             evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None),
        dict(signer=b, vertex="swB", fault_domain="dom:swB", root_type="software",
             evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None),
        dict(signer=c, vertex="hwC", fault_domain="dom:hwC", root_type="hardware",
             evidence_digest=HW_EVID, valid_seq_from=1, valid_seq_to=None, supersedes=None),
    ]
    reg = parse_registry(build_registry(ROOT, policy, entries), ROOT.pub_raw)
    st = LedgerState()
    soft_only, _ = make_round({"swA": a, "swB": b}, st, CH1)
    raises(QuorumNotMet, verify_quorum, reg, CH1, soft_only)
    ok, _ = make_round({"swA": a, "hwC": c}, st, CH1)
    assert verify_quorum(reg, CH1, ok).hardware_domains == ("dom:hwC",)
    # a registry that promises hardware but lists none cannot even be built
    bad = [
        dict(signer=a, vertex="swA", fault_domain="dom:swA", root_type="software",
             evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None),
    ]
    raises(RegistryInvalid, parse_registry,
           build_registry(ROOT, {"threshold": 1, "min_hardware_domains": 1}, bad),
           ROOT.pub_raw)


def test_key_rotation_window_and_countersign():
    s1, s2 = Signer.generate(), Signer.generate()
    other = Signer.generate()
    entries = [
        dict(signer=s1, vertex="pi", fault_domain="dom:hw", root_type="hardware",
             evidence_digest=HW_EVID, valid_seq_from=1, valid_seq_to=2, supersedes=None),
        dict(signer=s2, vertex="pi", fault_domain="dom:hw", root_type="hardware",
             evidence_digest=HW_EVID, valid_seq_from=3, valid_seq_to=None,
             supersedes=s1.key_id, prev_signer=s1),
    ]
    reg = parse_registry(build_registry(ROOT, {"threshold": 1, "min_hardware_domains": 1},
                                        entries), ROOT.pub_raw)
    old_at_3 = make_checkpoint(s1, "pi", 3, None, {"x": 1}, CH1, UTC)
    raises(KeyWindowViolation, verify_checkpoint, reg, old_at_3)
    new_at_2 = make_checkpoint(s2, "pi", 2, None, {"x": 1}, CH1, UTC)
    raises(KeyWindowViolation, verify_checkpoint, reg, new_at_2)
    new_at_3 = make_checkpoint(s2, "pi", 3, None, {"x": 1}, CH1, UTC)
    assert verify_checkpoint(reg, new_at_3).vertex == "pi"
    # rotation not countersigned by the outgoing key
    forged_entry = dict(signer=s2, vertex="pi", fault_domain="dom:hw", root_type="hardware",
                        evidence_digest=HW_EVID, valid_seq_from=3, valid_seq_to=None,
                        supersedes=s1.key_id, prev_signer=s2)
    raises(RegistryInvalid, lambda: parse_registry(
        build_registry(ROOT, {"threshold": 1, "min_hardware_domains": 1},
                       [entries[0], forged_entry]), ROOT.pub_raw))
    # rotation crossing vertices
    cross = [
        entries[0],
        dict(signer=s2, vertex="other", fault_domain="dom:hw", root_type="hardware",
             evidence_digest=HW_EVID, valid_seq_from=3, valid_seq_to=None,
             supersedes=s1.key_id, prev_signer=s1),
    ]
    raises(RegistryInvalid, lambda: parse_registry(
        build_registry(ROOT, {"threshold": 1, "min_hardware_domains": 1}, cross), ROOT.pub_raw))


def test_registry_tamper_and_binding():
    signers, reg, raw = make_world()
    tampered = {k: dict(v) if isinstance(v, dict) else v for k, v in raw.items()}
    tampered["witnesses"] = [dict(w) for w in raw["witnesses"]]
    tampered["witnesses"][0]["fault_domain"] = "dom:other"
    raises(RegistryInvalid, parse_registry, tampered, ROOT.pub_raw)
    raises(RegistryInvalid, parse_registry, raw, Signer.generate().pub_raw)
    # key of one vertex claiming another vertex
    cp = make_checkpoint(signers["sw0"], "hw0", 1, None, {"a": 1}, CH1, UTC)
    raises(RegistryInvalid, verify_checkpoint, reg, cp)
    stray = Signer.generate()
    cp2 = make_checkpoint(stray, "hw0", 1, None, {"a": 1}, CH1, UTC)
    raises(UnknownKey, verify_checkpoint, reg, cp2)
    # threshold larger than the number of domains
    s = Signer.generate()
    one = [dict(signer=s, vertex="v", fault_domain="d", root_type="software",
                evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None)]
    raises(RegistryInvalid, parse_registry,
           build_registry(ROOT, {"threshold": 2, "min_hardware_domains": 0}, one), ROOT.pub_raw)
    # hardware domain without an evidence digest
    hw_bad = [dict(signer=s, vertex="v", fault_domain="d", root_type="hardware",
                   evidence_digest=None, valid_seq_from=1, valid_seq_to=None, supersedes=None)]
    raises(RegistryInvalid, parse_registry,
           build_registry(ROOT, {"threshold": 1, "min_hardware_domains": 1}, hw_bad), ROOT.pub_raw)


def test_duplicate_vertex_and_state_file():
    signers, reg, _ = make_world()
    st = LedgerState()
    bundles, cps = make_round(signers, st, CH1)
    extra = make_checkpoint(signers["hw0"], "hw0", 2, None, {"a": 1}, CH1, UTC)
    dup = list(bundles) + [make_bundle(extra, {"a": 1}, [
        make_cosignature(signers["sw0"], "sw0", 1, extra, CH1, UTC)])]
    raises(DuplicateVertex, verify_quorum, reg, CH1, dup)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "state.json")
        verify_quorum(reg, CH1, bundles, state=st, commit=True)
        st.save_atomic(p)
        st2 = LedgerState.load(p)
        assert st2.to_dict() == st.to_dict()
        bad = st.to_dict()
        bad["heads"]["hw0"]["digest"] = bad["heads"]["hw0"]["digest"].upper()
        try:
            LedgerState.from_dict(bad)
            raise AssertionError("uppercase digest accepted")
        except Exception as exc:
            assert exc.__class__.__name__ == "StateInvalid"
        bad2 = st.to_dict()
        bad2["heads"]["hw0"]["seq"] = True
        try:
            LedgerState.from_dict(bad2)
            raise AssertionError("bool seq accepted")
        except Exception as exc:
            assert exc.__class__.__name__ == "StateInvalid"


ALL = [v for k, v in sorted(globals().items()) if k.startswith("test_")]

if __name__ == "__main__":
    failed = 0
    for fn in ALL:
        try:
            fn()
            print("PASS %s" % fn.__name__)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print("FAIL %s :: %s: %s" % (fn.__name__, type(exc).__name__, exc))
    print("%d passed, %d failed, %d total" % (len(ALL) - failed, failed, len(ALL)))
    sys.exit(1 if failed else 0)
