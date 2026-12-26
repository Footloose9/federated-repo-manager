"""M4: C2SP tlog-cosignature v1 (0x04) wire format for the mutual witness.

Implements the external wire format so a transparency-dev/witness or other
C2SP verifier can check the cosignature lines over a tlog-checkpoint note.
The internal M1 checkpoint/cosignature formats are untouched; this module
projects them onto the C2SP note representation without changing M1 crypto.
Reference: c2sp.org/tlog-cosignature@v1.0.0 and c2sp.org/signed-note.
"""
import base64
import binascii
import hashlib
import re
import struct

from .crypto import Signer, key_id
from .errors import SignatureInvalid, TypeValidationError, WitnessError
from .checkpoint import checkpoint_digest

SIG_TYPE = 0x04
_DASH = "\u2014"
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_B64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")


class C2SPError(WitnessError):
    code = "C2SP_INVALID"


def _refuse(detail):
    raise C2SPError(detail)


def _valid_name(name):
    if type(name) is not str or not name:
        return False
    try:
        raw = name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    if not 0 < len(raw) <= 255:
        return False
    if any(ch.isspace() for ch in name) or "+" in name or _CTRL.search(name):
        return False
    return True


def _b64e(raw):
    return base64.b64encode(raw).decode("ascii")


def _b64d(token):
    if type(token) is not str or not _B64_RE.match(token):
        _refuse("base64_syntax")
    try:
        raw = base64.b64decode(token, validate=True)
    except (binascii.Error, ValueError):
        _refuse("base64_decode")
    if _b64e(raw) != token:
        _refuse("base64_non_canonical")
    return raw


def c2sp_key_id(name, pub_raw):
    if not _valid_name(name):
        _refuse("name_invalid")
    if type(pub_raw) is not bytes or len(pub_raw) != 32:
        _refuse("pub_invalid")
    return hashlib.sha256(
        name.encode("utf-8") + b"\n" + bytes([SIG_TYPE]) + pub_raw).digest()[:4]


def c2sp_vkey(name, pub_raw):
    kid = c2sp_key_id(name, pub_raw)
    return "%s+%s+%s" % (name, kid.hex(), _b64e(bytes([SIG_TYPE]) + pub_raw))


def c2sp_checkpoint_body(origin, size, tree_hash, extensions=()):
    if not _valid_name(origin):
        _refuse("origin_invalid")
    if type(size) is not int or isinstance(size, bool) or size < 0:
        _refuse("size_invalid")
    if type(tree_hash) is not bytes or len(tree_hash) != 32:
        _refuse("tree_hash_invalid")
    if type(extensions) not in (tuple, list):
        _refuse("extensions_invalid")
    lines = [origin, str(size), _b64e(tree_hash)]
    for line in extensions:
        if type(line) is not str or not line or _CTRL.search(line):
            _refuse("extension_invalid")
        lines.append(line)
    return ("\n".join(lines) + "\n").encode("utf-8")


def parse_c2sp_checkpoint(body):
    if type(body) is bytes:
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            _refuse("body_encoding")
    elif type(body) is str:
        text = body
    else:
        _refuse("body_type")
    if not text.endswith("\n") or "\x00" in text:
        _refuse("body_shape")
    lines = text[:-1].split("\n")
    if len(lines) < 3:
        _refuse("body_lines")
    origin = lines[0]
    if not _valid_name(origin):
        _refuse("origin_invalid")
    if not lines[1].isdigit() or (len(lines[1]) > 1 and lines[1][0] == "0"):
        _refuse("size_invalid")
    size = int(lines[1])
    tree_hash = _b64d(lines[2])
    if len(tree_hash) != 32:
        _refuse("tree_hash_invalid")
    extensions = lines[3:]
    for line in extensions:
        if not line or _CTRL.search(line):
            _refuse("extension_invalid")
    return {"origin": origin, "size": size, "tree_hash": tree_hash,
            "extensions": extensions, "body": text}


def cosignature_input(body, timestamp):
    if type(body) is bytes:
        body_bytes = body
    elif type(body) is str:
        body_bytes = body.encode("utf-8")
    else:
        _refuse("body_type")
    if type(timestamp) is not int or isinstance(timestamp, bool) or not (
            0 <= timestamp < (1 << 64)):
        _refuse("timestamp_invalid")
    if not body_bytes.endswith(b"\n"):
        _refuse("body_shape")
    header = b"cosignature/v1\ntime " + str(timestamp).encode("ascii") + b"\n"
    return header + body_bytes


def make_c2sp_cosignature(signer, name, body, timestamp):
    """Return the C2SP note signature line (with trailing newline)."""
    if not isinstance(signer, Signer):
        raise TypeValidationError("not_signer")
    if not _valid_name(name):
        _refuse("name_invalid")
    parse_c2sp_checkpoint(body)
    msg = cosignature_input(body, timestamp)
    sig_raw = bytes.fromhex(signer.sign_raw(msg))
    kid = c2sp_key_id(name, signer.pub_raw)
    payload = kid + struct.pack(">Q", timestamp) + sig_raw
    return "%s %s %s\n" % (_DASH, name, _b64e(payload))


def make_c2sp_note(cp_body, signer, name, timestamp):
    """Return a complete signed note: checkpoint body + blank + line."""
    line = make_c2sp_cosignature(signer, name, cp_body, timestamp)
    body = cp_body if isinstance(cp_body, str) else cp_body.decode("utf-8")
    return body + "\n" + line


def parse_signed_note(note):
    if type(note) is not str or not note.endswith("\n"):
        _refuse("note_shape")
    if _CTRL_RE_BAD(note):
        _refuse("note_control")
    marker = "\n\n" + _DASH + " "
    idx = note.find(marker)
    if idx < 0:
        _refuse("note_no_signature")
    body = note[:idx + 1]
    sig_block = note[idx + 2:]
    sig_lines = sig_block.split("\n")
    if sig_lines[-1] != "":
        _refuse("note_signature_newline")
    sig_lines = sig_lines[:-1]
    if not sig_lines or len(sig_lines) > 64:
        _refuse("note_signature_count")
    parsed = []
    for line in sig_lines:
        if not line.startswith(_DASH + " "):
            _refuse("note_signature_prefix")
        parts = line[len(_DASH) + 1:].split(" ")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            _refuse("note_signature_shape")
        parsed.append((parts[0], parts[1]))
    return body, parsed


def _CTRL_RE_BAD(note):
    # control characters other than newline are forbidden in notes
    for ch in note:
        if ch != "\n" and _CTRL.search(ch):
            return True
    return False


def verify_c2sp_note(note, *, name, pub_raw, expected_origin=None,
                     expected_size=None, expected_hash=None,
                     require_timestamp_match=True):
    """Verify a signed C2SP checkpoint note produced by `name`."""
    if not _valid_name(name):
        _refuse("name_invalid")
    if type(pub_raw) is not bytes or len(pub_raw) != 32:
        _refuse("pub_invalid")
    body, sigs = parse_signed_note(note)
    parsed = parse_c2sp_checkpoint(body)
    if expected_origin is not None and parsed["origin"] != expected_origin:
        _refuse("origin_mismatch")
    if expected_size is not None and parsed["size"] != expected_size:
        _refuse("size_mismatch")
    if expected_hash is not None and parsed["tree_hash"] != expected_hash:
        _refuse("hash_mismatch")
    want_kid = c2sp_key_id(name, pub_raw)
    matched = None
    saw_matching_but_bad = False
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PublicKey)
    for sname, token in sigs:
        payload = _b64d(token)
        if len(payload) != 4 + 8 + 64:
            _refuse("signature_length")
        kid, ts = payload[:4], struct.unpack(">Q", payload[4:12])[0]
        sig_raw = payload[12:]
        if sname != name or kid != want_kid:
            continue
        msg = cosignature_input(body, ts)
        try:
            Ed25519PublicKey.from_public_bytes(pub_raw).verify(sig_raw, msg)
        except (InvalidSignature, ValueError):
            saw_matching_but_bad = True
            continue
        if require_timestamp_match and ts != 0 and str(ts) not in msg.decode(
                "utf-8", "replace"):
            _refuse("timestamp_mismatch")
        matched = {"origin": parsed["origin"], "size": parsed["size"],
                   "tree_hash": parsed["tree_hash"].hex(),
                   "extensions": parsed["extensions"],
                   "timestamp": ts, "cosigner": sname,
                   "key_id": kid.hex()}
        break
    if saw_matching_but_bad and matched is None:
        raise SignatureInvalid("c2sp_cosignature")
    if matched is None:
        raise SignatureInvalid("c2sp_no_matching_cosignature")
    return matched


def m1_checkpoint_to_c2sp(cp):
    """Project an M1 signed checkpoint to a C2SP checkpoint body.

    origin = vertex, size = seq, tree hash = the signed checkpoint digest,
    so a C2SP cosignature binds this exact M1 checkpoint.
    """
    if type(cp) is not dict:
        _refuse("checkpoint_type")
    for key in ("vertex", "seq", "payload_digest", "sig"):
        if key not in cp:
            _refuse("checkpoint_fields")
    digest = checkpoint_digest(cp)
    return c2sp_checkpoint_body(cp["vertex"], cp["seq"],
                                bytes.fromhex(digest))


def c2sp_note_for_m1_checkpoint(cp, signer, name, timestamp):
    return make_c2sp_note(m1_checkpoint_to_c2sp(cp), signer, name, timestamp)


def emit_c2sp_round(bundles, signers_by_vertex, names_by_vertex, timestamp):
    """Emit one C2SP signed note per M1 bundle, cosigned by its M1 cosigners.

    The M1 cosignature relations determine who cosigns which checkpoint; the
    C2SP line is produced with that cosigner's own signer and configured name.
    """
    if type(bundles) not in (list, tuple) or not bundles:
        _refuse("bundles_invalid")
    if type(signers_by_vertex) is not dict or type(names_by_vertex) is not dict:
        _refuse("signers_invalid")
    out = {}
    for bundle in bundles:
        if type(bundle) is not dict or "checkpoint" not in bundle:
            _refuse("bundle_invalid")
        cp = bundle["checkpoint"]
        vertex = cp.get("vertex")
        body = m1_checkpoint_to_c2sp(cp)
        lines = []
        seen = set()
        for cosig in bundle.get("cosignatures", ()):
            cv = cosig.get("vertex") if type(cosig) is dict else None
            if cv is None or cv == vertex or cv in seen:
                continue
            signer = signers_by_vertex.get(cv)
            cname = names_by_vertex.get(cv)
            if signer is None or cname is None:
                _refuse("cosigner_missing:" + str(cv))
            seen.add(cv)
            lines.append(make_c2sp_cosignature(signer, cname, body, timestamp))
        if not lines:
            _refuse("cosignature_missing:" + str(vertex))
        out[vertex] = body.decode("utf-8") + "\n" + "".join(lines)
    return out
