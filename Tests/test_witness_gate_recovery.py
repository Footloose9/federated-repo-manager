import datetime, json, sys
sys.path.insert(0, r"C:\Users\iamhu\FabricaUltima\engine_state")
sys.path.insert(0, r"C:\Users\iamhu\FabricaUltima")
import pytest
import protected_gate as gate
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from Core.mutual_witness.canonical import canonical_bytes


@pytest.fixture(autouse=True)
def _isolated_gate_store(tmp_path, monkeypatch):
    """Hermetic: the legacy-key probe must never read (or depend on) the live owner_gate store."""
    monkeypatch.setattr(gate, "GATE_STORE", str(tmp_path / "owner_gate.json"))


def _sign(payload, priv, pub_hex):
    msg = gate._domain_input(gate.APPROVAL_DOMAIN, canonical_bytes(payload))
    return priv.sign(msg).hex(), pub_hex


def _make_receipt(now, ttl=30):
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    text = json.dumps({"schema": "mw/gate-state/v1", "epoch": 7}, sort_keys=True)
    base = {
        "schema": gate.RECOVERY_BASELINE_SCHEMA,
        "captured_at": gate._utc_z(now),
        "gate_state_path": "witness_gate_state.json",
        "gate_state_sha256": gate._sha256(text.encode("utf-8")),
        "gate_state_text": text,
    }
    bsha = gate.recovery_baseline_digest(base)
    payload = gate.make_approval_payload(gate.RECOVERY_ACTION, bsha, bsha, ttl, nonce="a" * 32, now=now)
    sig, pub = _sign(payload, priv, pub)
    return {"schema": gate.RECOVERY_RECEIPT_SCHEMA, "baseline": base,
            "baseline_sha256": bsha, "approval": {"payload": payload, "sig": sig}}, pub, now


def test_valid_recovery_receipt_verifies():
    r, pub, now = _make_receipt(datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.timezone.utc))
    out = gate.verify_recovery_receipt(r, pub_hex=pub, now=now)
    assert out["verified"] is True, out


def test_tampered_baseline_fails_hash():
    r, pub, now = _make_receipt(datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.timezone.utc))
    r["baseline"]["gate_state_text"] = r["baseline"]["gate_state_text"].replace("7", "8")
    out = gate.verify_recovery_receipt(r, pub_hex=pub, now=now)
    assert out["verified"] is False and out["reason"] == "RECOVERY_BASELINE_STATE_HASH_MISMATCH"


def test_signed_digest_does_not_cover_changed_baseline():
    r, pub, now = _make_receipt(datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.timezone.utc))
    r["baseline"]["captured_at"] = "2026-12-25T00:00:00Z"
    out = gate.verify_recovery_receipt(r, pub_hex=pub, now=now)
    assert out["verified"] is False and out["reason"] == "RECOVERY_BASELINE_DIGEST_MISMATCH"


def test_wrong_signature_or_expired_fails():
    r, pub, now = _make_receipt(datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.timezone.utc))
    bad = json.loads(json.dumps(r)); bad["approval"]["sig"] = "0" * 128
    out = gate.verify_recovery_receipt(bad, pub_hex=pub, now=now)
    assert out["verified"] is False and out["reason"] == "RECOVERY_SIGNATURE_INVALID"
    later = now + datetime.timedelta(seconds=31)
    out = gate.verify_recovery_receipt(r, pub_hex=pub, now=later)
    assert out["verified"] is False and out["reason"] == "APPROVAL_EXPIRED"


def test_live_baseline_matches_disk_state():
    import os
    base = gate.make_recovery_baseline()
    assert base["gate_state_present"] is os.path.isfile(gate.GATE_STATE)
    if os.path.isfile(gate.GATE_STATE):
        with open(gate.GATE_STATE, encoding="utf-8") as f:
            text = f.read()
        assert base["gate_state_text"] == text
        assert base["gate_state_sha256"] == gate._sha256(text.encode("utf-8"))
    else:
        assert base["gate_state_text"] is None and base["gate_state_sha256"] is None


def test_absent_baseline_round_trips_verification():
    import datetime as dt
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    now = dt.datetime(2026, 12, 26, 12, 0, tzinfo=dt.timezone.utc)
    base = {"schema": gate.RECOVERY_BASELINE_SCHEMA, "captured_at": gate._utc_z(now),
            "gate_state_path": "witness_gate_state.json", "gate_state_present": False,
            "gate_state_sha256": None, "gate_state_text": None}
    bsha = gate.recovery_baseline_digest(base)
    payload = gate.make_approval_payload(gate.RECOVERY_ACTION, bsha, bsha, 20, nonce="b" * 32, now=now)
    sig, _ = _sign(payload, priv, pub)
    r = {"schema": gate.RECOVERY_RECEIPT_SCHEMA, "baseline": base, "baseline_sha256": bsha,
         "approval": {"payload": payload, "sig": sig}}
    assert gate.verify_recovery_receipt(r, pub_hex=pub, now=now)["verified"] is True


def _absent_receipt(now, ttl=30, nonce="c" * 32):
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    base = {"schema": gate.RECOVERY_BASELINE_SCHEMA, "captured_at": gate._utc_z(now),
            "gate_state_path": "witness_gate_state.json", "gate_state_present": False,
            "gate_state_sha256": None, "gate_state_text": None}
    bsha = gate.recovery_baseline_digest(base)
    payload = gate.make_approval_payload(gate.RECOVERY_ACTION, bsha, bsha, ttl, nonce=nonce, now=now)
    sig, _ = _sign(payload, priv, pub)
    return {"schema": gate.RECOVERY_RECEIPT_SCHEMA, "baseline": base, "baseline_sha256": bsha,
            "approval": {"payload": payload, "sig": sig}}, pub


def test_restore_absent_baseline_removes_state_and_audits(tmp_path, monkeypatch):
    now = datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.timezone.utc)
    r, pub = _absent_receipt(now, nonce="d" * 32)
    monkeypatch.setattr(gate, "GATE_STATE", str(tmp_path / "gate_state.json"))
    monkeypatch.setattr(gate, "GATE_KEY_PATH", str(tmp_path / "gate_state.key"))
    monkeypatch.setattr(gate, "AUDIT", str(tmp_path / "audit.jsonl"))
    (tmp_path / "gate_state.json").write_text('{"bad": true}', encoding="utf-8")
    out = gate.restore_recovery_receipt(r, pub_hex=pub, now=now)
    assert out["restored"] is True, out
    assert not (tmp_path / "gate_state.json").exists()
    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["action"] == gate.RECOVERY_ACTION


def test_restore_rejects_tampered_receipt_without_writing(tmp_path, monkeypatch):
    now = datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.timezone.utc)
    r, pub = _absent_receipt(now, nonce="e" * 32)
    r["baseline"]["captured_at"] = "2026-12-25T00:00:00Z"
    target = tmp_path / "gate_state.json"
    target.write_text('{"keep": true}', encoding="utf-8")
    monkeypatch.setattr(gate, "GATE_STATE", str(target))
    monkeypatch.setattr(gate, "AUDIT", str(tmp_path / "audit.jsonl"))
    out = gate.restore_recovery_receipt(r, pub_hex=pub, now=now)
    assert out["restored"] is False
    assert target.read_text(encoding="utf-8") == '{"keep": true}'
    assert not (tmp_path / "audit.jsonl").exists()
