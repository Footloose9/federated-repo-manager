"""M2: read-only evidence bundle for OS / boot / service configuration.

The bundle is composed only from safe_read bytes (regular files, no
unlisted symlinks), carries a sha256 and exact bytes for every source and
for every included boot file, contains no private-key material, and is
re-verified structurally and semantically by verify_evidence_bundle().
Any missing mandatory input, unreadable path, malformed config, digest
mismatch or private-key marker is a typed refusal.
"""
import hashlib
import json
import re

from .bootconfig import parse_boot_config
from .safeio import (
    DEFAULT_ALLOWED_SYMLINKS, EvidenceRefused, parse_os_release, safe_read)

SCHEMA = "root-m001/evidence-runtime/v2"
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|-----BEGIN OPENSSH PRIVATE KEY-----")
_OS_FIELDS = ("ID", "NAME", "PRETTY_NAME", "VERSION_ID", "VERSION_CODENAME")
_BOOT_CONTEXT_KEYS = frozenset(
    {"model", "board_type", "serial", "tryboot", "edid", "gpio", "bootvars"})


def _refuse(code, detail=""):
    raise EvidenceRefused(code, detail)


def _canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def evidence_bundle_digest(bundle):
    if type(bundle) is not dict:
        _refuse("EVIDENCE_TYPE", "bundle must be dict")
    body = {k: v for k, v in bundle.items() if k != "bundle_sha256"}
    return hashlib.sha256(_canonical_json(body)).hexdigest()


def _source_record(kind, path, raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _refuse("EVIDENCE_ENCODING_INVALID", path)
    if _PRIVATE_KEY_RE.search(text):
        _refuse("EVIDENCE_PRIVATE_KEY_MATERIAL", path)
    return {
        "kind": kind,
        "path": path,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
        "text": text,
    }


def collect_readonly_evidence(*, root="/", boot_config_path="/boot/firmware/config.txt",
                              service_config_paths=(), boot_context=None,
                              allowed_symlinks=None):
    """Collect the readonly runtime evidence bundle or raise EvidenceRefused."""
    if type(service_config_paths) not in (tuple, list):
        _refuse("EVIDENCE_SERVICE_PATHS_INVALID", "service_config_paths")
    if boot_context is None:
        boot_context = {}
    if type(boot_context) is not dict:
        _refuse("EVIDENCE_BOOT_CONTEXT_INVALID", "boot_context")
    for key in boot_context:
        if key not in _BOOT_CONTEXT_KEYS:
            _refuse("EVIDENCE_BOOT_CONTEXT_INVALID", key)
    if allowed_symlinks is None:
        allowed_symlinks = DEFAULT_ALLOWED_SYMLINKS
    if type(allowed_symlinks) is not dict:
        _refuse("EVIDENCE_SYMLINK_POLICY_INVALID", "allowed_symlinks")

    os_raw = safe_read("/etc/os-release", root=root,
                       allowed_symlinks=allowed_symlinks, encoding=None)
    os_src = _source_record("os-release", "/etc/os-release", os_raw)
    os_release = parse_os_release(os_src["text"], required=("ID", "PRETTY_NAME"))

    included_raw = {}

    def _boot_reader(target):
        if target in included_raw:
            return included_raw[target]
        raw = safe_read(target, root=root, allowed_symlinks={}, encoding=None)
        included_raw[target] = raw
        return raw

    boot_raw = safe_read(boot_config_path, root=root, allowed_symlinks={},
                         encoding=None)
    boot_src = _source_record("boot-config", boot_config_path, boot_raw)
    boot = parse_boot_config(
        boot_src["text"], path=boot_config_path, reader=_boot_reader,
        **boot_context)

    sources = [os_src, boot_src]
    required = [
        {"kind": "os-release", "path": "/etc/os-release"},
        {"kind": "boot-config", "path": boot_config_path},
    ]
    for target in sorted(included_raw):
        rec = _source_record("boot-config-include", target, included_raw[target])
        sources.append(rec)
        required.append({"kind": "boot-config-include", "path": target})

    services = {}
    seen = {"/etc/os-release", boot_config_path}
    for path in service_config_paths:
        if type(path) is not str or not path.startswith("/"):
            _refuse("EVIDENCE_SERVICE_PATH_INVALID", str(path)[:80])
        if path in seen:
            _refuse("EVIDENCE_DUPLICATE_SOURCE", path)
        seen.add(path)
        raw = safe_read(path, root=root, allowed_symlinks={}, encoding=None)
        rec = _source_record("service-config", path, raw)
        sources.append(rec)
        required.append({"kind": "service-config", "path": path})
        services[path] = {
            "sha256": rec["sha256"],
            "size": rec["size"],
            "lines": len(rec["text"].splitlines()),
        }

    seen_sources = set()
    for rec in sources:
        key = (rec["kind"], rec["path"])
        if key in seen_sources:
            _refuse("EVIDENCE_DUPLICATE_SOURCE", rec["path"])
        seen_sources.add(key)

    bundle = {
        "schema": SCHEMA,
        "sources": sources,
        "required": required,
        "os_release": os_release,
        "os_fields": {key: os_release.get(key) for key in _OS_FIELDS},
        "boot_context": boot_context,
        "boot": boot,
        "services": services,
        "completeness": {
            "complete": True,
            "source_count": len(sources),
            "kinds": {
                "os-release": 1,
                "boot-config": 1,
                "boot-config-include": len(included_raw),
                "service-config": len(services),
            },
        },
    }
    bundle["bundle_sha256"] = evidence_bundle_digest(bundle)
    return bundle


def verify_evidence_bundle(bundle):
    """Verify structure, digests, mandatory inputs and derived content.

    Raises EvidenceRefused on any violation; returns a small dict on success.
    """
    if type(bundle) is not dict:
        _refuse("EVIDENCE_TYPE", "bundle must be dict")
    if bundle.get("schema") != SCHEMA:
        _refuse("EVIDENCE_SCHEMA", str(bundle.get("schema"))[:80])
    if "bundle_sha256" not in bundle:
        _refuse("EVIDENCE_DIGEST_MISSING", "bundle_sha256")
    if bundle.get("bundle_sha256") != evidence_bundle_digest(bundle):
        _refuse("EVIDENCE_BUNDLE_DIGEST_MISMATCH", "bundle_sha256")
    sources = bundle.get("sources")
    required = bundle.get("required")
    if type(sources) is not list or not sources:
        _refuse("EVIDENCE_INCOMPLETE", "sources")
    if type(required) is not list or not required:
        _refuse("EVIDENCE_INCOMPLETE", "required")
    by_key = {}
    for rec in sources:
        if type(rec) is not dict:
            _refuse("EVIDENCE_SOURCE_INVALID", "source record")
        kind, path, sha, size, text = (
            rec.get("kind"), rec.get("path"), rec.get("sha256"),
            rec.get("size"), rec.get("text"))
        if type(kind) is not str or type(path) is not str or not path.startswith("/"):
            _refuse("EVIDENCE_SOURCE_INVALID", str(path)[:80])
        if type(sha) is not str or len(sha) != 64:
            _refuse("EVIDENCE_SOURCE_INVALID", path)
        if type(size) is not int or size < 0 or type(text) is not str:
            _refuse("EVIDENCE_SOURCE_INVALID", path)
        if _PRIVATE_KEY_RE.search(text):
            _refuse("EVIDENCE_PRIVATE_KEY_MATERIAL", path)
        try:
            raw = text.encode("utf-8")
        except UnicodeEncodeError:
            _refuse("EVIDENCE_ENCODING_INVALID", path)
        if hashlib.sha256(raw).hexdigest() != sha:
            _refuse("EVIDENCE_DIGEST_MISMATCH", path)
        if len(raw) != size:
            _refuse("EVIDENCE_SIZE_MISMATCH", path)
        key = (kind, path)
        if key in by_key:
            _refuse("EVIDENCE_DUPLICATE_SOURCE", path)
        by_key[key] = rec
    req_keys = set()
    for entry in required:
        if type(entry) is not dict:
            _refuse("EVIDENCE_INCOMPLETE", "required record")
        key = (entry.get("kind"), entry.get("path"))
        if type(key[0]) is not str or type(key[1]) is not str:
            _refuse("EVIDENCE_INCOMPLETE", "required record")
        if key in req_keys:
            _refuse("EVIDENCE_DUPLICATE_REQUIRED", str(key))
        req_keys.add(key)
        if key not in by_key:
            _refuse("EVIDENCE_INCOMPLETE", "%s:%s" % key)
    kinds = {}
    for kind, _ in req_keys:
        kinds[kind] = kinds.get(kind, 0) + 1
    for mandatory in ("os-release", "boot-config"):
        if kinds.get(mandatory) != 1:
            _refuse("EVIDENCE_INCOMPLETE", "missing %s" % mandatory)
    if set(by_key) != req_keys:
        _refuse("EVIDENCE_INCOMPLETE", "unlisted source present")

    os_rec = by_key[("os-release", "/etc/os-release")]
    parsed_os = parse_os_release(os_rec["text"], required=("ID", "PRETTY_NAME"))
    if bundle.get("os_release") != parsed_os:
        _refuse("EVIDENCE_TAMPERED", "os_release")
    if bundle.get("os_fields") != {k: parsed_os.get(k) for k in _OS_FIELDS}:
        _refuse("EVIDENCE_TAMPERED", "os_fields")

    ctx = bundle.get("boot_context")
    if type(ctx) is not dict:
        _refuse("EVIDENCE_BOOT_CONTEXT_INVALID", "boot_context")
    for key in ctx:
        if key not in _BOOT_CONTEXT_KEYS:
            _refuse("EVIDENCE_BOOT_CONTEXT_INVALID", key)
    boot_entries = [k for k in req_keys if k[0] == "boot-config"]
    if len(boot_entries) != 1:
        _refuse("EVIDENCE_INCOMPLETE", "boot-config count")
    boot_key = boot_entries[0]
    boot_rec = by_key[boot_key]
    files = {}
    for (kind, path), rec in by_key.items():
        if kind == "boot-config-include":
            files[path] = rec["text"]
    try:
        parsed_boot = parse_boot_config(
            boot_rec["text"], path=boot_key[1], files=files, **ctx)
    except EvidenceRefused:
        raise
    except Exception:
        _refuse("EVIDENCE_TAMPERED", "boot config invalid")
    if bundle.get("boot") != parsed_boot:
        _refuse("EVIDENCE_TAMPERED", "boot")
    include_paths = set()
    for entry in parsed_boot.get("includes", []):
        include_paths.add(entry["path"])
    included_required = {path for kind, path in req_keys
                         if kind == "boot-config-include"}
    if include_paths != included_required:
        _refuse("EVIDENCE_INCOMPLETE", "boot include coverage")

    services = bundle.get("services")
    if type(services) is not dict:
        _refuse("EVIDENCE_SERVICE_INVALID", "services")
    svc_required = {path for kind, path in req_keys if kind == "service-config"}
    if set(services) != svc_required:
        _refuse("EVIDENCE_INCOMPLETE", "service-config coverage")
    for path in svc_required:
        rec = by_key[("service-config", path)]
        info = services.get(path)
        if type(info) is not dict:
            _refuse("EVIDENCE_SERVICE_INVALID", path)
        expected = {"sha256": rec["sha256"], "size": rec["size"],
                    "lines": len(rec["text"].splitlines())}
        if info != expected:
            _refuse("EVIDENCE_TAMPERED", path)

    comp = bundle.get("completeness")
    if type(comp) is not dict or comp.get("complete") is not True:
        _refuse("EVIDENCE_INCOMPLETE", "completeness")
    expected_kinds = {
        "os-release": 1,
        "boot-config": 1,
        "boot-config-include": len(included_required),
        "service-config": len(svc_required),
    }
    if comp.get("source_count") != len(sources) or comp.get("kinds") != expected_kinds:
        _refuse("EVIDENCE_INCOMPLETE", "completeness counts")
    return {
        "ok": True,
        "schema": SCHEMA,
        "sources": len(sources),
        "services": len(svc_required),
        "includes": len(included_required),
        "bundle_sha256": bundle["bundle_sha256"],
    }
