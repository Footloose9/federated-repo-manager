"""Checkpoints (a witness's own signed chain step) and cosignatures
(one witness endorsing another witness's checkpoint in the same round).

Verify-side validation is strict: exact field sets, exact python types
(bool is not an int), lowercase hex only, UTC timestamps of fixed shape.
"""
import re
from dataclasses import dataclass

from . import crypto
from .canonical import digest
from .errors import (ChallengeMismatch, DigestMismatch, SignatureInvalid,
                     TypeValidationError)

CHECKPOINT_SCHEMA = "mw/checkpoint/v1"
COSIGNATURE_SCHEMA = "mw/cosignature/v1"

_CP = {"schema", "vertex", "seq", "prev", "payload_digest", "challenge",
       "key_id", "issued_utc", "sig"}
_CP_HW = _CP | {"hw_sig"}
_CS = {"schema", "vertex", "seq", "target_digest", "target_vertex", "target_seq",
       "challenge", "key_id", "issued_utc", "sig"}
_CS_HW = _CS | {"hw_sig"}

_UTC = re.compile(r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z")
_CHALLENGE = re.compile(r"\A[0-9a-f]{32,128}\Z")


def _text(v, limit=64):
    return type(v) is str and 0 < len(v) <= limit and v.isascii() and v.isprintable()


def _utc(v):
    return type(v) is str and _UTC.match(v) is not None


def is_challenge(v):
    return type(v) is str and _CHALLENGE.match(v) is not None


@dataclass(frozen=True)
class CheckpointView:
    vertex: str
    seq: int
    prev: object
    payload_digest: str
    challenge: str
    key_id: str
    digest: str          # digest of the signed checkpoint (sig included)
    fault_domain: str
    root_type: str
    hardware_endorsed: bool = False


@dataclass(frozen=True)
class CosigView:
    vertex: str
    seq: int
    target_vertex: str
    target_seq: int
    target_digest: str
    challenge: str
    key_id: str
    fault_domain: str
    root_type: str = "software"
    hardware_endorsed: bool = False


def checkpoint_digest(cp: dict) -> str:
    return digest(cp)


def make_checkpoint(signer, vertex: str, seq: int, prev, payload, challenge: str,
                    issued_utc: str) -> dict:
    unsigned = {
        "schema": CHECKPOINT_SCHEMA,
        "vertex": vertex,
        "seq": seq,
        "prev": prev,
        "payload_digest": digest(payload),
        "challenge": challenge,
        "key_id": signer.key_id,
        "issued_utc": issued_utc,
    }
    out = dict(unsigned)
    out["sig"] = signer.sign_object("checkpoint", unsigned)
    hw = getattr(signer, "sign_hw_object", None)
    if hw is not None:
        out["hw_sig"] = hw("checkpoint", unsigned)
    return out


def verify_checkpoint(reg, cp, payload=None) -> CheckpointView:
    if type(cp) is not dict or set(cp) not in (_CP, _CP_HW):
        raise TypeValidationError("checkpoint_fields")
    has_hw = set(cp) == _CP_HW
    if cp["schema"] != CHECKPOINT_SCHEMA:
        raise TypeValidationError("checkpoint_schema")
    if not _text(cp["vertex"]) or not _text(cp["key_id"], 32):
        raise TypeValidationError("checkpoint_text")
    if not _text(cp["key_id"], 32) or not crypto.is_hex(cp["key_id"], 32):
        raise TypeValidationError("checkpoint_key_id")
    if type(cp["seq"]) is not int or cp["seq"] < 1 or cp["seq"] > 2 ** 53 - 1:
        raise TypeValidationError("checkpoint_seq")
    if cp["prev"] is not None and not crypto.is_hex(cp["prev"], 64):
        raise TypeValidationError("checkpoint_prev")
    if not crypto.is_hex(cp["payload_digest"], 64):
        raise TypeValidationError("checkpoint_payload_digest")
    if not is_challenge(cp["challenge"]):
        raise TypeValidationError("checkpoint_challenge")
    if not _utc(cp["issued_utc"]):
        raise TypeValidationError("checkpoint_issued_utc")
    if not crypto.is_hex(cp["sig"], 128):
        raise TypeValidationError("checkpoint_sig")
    if has_hw and not crypto.is_hex(cp["hw_sig"], 128):
        raise TypeValidationError("checkpoint_hw_sig")

    record = reg.witness_for(cp["vertex"], cp["key_id"], cp["seq"])
    unsigned = {k: v for k, v in cp.items() if k not in ("sig", "hw_sig")}
    crypto.verify_object(record.pub_raw, "checkpoint", unsigned, cp["sig"])
    if has_hw:
        if record.hw_pub is None:
            raise TypeValidationError("checkpoint_hw_unexpected")
        crypto.verify_p256_object(record.hw_pub, "checkpoint", unsigned, cp["hw_sig"])
    elif record.hw_required(cp["seq"]):
        raise SignatureInvalid("hardware_endorsement_missing")

    if payload is not None and digest(payload) != cp["payload_digest"]:
        raise DigestMismatch("payload")

    return CheckpointView(
        vertex=cp["vertex"], seq=cp["seq"], prev=cp["prev"],
        payload_digest=cp["payload_digest"], challenge=cp["challenge"],
        key_id=cp["key_id"], digest=checkpoint_digest(cp),
        fault_domain=record.fault_domain, root_type=record.root_type,
        hardware_endorsed=has_hw)


def make_cosignature(signer, vertex: str, seq: int, target_cp: dict,
                     challenge: str, issued_utc: str) -> dict:
    unsigned = {
        "schema": COSIGNATURE_SCHEMA,
        "vertex": vertex,
        "seq": seq,
        "target_digest": checkpoint_digest(target_cp),
        "target_vertex": target_cp["vertex"],
        "target_seq": target_cp["seq"],
        "challenge": challenge,
        "key_id": signer.key_id,
        "issued_utc": issued_utc,
    }
    out = dict(unsigned)
    out["sig"] = signer.sign_object("cosignature", unsigned)
    hw = getattr(signer, "sign_hw_object", None)
    if hw is not None:
        out["hw_sig"] = hw("cosignature", unsigned)
    return out


def verify_cosignature(reg, cs, challenge_expected: str) -> CosigView:
    if type(cs) is not dict or set(cs) not in (_CS, _CS_HW):
        raise TypeValidationError("cosig_fields")
    has_hw = set(cs) == _CS_HW
    if cs["schema"] != COSIGNATURE_SCHEMA:
        raise TypeValidationError("cosig_schema")
    if not _text(cs["vertex"]) or not _text(cs["target_vertex"]):
        raise TypeValidationError("cosig_text")
    if type(cs["seq"]) is not int or cs["seq"] < 1:
        raise TypeValidationError("cosig_seq")
    if type(cs["target_seq"]) is not int or cs["target_seq"] < 1:
        raise TypeValidationError("cosig_target_seq")
    if not crypto.is_hex(cs["target_digest"], 64):
        raise TypeValidationError("cosig_target_digest")
    if not is_challenge(cs["challenge"]) or not crypto.is_hex(cs["key_id"], 32):
        raise TypeValidationError("cosig_challenge_or_key")
    if not _utc(cs["issued_utc"]) or not crypto.is_hex(cs["sig"], 128):
        raise TypeValidationError("cosig_utc_or_sig")
    if has_hw and not crypto.is_hex(cs["hw_sig"], 128):
        raise TypeValidationError("cosig_hw_sig")

    record = reg.witness_for(cs["vertex"], cs["key_id"], cs["seq"])
    unsigned = {k: v for k, v in cs.items() if k not in ("sig", "hw_sig")}
    crypto.verify_object(record.pub_raw, "cosignature", unsigned, cs["sig"])
    if has_hw:
        if record.hw_pub is None:
            raise TypeValidationError("cosig_hw_unexpected")
        crypto.verify_p256_object(record.hw_pub, "cosignature", unsigned, cs["hw_sig"])
    elif record.hw_required(cs["seq"]):
        raise SignatureInvalid("hardware_endorsement_missing")
    if cs["challenge"] != challenge_expected:
        raise ChallengeMismatch("cosig")
    return CosigView(vertex=cs["vertex"], seq=cs["seq"],
                     target_vertex=cs["target_vertex"], target_seq=cs["target_seq"],
                     target_digest=cs["target_digest"], challenge=cs["challenge"],
                     key_id=cs["key_id"], fault_domain=record.fault_domain,
                     root_type=record.root_type, hardware_endorsed=has_hw)
