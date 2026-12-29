"""Ed25519 signing with domain separation and strict hex validation.

Signature input is always:
    b"root-m001/mutual-witness/v1/" + domain_ascii + b"\\n" + canonical_bytes(obj)

Domains used by the core: registry, checkpoint, cosignature, key-rotation.
``control-anchor`` (R025) is the owner signature over a control-plane anchor
record; it shares the prefix so a signature can never cross domains.
A signature made for one domain/artifact type can never verify for another
(R022 S6).
"""
import hashlib
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .canonical import canonical_bytes
from .errors import SignatureInvalid, TypeValidationError

PREFIX = b"root-m001/mutual-witness/v1/"

_HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")
_HEX32 = re.compile(r"\A[0-9a-f]{32}\Z")
_HEX128 = re.compile(r"\A[0-9a-f]{128}\Z")
_HEX130 = re.compile(r"\A04[0-9a-f]{128}\Z")

DOMAINS = ("registry", "checkpoint", "cosignature", "key-rotation",
           "control-anchor", "receipt", "runtime-attestation", "exchange",
           "presence_grant")


_HEX = {32: _HEX32, 64: _HEX64, 128: _HEX128, 130: _HEX130}


def is_hex(v, n):
    pat = _HEX.get(n)
    return pat is not None and type(v) is str and pat.match(v) is not None


def key_id(pub_raw: bytes) -> str:
    return hashlib.sha256(b"mw-key-id/v1" + pub_raw).hexdigest()[:32]


def domain_input(domain: str, data: bytes) -> bytes:
    if type(domain) is not str or not domain or not domain.isascii():
        raise TypeValidationError("domain")
    if domain not in DOMAINS:
        raise TypeValidationError("unknown_domain:" + domain)
    if type(data) is not bytes:
        raise TypeValidationError("data_not_bytes")
    return PREFIX + domain.encode("ascii") + b"\n" + data


class Signer:
    """Holds an Ed25519 private key. Never serialises it implicitly."""

    def __init__(self, key: Ed25519PrivateKey):
        if not isinstance(key, Ed25519PrivateKey):
            raise TypeValidationError("not_ed25519_private_key")
        self._key = key
        self.pub_raw = key.public_key().public_bytes_raw()
        self.pub_hex = self.pub_raw.hex()
        self.key_id = key_id(self.pub_raw)

    @classmethod
    def generate(cls):
        return cls(Ed25519PrivateKey.generate())

    def sign_bytes(self, domain: str, data: bytes) -> str:
        return self._key.sign(domain_input(domain, data)).hex()

    def sign_object(self, domain: str, obj_without_sig: dict) -> str:
        return self.sign_bytes(domain, canonical_bytes(obj_without_sig))

    def sign_raw(self, data: bytes) -> str:
        """Raw Ed25519 signature for external wire formats (e.g. C2SP)."""
        if type(data) is not bytes:
            raise TypeValidationError("raw_data_not_bytes")
        return self._key.sign(data).hex()


def verify_bytes(pub_raw: bytes, domain: str, data: bytes, sig_hex: str) -> None:
    if not is_hex(sig_hex, 128):
        raise SignatureInvalid("sig_format")
    try:
        Ed25519PublicKey.from_public_bytes(pub_raw).verify(
            bytes.fromhex(sig_hex), domain_input(domain, data))
    except (InvalidSignature, ValueError):
        raise SignatureInvalid(domain)


def verify_object(pub_raw: bytes, domain: str, obj_without_sig: dict, sig_hex: str) -> None:
    verify_bytes(pub_raw, domain, canonical_bytes(obj_without_sig), sig_hex)


def valid_p256_pub(hw_pub_hex: str) -> bool:
    if not is_hex(hw_pub_hex, 130):
        return False
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), bytes.fromhex(hw_pub_hex))
        return True
    except ValueError:
        return False


def verify_p256_bytes(hw_pub_hex: str, domain: str, data: bytes, sig_hex: str) -> None:
    """Verify a CNG-platform raw r||s P-256 signature over the same domain input.

    hw_pub_hex is a SEC1 uncompressed point (04 || X || Y). CNG ECDsaCng emits
    IEEE-P1363 r||s; cryptography verifies DER, so convert without loosening.
    """
    if not is_hex(hw_pub_hex, 130):
        raise SignatureInvalid("hw_pub_format")
    if not is_hex(sig_hex, 128):
        raise SignatureInvalid("hw_sig_format")
    if type(data) is not bytes:
        raise TypeValidationError("data_not_bytes")
    r = int(sig_hex[:64], 16)
    s = int(sig_hex[64:], 16)
    try:
        pub = ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), bytes.fromhex(hw_pub_hex))
        pub.verify(utils.encode_dss_signature(r, s), domain_input(domain, data),
                   ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        raise SignatureInvalid("hardware:" + domain)


def verify_p256_object(hw_pub_hex: str, domain: str, obj_without_sig: dict,
                       sig_hex: str) -> None:
    verify_p256_bytes(hw_pub_hex, domain, canonical_bytes(obj_without_sig), sig_hex)


def resolve_sig(obj: dict, domain: str, pub_raw: bytes) -> dict:
    """Pop the 'sig' field after verifying it; returns the unsigned view."""
    if type(obj) is not dict or "sig" not in obj:
        raise SignatureInvalid("missing_sig")
    unsigned = {k: v for k, v in obj.items() if k != "sig"}
    verify_object(pub_raw, domain, unsigned, obj["sig"])
    return unsigned
