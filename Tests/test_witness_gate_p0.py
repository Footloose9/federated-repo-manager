"""P0 regression tests for the protected-action gate (adversarial review R1-R4, R12).

Every test runs in a temp dir: the gate's store/state/audit/attestation/anchor paths are
monkeypatched, so live engine_state artifacts are never touched. A synthetic quorum
round is minted with a throwaway root, a software laptop witness, a hardware laptop-tpm
witness and the neutral pi5 hardware witness (policy floor: epoch>=1, 3 of 3,
min_hardware_domains=2, require_hw_endorsement, neutral pi5 present).

R1  self-signed / unpinned root is rejected (root_authorized)
R2  tampered registry / mismatched round digest is rejected
R3  replayed attestation round is rejected (ATTESTATION_REPLAY)
R4  expired attestation is rejected; decide() no longer accepts attestation_ok / caller keys
R5  gate state tamper (epoch floor rewrite) is rejected
R6  older registry epoch after a higher epoch was consumed is rejected (EPOCH_ROLLBACK)
R7  bound owner approval: TTL, nonce single-use, params binding, bare secret rejected
R12 rewritten audit-ledger line is detected (tip_mismatch)
"""
import copy
import os, sys, json, tempfile, datetime, importlib

import pytest

REPO = r'C:\Users\iamhu\FabricaUltima'
ENGINE = os.path.join(REPO, 'engine_state')
for p in (REPO, ENGINE):
    if p not in sys.path:
        sys.path.insert(0, p)

from Core.mutual_witness import crypto, quorum, policy_floor  # noqa: E402
from Core.mutual_witness.canonical import canonical_bytes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import utils as asym_utils  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

import protected_gate as gate  # noqa: E402
import protected_effect_engine as engine  # noqa: E402

# P1 tiered policy used by the 4-witness fixture (tier2 requires the phone).
TIER_POLICY = {"threshold": 3, "min_hardware_domains": 2, "require_hw_endorsement": True,
               "tier1_threshold": 2, "tier1_min_hardware_domains": 1,
               "tier2_require_phone": True}


# ------------------------------------------------------------------ fixtures
def _utc(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


class _HwP256:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.hw_pub = self.key.public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint).hex()

    def sign_hw_object(self, domain, obj):
        data = crypto.domain_input(domain, canonical_bytes(obj))
        der = self.key.sign(data, ec.ECDSA(hashes.SHA256()))
        r, s = asym_utils.decode_dss_signature(der)
        return r.to_bytes(32, 'big').hex() + s.to_bytes(32, 'big').hex()


class _HwWitness:
    def __init__(self):
        self._base = crypto.Signer.generate()
        self.hw_signer = _HwP256()

    def __getattr__(self, name):
        return getattr(self._base, name)

    def sign_hw_object(self, domain, obj):
        return self.hw_signer.sign_hw_object(domain, obj)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, 'GATE_STORE', str(tmp_path / 'owner_gate.json'))
    monkeypatch.setattr(gate, 'GATE_STATE', str(tmp_path / 'witness_gate_state.json'))
    monkeypatch.setattr(gate, 'GATE_KEY_PATH', str(tmp_path / 'gate_state.key'))
    monkeypatch.setattr(gate, 'AUDIT', str(tmp_path / 'protected_action_audit.jsonl'))
    monkeypatch.setattr(gate, 'ATTESTATION', str(tmp_path / 'attestation.json'))
    monkeypatch.setattr(gate, 'ROOT_ANCHOR_PATH', str(tmp_path / 'root_anchor.json'))
    monkeypatch.setenv('FU_PROMPT_INTEGRITY_STATE', str(tmp_path / 'prompt_state.json'))
    monkeypatch.setenv('FU_PROMPT_TAINT_LEDGER', str(tmp_path / 'taint.jsonl'))
    monkeypatch.setenv('FU_PROMPT_RATE_LEDGER', str(tmp_path / 'rate.jsonl'))
    import prompt_integrity
    prompt_integrity._atomic_write(str(tmp_path / 'prompt_state.json'), prompt_integrity._default_state())
    monkeypatch.setattr(engine, 'AUDIT', gate.AUDIT)
    # Owner presence: fixtures hold no Windows Hello grant; enforcement itself
    # is covered by Tests/test_owner_presence_enforcement.py.
    monkeypatch.setattr(engine, 'presence_gate', lambda now=None: (
        True, 'test_fixture_grant', {'present': True, 'strength': 'test_fixture'}))

    root = crypto.Signer.generate()
    decoy = crypto.Signer.generate()
    anchor = {'schema': 'mw/root-anchor/v1', 'created_utc': _utc(datetime.datetime.now(datetime.timezone.utc)),
              'root_key_ids': [root.key_id, decoy.key_id], 'root_pubs': [root.pub_hex, decoy.pub_hex],
              'threshold': 1}
    with open(gate.ROOT_ANCHOR_PATH, 'w', encoding='utf-8') as f:
        json.dump(anchor, f)

    witnesses = [
        {'signer': crypto.Signer.generate(), 'vertex': 'laptop', 'fault_domain': 'laptop', 'root_type': 'software'},
        {'signer': _HwWitness(), 'vertex': 'laptop-tpm', 'fault_domain': 'laptop-tpm', 'root_type': 'hardware'},
        {'signer': _HwWitness(), 'vertex': 'pi5', 'fault_domain': 'pi5-tpm', 'root_type': 'hardware'},
        {'signer': _HwWitness(), 'vertex': 'phone', 'fault_domain': 'phone', 'root_type': 'hardware'},
    ]
    return {'tmp': tmp_path, 'root': root, 'witnesses': witnesses}


def _make_doc(env, *, epoch=3, issued=None, root=None, challenge=None, payloads=None, witnesses=None):
    witnesses = witnesses if witnesses is not None else env['witnesses']
    issued = issued or datetime.datetime.now(datetime.timezone.utc)
    issued_utc = _utc(issued)
    challenge = challenge or os.urandom(32).hex()
    import manifest_digest
    signer = root or env['root']
    base_payloads = payloads or {w['vertex']: {'kind': 'attestation-refresh', 'round_id': 'TEST', 'audit_tip': 'x' * 64}
                                 for w in witnesses}

    def _build(pl):
        d = engine.build_quorum_attestation(signer, witnesses, challenge, pl,
                                            issued_utc=issued_utc, epoch=epoch)
        unsigned = {'schema': d['reg']['schema'], 'epoch': d['reg']['epoch'],
                    'policy': dict(TIER_POLICY), 'witnesses': d['reg']['witnesses']}
        sig = signer.sign_object('registry', copy.deepcopy(unsigned))
        d['reg'] = dict(unsigned, root_sigs=[{'key_id': signer.key_id, 'sig': sig}])
        return d

    doc = _build(base_payloads)
    doc['round_id'] = base_payloads.get('laptop', {}).get('round_id', 'TEST')
    try:
        reg = policy_floor.parse_registry(doc['reg'], root_anchor=gate.load_root_anchor()[3],
                                          require_phone_for_tier2=True)
        # P2: bind the current estate + policy manifest digests into each signed payload.
        est = manifest_digest.estate_manifest()['digest']
        pol = manifest_digest.policy_manifest(gate=gate, reg=reg)['digest']
        if payloads is None:
            bound = {v: dict(pl, estate_manifest_digest=est, policy_manifest_digest=pol)
                     for v, pl in base_payloads.items()}
            doc = _build(bound)
            reg = policy_floor.parse_registry(doc['reg'], root_anchor=gate.load_root_anchor()[3],
                                              require_phone_for_tier2=True)
        tier = 'tier2' if any(w.get('vertex') == 'phone' for w in witnesses) else 'tier_local'
        rv = quorum.verify_quorum(reg, doc['challenge'], doc['bundles'], tier=tier)
        doc['round_digest'] = rv.round_digest
        # P3: when the phone is in the round, attach the phone-signed round log
        # binding this round id to the phone checkpoint digest.
        if any(w.get('vertex') == 'phone' for w in witnesses):
            doc['round_id'] = base_payloads.get('laptop', {}).get('round_id', 'TEST')
            _attach_phone_round_log(env, doc, witnesses=witnesses)
    except Exception:
        doc['round_digest'] = '00' * 32  # attacker-rooted doc cannot be parsed under the pinned anchor
    doc['source'] = 'pytest'
    doc.setdefault('round_id', base_payloads.get('laptop', {}).get('round_id', 'TEST'))
    return doc


def _attach_phone_round_log(env, doc, *, witnesses=None, entries=None, key_id=None):
    """Sign an mw/round-log/v1 proof with the fixture phone witness key."""
    import base64
    from Core.mutual_witness.checkpoint import checkpoint_digest
    witnesses = witnesses if witnesses is not None else env['witnesses']
    phone = next(w for w in witnesses if w['vertex'] == 'phone')
    phone_cp = next(b['checkpoint'] for b in doc['bundles'] if b['checkpoint']['vertex'] == 'phone')
    digest = checkpoint_digest(phone_cp)
    kid = key_id or phone['signer'].key_id
    if entries is None:
        entries = [{'round_id': doc['round_id'], 'round_digest': digest,
                    'recorded_ms': 1766760000000, 'laptop_head': '', 'pi_head': ''}]
    obj = {'schema': 'mw/round-log/v1', 'key_id': kid, 'entries': entries}
    canon = canonical_bytes(obj)
    base = getattr(phone['signer'], '_base', phone['signer'])
    sig = base._key.sign(crypto.PREFIX + b'round_log\n' + canon).hex()
    proof = {'schema': 'mw/round-log/v1', 'key_id': kid, 'sig': sig,
             'log_canon_b64': base64.b64encode(canon).decode('ascii')}
    doc['phone_round_log'] = proof
    return proof


def _anchor_note():
    return gate.load_root_anchor()[3]


# ------------------------------------------------------------------ R1
def test_r1_self_signed_root_is_rejected(env):
    attacker_root = crypto.Signer.generate()
    doc = _make_doc(env, root=attacker_root)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    assert 'root_authorized' in [c['criterion_id'] for c in res['blocking_criteria']]
    with open(gate.ATTESTATION, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    assert gate.attestation_available()['available'] is False
    allow, reason, _ = engine.decide('scm_sync_automations', 'subject')
    assert allow is False and reason == 'protected_fail_closed_no_approval'


def test_r1_legacy_verified_flag_file_is_ignored(env):
    # the old dead wire accepted {"verified": true, "type": "mutual_witness"} in a
    # separate file; that flag is no longer trusted anywhere.
    bogus = os.path.join(str(env['tmp']), 'protected_attestation.json')
    with open(bogus, 'w', encoding='utf-8') as f:
        json.dump({'verified': True, 'type': 'mutual_witness', 'detail': 'fake'}, f)
    assert gate.attestation_available()['available'] is False


# ------------------------------------------------------------------ R2
def test_r2_tampered_registry_is_rejected(env):
    doc = _make_doc(env)
    doc['reg']['witnesses'][0]['valid_seq_to'] = 10**12  # registry body changes -> root sig invalid
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    blocked = [c['criterion_id'] for c in res['blocking_criteria']]
    assert 'root_authorized' in blocked or 'quorum_verified' in blocked


def test_r2_mismatched_round_digest_is_rejected(env):
    doc = _make_doc(env)
    doc['round_digest'] = 'ab' * 32
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    assert 'round_digest_bound' in [c['criterion_id'] for c in res['blocking_criteria']]


def test_r2_tampered_bundle_payload_is_rejected(env):
    doc = _make_doc(env)
    doc['bundles'][0]['payload'] = {'kind': 'attestation-refresh', 'round_id': 'EVIL'}
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    assert 'quorum_verified' in [c['criterion_id'] for c in res['blocking_criteria']]


# ------------------------------------------------------------------ R3
def test_r3_valid_document_verifies_and_consumes_once(env):
    doc = _make_doc(env)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is True, [c for c in res['blocking_criteria']]
    assert res['epoch'] == 3
    with open(gate.ATTESTATION, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    # read-only availability does NOT consume
    assert gate.attestation_available()['available'] is True
    assert gate.attestation_available()['available'] is True
    allow, reason, _ = engine.decide('scm_sync_automations', 'subject-a', params_digest='p1')
    assert allow is True and reason == 'quorum_attestation_verified'
    # same round, same binding -> replay refused
    ok, why, _ = gate.consume_attestation_for_effect('scm_sync_automations', 'subject-a', 'p1')
    assert ok is False and why == 'ATTESTATION_REPLAY'
    allow2, reason2, _ = engine.decide('scm_sync_automations', 'subject-a', params_digest='p1')
    assert allow2 is False and reason2 == 'protected_fail_closed_no_approval'
    # a different binding (different params) is a different effect -> still allowed once
    allow3, reason3, _ = engine.decide('scm_sync_automations', 'subject-a', params_digest='p2')
    assert allow3 is True and reason3 == 'quorum_attestation_verified'


# ------------------------------------------------------------------ R4
def test_r4_expired_attestation_is_rejected(env):
    old = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)
    doc = _make_doc(env, issued=old)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    assert 'freshness' in [c['criterion_id'] for c in res['blocking_criteria']]


def test_r4_future_attestation_is_rejected(env):
    fut = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)
    doc = _make_doc(env, issued=fut)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    assert 'freshness' in [c['criterion_id'] for c in res['blocking_criteria']]


def test_r4_decide_rejects_trust_the_caller_arguments(env):
    with pytest.raises(TypeError):
        engine.decide('scm_sync_automations', 'subject', attestation_ok=True)
    with pytest.raises(TypeError):
        engine.decide('scm_sync_automations', 'subject', owner_pub_raw=b'\x00' * 32)


# ------------------------------------------------------------------ R5
def test_r5_gate_state_tamper_is_rejected(env):
    doc = _make_doc(env)
    with open(gate.ATTESTATION, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    assert engine.decide('scm_sync_automations', 's1')[0] is True  # initializes signed state
    st = json.load(open(gate.GATE_STATE, encoding='utf-8'))
    st['epoch_floor'] = 0
    st['last_issued_utc'] = None
    json.dump(st, open(gate.GATE_STATE, 'w', encoding='utf-8'))
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    assert 'gate_state_integrity' in [c['criterion_id'] for c in res['blocking_criteria']]


# ------------------------------------------------------------------ R6
def test_r6_epoch_rollback_is_rejected(env):
    doc3 = _make_doc(env, epoch=3)
    with open(gate.ATTESTATION, 'w', encoding='utf-8') as f:
        json.dump(doc3, f)
    assert engine.decide('scm_sync_automations', 's1')[0] is True
    doc2 = _make_doc(env, epoch=2)
    res = gate.verify_attestation_document(doc2)
    assert res['verified'] is False
    assert 'epoch_floor' in [c['criterion_id'] for c in res['blocking_criteria']]


def test_r6_older_round_is_rejected(env):
    now = datetime.datetime.now(datetime.timezone.utc)
    newer = _make_doc(env, epoch=3, issued=now)
    with open(gate.ATTESTATION, 'w', encoding='utf-8') as f:
        json.dump(newer, f)
    assert engine.decide('scm_sync_automations', 's1')[0] is True
    older = _make_doc(env, epoch=3, issued=now - datetime.timedelta(minutes=10))
    res = gate.verify_attestation_document(older)
    assert res['verified'] is False
    assert 'round_monotonic' in [c['criterion_id'] for c in res['blocking_criteria']]


# ------------------------------------------------------------------ R7
def _enroll(env):
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    gate.enroll_owner_public_key(pub)
    return priv


def _signed_approval(signer, action, subject, params_digest='', ttl_s=600, nonce=None, now=None):
    payload = gate.make_approval_payload(action, subject, params_digest, ttl_s=ttl_s, nonce=nonce, now=now)
    msg = gate._domain_input(gate.APPROVAL_DOMAIN, canonical_bytes(payload))
    return {'sig': signer.sign(msg).hex(), 'payload': payload}


def test_r7_bound_owner_approval_allows_once_then_replays_rejected(env):
    signer = _enroll(env)
    ap = _signed_approval(signer, 'publish.external', 'release-1', params_digest='d1')
    ok, why = gate.verify_approval('publish.external', 'release-1', ap, params_digest='d1')
    assert ok is True and why == 'owner_signature'
    ok2, why2 = gate.verify_approval('publish.external', 'release-1', ap, params_digest='d1')
    assert ok2 is False and why2 == 'APPROVAL_REPLAY'
    allow, reason, _ = engine.decide('publish.external', 'release-1', approval=ap, params_digest='d1')
    assert allow is False and reason == 'protected_fail_closed_no_approval'


def test_r7_approval_binding_ttl_and_bare_secret(env):
    signer = _enroll(env)
    gate.enroll_owner_secret('correct horse battery staple')
    now = datetime.datetime.now(datetime.timezone.utc)
    ap = _signed_approval(signer, 'publish.external', 'release-1', params_digest='d1')
    # action / subject / params binding
    assert gate.verify_approval('publish.external', 'release-2', ap, params_digest='d1')[1] == 'APPROVAL_SUBJECT_MISMATCH'
    assert gate.verify_approval('delete.any', 'release-1', ap, params_digest='d1')[1] == 'APPROVAL_ACTION_MISMATCH'
    assert gate.verify_approval('publish.external', 'release-1', ap, params_digest='d2')[1] == 'APPROVAL_PARAMS_MISMATCH'
    # expired
    old_ap = _signed_approval(signer, 'publish.external', 'release-1', params_digest='d1', ttl_s=60,
                              now=now - datetime.timedelta(minutes=30))
    assert gate.verify_approval('publish.external', 'release-1', old_ap, params_digest='d1')[1] == 'APPROVAL_EXPIRED'
    # ttl above the max window refused at creation
    with pytest.raises(ValueError):
        gate.make_approval_payload('publish.external', 'release-1', ttl_s=10**6)
    # bare secret without a bound payload is no longer an approval
    assert gate.verify_approval('publish.external', 'release-1', {'secret': 'correct horse battery staple'})[1] == 'APPROVAL_PAYLOAD_MISSING'
    # secret + bound payload works
    payload = gate.make_approval_payload('publish.external', 'release-1', 'd1')
    ok, why = gate.verify_approval('publish.external', 'release-1',
                                   {'secret': 'correct horse battery staple', 'payload': payload}, params_digest='d1')
    assert ok is True and why == 'owner_secret'


def test_r7_wrong_signature_and_unenrolled_key(env):
    stranger = Ed25519PrivateKey.generate()
    ap = _signed_approval(stranger, 'publish.external', 'release-1', params_digest='d1')
    assert gate.verify_approval('publish.external', 'release-1', ap, params_digest='d1')[1] == 'APPROVAL_NO_ENROLLED_OWNER_KEY'
    _enroll(env)
    assert gate.verify_approval('publish.external', 'release-1', ap, params_digest='d1')[1] == 'APPROVAL_SIGNATURE_INVALID'


# ------------------------------------------------------------------ R12 audit chain
def test_r12_audit_chain_detects_rewrite(env):
    gate._append({'action': 'a', 'subject': 's', 'decision': 'DENY', 'reason': 'r1'})
    gate._append({'action': 'a', 'subject': 's', 'decision': 'DENY', 'reason': 'r2'})
    res = gate.verify_audit_chain()
    assert res['ok'] is True and res['chained_entries'] == 2 and res['tip'] == gate.audit_tip()
    lines = open(gate.AUDIT, encoding='utf-8').read().splitlines()
    rec = json.loads(lines[1]); rec['decision'] = 'ALLOW'
    lines[1] = json.dumps(rec)
    open(gate.AUDIT, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    bad = gate.verify_audit_chain()
    assert bad['ok'] is False and bad['error'].startswith('tip_mismatch')


def test_r12_legacy_prefix_is_tolerated_but_chain_is_enforced(env):
    with open(gate.AUDIT, 'w', encoding='utf-8') as f:
        f.write(json.dumps({'utc': '2026-01-01T00:00:00Z', 'action': 'a', 'decision': 'ALLOW'}) + '\n')
    gate._append({'action': 'a', 'subject': 's', 'decision': 'DENY', 'reason': 'r1'})
    res = gate.verify_audit_chain()
    assert res['ok'] is True and res['legacy_entries'] == 1 and res['chained_entries'] == 1
    # dropping the chained entry leaves a legacy line -> legacy_after_chain if re-added after
    gate._append({'action': 'a', 'subject': 's', 'decision': 'DENY', 'reason': 'r2'})
    lines = open(gate.AUDIT, encoding='utf-8').read().splitlines()
    lines.insert(2, json.dumps({'utc': '2026-01-01T00:00:00Z', 'action': 'a', 'decision': 'ALLOW'}))
    open(gate.AUDIT, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    assert gate.verify_audit_chain()['error'].startswith('legacy_after_chain')


# ------------------------------------------------------------------ scope coverage
def test_protected_universe_covers_recomposition_effects():
    universe = engine.protected_action_universe()
    assert 'scm_sync_automations' in universe and 'reintegrate_pinned_brain_code_routes' in universe
    from Core.recomposition import authority
    assert set(authority.PROTECTED_EFFECTS) <= set(universe)
    assert engine.is_protected('publish.external') is True
    assert engine.is_protected('read.file') is False


def test_gate_state_key_is_separate_and_missing_key_fails_closed(env):
    state = gate._default_state()
    gate._save_state(state)
    assert os.path.isfile(gate.GATE_KEY_PATH)
    store = json.load(open(gate.GATE_STORE, encoding='utf-8')) if os.path.isfile(gate.GATE_STORE) else {}
    assert 'gate_state_key' not in store
    os.remove(gate.GATE_KEY_PATH)
    with pytest.raises(gate.GateStateError, match='gate_state_key_missing'):
        gate._load_state()


# ------------------------------------------------------------------ P1 tiers
def test_p1_tier1_bundle_passes_routine_quorum_but_not_protected_gate(env):
    """A 3-vertex routine bundle without the phone is valid tier1, yet the
    protected gate verifies at tier2 and therefore must refuse it."""
    wits = [w for w in env['witnesses'] if w['vertex'] != 'phone']
    doc = _make_doc(env, witnesses=wits)
    # tier1 routine quorum accepts the phone-less 3-vertex bundle
    reg = policy_floor.parse_registry(doc['reg'], root_anchor=_anchor_note(),
                                      require_phone_for_tier2=True)
    rv = quorum.verify_quorum(reg, doc['challenge'], doc['bundles'], tier='tier1')
    assert rv.approved is True
    # the same document is not enough for a protected effect (tier2)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    assert 'quorum_verified' in [c['criterion_id'] for c in res['blocking_criteria']]
