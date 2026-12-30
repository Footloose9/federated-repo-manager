"""Owner-presence enforcement: protected effects need a Windows Hello grant.

A round payload attesting ``owner_presence`` is not enough; ``decide()`` calls
``presence_gate()`` which re-verifies the newest ``mw/presence-grant/v1`` against
the root-signed registry on every protected decision.  The daily ceremony
(engine_state/presence_ceremony.py) is idempotent: at most one Hello prompt per
24 h, silent skip when a fresh grant already exists.
"""
import os
import sys
import types

import pytest

REPO = r'C:\Users\iamhu\FabricaUltima'
ENGINE = os.path.join(REPO, 'engine_state')
for _p in (REPO, ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import protected_effect_engine as engine  # noqa: E402
import presence_ceremony as ceremony  # noqa: E402
import prompt_integrity as _prompt_integrity  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_prompt_state(monkeypatch, tmp_path):
    path = str(tmp_path / 'prompt_state.json')
    monkeypatch.setenv('FU_PROMPT_INTEGRITY_STATE', path)
    _prompt_integrity._atomic_write(path, _prompt_integrity._default_state())


def _stub_presence(monkeypatch, rec):
    mod = types.SimpleNamespace(round_presence=lambda now=None, _rec=rec: dict(_rec))
    monkeypatch.setitem(sys.modules, 'owner_presence', mod)
    return mod


def _no_audit(monkeypatch):
    rows = []
    monkeypatch.setattr(engine, '_append', lambda rec: rows.append(rec) or rec)
    return rows


def test_decide_denies_without_presence_grant(monkeypatch, tmp_path):
    rows = _no_audit(monkeypatch)
    monkeypatch.setattr(engine.gate, 'ATTESTATION', str(tmp_path / 'none.json'))
    _stub_presence(monkeypatch, {'present': False, 'reason': 'GRANT_EXPIRED'})
    allow, reason, facets = engine.decide('delete.any', 'subject')
    assert allow is False
    assert reason == 'owner_presence_required'
    assert 'PRESENCE' not in facets
    assert any(r.get('reason') == 'owner_presence_required' and r.get('decision') == 'DENY'
               for r in rows)


def test_decide_proceeds_past_presence_with_valid_grant(monkeypatch, tmp_path):
    _no_audit(monkeypatch)
    monkeypatch.setattr(engine.gate, 'ATTESTATION', str(tmp_path / 'none.json'))
    _stub_presence(monkeypatch, {'present': True, 'strength': 'triple_round_colocated',
                                 'grant_id': 'PRESENCE_TEST'})
    allow, reason, facets = engine.decide('delete.any', 'subject')
    # no attestation + no approval -> still fail-closed, but NOT on presence
    assert allow is False
    assert reason == 'protected_fail_closed_no_approval'
    assert facets['PRESENCE'] == 'grant:triple_round_colocated'


def test_presence_gate_fails_closed_when_module_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, 'owner_presence', None)
    ok, why, rec = engine.presence_gate()
    assert ok is False
    assert why.startswith('owner_presence_unavailable:')
    assert rec == {}


def test_presence_gate_reports_grant(monkeypatch):
    _stub_presence(monkeypatch, {'present': True, 'strength': 'windows_hello_local',
                                 'grant_id': 'PRESENCE_A', 'age_s': 60, 'ttl_s': 259200})
    ok, why, rec = engine.presence_gate()
    assert ok is True
    assert why == 'owner_presence_grant:windows_hello_local'
    assert rec['grant_id'] == 'PRESENCE_A'


def _ceremony_env(monkeypatch, tmp_path, rec, issue=None):
    monkeypatch.setattr(ceremony, 'LOG_PATH', str(tmp_path / 'ceremony_log.jsonl'))
    monkeypatch.setattr(ceremony.owner_presence, 'round_presence',
                        lambda now=None, _rec=rec: dict(_rec))
    calls = []

    def _issue(**kw):
        calls.append(kw)
        if isinstance(issue, Exception):
            raise issue
        return issue or {'grant_id': 'PRESENCE_NEW', 'strength': 'windows_hello_local',
                         'verified_utc': '2026-12-29T12:00:00Z', 'expires_epoch': 1798600000}
    monkeypatch.setattr(ceremony.owner_presence, 'issue_from_hello', _issue)
    return calls


def test_ceremony_skips_silently_when_grant_is_fresh(monkeypatch, tmp_path):
    calls = _ceremony_env(monkeypatch, tmp_path,
                          {'present': True, 'age_s': 3600, 'strength': 'windows_hello_local',
                           'grant_id': 'PRESENCE_A'})
    out = ceremony.run(now=1798600000)
    assert out['outcome'] == 'SKIP_FRESH'
    assert calls == []
    assert os.path.isfile(ceremony.LOG_PATH)


def test_ceremony_prompts_once_when_grant_is_older_than_a_day(monkeypatch, tmp_path):
    calls = _ceremony_env(monkeypatch, tmp_path,
                          {'present': True, 'age_s': 25 * 3600,
                           'strength': 'windows_hello_local', 'grant_id': 'PRESENCE_A'})
    out = ceremony.run(now=1798600000)
    assert out['outcome'] == 'ISSUED'
    assert out['grant']['grant_id'] == 'PRESENCE_NEW'
    assert len(calls) == 1
    assert 'fingerprint' in calls[0]['message'].lower()


def test_ceremony_reports_hello_denial(monkeypatch, tmp_path):
    calls = _ceremony_env(monkeypatch, tmp_path, {'present': False, 'reason': 'NO_VALID_GRANT'},
                          issue=RuntimeError('PRESENCE_HELLO_FAILED:Canceled'))
    out = ceremony.run(now=1798600000)
    assert out['outcome'] == 'NOT_VERIFIED'
    assert 'PRESENCE_HELLO_FAILED' in out['detail']
    assert len(calls) == 1


def test_ceremony_force_prompts_despite_fresh_grant(monkeypatch, tmp_path):
    calls = _ceremony_env(monkeypatch, tmp_path,
                          {'present': True, 'age_s': 30, 'strength': 'windows_hello_local',
                           'grant_id': 'PRESENCE_A'})
    out = ceremony.run(force=True, now=1798600000)
    assert out['outcome'] == 'ISSUED'
    assert len(calls) == 1
