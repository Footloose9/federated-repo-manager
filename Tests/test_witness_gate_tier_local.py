"""Option two regression tests: non-phone tier_local (laptop + Pi) for
protected local effects, while high-risk effects keep tier2 with the V55
owner phone required as signer.

Policy is explicit in protected_gate.LOCAL_TIER_ACTIONS / TIER2_ACTIONS;
required_tier() is fail-closed to tier2 for anything not listed as local.
"""
import json
import os
import sys

import pytest

REPO = r'C:\Users\iamhu\FabricaUltima'
ENGINE = os.path.join(REPO, 'engine_state')
for p in (REPO, ENGINE):
    if p not in sys.path:
        sys.path.insert(0, p)

import protected_gate as gate  # noqa: E402
import protected_effect_engine as engine  # noqa: E402
from Core.mutual_witness import quorum  # noqa: E402
from Tests.test_witness_gate_p0 import env, _make_doc  # noqa: E402,F401

LOCAL_WITS = ('laptop', 'laptop-tpm', 'pi5')


def _without_phone(env, vertices=LOCAL_WITS):
    return [w for w in env['witnesses'] if w['vertex'] in vertices]


def _write_attestation(doc):
    with open(gate.ATTESTATION, 'w', encoding='utf-8') as f:
        json.dump(doc, f)


def test_tier_local_is_a_declared_quorum_tier():
    assert 'tier_local' in quorum.TIERS
    # high-risk tier stays declared
    assert 'tier2' in quorum.TIERS


def test_required_tier_mapping_is_explicit_and_fail_closed():
    for a in ('delete.any', 'overwrite.recorded_bytes', 'move.historical_custody',
              'execute.legacy_code', 'modify.ledger_rows', 'widen.scope',
              'scm_sync_automations'):
        assert gate.required_tier(a) == 'tier_local', a
    for a in ('apply.restoration_to_live', 'amend.owner_constitution',
              'publish.external', 'reintegrate_pinned_brain_code_routes'):
        assert gate.required_tier(a) == 'tier2', a
    # unknown / unlisted actions must fail closed to the phone tier
    assert gate.required_tier('some.new.protected_effect') == 'tier2'
    assert gate.required_tier(None) == 'tier2'
    # the two registries are disjoint
    assert not (gate.LOCAL_TIER_ACTIONS & gate.TIER2_ACTIONS)


def test_phone_less_round_verifies_under_tier_local_not_tier2(env):
    doc = _make_doc(env, witnesses=_without_phone(env))
    local = gate.verify_attestation_document(doc, tier='tier_local')
    assert local['verified'] is True, local.get('blocking_criteria')
    assert local['tier'] == 'tier_local'
    assert 'phone' not in local['vertices']
    assert 'pi5' in local['vertices']
    assert 'quorum_verified' not in [c['criterion_id'] for c in local['blocking_criteria']]

    strict = gate.verify_attestation_document(doc, tier='tier2')
    assert strict['verified'] is False
    assert 'quorum_verified' in [c['criterion_id'] for c in strict['blocking_criteria']]
    # default remains fail-closed tier2
    default = gate.verify_attestation_document(doc)
    assert default['verified'] is False


def test_laptop_and_pi_alone_below_threshold_is_rejected(env):
    doc = _make_doc(env, witnesses=_without_phone(env, ('laptop', 'pi5')))
    res = gate.verify_attestation_document(doc, tier='tier_local')
    assert res['verified'] is False
    assert 'quorum_verified' in [c['criterion_id'] for c in res['blocking_criteria']]


def test_tier_local_doc_cannot_authorize_high_risk_action(env):
    _write_attestation(_make_doc(env, witnesses=_without_phone(env)))
    ok, why, _ = engine.decide('publish.external', 'artifact-1')
    assert ok is False
    ok2, why2, _ = engine.decide('amend.owner_constitution', 'constitution')
    assert ok2 is False
    # the layer-specific reason is recorded in the audit ledger
    with open(gate.AUDIT, encoding='utf-8') as f:
        entries = [json.loads(line) for line in f if line.strip()]
    denied = [e for e in entries if e.get('decision') == 'DENY' and e.get('action') == 'publish.external'
              and str(e.get('reason', '')).startswith('ATTESTATION_INVALID:')]
    assert denied
    assert 'quorum_verified' in denied[-1]['reason']


def test_local_protected_action_allowed_once_then_replayed_under_tier_local(env):
    _write_attestation(_make_doc(env, witnesses=_without_phone(env)))
    ok, why, facets = engine.decide('overwrite.recorded_bytes', 'Core/file.py', params_digest='p1')
    assert ok is True, why
    assert why == 'quorum_attestation_verified'
    assert facets.get('IDENTITY') == 'witness'
    ok2, why2, _ = engine.decide('overwrite.recorded_bytes', 'Core/file.py', params_digest='p1')
    assert ok2 is False
    assert why2 == 'protected_fail_closed_no_approval'
    # single-use audit carries the enforcing tier, and the replay is recorded
    with open(gate.AUDIT, encoding='utf-8') as f:
        entries = [json.loads(line) for line in f if line.strip()]
    allows = [e for e in entries if e.get('decision') == 'ALLOW'
              and e.get('reason') == 'quorum_attestation_verified'
              and e.get('subject') == 'Core/file.py']
    assert allows and allows[-1].get('tier') == 'tier_local'
    assert 'phone' not in (allows[-1].get('vertices') or [])
    replays = [e for e in entries if e.get('reason') == 'ATTESTATION_REPLAY'
               and e.get('subject') == 'Core/file.py']
    assert replays


def test_high_risk_action_still_requires_phone_tier(env):
    doc = _make_doc(env)  # full witness set incl. phone + phone round log
    assert gate.verify_attestation_document(doc, tier='tier2')['verified'] is True
    _write_attestation(doc)
    ok, why, _ = engine.decide('publish.external', 'release.bin', params_digest='p2')
    assert ok is True, why
    ok2, why2, _ = engine.decide('publish.external', 'release.bin', params_digest='p2')
    assert ok2 is False
    with open(gate.AUDIT, encoding='utf-8') as f:
        entries = [json.loads(line) for line in f if line.strip()]
    assert [e for e in entries if e.get('reason') == 'ATTESTATION_REPLAY'
            and e.get('subject') == 'release.bin']


def test_status_reports_required_tier_and_local_availability(env):
    _write_attestation(_make_doc(env, witnesses=_without_phone(env)))
    st_local = engine.status_for('overwrite.recorded_bytes', 'Core/x.py')
    assert st_local['required_tier'] == 'tier_local'
    assert st_local['attestation']['available'] is True
    assert st_local['attestation']['tier'] == 'tier_local'
    st_tier2 = engine.status_for('publish.external', 'release.bin')
    assert st_tier2['required_tier'] == 'tier2'
    assert st_tier2['attestation']['available'] is False


def test_effect_guard_is_enforced_by_live_tier_local_quorum(env):
    from Core import effect_guard
    _write_attestation(_make_doc(env, witnesses=_without_phone(env)))
    facets = effect_guard.require_witness('delete.any', 'plan:rootA', params_digest='pd')
    assert facets.get('IDENTITY') == 'witness'
    with open(gate.AUDIT, encoding='utf-8') as f:
        entries = [json.loads(line) for line in f if line.strip()]
    allows = [e for e in entries if e.get('decision') == 'ALLOW'
              and e.get('subject') == 'plan:rootA']
    assert allows and allows[-1].get('tier') == 'tier_local'
    with pytest.raises(effect_guard.ProtectedEffectDenied) as ctx:
        effect_guard.require_witness('publish.external', 'release.bin')
    assert ctx.value.reason == 'protected_fail_closed_no_approval'
