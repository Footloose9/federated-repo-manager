"""P2 regression tests: estate + policy manifest digests bound into quorum rounds.

P2 closes the "quorum signs some round, not this gate/policy" gap:
  - estate_manifest_digest  covers the verifier/gate/engine/refresher/signer bytes
  - policy_manifest_digest  covers authority sets, policy floors, gate constants,
                            the protected action universe and the registry policy
Both are embedded in every witness payload (signed -> round_digest bound) and
recomputed by protected_gate.verify_attestation_document at verification time.
witness_health compares the latest committed round's digests against disk now.
"""
import copy
import os, sys, json

import pytest

REPO = r'C:\Users\iamhu\FabricaUltima'
ENGINE = os.path.join(REPO, 'engine_state')
for p in (REPO, ENGINE):
    if p not in sys.path:
        sys.path.insert(0, p)

import manifest_digest as md  # noqa: E402
import protected_gate as gate  # noqa: E402
from engine_state import witness_health  # noqa: E402
from Tests.test_witness_gate_p0 import env, _make_doc  # noqa: E402,F401


def test_p2_manifest_criteria_are_required():
    assert 'estate_manifest_current' in gate.REQUIRED_CRITERIA
    assert 'policy_manifest_current' in gate.REQUIRED_CRITERIA
    # they must be checked after the quorum round digest is bound
    i_bind = gate.REQUIRED_CRITERIA.index('round_digest_bound')
    assert gate.REQUIRED_CRITERIA.index('estate_manifest_current') > i_bind
    assert gate.REQUIRED_CRITERIA.index('policy_manifest_current') > i_bind


def test_p2_estate_manifest_is_deterministic_and_complete():
    a = md.estate_manifest()
    b = md.estate_manifest()
    assert a['digest'] == b['digest'] and len(a['digest']) == 64
    assert a['schema'] == 'mw/estate-manifest/v1'
    assert a['missing'] == []
    for rel in ('engine_state/protected_gate.py', 'engine_state/protected_effect_engine.py',
                'Core/mutual_witness/quorum.py', 'engine_state/attestation_refresher.py'):
        assert rel in a['files'] and a['files'][rel]['sha256']


def test_p2_policy_manifest_tracks_policy_values():
    reg = md.load_current_registry()
    a = md.policy_manifest(reg=reg)
    assert a['schema'] == 'mw/policy-manifest/v1' and len(a['digest']) == 64
    assert a['values']['protected_actions']
    b = md.policy_manifest(reg=reg)
    assert a['digest'] == b['digest']
    # changing any covered policy value must change the digest
    orig = gate.MAX_ATTEST_AGE_S
    try:
        gate.MAX_ATTEST_AGE_S = orig + 1
        assert md.policy_manifest(reg=reg)['digest'] != a['digest']
    finally:
        gate.MAX_ATTEST_AGE_S = orig


def test_p2_current_digests_computes_without_error():
    c = md.current_digests()
    assert c['error'] is None
    assert len(c['estate_manifest_digest']) == 64
    assert len(c['policy_manifest_digest']) == 64


def test_p2_valid_document_with_digests_verifies(env):
    doc = _make_doc(env)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is True, res['blocking_criteria']
    crit = {c['criterion_id']: c['passed'] for c in res['criteria']}
    assert crit['estate_manifest_current'] is True
    assert crit['policy_manifest_current'] is True


def test_p2_document_without_manifest_digests_is_rejected(env):
    doc = _make_doc(env)
    for b in doc['bundles']:
        b['payload'].pop('estate_manifest_digest', None)
        b['payload'].pop('policy_manifest_digest', None)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    blocked = {c['criterion_id'] for c in res['blocking_criteria']}
    assert 'estate_manifest_current' in blocked
    assert 'policy_manifest_current' in blocked


def test_p2_estate_drift_is_rejected(env, monkeypatch):
    doc = _make_doc(env)
    monkeypatch.setattr(md, 'estate_manifest',
                        lambda repo=None: {'digest': 'f' * 64, 'missing': [], 'files': {}})
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    blocked = [c for c in res['blocking_criteria'] if c['criterion_id'] == 'estate_manifest_current']
    assert blocked and blocked[0]['reason'].startswith('drift:')


def test_p2_policy_drift_is_rejected(env, monkeypatch):
    doc = _make_doc(env)
    monkeypatch.setattr(md, 'policy_manifest',
                        lambda repo=None, gate=None, reg=None: {'digest': 'e' * 64})
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    blocked = [c for c in res['blocking_criteria'] if c['criterion_id'] == 'policy_manifest_current']
    assert blocked and blocked[0]['reason'].startswith('drift:')


def _round(est, pol):
    return {'round_id': 'r', 'ts': 1000, 'summary': {
        'ok': True, 'approved': True, 'absent': [],
        'heads': {'phone': {'seq': 1, 'digest': 'a' * 64},
                  'laptop': {'seq': 1, 'digest': 'a' * 64}},
        'estate_manifest_digest': est, 'policy_manifest_digest': pol}}


def _codes(alerts):
    return {a['code'] for a in alerts}


def test_p2_health_clean_when_digests_match():
    now = {'estate_manifest_digest': '1' * 64, 'policy_manifest_digest': '2' * 64, 'error': None}
    alerts = witness_health.evaluate([_round('1' * 64, '2' * 64)], now=1000, interval_s=900,
                                     registered=('phone', 'laptop'), manifest_now=now)
    assert alerts == []


def test_p2_health_alerts_on_estate_and_policy_drift():
    now = {'estate_manifest_digest': '1' * 64, 'policy_manifest_digest': '2' * 64, 'error': None}
    alerts = witness_health.evaluate([_round('0' * 64, '9' * 64)], now=1000, interval_s=900,
                                     registered=('phone', 'laptop'), manifest_now=now)
    codes = _codes(alerts)
    assert 'estate_manifest_drift' in codes and 'policy_manifest_drift' in codes


def test_p2_health_alerts_on_missing_digests_and_check_failure():
    now = {'estate_manifest_digest': '1' * 64, 'policy_manifest_digest': '2' * 64, 'error': None}
    alerts = witness_health.evaluate([_round(None, None)], now=1000, interval_s=900,
                                     registered=('phone', 'laptop'), manifest_now=now)
    codes = _codes(alerts)
    assert 'estate_manifest_missing' in codes and 'policy_manifest_missing' in codes
    bad = {'estate_manifest_digest': None, 'policy_manifest_digest': None, 'error': 'OSError:x'}
    alerts = witness_health.evaluate([_round('1' * 64, '2' * 64)], now=1000, interval_s=900,
                                     registered=('phone', 'laptop'), manifest_now=bad)
    assert 'manifest_check_failed' in _codes(alerts)
    # default manifest_now=None keeps pure round-chain semantics
    assert witness_health.evaluate([_round('1' * 64, '1' * 64)], now=1000, interval_s=900,
                                   registered=('phone', 'laptop')) == []


def test_p2_tampered_payload_digest_is_rejected(env):
    doc = _make_doc(env)
    doc['bundles'][0]['payload']['estate_manifest_digest'] = '0' * 64
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    blocked = {c['criterion_id'] for c in res['blocking_criteria']}
    # signature covers payload -> quorum_verified fails before the manifest check
    assert 'quorum_verified' in blocked
