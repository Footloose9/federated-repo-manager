"""F-03: TPM NV monotonic counter anti-rollback tests (Pi helper invariant).

The Pi witness state file (pair_state.json) and the counter anchor are both
writable by the SSH user. The security property comes from the SLM9670 TPM NV
counter at 0x01500020: every committed round increments it, and a state file
restored behind the counter is refused with NV_COUNTER_AHEAD.
"""
import importlib.util
import os
import sys

import pytest

REPO = r'C:\Users\iamhu\FabricaUltima'
for p in (REPO, os.path.join(REPO, 'engine_state')):
    if p not in sys.path:
        sys.path.insert(0, p)

HELPER = os.path.join(REPO, 'engine_state', 'mutual_witness',
                      'M4_LIVE_PAIR_20261224', 'pi_pair_helper.py')
# Pi helper uses POSIX fcntl for its request rate lock; stub it to import the
# pure helper logic on Windows (never called in these tests).
import types
if 'fcntl' not in sys.modules:
    _fcntl = types.ModuleType('fcntl')
    _fcntl.flock = lambda *a, **k: None
    _fcntl.LOCK_EX, _fcntl.LOCK_UN = 2, 8
    sys.modules['fcntl'] = _fcntl
_spec = importlib.util.spec_from_file_location('pi_pair_helper_repo', HELPER)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _anchor(seq, counter):
    return {'schema': 'mw/tpm-counter-anchor/v1', 'index': '0x01500020',
            'seq': seq, 'counter': counter}


def test_consistent_anchor_and_state_pass():
    a = _anchor(421, 1)
    assert mod._check_counter_state(a, 421, 1) == 1
    assert mod._check_counter_state(a, 422, 2) == 2
    assert mod._check_counter_state(a, 425, 5) == 5


def test_restored_state_behind_counter_is_refused():
    a = _anchor(422, 2)
    # pair_state.json restored to the previous committed round, NV counter at 2
    with pytest.raises(RuntimeError, match='NV_COUNTER_AHEAD'):
        mod._check_counter_state(a, 421, 2)
    # pair_state.json restored far back
    with pytest.raises(RuntimeError, match='NV_COUNTER_AHEAD'):
        mod._check_counter_state(a, 300, 2)
    # counter and anchor file both restored behind an advanced NV counter (the
    # attacker keeps the live NV counter): state says seq=300 counter=1, NV=2
    with pytest.raises(RuntimeError, match='NV_COUNTER_AHEAD'):
        mod._check_counter_state(_anchor(300, 1), 300, 2)


def test_counter_behind_anchor_is_refused():
    with pytest.raises(RuntimeError, match='NV_COUNTER_BEHIND'):
        mod._check_counter_state(_anchor(422, 5), 422, 2)


def test_missing_anchor_is_refused():
    with pytest.raises(RuntimeError, match='TPM_COUNTER_ANCHOR_MISSING'):
        mod._check_counter_state(None, 421, 1)


def test_helper_exposes_counter_commands_and_index():
    assert mod.TPM_NV_INDEX == '0x01500020'
    assert 'nv_counter' in mod.COMMANDS
    assert 'bootstrap_counter_anchor' in mod.COMMANDS
    assert 'verify_commit' in mod.COMMANDS


def test_verify_commit_advances_counter_before_persisting_state():
    src = open(HELPER, encoding='utf-8').read()
    vc = src[src.index('def _verify_commit(req):'):src.index('def _c2sp_line(req):')]
    i_check = vc.index('_check_counter_state(')
    i_verify = vc.index('verify_quorum(')
    i_inc = vc.index('_nv_counter_increment()')
    i_save = vc.index('state.save_atomic(STATE_PATH)')
    i_anchor = vc.index('_counter_anchor_save(')
    assert i_check < i_verify < i_inc < i_save < i_anchor
    # payload counter field, when present, must equal the live NV counter
    assert 'pi_tpm_counter' in vc and 'NV_COUNTER_MISMATCH' in vc


def test_refresher_binds_pi_tpm_counter_in_payload():
    src = open(os.path.join(REPO, 'engine_state', 'attestation_refresher.py'),
               encoding='utf-8').read()
    i_payload = src.index('payload = {')
    i_nv = src.index('payload["pi_tpm_counter"] = int(_nvc.get("counter"))')
    i_cp = src.index('def build_local_cp(v):')
    assert i_payload < i_nv < i_cp, 'counter must be in payload before checkpoints sign it'
