import copy, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "engine_state"))
import pytest
import exchange_log as ex
import attestation_refresher as ar

REAL = os.path.exists(ex.LOG_PATH) and os.path.getsize(ex.LOG_PATH) > 0


def _ctx():
    obj, reg, root = ar.load_registry()
    key = reg.by_vertex["laptop"][0].key_id
    return obj, reg, key


@pytest.mark.skipif(not REAL, reason="no exchange log")
def test_real_exchange_chain_verifies():
    obj, reg, key = _ctx()
    rows = ex.read_log()
    assert rows
    assert ex.verify_chain(reg, rows, key) is True
    assert rows[0]["core"]["draft"]["model"]["manifest_digest"]
    assert rows[0]["core"]["draft"]["model"]["gguf_digest"].startswith("sha256:")


@pytest.mark.skipif(not REAL, reason="no exchange log")
def test_tampered_draft_rejected():
    obj, reg, key = _ctx()
    rows = copy.deepcopy(ex.read_log())
    rows[0]["core"]["draft"]["response_sha256"] = "11" * 32
    with pytest.raises(Exception):
        ex.verify_chain(reg, rows, key)


@pytest.mark.skipif(not REAL, reason="no exchange log")
def test_tampered_anchor_receipt_rejected():
    obj, reg, key = _ctx()
    rows = copy.deepcopy(ex.read_log())
    rows[0]["anchor"]["receipt"]["entry_digest"] = "22" * 32
    with pytest.raises(Exception):
        ex.verify_chain(reg, rows, key)


@pytest.mark.skipif(not REAL, reason="no exchange log")
def test_anchor_receipt_hw_signature_required():
    obj, reg, key = _ctx()
    rows = copy.deepcopy(ex.read_log())
    rows[0]["anchor"]["receipt_hw_sig"] = "00" * 64
    with pytest.raises(Exception):
        ex.verify_chain(reg, rows, key)
