import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine_state"))
import pytest
import phone_attestation as pa
from Core.mutual_witness import checkpoint, crypto, policy_floor

ENG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine_state")
RES = os.path.join(ENG, "phone_hw_enroll_result.json")
PEND = os.path.join(ENG, "phone_hw_enroll_pending.json")
REAL = os.path.exists(RES) and os.path.exists(PEND)


def _load():
    spec = json.load(open(RES, encoding="utf-8"))["spec"]
    ch = json.load(open(PEND, encoding="utf-8"))["challenge"]
    return spec, ch


@pytest.mark.skipif(not REAL, reason="no enrolled phone attestation")
def test_real_strongbox_evidence_verifies():
    spec, ch = _load()
    out = pa.verify_attestation_spec(spec, ch)
    assert out["verified"] is True
    assert out["attestation_security_level"] == 2
    assert out["root_serial"] == "f92009e853b6b045"


@pytest.mark.skipif(not REAL, reason="no enrolled phone attestation")
def test_wrong_challenge_rejected():
    spec, ch = _load()
    with pytest.raises(pa.AttestationInvalid):
        pa.verify_attestation_spec(spec, "00" * 32)
    bad = dict(spec); bad["attestation_challenge"] = "11" * 32
    with pytest.raises(pa.AttestationInvalid):
        pa.verify_attestation_spec(bad, "11" * 32)


@pytest.mark.skipif(not REAL, reason="no enrolled phone attestation")
def test_tampered_ed25519_evidence_rejected():
    spec, ch = _load()
    bad = dict(spec); bad["signature"] = "00" * 64
    with pytest.raises(pa.AttestationInvalid):
        pa.verify_attestation_spec(bad, ch)


@pytest.mark.skipif(not REAL, reason="no enrolled phone attestation")
def test_wrong_hw_pub_rejected():
    spec, ch = _load()
    bad = dict(spec); bad["hw_pub"] = "04" + "11" * 64
    with pytest.raises(pa.AttestationInvalid):
        pa.verify_attestation_spec(bad, ch)


@pytest.mark.skipif(not REAL, reason="no enrolled phone attestation")
def test_corrupt_chain_rejected():
    spec, ch = _load()
    bad = dict(spec); bad["attestation_chain"] = ["AAAA", spec["attestation_chain"][1]]
    with pytest.raises(pa.AttestationInvalid):
        pa.verify_attestation_spec(bad, ch)


def test_parser_rejects_garbage():
    with pytest.raises(pa.AttestationInvalid):
        pa.parse_key_attestation(b"\x30\x03\x02\x01\x00")
