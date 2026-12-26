"""Canonical JSON (RFC 8785 / JCS subset) and digests.

Deliberate restrictions, all fail-closed:
  * only dict, list, str, int, bool, None survive (floats refused: no
    cross-language float formatting ambiguity),
  * object keys must be ASCII (so Python code-point sort == UTF-16 order),
  * integers limited to |n| <= 2**53 - 1 (IEEE-754 exact range),
  * strings must encode as UTF-8 (lone surrogates refused),
  * nesting depth capped.
Output: UTF-8 bytes, no whitespace, keys sorted.
"""
import hashlib
import json

from .errors import CanonicalError

MAX_DEPTH = 64
MAX_INT = 2 ** 53 - 1


def _check(obj, depth=0):
    if depth > MAX_DEPTH:
        raise CanonicalError("MAX_DEPTH")
    t = type(obj)
    if obj is None or t is bool:
        return
    if t is int:
        if abs(obj) > MAX_INT:
            raise CanonicalError("INT_OUT_OF_RANGE")
        return
    if t is str:
        try:
            obj.encode("utf-8")
        except UnicodeEncodeError:
            raise CanonicalError("LONE_SURROGATE")
        return
    if t is float:
        raise CanonicalError("FLOAT_NOT_ALLOWED")
    if t is list:
        for v in obj:
            _check(v, depth + 1)
        return
    if t is dict:
        for k, v in obj.items():
            if type(k) is not str:
                raise CanonicalError("NON_STRING_KEY")
            try:
                k.encode("ascii")
            except UnicodeEncodeError:
                raise CanonicalError("NON_ASCII_KEY")
            _check(v, depth + 1)
        return
    raise CanonicalError("UNSUPPORTED_TYPE:" + t.__name__)


def canonical_str(obj) -> str:
    _check(obj)
    try:
        return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:  # pragma: no cover - guarded above
        raise CanonicalError(type(exc).__name__)


def canonical_bytes(obj) -> bytes:
    return canonical_str(obj).encode("utf-8")


def digest(obj) -> str:
    """Lowercase hex sha256 of the canonical form of obj."""
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def digest_bytes(data: bytes) -> str:
    if type(data) is not bytes:
        raise CanonicalError("NOT_BYTES")
    return hashlib.sha256(data).hexdigest()
