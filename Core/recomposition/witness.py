"""Control-plane witness anchor (R024): bind the control plane's own state to
Core.mutual_witness.

Why this module exists
----------------------
The recomposition control plane keeps all four things that decide what is
"current" inside the same writable checkout:

  * ``engine_state/archaeology_ledger.db``   (event / decision / occurrence)
  * ``engine_state/lexicon.jsonl``           (source-attested definitions)
  * ``Core/recomposition/{authority,anchors,godmode,lexicon}.py``  (the scope
    boundary and the rule that says what counts as verified)
  * ``Knowledge/NOW.md``                     (the narrative state)

Nothing outside the checkout records that any of this was what the owner
last saw, so restoring an older snapshot, deleting a decision row, or editing
the scope boundary is invisible to the engine itself.  This module supplies
the missing external, monotonic record:

    record  ->  append one anchor (seq, prev, material, digest) to a state
                file that must live OUTSIDE the repository
    status  ->  verify the chain, recompute the material and say whether the
                checkout is CURRENT, DRIFTED, or REGRESSED since the anchor

Tiers
-----
``local_anchor_unsigned``
    Hash-chained records with no key.  Detect edits made inside the checkout,
    not an attacker who can rewrite the state file.
``owner_ed25519``  (R025)
    Each record carries ``signer`` (public half + key_id, never the private
    key) and ``sig`` = Ed25519 over the whole record (excluding ``sig``) under
    the mutual-witness prefix with domain ``control-anchor``.  The owner's
    public key is pinned next to the chain in ``owner_keys.json``; a signed
    record whose key is not pinned, or whose signature fails, breaks the chain
    (CHAIN_SIGNATURE / CHAIN_UNTRUSTED_KEY).  Once a chain has a signed record
    an unsigned append is refused, so the tier cannot be silently downgraded.
    The offline copy of the key can re-pin by editing ``owner_keys.json``.

Files under ``engine_state/mutual_witness/receipts`` (filename -> SHA-256) are
part of the material, so editing, adding, or deleting one is pinned drift
against the signed record.  The TPM quote and the two-domain
peer cosignature live in the separate pair round (``Core.mutual_witness``);
this module does not claim hardware backing for its own chain.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from Core.mutual_witness import crypto
from Core.mutual_witness.canonical import digest

REPO = Path(__file__).resolve().parents[2]
ANCHOR_SCHEMA = "mw/control-anchor/v1"
MATERIAL_SCHEMA = "mw/control-material/v1"
TIER = "local_anchor_unsigned"
SIGNED_TIER = "owner_ed25519"
ANCHOR_DOMAIN = "control-anchor"
SIG_SCHEMA = "mw/anchor-sig/v1"
KEYSTORE_SCHEMA = "mw/owner-keys/v1"
EXPORT_SCHEMA = "mw/control-anchor-export/v1"

# The files that define what is protected and how "verified" is decided.
# Digesting them into every anchor makes an edit to the scope boundary or to
# the benchmark an observable event instead of a silent one.
SCOPE_FILES = (
    "Core/recomposition/authority.py",
    "Core/recomposition/anchors.py",
    "Core/recomposition/godmode.py",
    "Core/recomposition/lexicon.py",
    "Core/recomposition/witness.py",
    "Core/recomposition/cli.py",
)
SCOPE_DIRS = ("Core/mutual_witness",)
RECEIPTS_DIR = "engine_state/mutual_witness/receipts"

LEDGER_TABLES = ("occurrence", "event", "decision")
LEXICON_KINDS = ("definition", "edge")
MONOTONE = ("occurrences", "occurrence_max", "events", "event_max",
            "decisions", "decision_max", "definitions", "edges")

# Fields the live engine loop advances on its own, many times per minute.
# Growth here is not drift; shrinkage is already caught by ``regressions``.
LIVE_COUNTER_PATHS = frozenset(
    "ledger.%s.%s" % (table, field)
    for table in LEDGER_TABLES
    for field in ("rows", "max_id")
)


class AnchorError(Exception):
    """Typed refusal.  ``str(exc)`` is CODE or CODE:detail."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(code + (":" + detail if detail else ""))


# --------------------------------------------------------------------------
# paths
# --------------------------------------------------------------------------
def default_state_path() -> Path:
    """Anchor chain location.  Must be outside the repository it anchors."""
    env = os.environ.get("FABRICA_WITNESS_STATE")
    if env:
        return Path(env)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "FabricaUltima" / "witness" / "anchors.jsonl"
    return Path.home() / ".local" / "state" / "fabrica" / "witness" / "anchors.jsonl"


def _check_outside(path: Path, repo_root: Path) -> Path:
    p = Path(path).resolve()
    r = Path(repo_root).resolve()
    try:
        p.relative_to(r)
    except ValueError:
        return p
    raise AnchorError("STATE_INSIDE_REPO", str(p))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------
# owner key (public half only ever reaches disk or a record)
# --------------------------------------------------------------------------
def load_owner_signer(key_path, password=None):
    """Load an Ed25519 private key from an OpenSSH key file (e.g.
    ~/.ssh/id_ed25519) or a PEM/PKCS8 file.  Returns a crypto.Signer.

    The private bytes are read, wrapped and returned; they are never logged,
    printed, or placed in a record.  Only ``signer.pub_hex`` is written.
    """
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    try:
        data = Path(key_path).read_bytes()
    except OSError as exc:
        raise AnchorError("KEY_UNREADABLE", type(exc).__name__)
    pw = password.encode("utf-8") if isinstance(password, str) else password
    try:
        if b"OPENSSH PRIVATE KEY" in data:
            key = serialization.load_ssh_private_key(data, password=pw)
        else:
            key = serialization.load_pem_private_key(data, password=pw)
    except TypeError:
        raise AnchorError("KEY_ENCRYPTED", "passphrase required")
    except ValueError as exc:
        if "encrypted" in str(exc).lower():
            raise AnchorError("KEY_ENCRYPTED", "passphrase required")
        raise AnchorError("KEY_UNREADABLE", type(exc).__name__)
    except UnsupportedAlgorithm as exc:
        raise AnchorError("KEY_UNSUPPORTED", type(exc).__name__)
    if not isinstance(key, Ed25519PrivateKey):
        raise AnchorError("KEY_NOT_ED25519", type(key).__name__)
    return crypto.Signer(key)


def keystore_path(state_path) -> Path:
    return Path(state_path).parent / "owner_keys.json"


def load_owner_keys(state_path) -> dict | None:
    """Pinned owner public keys next to the chain: {key_id: entry}, or None
    when no store exists yet."""
    p = keystore_path(state_path)
    if not p.exists():
        return None
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AnchorError("KEYSTORE_UNREADABLE", str(p))
    if (not isinstance(obj, dict) or obj.get("schema") != KEYSTORE_SCHEMA
            or not isinstance(obj.get("keys"), list)):
        raise AnchorError("KEYSTORE_MALFORMED", str(p))
    out = {}
    for entry in obj["keys"]:
        if not isinstance(entry, dict) or not crypto.is_hex(entry.get("pub"), 64):
            raise AnchorError("KEYSTORE_MALFORMED", str(p))
        if entry.get("key_id") != crypto.key_id(bytes.fromhex(entry["pub"])):
            raise AnchorError("KEYSTORE_MALFORMED", str(p))
        out[entry["key_id"]] = entry
    return out


def pin_owner_key(state_path, signer, repo_root=None, source: str = "") -> bool:
    """Pin the signer's PUBLIC key next to the anchor chain.  Returns True if
    newly written.  First pin on the owner's machine is trust-on-first-use;
    the offline copy of the private key, not this file, is the root."""
    root = Path(repo_root) if repo_root else REPO
    sp = _check_outside(Path(state_path), root)
    existing = load_owner_keys(sp) or {}
    if signer.key_id in existing:
        return False
    entries = list(existing.values())
    entries.append({
        "key_id": signer.key_id, "pub": signer.pub_hex, "alg": "ed25519",
        "pinned_utc": _now(),
        "source": source or "pinned on first owner-signed anchor (TOFU; re-pin by editing this file)",
    })
    kp = keystore_path(sp)
    kp.parent.mkdir(parents=True, exist_ok=True)
    tmp = kp.with_name(kp.name + ".tmp")
    tmp.write_text(json.dumps({"schema": KEYSTORE_SCHEMA, "keys": entries},
                              indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, kp)
    return True


# --------------------------------------------------------------------------
# material
# --------------------------------------------------------------------------
def _sha_file(p: Path) -> str | None:
    try:
        with open(p, "rb") as fh:
            return hashlib.file_digest(fh, "sha256").hexdigest()
    except FileNotFoundError:
        return None


def _ledger_summary(db: Path) -> dict:
    out: dict = {"present": db.is_file()}
    if not out["present"]:
        return out
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    try:
        for table in LEDGER_TABLES:
            rows, max_id = con.execute(
                "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM " + table).fetchone()
            out[table] = {"rows": int(rows), "max_id": int(max_id)}
    except sqlite3.Error as exc:
        out["error"] = type(exc).__name__
    finally:
        con.close()
    return out


def _lexicon_summary(path: Path) -> dict:
    out: dict = {"present": path.is_file(), "definitions": 0, "edges": 0,
                 "file_sha256": None}
    if not out["present"]:
        return out
    out["file_sha256"] = _sha_file(path)
    counts = {k: 0 for k in LEXICON_KINDS}
    with open(path, "rb") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = json.loads(line)
            kind = rec.get("kind")
            if kind in counts:
                counts[kind] += 1
    out["definitions"] = counts["definition"]
    out["edges"] = counts["edge"]
    return out


def _receipts_summary(path: Path) -> dict:
    out: dict = {"present": path.is_dir(), "count": 0, "files": {}}
    if not out["present"]:
        return out
    files = {}
    for f in sorted(path.glob("*.json")):
        if f.is_file():
            files[f.name] = _sha_file(f)
    out["files"] = files
    out["count"] = len(files)
    return out


def _inspect_pinned_receipts(path: Path, root: Path) -> tuple:
    """Return (verified milestone count, list of receipt problems)."""
    if not path.is_dir():
        return 0, []
    from Core.mutual_witness.receipts import (MILESTONE_SCHEMA,
                                              verify_milestone_receipt)
    verified = 0
    problems = []
    for f in sorted(path.glob("*.json")):
        if not f.is_file():
            continue
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            problems.append("%s:%s" % (f.name, type(exc).__name__))
            continue
        if type(rec) is dict and rec.get("schema") == MILESTONE_SCHEMA:
            try:
                verify_milestone_receipt(rec, repo_root=str(root))
            except Exception as exc:
                problems.append("%s:%s" % (f.name, str(exc)[:160]))
                continue
            verified += 1
    return verified, problems


def _verify_pinned_receipts(path: Path, root: Path) -> int:
    """Refuse to anchor over a broken milestone receipt.

    ``control_material`` pins receipt bytes, so a later re-anchor could
    otherwise launder a receipt whose signature or artifacts no longer
    verify.  Every JSON file must parse; every milestone receipt must pass
    signature and artifact verification against the current checkout.
    Supporting records with other schemas are pinned but not receipt-verified.
    """
    verified, problems = _inspect_pinned_receipts(path, root)
    if problems:
        raise AnchorError("RECEIPTS_INVALID", problems[0])
    return verified


def scope_files(root) -> tuple:
    """Pinned files plus every module of the witness core (never a wildcard
    beyond that one directory)."""
    files = list(SCOPE_FILES)
    for rel in SCOPE_DIRS:
        d = Path(root) / rel
        if d.is_dir():
            files += sorted(rel + "/" + f.name for f in d.glob("*.py"))
    return tuple(files)


def control_material(repo_root=None) -> dict:
    """Everything the next witness checkpoint commits to.  Pure read."""
    root = Path(repo_root) if repo_root else REPO
    es = root / "engine_state"
    material = {
        "schema": MATERIAL_SCHEMA,
        "ledger": _ledger_summary(es / "archaeology_ledger.db"),
        "lexicon": _lexicon_summary(es / "lexicon.jsonl"),
        "scope": {rel: _sha_file(root / rel) for rel in scope_files(root)},
        "receipts": _receipts_summary(root / RECEIPTS_DIR),
        "now_md_sha256": _sha_file(root / "Knowledge" / "NOW.md"),
    }
    return material


def material_digest(material: dict) -> str:
    return digest(material)


def counters(material: dict) -> dict:
    led = material.get("ledger") or {}
    lex = material.get("lexicon") or {}
    ev = led.get("event") or {}
    de = led.get("decision") or {}
    oc = led.get("occurrence") or {}
    return {
        "occurrences": int(oc.get("rows", 0)), "occurrence_max": int(oc.get("max_id", 0)),
        "events": int(ev.get("rows", 0)), "event_max": int(ev.get("max_id", 0)),
        "decisions": int(de.get("rows", 0)), "decision_max": int(de.get("max_id", 0)),
        "definitions": int(lex.get("definitions", 0)),
        "edges": int(lex.get("edges", 0)),
    }


def _flatten(obj, prefix: str = "") -> dict:
    out: dict = {}
    for key, val in (obj or {}).items():
        path = prefix + key if not prefix else prefix + "." + key
        if isinstance(val, dict):
            out.update(_flatten(val, path))
        else:
            out[path] = val
    return out


def diff_material(old: dict, new: dict) -> dict:
    """Field-level difference between two materials (paths -> [old, new])."""
    a, b = _flatten(old), _flatten(new)
    changed = {}
    for key in sorted(set(a) | set(b)):
        if a.get(key, "<absent>") != b.get(key, "<absent>"):
            changed[key] = [a.get(key, "<absent>"), b.get(key, "<absent>")]
    return changed


def regressions(old: dict, new: dict) -> list:
    a, b = counters(old), counters(new)
    return [k for k in MONOTONE if b[k] < a[k]]


# --------------------------------------------------------------------------
# anchor chain (append-only JSONL, external to the repository)
# --------------------------------------------------------------------------
_REQUIRED = ("schema", "seq", "utc", "prev", "material", "material_digest",
             "tier", "note", "digest")


def _record_digest(record: dict) -> str:
    return digest({k: v for k, v in record.items() if k not in ("digest", "sig")})


def load_chain(state_path) -> list:
    p = Path(state_path)
    if not p.exists():
        return []
    records = []
    with open(p, "r", encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                raise AnchorError("CHAIN_UNREADABLE", "line %d" % n)
            if not isinstance(rec, dict) or any(k not in rec for k in _REQUIRED):
                raise AnchorError("CHAIN_RECORD_MALFORMED", "line %d" % n)
            records.append(rec)
    return records


def _verify_sig(rec: dict, i: int, trusted) -> None:
    """Verify one record's owner signature; ``trusted`` maps key_id->pub or is
    None (no store yet: signature is checked against the embedded key)."""
    signer, sig = rec.get("signer"), rec.get("sig")
    if not isinstance(signer, dict) or set(signer) != {"key_id", "pub", "alg", "scheme"}:
        raise AnchorError("CHAIN_SIGNER_MALFORMED", "record %d" % i)
    if signer["alg"] != "ed25519" or signer["scheme"] != SIG_SCHEMA:
        raise AnchorError("CHAIN_SIGNER_MALFORMED", "record %d" % i)
    pub_hex = signer["pub"]
    if not crypto.is_hex(pub_hex, 64):
        raise AnchorError("CHAIN_SIGNER_MALFORMED", "record %d" % i)
    pub_raw = bytes.fromhex(pub_hex)
    if signer["key_id"] != crypto.key_id(pub_raw):
        raise AnchorError("CHAIN_KEY_ID_MISMATCH", "record %d" % i)
    unsigned = {k: v for k, v in rec.items() if k != "sig"}
    try:
        crypto.verify_object(pub_raw, ANCHOR_DOMAIN, unsigned, sig)
    except crypto.SignatureInvalid:
        raise AnchorError("CHAIN_SIGNATURE", "record %d" % i)
    if trusted is not None and trusted.get(signer["key_id"]) != pub_hex:
        raise AnchorError("CHAIN_UNTRUSTED_KEY", "record %d key %s" % (i, signer["key_id"]))


def verify_chain(records: list, trusted=None) -> list:
    """Raise AnchorError on the first broken link or bad signature; returns the
    records.  A record may be unsigned only while no earlier record is signed."""
    prev = None
    signed_seen = False
    for i, rec in enumerate(records, 1):
        if rec["schema"] != ANCHOR_SCHEMA:
            raise AnchorError("CHAIN_SCHEMA", "record %d" % i)
        if rec["seq"] != i:
            raise AnchorError("CHAIN_SEQ", "record %d seq %r" % (i, rec["seq"]))
        if rec["prev"] != prev:
            raise AnchorError("CHAIN_PREV", "record %d" % i)
        if rec["material_digest"] != material_digest(rec["material"]):
            raise AnchorError("CHAIN_MATERIAL_DIGEST", "record %d" % i)
        if rec["digest"] != _record_digest(rec):
            raise AnchorError("CHAIN_DIGEST", "record %d" % i)
        if "sig" in rec or "signer" in rec:
            _verify_sig(rec, i, trusted)
            signed_seen = True
        elif signed_seen:
            raise AnchorError("CHAIN_UNSIGNED_AFTER_SIGNED", "record %d" % i)
        prev = rec["digest"]
    return records


def record_anchor(state_path=None, repo_root=None, note: str = "", utc=None,
                  key_path=None, password=None, signer=None,
                  rebaseline: str = None) -> dict:
    """Append one anchor.  Refuses regressions, unchanged state, and (on a
    signed chain) an unsigned append.  Pass ``key_path`` (or ``signer``) to
    sign with the owner's Ed25519 key: tier becomes ``owner_ed25519``.

    A shrinking count is refused as REGRESSION unless the owner explicitly
    accepts it: ``rebaseline="<reason>"`` together with the owner key.  The
    new record then carries ``supersedes`` (previous seq, the regressed
    counters, their before/after values and the reason) inside the signed
    payload, so the loss stays on the record instead of being hidden."""
    root = Path(repo_root) if repo_root else REPO
    path = _check_outside(Path(state_path) if state_path else default_state_path(), root)
    if key_path is not None and signer is not None:
        raise AnchorError("KEY_ARG_CONFLICT", "key_path and signer")
    owner = signer if signer is not None else (load_owner_signer(key_path, password) if key_path is not None else None)
    records = verify_chain(load_chain(path))
    has_signed = any("sig" in r for r in records)
    if has_signed and owner is None:
        raise AnchorError("UNSIGNED_AFTER_SIGNED", "chain has signed records; pass --key")
    material = control_material(root)
    verified_receipts = _verify_pinned_receipts(root / RECEIPTS_DIR, root)
    md = material_digest(material)
    last = records[-1] if records else None
    down = regressions(last["material"], material) if last is not None else []
    reason = (rebaseline or "").strip()
    if rebaseline is not None and not down:
        raise AnchorError("NO_REGRESSION", "rebaseline given but no count shrank")
    if down and not reason:
        raise AnchorError("REGRESSION", ",".join(down))
    if down and owner is None:
        raise AnchorError("REBASELINE_UNSIGNED",
                          "accepting a regression needs the owner key and a reason")
    if last is not None:
        if not down and last["material_digest"] == md:
            return {"recorded": False, "reason": "UNCHANGED", "seq": last["seq"],
                    "digest": last["digest"], "material_digest": md,
                    "state_path": str(path), "tier": last["tier"],
                    "signed": "sig" in last,
                    "key_id": (last.get("signer") or {}).get("key_id"),
                    "receipts_verified": verified_receipts}
    rec = {
        "schema": ANCHOR_SCHEMA,
        "seq": (last["seq"] + 1) if last else 1,
        "utc": utc or _now(),
        "prev": last["digest"] if last else None,
        "material": material,
        "material_digest": md,
        "tier": SIGNED_TIER if owner else TIER,
        "note": str(note),
    }
    if down:
        old_c, new_c = counters(last["material"]), counters(material)
        rec["supersedes"] = {
            "seq": last["seq"],
            "regressed": down,
            "from": {k: old_c[k] for k in down},
            "to": {k: new_c[k] for k in down},
            "reason": reason,
        }
    if owner is not None:
        rec["signer"] = {"key_id": owner.key_id, "pub": owner.pub_hex,
                         "alg": "ed25519", "scheme": SIG_SCHEMA}
    rec["digest"] = _record_digest(rec)
    if owner is not None:
        rec["sig"] = owner.sign_object(ANCHOR_DOMAIN, dict(rec))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    pinned = pin_owner_key(path, owner, root) if owner is not None else False
    return {"recorded": True, "seq": rec["seq"], "digest": rec["digest"],
            "material_digest": md, "state_path": str(path), "tier": rec["tier"],
            "signed": owner is not None,
            "key_id": owner.key_id if owner is not None else None,
            "sig": rec.get("sig"), "key_pinned": pinned,
            "receipts_verified": verified_receipts}


def anchor_status(state_path=None, repo_root=None) -> dict:
    """Verify the chain and classify the checkout against the last anchor."""
    root = Path(repo_root) if repo_root else REPO
    path = _check_outside(Path(state_path) if state_path else default_state_path(), root)
    out = {"schema": ANCHOR_SCHEMA, "state_path": str(path), "tier": TIER,
           "chain_ok": True, "records": 0, "last_seq": None, "last_utc": None,
           "anchored": "NO_ANCHOR", "material_digest": None,
           "signed_records": 0, "unsigned_records": 0, "signed": False,
           "signer": None, "trusted_keys": None,
           "receipts_verified": 0, "receipts_invalid": [],
           "changed": [], "advanced": [], "pinned_changed": [], "regressed": []}
    try:
        store = load_owner_keys(path)
        trusted = {k: e["pub"] for k, e in store.items()} if store is not None else None
        records = verify_chain(load_chain(path), trusted)
    except AnchorError as exc:
        out.update({"chain_ok": False, "anchored": "CHAIN_BROKEN",
                    "error": str(exc)})
        return out
    signed = [r for r in records if "sig" in r]
    out["signed_records"] = len(signed)
    out["unsigned_records"] = len(records) - len(signed)
    out["signed"] = bool(signed)
    out["tier"] = SIGNED_TIER if signed else TIER
    if signed:
        s = signed[-1]["signer"]
        out["trusted_keys"] = str(keystore_path(path)) if trusted is not None else None
        out["signer"] = {"key_id": s["key_id"], "pub": s["pub"],
                         "sig_verified": True,
                         "trusted": None if trusted is None else trusted.get(s["key_id"]) == s["pub"],
                         "pinned": False if trusted is None else s["key_id"] in trusted}
    material = control_material(root)
    md = material_digest(material)
    rv, rp = _inspect_pinned_receipts(root / RECEIPTS_DIR, root)
    out["receipts_verified"] = rv
    out["receipts_invalid"] = rp
    out["records"] = len(records)
    out["material_digest"] = md
    if not records:
        return out
    last = records[-1]
    out["last_seq"] = last["seq"]
    out["last_utc"] = last["utc"]
    out["regressed"] = regressions(last["material"], material)
    changed = sorted(diff_material(last["material"], material))
    out["changed"] = changed
    out["advanced"] = [c for c in changed if c in LIVE_COUNTER_PATHS]
    pinned_changed = [c for c in changed if c not in LIVE_COUNTER_PATHS]
    out["pinned_changed"] = pinned_changed
    if out["regressed"]:
        out["anchored"] = "REGRESSED"
    elif pinned_changed or rp:
        out["anchored"] = "DRIFTED"
    else:
        # Pinned material identical; any difference is only the live ledger
        # counters advancing, which is the engine doing its job.
        out["anchored"] = "CURRENT"
    return out


def export_anchor(state_path=None, out_path=None, repo_root=None) -> dict:
    """Write the last signed record as a standalone, portable attestation that
    can be carried off the machine (the state file stays where it is)."""
    root = Path(repo_root) if repo_root else REPO
    path = _check_outside(Path(state_path) if state_path else default_state_path(), root)
    if not out_path:
        raise AnchorError("OUT_REQUIRED", "export needs out_path")
    out = _check_outside(Path(out_path), root)
    store = load_owner_keys(path)
    trusted = {k: e["pub"] for k, e in store.items()} if store is not None else None
    records = verify_chain(load_chain(path), trusted)
    signed = [r for r in records if "sig" in r]
    if not signed:
        raise AnchorError("NOTHING_SIGNED", "no signed anchor record")
    rec = signed[-1]
    bundle = {
        "schema": EXPORT_SCHEMA,
        "exported_utc": _now(),
        "record": rec,
        "verify_with": {"domain": ANCHOR_DOMAIN, "prefix": "root-m001/mutual-witness/v1/",
                        "key_id": rec["signer"]["key_id"], "pub": rec["signer"]["pub"]},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(bundle, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, out)
    return {"exported": True, "path": str(out), "seq": rec["seq"],
            "material_digest": rec["material_digest"], "digest": rec["digest"],
            "key_id": rec["signer"]["key_id"], "sig": rec["sig"]}
