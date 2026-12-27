import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "engine_state"))
import pytest
import runtime_attestation as ra

LATEST = os.path.join(ROOT, "engine_state", "runtime_attestations", "latest.json")
PIN = os.path.join(ROOT, "engine_state", "pi5_quote_ak_pub.pem")
REAL = os.path.exists(LATEST) and os.path.exists(PIN)


def _doc():
    return json.load(open(LATEST, encoding="utf-8"))


@pytest.mark.skipif(not REAL, reason="no runtime attestation")
def test_real_runtime_attestation_verifies():
    out = ra.verify_document(_doc())
    assert out["verified"] is True
    q = out["quote"]
    assert q["checks"]["ak_pinned"] is True
    assert q["checks"]["nonce"] is True
    assert q["checks"]["pcr_digest"] is True
    assert q["checks"]["signature"] is True
    assert q["checks"]["magic"] is True
    assert q["checks"]["type_quote"] is True


@pytest.mark.skipif(not REAL, reason="no runtime attestation")
def test_manifest_is_model_bound_and_resolved():
    d = _doc()
    ms = [m for s in d["manifest"]["ollama"]["services"] for m in s["models"]
          if m.get("manifest_resolved")]
    assert ms, "at least one served model must resolve to local manifest/GGUF blobs"
    assert all(m.get("manifest_sha256_ok") for m in ms)


@pytest.mark.skipif(not REAL, reason="no runtime attestation")
def test_tampered_manifest_rejected():
    d = _doc()
    d["manifest"]["runtime"]["machine"] = "forged-machine"
    out = ra.verify_document(d)
    assert out["verified"] is False
