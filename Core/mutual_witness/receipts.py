"""M3: reproducible signed receipts binding the exact evidence material.

A receipt is an Ed25519 signature over the canonical unsigned receipt using a
dedicated "receipt" signing domain (separate from registry/checkpoint/
cosignature/key-rotation/control-anchor).  It binds the evidence bundle
digest, the collector implementation digest, the run id and issue time.
Verification is independent of the collector run: it re-verifies the bundle
and recomputes the collector digest from the installed collector modules.
The signing private key is never serialised, stored or embedded; only the
public key is present in the receipt.
"""
import hashlib
import os
import re

from . import bootconfig, evidence, safeio
from .canonical import canonical_bytes
from .crypto import Signer, verify_object
from .errors import SignatureInvalid, TypeValidationError, WitnessError
from .evidence import evidence_bundle_digest, verify_evidence_bundle

SCHEMA = "root-m001/witness-receipt/v1"
COLLECTOR_SCHEMA = "root-m001/collector-impl/v1"
DOMAIN = "receipt"
_COLLECTOR_MODULES = (("safeio.py", safeio), ("bootconfig.py", bootconfig),
                      ("evidence.py", evidence))
_COLLECTOR_DIR = os.path.dirname(os.path.abspath(__file__))
_PEM_RE = re.compile(
    r"^-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[ \t]*\r?\n[A-Za-z0-9+/=]{20,}",
    re.MULTILINE)


class ReceiptError(WitnessError):
    code = "RECEIPT_INVALID"


def _refuse(detail):
    raise ReceiptError(detail)


def collector_manifest():
    """Exact digests of the M2 evidence-collector implementation files."""
    files = []
    for name, _module in _COLLECTOR_MODULES:
        path = os.path.join(_COLLECTOR_DIR, name)
        try:
            with open(path, "rb") as handle:
                raw = handle.read()
        except OSError:
            _refuse("collector_source_unreadable:" + name)
        files.append({"name": name, "sha256": hashlib.sha256(raw).hexdigest(),
                      "size": len(raw)})
    return {"schema": COLLECTOR_SCHEMA, "files": files}


def collector_implementation_digest(manifest=None):
    if manifest is None:
        manifest = collector_manifest()
    if type(manifest) is not dict or manifest.get("schema") != COLLECTOR_SCHEMA:
        _refuse("collector_manifest_invalid")
    files = manifest.get("files")
    if type(files) is not list or not files:
        _refuse("collector_manifest_invalid")
    digest = hashlib.sha256(COLLECTOR_SCHEMA.encode("ascii"))
    for entry in files:
        if type(entry) is not dict:
            _refuse("collector_manifest_invalid")
        name = entry.get("name")
        sha = entry.get("sha256")
        if type(name) is not str or type(sha) is not str or len(sha) != 64:
            _refuse("collector_manifest_invalid")
        digest.update(b"\n" + name.encode("utf-8") + b"\x00" + sha.encode("ascii"))
    return digest.hexdigest()


def core_material_digest(bundle):
    """Digest of the exact evidence bundle that a receipt binds."""
    if type(bundle) is not dict:
        _refuse("bundle_not_dict")
    return evidence_bundle_digest(bundle)


def _validate_run_fields(run_id, issued_at, purpose):
    if type(run_id) is not str or not run_id or not run_id.strip():
        raise TypeValidationError("run_id")
    if type(issued_at) is not str or not issued_at or not issued_at.strip():
        raise TypeValidationError("issued_at")
    if type(purpose) is not str or not purpose or not purpose.strip():
        raise TypeValidationError("purpose")


def make_receipt(bundle, signer, *, run_id, issued_at,
                 purpose="root-m001.readonly-evidence",
                 collector_digest=None):
    """Verify the bundle and sign a receipt binding its exact material."""
    if not isinstance(signer, Signer):
        raise TypeValidationError("not_signer")
    _validate_run_fields(run_id, issued_at, purpose)
    verify_evidence_bundle(bundle)
    material = core_material_digest(bundle)
    manifest = collector_manifest()
    current_collector = collector_implementation_digest(manifest)
    if collector_digest is not None and collector_digest != current_collector:
        if type(collector_digest) is not str or len(collector_digest) != 64:
            _refuse("collector_digest_invalid")
    receipt = {
        "schema": SCHEMA,
        "domain": DOMAIN,
        "run_id": run_id,
        "issued_at": issued_at,
        "purpose": purpose,
        "evidence_schema": bundle["schema"],
        "core_material_digest": material,
        "bundle_sha256": bundle["bundle_sha256"],
        "collector_digest": collector_digest if collector_digest is not None
        else current_collector,
        "collector_manifest": manifest,
        "signer_key_id": signer.key_id,
        "signer_pub_hex": signer.pub_hex,
        "algorithm": "Ed25519",
    }
    receipt["sig"] = signer.sign_object(DOMAIN, receipt)
    return receipt


MILESTONE_SCHEMA = "root-m001/milestone-receipt/v1"


def _artifact_record(path, base_dir, label=None):
    if type(path) is not str or not path:
        _refuse("artifact_path")
    full = path if os.path.isabs(path) else os.path.join(base_dir, path)
    full = os.path.abspath(os.path.normpath(full))
    base = os.path.abspath(base_dir)
    try:
        common = os.path.commonpath([base, full])
    except ValueError:
        _refuse("artifact_outside_base")
    if common != base:
        _refuse("artifact_outside_base")
    try:
        with open(full, "rb") as handle:
            raw = handle.read()
    except OSError:
        _refuse("artifact_unreadable:" + path)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = ""
    if _PEM_RE.search(text):
        _refuse("artifact_private_key_material")
    return {"label": label or path, "path": path,
            "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}


def make_milestone_receipt(milestone, artifact_paths, signer, *, issued_at,
                           note="", repo_root=None, labels=None):
    """Sign one milestone receipt over exact artifact bytes."""
    if not isinstance(signer, Signer):
        raise TypeValidationError("not_signer")
    if type(milestone) is not str or not milestone.strip():
        _refuse("milestone")
    if type(issued_at) is not str or not issued_at.strip():
        _refuse("issued_at")
    if type(note) is not str:
        _refuse("note")
    if type(artifact_paths) not in (list, tuple) or not artifact_paths:
        _refuse("artifacts")
    if labels is None:
        labels = {}
    base = repo_root or os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    artifacts = []
    for path in artifact_paths:
        artifacts.append(_artifact_record(path, base, labels.get(path)))
    receipt = {
        "schema": MILESTONE_SCHEMA,
        "domain": DOMAIN,
        "milestone": milestone,
        "issued_at": issued_at,
        "note": note,
        "artifacts": artifacts,
        "signer_key_id": signer.key_id,
        "signer_pub_hex": signer.pub_hex,
        "algorithm": "Ed25519",
    }
    receipt["sig"] = signer.sign_object(DOMAIN, receipt)
    return receipt


def verify_milestone_receipt(receipt, *, repo_root=None, public_key=None,
                             expected_key_id=None):
    if type(receipt) is not dict:
        _refuse("receipt_not_dict")
    if receipt.get("schema") != MILESTONE_SCHEMA:
        _refuse("schema")
    if receipt.get("domain") != DOMAIN:
        _refuse("domain")
    if receipt.get("algorithm") != "Ed25519":
        _refuse("algorithm")
    sig = receipt.get("sig")
    pub_hex = receipt.get("signer_pub_hex")
    if type(sig) is not str or type(pub_hex) is not str or len(pub_hex) != 64:
        _refuse("signature_fields")
    try:
        pub_raw = bytes.fromhex(pub_hex)
    except ValueError:
        _refuse("signer_pub_hex")
    if public_key is not None:
        if isinstance(public_key, Signer):
            expected_raw = public_key.pub_raw
        elif type(public_key) is bytes:
            expected_raw = public_key
        elif type(public_key) is str:
            try:
                expected_raw = bytes.fromhex(public_key)
            except ValueError:
                _refuse("public_key_invalid")
        else:
            _refuse("public_key_invalid")
        if expected_raw != pub_raw:
            _refuse("signer_pub_mismatch")
    if expected_key_id is not None and receipt.get("signer_key_id") != expected_key_id:
        _refuse("signer_key_id_mismatch")
    unsigned = {k: v for k, v in receipt.items() if k != "sig"}
    try:
        verify_object(pub_raw, DOMAIN, unsigned, sig)
    except SignatureInvalid:
        raise
    base = repo_root or os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    artifacts = receipt.get("artifacts")
    if type(artifacts) is not list or not artifacts:
        _refuse("artifacts")
    for rec in artifacts:
        if type(rec) is not dict or type(rec.get("path")) is not str:
            _refuse("artifact_record")
        check = _artifact_record(rec["path"], base, rec.get("label"))
        if (check["sha256"] != rec.get("sha256")
                or check["size"] != rec.get("size")):
            _refuse("artifact_changed:" + rec["path"])
    return {"ok": True, "schema": MILESTONE_SCHEMA,
            "milestone": receipt.get("milestone"),
            "artifacts": len(artifacts),
            "signer_key_id": receipt.get("signer_key_id"),
            "receipt_digest": receipt_digest(receipt)}


def receipt_digest(receipt):
    if type(receipt) is not dict:
        _refuse("receipt_not_dict")
    unsigned = {k: v for k, v in receipt.items() if k != "sig"}
    return hashlib.sha256(canonical_bytes(unsigned)).hexdigest()


def verify_receipt(receipt, bundle, *, run_id=None, issued_at=None,
                   purpose=None, collector_digest=None, public_key=None,
                   expected_key_id=None):
    """Independently verify a receipt against the exact evidence bundle.

    collector_digest defaults to the digest of the currently installed
    collector implementation, so a receipt made by different collector code
    is rejected unless the caller explicitly supplies the pinned digest.
    public_key may be raw bytes, hex, or a Signer; when omitted the receipt's
    own public key is used and only the signature is checked.
    """
    if type(receipt) is not dict:
        _refuse("receipt_not_dict")
    if receipt.get("schema") != SCHEMA:
        _refuse("schema")
    if receipt.get("domain") != DOMAIN:
        _refuse("domain")
    if receipt.get("algorithm") != "Ed25519":
        _refuse("algorithm")
    sig = receipt.get("sig")
    if type(sig) is not str:
        _refuse("missing_sig")
    pub_hex = receipt.get("signer_pub_hex")
    if type(pub_hex) is not str or len(pub_hex) != 64:
        _refuse("signer_pub_hex")
    try:
        pub_raw = bytes.fromhex(pub_hex)
    except ValueError:
        _refuse("signer_pub_hex")
    if public_key is not None:
        if isinstance(public_key, Signer):
            expected_raw = public_key.pub_raw
            expected_key = public_key.key_id
        elif type(public_key) is bytes:
            expected_raw = public_key
            expected_key = None
        elif type(public_key) is str:
            try:
                expected_raw = bytes.fromhex(public_key)
            except ValueError:
                _refuse("public_key_invalid")
            expected_key = None
        else:
            _refuse("public_key_invalid")
        if expected_raw != pub_raw:
            _refuse("signer_pub_mismatch")
        if expected_key is not None and receipt.get("signer_key_id") != expected_key:
            _refuse("signer_key_id_mismatch")
    if expected_key_id is not None:
        if type(expected_key_id) is not str or receipt.get("signer_key_id") != expected_key_id:
            _refuse("signer_key_id_mismatch")
    unsigned = {k: v for k, v in receipt.items() if k != "sig"}
    try:
        verify_object(pub_raw, DOMAIN, unsigned, sig)
    except SignatureInvalid:
        raise
    _validate_run_fields(receipt.get("run_id"), receipt.get("issued_at"),
                         receipt.get("purpose"))
    if run_id is not None and receipt["run_id"] != run_id:
        _refuse("run_id_mismatch")
    if issued_at is not None and receipt["issued_at"] != issued_at:
        _refuse("issued_at_mismatch")
    if purpose is not None and receipt["purpose"] != purpose:
        _refuse("purpose_mismatch")
    material = core_material_digest(bundle)
    verify_evidence_bundle(bundle)
    if material != bundle["bundle_sha256"]:
        _refuse("bundle_digest_mismatch")
    if receipt.get("core_material_digest") != material:
        _refuse("core_material_digest_mismatch")
    if receipt.get("bundle_sha256") != bundle["bundle_sha256"]:
        _refuse("bundle_sha256_mismatch")
    if receipt.get("evidence_schema") != bundle["schema"]:
        _refuse("evidence_schema_mismatch")
    manifest = collector_manifest()
    current_collector = collector_implementation_digest(manifest)
    expected_collector = (current_collector if collector_digest is None
                          else collector_digest)
    if receipt.get("collector_digest") != expected_collector:
        _refuse("collector_digest_mismatch")
    if receipt.get("collector_manifest") != manifest:
        _refuse("collector_manifest_mismatch")
    if receipt.get("collector_manifest") and receipt.get(
            "collector_digest") != collector_implementation_digest(
                receipt.get("collector_manifest")):
        _refuse("collector_digest_inconsistent")
    return {
        "ok": True,
        "schema": SCHEMA,
        "run_id": receipt["run_id"],
        "core_material_digest": material,
        "collector_digest": expected_collector,
        "signer_key_id": receipt.get("signer_key_id"),
        "receipt_digest": receipt_digest(receipt),
    }
