"""P3 regression tests: the phone's no-biometric round log must bind the round.

When the phone is in the quorum round, P3 requires a phone-signed mw/round-log/v1
proof whose entry for this round carries the phone checkpoint digest. This rejects
a phone that signed a round the host never saw (round_not_logged), a split view
(split_view), a different phone key (key_id), or a forged/tampered log (sig_invalid).
A round without the phone is unaffected (phone_absent).

The fixture binds the phone round log as part of _make_doc; these tests remove or
mutate it to prove each rejection path fails closed.
"""
import base64
import copy
import os
import sys

import pytest

REPO = r'C:\Users\iamhu\FabricaUltima'
ENGINE = os.path.join(REPO, 'engine_state')
for p in (REPO, ENGINE):
    if p not in sys.path:
        sys.path.insert(0, p)

import protected_gate as gate  # noqa: E402
from Tests.test_witness_gate_p0 import env, _make_doc, _attach_phone_round_log  # noqa: E402,F401


def _blocked(doc, cid):
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is False
    hits = [c for c in res['blocking_criteria'] if c['criterion_id'] == cid]
    assert hits, res['blocking_criteria']
    return hits[0]['reason']


def test_p3_valid_phone_round_log_verifies(env):
    doc = _make_doc(env)
    res = gate.verify_attestation_document(doc)
    assert res['verified'] is True, res['blocking_criteria']
    crit = {c['criterion_id']: c for c in res['criteria']}
    assert crit['phone_round_log_consistent']['passed'] is True
    assert crit['phone_round_log_consistent']['reason'] == 'ok'


def test_p3_missing_phone_log_is_rejected(env):
    doc = _make_doc(env)
    doc.pop('phone_round_log')
    assert _blocked(doc, 'phone_round_log_consistent') == 'missing'


def test_p3_split_view_digest_is_rejected(env):
    # The phone signed this round id but recorded a different checkpoint digest:
    # the host and phone disagree on what was signed.
    doc = _make_doc(env)
    _attach_phone_round_log(env, doc, entries=[{
        'round_id': doc['round_id'], 'round_digest': 'ab' * 32,
        'recorded_ms': 1766760000000}])
    assert _blocked(doc, 'phone_round_log_consistent') == 'split_view'


def test_p3_unlogged_round_is_rejected(env):
    # A phone log that has no entry for this round (the phone signed something
    # else, or never recorded it) cannot authorize this gate action.
    doc = _make_doc(env)
    _attach_phone_round_log(env, doc, entries=[{
        'round_id': 'OTHER_ROUND', 'round_digest': 'ab' * 32,
        'recorded_ms': 1766760000000}])
    assert _blocked(doc, 'phone_round_log_consistent') == 'round_not_logged'


def test_p3_tampered_log_signature_is_rejected(env):
    doc = _make_doc(env)
    p = doc['phone_round_log']
    p['sig'] = ('0' if p['sig'][0] != '0' else '1') + p['sig'][1:]
    assert _blocked(doc, 'phone_round_log_consistent') == 'sig_invalid'


def test_p3_tampered_log_body_is_rejected(env):
    doc = _make_doc(env)
    p = doc['phone_round_log']
    obj = __import__('json').loads(base64.b64decode(p['log_canon_b64']))
    obj['entries'][0]['round_id'] = 'REWRITTEN'
    p['log_canon_b64'] = base64.b64encode(
        __import__('json').dumps(obj, sort_keys=True, separators=(',', ':')).encode()).decode()
    assert _blocked(doc, 'phone_round_log_consistent') == 'sig_invalid'


def test_p3_wrong_phone_key_id_is_rejected(env):
    doc = _make_doc(env)
    _attach_phone_round_log(env, doc, key_id='f' * 32)
    assert _blocked(doc, 'phone_round_log_consistent') == 'key_id'


def test_p3_duplicate_round_entries_are_rejected(env):
    doc = _make_doc(env)
    phone_cp = next(b['checkpoint'] for b in doc['bundles']
                    if b['checkpoint']['vertex'] == 'phone')
    from Core.mutual_witness.checkpoint import checkpoint_digest
    e = {'round_id': doc['round_id'], 'round_digest': checkpoint_digest(phone_cp),
         'recorded_ms': 1766760000000}
    _attach_phone_round_log(env, doc, entries=[e, dict(e)])
    assert _blocked(doc, 'phone_round_log_consistent') == 'entry_round_id'


def test_p3_phone_absent_round_has_no_log_requirement(env):
    doc = _make_doc(env)
    ok, reason = gate._verify_phone_round_log(doc, None, ('laptop', 'laptop-tpm', 'pi5'))
    assert ok is True and reason == 'phone_absent'
