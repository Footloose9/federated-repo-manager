"""Estate storage custodian: deterministic C:-drive relief with receipts.

The laptop's system volume (C:) holds runtime state, OS, and application
binaries.  Everything else -- historical work trees, cold archives, caches --
belongs on the cold volumes (F:, R:).  This module is the machine that keeps
that boundary true without asking a model or a human each time:

    python -B -m Core.custodian plan      # show what the policy wants done
    python -B -m Core.custodian apply     # do it, receipt it, verify it
    python -B -m Core.custodian status    # last receipts + volume free space

The policy is a declarative JSON file (``Core/estate_storage_policy.json``).
Every rule carries a ``why``.  A rule without a causal justification is a
policy error, not an acceptable rule.

Rule actions
------------
``purge``     blocked: permanent unlink is disabled; purge opportunities are
              reported, never actioned until a Recycle Bin path exists.
``relocate``  copy ``path`` to ``to`` (no move), hash-verify every file, rename
              the source into a reversible quarantine, then leave a directory
              junction at the original path.
``archive``   copy ``path`` to ``to`` (no move), hash-verify every file, and
              rename the source into a reversible quarantine; no junction.
``keep``      documented exclusion; never actioned.  Exists so that the
              boundary between live and cold storage is stated, not implied.

Safety properties
-----------------
* Incremental: one rule is copied, verified, quarantined and receipted at a
  time; a failed step leaves the source untouched and no junction behind.
* No unlink: relocate/archive never delete source content.  The source tree
  is renamed atomically into ``engine_state/custodian/quarantine`` so it can
  be restored or reviewed; deletion is a separate owner-approved step.
* Hash-verified: a SHA-256 manifest of the source is written before copying;
  every destination file must match size and hash before the source is
  quarantined.  Extra destination files are preserved, never purged.
* Space-gated: a copy never starts unless the destination volume has the
  source's bytes plus ``reserve_gb`` free.
* Receipted: every action appends one JSON line to
  ``engine_state/custodian/receipts.jsonl`` and rewrites ``status.json``.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from Core import effect_guard

REPO = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = REPO / "Core" / "estate_storage_policy.json"
STATE_DIR = REPO / "engine_state" / "custodian"
RECEIPTS = STATE_DIR / "receipts.jsonl"
STATUS = STATE_DIR / "status.json"

VALID_ACTIONS = ("purge", "relocate", "archive", "keep")

_BYTES_RE = re.compile(r"Bytes\s*:\s*(\d+)")
_FILES_RE = re.compile(r"Files\s*:\s*(\d+)")
_ROBOCOPY_ROW_RE = re.compile(
    r"^\s*(Dirs|Files|Bytes)\s*:\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*$",
    re.MULTILINE,
)


def _robocopy_summary(out: str) -> dict | None:
    """Parse robocopy's summary table (/BYTES).  None if no usable summary."""
    rows = {}
    for m in _ROBOCOPY_ROW_RE.finditer(out or ""):
        rows[m.group(1).lower()] = {
            "total": int(m.group(2)), "copied": int(m.group(3)),
            "skipped": int(m.group(4)), "mismatch": int(m.group(5)),
            "failed": int(m.group(6)), "extras": int(m.group(7)),
        }
    if not all(k in rows for k in ("dirs", "files", "bytes")):
        return None
    return rows


# --------------------------------------------------------------------------
# policy
# --------------------------------------------------------------------------
class PolicyError(ValueError):
    """The policy file is malformed or a rule lacks a justification."""


def load_policy(path: Path | str | None = None) -> dict:
    p = Path(path) if path else DEFAULT_POLICY
    raw = json.loads(p.read_text(encoding="utf-8"))
    validate_policy(raw)
    return raw


def validate_policy(policy: dict) -> None:
    rules = policy.get("rules")
    if not isinstance(rules, list) or not rules:
        raise PolicyError("policy must contain a non-empty 'rules' list")
    seen = set()
    for r in rules:
        rid = r.get("id")
        if not rid or rid in seen:
            raise PolicyError(f"rule id missing or duplicated: {rid!r}")
        seen.add(rid)
        action = r.get("action")
        if action not in VALID_ACTIONS:
            raise PolicyError(f"rule {rid}: unknown action {action!r}")
        if not str(r.get("why", "")).strip():
            raise PolicyError(f"rule {rid}: every rule needs a 'why'")
        if not r.get("path"):
            raise PolicyError(f"rule {rid}: 'path' is required")
        if action in ("relocate", "archive") and not r.get("to"):
            raise PolicyError(f"rule {rid}: {action} requires 'to'")
        if action == "purge" and "max_age_hours" not in r:
            raise PolicyError(f"rule {rid}: purge requires 'max_age_hours'")


# --------------------------------------------------------------------------
# measurement
# --------------------------------------------------------------------------
def measure(path: str | os.PathLike) -> tuple[int, int]:
    """Return (bytes, files) under ``path`` using robocopy's listing scan.

    robocopy /L /XJ is fast and skips junctions, matching what a copy with
    /XJ will actually transfer.
    """
    p = str(path)
    if not os.path.exists(p):
        return (0, 0)
    out = subprocess.run(
        ["robocopy", p, "NULL", "/L", "/S", "/NJH", "/BYTES",
         "/NFL", "/NDL", "/XJ", "/NC", "/NS"],
        capture_output=True, text=True, errors="replace", timeout=1800,
    ).stdout
    b = _BYTES_RE.search(out)
    f = _FILES_RE.search(out)
    return (int(b.group(1)) if b else 0, int(f.group(1)) if f else 0)


def free_bytes(path: str | os.PathLike) -> int:
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(str(probe)).free
    except OSError:
        return 0


def junction_target(path: str | os.PathLike) -> str | None:
    """Return the junction target of ``path`` if it is a junction, else None."""
    try:
        if os.path.isjunction(path):
            return os.readlink(path)
    except OSError:
        pass
    return None


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(os.path.abspath(_strip_prefix(a)))) == \
        os.path.normcase(os.path.normpath(os.path.abspath(_strip_prefix(b))))


def _strip_prefix(p: str) -> str:
    """os.readlink on a junction returns an NT \\\\?\\ prefix; drop it."""
    if p.startswith("\\\\?\\"):
        return p[4:]
    if p.startswith("\\??\\"):
        return p[4:]
    return p


# --------------------------------------------------------------------------
# rule inspection
# --------------------------------------------------------------------------
def inspect_rule(rule: dict, measure_files: bool = True) -> dict:
    """Describe the current state of one rule: satisfied / pending / missing.

    ``measure_files=False`` skips the robocopy size scan.  The scheduled apply
    pass uses that fast path so a multi-million-file tree cannot make a dry run
    or a policy-blocked receipt hang; sizes are measured only after the witness
    quorum has approved an actual move.
    """
    action = rule["action"]
    path = rule["path"]
    out = {"id": rule["id"], "action": action, "path": path,
           "state": "pending", "bytes": 0, "files": 0,
           "detail": ""}
    if action == "keep":
        out["state"] = "excluded"
        out["detail"] = rule.get("why", "")
        return out

    exists = os.path.exists(path)
    if action == "purge":
        if not exists:
            out["state"] = "missing"
            return out
        b, f, n_old = _purge_scan(path, rule["max_age_hours"])
        out.update(bytes=b, files=f, detail=f"{n_old} old files")
        out["state"] = "pending" if f else "satisfied"
        return out

    # relocate / archive
    target = rule["to"]
    jt = junction_target(path)
    if jt is not None and _same_path(jt, target):
        out["state"] = "satisfied"
        out["detail"] = "junction already in place"
        return out
    if jt is None and (not exists) and os.path.exists(target):
        if rule.get("action") == "relocate":
            out["state"] = "pending"
            out["detail"] = "source gone, destination present, junction missing"
        else:
            out["state"] = "satisfied"
            out["detail"] = "source gone, destination present"
        return out
    if jt is None and (not exists) and not os.path.exists(target):
        out["state"] = "missing"
        out["detail"] = "neither source nor destination exists"
        return out
    if jt is not None and not _same_path(jt, target):
        out["state"] = "error"
        out["detail"] = f"source is a junction to unexpected target {jt}"
        return out
    if not exists:
        out["state"] = "missing"
        return out
    if measure_files:
        b, f = measure(path)
        out.update(bytes=b, files=f)
    else:
        out["detail"] = "size not measured (fast inspect)"
    return out


def _purge_scan(path: str, max_age_hours: float) -> tuple[int, int, int]:
    """Return (bytes, files, n_old) of files that a purge rule would delete."""
    cutoff = time.time() - float(max_age_hours) * 3600.0
    b = f = 0
    for root, _dirs, files in os.walk(path, onerror=lambda e: None):
        for name in files:
            fp = os.path.join(root, name)
            try:
                st = os.lstat(fp)
            except OSError:
                continue
            if st.st_mtime <= cutoff:
                b += st.st_size
                f += 1
    return b, f, f


def plan(policy: dict, measure_files: bool = True) -> list[dict]:
    return [inspect_rule(r, measure_files=measure_files) for r in policy["rules"]]


# --------------------------------------------------------------------------
# actions
# --------------------------------------------------------------------------
def _robocopy_copy(src: str, dst: str) -> tuple[int, str]:
    """Copy src -> dst without /MOVE, /MIR or /PURGE.  Extra dst files stay."""
    os.makedirs(os.path.dirname(dst.rstrip("\\/")) or dst, exist_ok=True)
    proc = subprocess.run(
        ["robocopy", src, dst, "/E", "/COPY:DAT", "/DCOPY:DAT",
         "/XJ", "/R:1", "/W:1", "/MT:8", "/BYTES", "/NFL", "/NDL", "/NP", "/NJH"],
        capture_output=True, text=True, errors="replace",
    )
    return proc.returncode, proc.stdout


def _is_reparse(path: str) -> bool:
    try:
        return os.path.islink(path) or os.path.isjunction(path)
    except OSError:
        return True


def _regular_files(root: str) -> tuple[list[str], list[str], int]:
    """List regular files under root, pruning junctions and symlinks."""
    entries: list[str] = []
    errors: list[str] = []
    skipped = 0

    def _onerr(exc: OSError) -> None:
        errors.append(str(exc))

    for dirpath, dirnames, filenames in os.walk(
            root, topdown=True, onerror=_onerr, followlinks=False):
        kept = []
        for name in dirnames:
            p = os.path.join(dirpath, name)
            if _is_reparse(p):
                skipped += 1
            else:
                kept.append(name)
        dirnames[:] = kept
        for name in filenames:
            p = os.path.join(dirpath, name)
            if _is_reparse(p):
                skipped += 1
            else:
                entries.append(p)
    return entries, errors, skipped


def _longpath(path: str) -> str:
    """Win32 extended-length form so >260-char paths hash and stat correctly."""
    if os.name == "nt":
        raw = os.fspath(path)
        if raw.startswith("\\\\?\\"):
            return raw
        ap = raw.replace("/", "\\") if os.path.isabs(raw) else os.path.abspath(raw)
        if not os.path.isabs(ap):
            ap = os.path.abspath(ap)
        return "\\\\?\\" + ap
    return os.path.abspath(path)


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(_longpath(path), "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _build_manifest(src: str) -> dict:
    """Promised content of src: every regular file with size and SHA-256."""
    root = os.path.abspath(src)
    paths, errors, skipped = _regular_files(src)
    files = []
    read_errors = []
    total = 0
    for path in paths:
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        try:
            st = os.stat(_longpath(path))
            digest = _sha256_file(path)
        except OSError as exc:
            read_errors.append(f"{rel}: {exc}")
            continue
        files.append({"path": rel, "bytes": st.st_size,
                      "sha256": digest, "mtime_ns": st.st_mtime_ns})
        total += st.st_size
    files.sort(key=lambda e: e["path"])
    return {"src": root, "files": files, "bytes": total,
            "errors": errors + read_errors, "skipped_reparse": skipped}


def _write_manifest(rule_id: str, manifest: dict) -> tuple[str, str]:
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = STATE_DIR / "manifests"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{rule_id}.{ts}.jsonl"
    digest = hashlib.sha256()
    with out.open("wb") as fh:
        for entry in manifest["files"]:
            line = (json.dumps(entry, sort_keys=True) + "\n").encode("utf-8")
            fh.write(line)
            digest.update(line)
    return str(out), digest.hexdigest()


def _verify_manifest(manifest: dict, dst: str) -> dict:
    res = {"checked": 0, "missing": 0, "size_mismatch": 0,
           "hash_mismatch": 0, "unreadable": 0, "examples": []}
    for entry in manifest["files"]:
        res["checked"] += 1
        rel = entry["path"]
        target = os.path.join(dst, rel.replace("/", os.sep))
        try:
            st = os.stat(_longpath(target))
        except FileNotFoundError:
            res["missing"] += 1
            if len(res["examples"]) < 5:
                res["examples"].append(f"missing:{rel}")
            continue
        except OSError:
            res["unreadable"] += 1
            if len(res["examples"]) < 5:
                res["examples"].append(f"unreadable:{rel}")
            continue
        if st.st_size != entry["bytes"]:
            res["size_mismatch"] += 1
            if len(res["examples"]) < 5:
                res["examples"].append(f"size:{rel}")
            continue
        try:
            actual = _sha256_file(target)
        except OSError:
            res["unreadable"] += 1
            if len(res["examples"]) < 5:
                res["examples"].append(f"unreadable:{rel}")
            continue
        if actual != entry["sha256"]:
            res["hash_mismatch"] += 1
            if len(res["examples"]) < 5:
                res["examples"].append(f"hash:{rel}")
    res["ok"] = (res["missing"] == 0 and res["size_mismatch"] == 0
                 and res["hash_mismatch"] == 0 and res["unreadable"] == 0)
    return res


def _source_unchanged(src: str, manifest: dict) -> tuple[bool, str]:
    """Detect writes/deletes under src between manifest creation and rename."""
    root = os.path.abspath(src)
    for entry in manifest["files"]:
        p = os.path.join(root, entry["path"].replace("/", os.sep))
        try:
            st = os.stat(_longpath(p))
        except OSError:
            return False, f"source file disappeared: {entry['path']}"
        if st.st_size != entry["bytes"] or st.st_mtime_ns != entry["mtime_ns"]:
            return False, f"source file changed during copy: {entry['path']}"
    paths, errors, skipped = _regular_files(src)
    if errors:
        return False, f"source became unreadable during copy: {errors[0]}"
    if len(paths) != len(manifest["files"]):
        return False, "source file count changed during copy"
    if skipped != manifest["skipped_reparse"]:
        return False, "source junction count changed during copy"
    return True, ""


def _quarantine_tree(src: str) -> str | None:
    """Rename src into a reversible quarantine directory (never delete it)."""
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = os.path.basename(src.rstrip("\\/")) or "source"
    qdir = STATE_DIR / "quarantine"
    try:
        qdir.mkdir(parents=True, exist_ok=True)
        dest = qdir / f"{name}.{ts}"
        n = 1
        while dest.exists():
            dest = qdir / f"{name}.{ts}.{n}"
            n += 1
        os.rename(src, str(dest))
        return str(dest)
    except OSError:
        return None


def _quarantine_rollback(quarantine_path: str, src: str) -> bool:
    try:
        os.rename(quarantine_path, src)
        return True
    except OSError:
        return False


def _make_junction(path: str, target: str) -> bool:
    # cmd's mklink reads a forward slash in a path argument as a switch
    # ("Invalid switch - Users"), so both arguments must be native backslash paths.
    path = os.path.normpath(os.fspath(path))
    target = os.path.normpath(os.fspath(target))
    os.makedirs(os.path.dirname(path.rstrip("\\/")) or path, exist_ok=True)
    proc = subprocess.run(
        ["cmd", "/c", "mklink", "/J", path, target],
        capture_output=True, text=True, errors="replace",
    )
    jt = junction_target(path)
    return proc.returncode == 0 and jt is not None and _same_path(jt, target)


def apply_rule(rule: dict, policy: dict, dry_run: bool = False) -> dict:
    """Action one rule.  Returns a receipt dict (never raises for I/O)."""
    insp = inspect_rule(rule, measure_files=False)
    receipt = {"ts": _now(), "id": rule["id"], "action": rule["action"],
               "path": rule["path"], "to": rule.get("to"),
               "why": rule.get("why", ""), "state_before": insp["state"],
               "bytes": insp["bytes"], "files": insp["files"],
               "result": "skipped", "verified": False, "detail": insp["detail"],
               "free_c_before": free_bytes("C:\\"),
               "free_c_after": None}
    if insp["state"] in ("satisfied", "excluded", "missing"):
        return receipt
    if insp["state"] == "error":
        receipt.update(result="error", detail=insp["detail"])
        return receipt

    if dry_run:
        receipt.update(result="dry_run")
        return receipt

    hold = STATE_DIR / "HOLD"
    if hold.exists():
        receipt.update(result="held", verified=False, state_before="held",
                       detail=f"custodian HOLD active: {hold}")
        return receipt

    if rule["action"] in ("purge", "relocate", "archive") and \
            os.environ.get("CUSTODIAN_ALLOW_DESTRUCTIVE") != "1":
        receipt.update(
            result="blocked_destructive_disabled", verified=False,
            detail="destructive actions are disabled by default; set "
                   "CUSTODIAN_ALLOW_DESTRUCTIVE=1 only after the owner approves "
                   "a recoverable method",
        )
        return receipt

    if rule["action"] == "purge":
        receipt.update(
            result="blocked_purge_disabled", verified=False,
            detail="purge is disabled: no Recycle Bin path is implemented, so "
                   "nothing was deleted",
        )
        return receipt

    # A storage move changes live custody.  The witness quorum must approve the
    # exact rule and policy before any copy, rename, quarantine or junction.
    payload = json.dumps({"rule": rule, "policy": policy}, sort_keys=True,
                         separators=(",", ":"), default=str)
    try:
        effect_guard.require_witness(
            "move.historical_custody",
            f"{rule['id']}:{str(rule['path']).rstrip(chr(92) + '/')}->{str(rule.get('to') or '').rstrip(chr(92) + '/')}",
            params_digest=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        )
    except effect_guard.ProtectedEffectDenied as exc:
        receipt.update(result="blocked_witness_quorum", verified=False,
                       detail=str(exc))
        return receipt

    # relocate / archive: copy -> hash-verify -> quarantine source -> junction
    src, dst = rule["path"], rule["to"]
    src_exists = os.path.exists(src)
    dst_exists = os.path.exists(dst)
    already_moved = (not src_exists) and dst_exists

    if already_moved:
        if rule["action"] == "relocate":
            if _make_junction(src, dst):
                receipt.update(result="relocated", verified=True,
                               content_verified=False,
                               detail="source absent; junction restored to existing destination; content unverified")
            else:
                receipt.update(result="junction_failed", verified=False,
                               detail="source absent and destination exists; junction not created")
        else:
            receipt.update(result="skipped", detail=insp["detail"])
        receipt["free_c_after"] = free_bytes("C:\\")
        return receipt

    # Measure only after the quorum has approved this exact move.  A giant tree
    # cannot stall the fast pass or the policy-blocked receipt path above.
    try:
        b, f = measure(src)
    except Exception as exc:
        receipt.update(result="measure_failed", verified=False,
                       detail=f"size scan failed: {type(exc).__name__}: {exc}")
        return receipt
    insp["bytes"], insp["files"] = b, f
    receipt["bytes"], receipt["files"] = b, f
    reserve = int(policy.get("reserve_gb", 15) * 1e9)
    need = insp["bytes"] + reserve
    avail = free_bytes(dst)
    if avail < need:
        receipt.update(result="blocked_insufficient_space",
                       detail=f"need {need} bytes, {avail} free at {dst}")
        return receipt

    manifest = _build_manifest(src)
    if manifest["errors"]:
        receipt.update(result="manifest_incomplete", verified=False,
                       detail=f"{len(manifest['errors'])} unreadable path(s); first: {manifest['errors'][0][:200]}")
        return receipt
    manifest_path, manifest_sha = _write_manifest(rule["id"], manifest)
    receipt.update(manifest_path=manifest_path, manifest_sha256=manifest_sha,
                   manifest_files=len(manifest["files"]),
                   manifest_bytes=manifest["bytes"])

    os.makedirs(os.path.dirname(dst.rstrip("\\/")) or dst, exist_ok=True)
    rc, out = _robocopy_copy(src, dst)
    summary = _robocopy_summary(out)
    copy_ok = (rc < 8 and summary is not None
               and summary["files"]["failed"] == 0
               and summary["bytes"]["failed"] == 0)
    receipt["copy_rc"] = rc
    if not copy_ok:
        receipt.update(result="copy_incomplete", verified=False,
                       detail=f"rc={rc} summary={summary}")
        receipt["free_c_after"] = free_bytes("C:\\")
        return receipt

    verification = _verify_manifest(manifest, dst)
    receipt["verification"] = verification
    if not verification["ok"]:
        receipt.update(result="verification_failed", verified=False,
                       detail=(f"manifest copy mismatch: missing={verification['missing']} "
                               f"size={verification['size_mismatch']} hash={verification['hash_mismatch']} "
                               f"unreadable={verification['unreadable']}"))
        receipt["free_c_after"] = free_bytes("C:\\")
        return receipt

    unchanged, why = _source_unchanged(src, manifest)
    if not unchanged:
        receipt.update(result="source_changed_during_copy", verified=False,
                       detail=why)
        receipt["free_c_after"] = free_bytes("C:\\")
        return receipt

    quarantine_path = _quarantine_tree(src)
    if quarantine_path is None:
        receipt.update(result="copy_verified_quarantine_failed", verified=False,
                       detail="copy verified but source could not be renamed into quarantine; no junction created")
        receipt["free_c_after"] = free_bytes("C:\\")
        return receipt
    receipt["quarantine_path"] = quarantine_path

    if rule["action"] == "relocate":
        if not _make_junction(src, dst):
            restored = _quarantine_rollback(quarantine_path, src)
            if restored:
                receipt.pop("quarantine_path", None)
                receipt.update(result="junction_failed_source_restored", verified=False,
                               detail="copy verified; junction failed; source restored from quarantine")
            else:
                receipt.update(result="junction_failed_quarantine_preserved", verified=False,
                               detail=f"copy verified; junction failed; source remains at {quarantine_path}")
        else:
            receipt.update(result="relocated", verified=True, content_verified=True,
                           detail=f"copied and hash-verified; source quarantined at {quarantine_path}; junction in place")
    else:
        receipt.update(result="archived", verified=True, content_verified=True,
                       detail=f"copied and hash-verified; source quarantined at {quarantine_path}; no junction left")
    if receipt.get("quarantine_path") and receipt.get("manifest_path"):
        _record_custody(receipt, rule, manifest)
    receipt["free_c_after"] = free_bytes("C:/")
    return receipt


# --------------------------------------------------------------------------
# receipts / status
# --------------------------------------------------------------------------
def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ledger_path() -> str:
    """Custody graph lives beside STATE_DIR (engine_state/archaeology_ledger.db)."""
    override = os.environ.get("CUSTODIAN_LEDGER")
    if override:
        return override
    return str(STATE_DIR.parent / "archaeology_ledger.db")


def _pending_path() -> str:
    return str(STATE_DIR / "custody_pending.jsonl")


def _record_custody(receipt: dict, rule: dict, manifest: dict) -> None:
    """Write the move into the archaeology ledger graph; queue if busy.

    Never raises: the file operation already succeeded and is the source of
    truth, so a graph failure is reported on the receipt and queued for retry.
    """
    payload = {
        "rule_id": rule["id"], "action": rule["action"], "src": rule["path"],
        "dst": rule["to"], "quarantine_path": receipt["quarantine_path"],
        "manifest_path": receipt["manifest_path"],
        "manifest_sha256": receipt["manifest_sha256"],
        "entries": manifest["files"], "result": receipt["result"],
        "verified": bool(receipt.get("content_verified")),
        "files": int(receipt.get("manifest_files") or len(manifest["files"])),
        "bytes_total": int(receipt.get("manifest_bytes") or manifest["bytes"]),
    }
    try:
        from Core.archaeology.custody import enqueue_pending, record_move
    except Exception as exc:  # pragma: no cover - import path broken
        receipt["custody_graph"] = {"error": f"import {type(exc).__name__}: {exc}",
                                    "queued": False}
        return
    try:
        receipt["custody_graph"] = record_move(ledger_path=_ledger_path(), **payload)
    except Exception as exc:
        queued = enqueue_pending(payload, path=_pending_path())
        receipt["custody_graph"] = {"error": f"{type(exc).__name__}: {exc}",
                                    "queued": queued}
    _record_god_mode(receipt, rule, payload)


def _record_god_mode(receipt: dict, rule: dict, payload: dict) -> None:
    """Mirror the move into God Mode's graph. Never raises."""
    try:
        from Core.archaeology.godmode_bridge import record_move as god_record_move
        receipt["god_mode"] = god_record_move(
            rule_id=rule["id"], action=rule["action"], src=rule["path"],
            dst=rule["to"], quarantine_path=payload["quarantine_path"],
            manifest_path=payload["manifest_path"],
            manifest_sha256=payload["manifest_sha256"],
            generation=(receipt.get("custody_graph") or {}).get("generation"))
    except Exception as exc:
        receipt["god_mode"] = {"error": f"{type(exc).__name__}: {exc}", "moved": 0}


def record(receipt: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with RECEIPTS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(receipt, sort_keys=True) + "\n")


def write_status(policy: dict, rows: list[dict]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    snap = {
        "ts": _now(),
        "free_c_gb": round(free_bytes("C:\\") / 1e9, 2),
        "free_f_gb": round(free_bytes("F:\\") / 1e9, 2) if os.path.exists("F:\\") else None,
        "rules": [{"id": r["id"], "action": r["action"], "path": r["path"],
                   "state": r["state"], "bytes": r["bytes"], "files": r["files"],
                   "detail": r.get("detail", "")} for r in rows],
    }
    STATUS.write_text(json.dumps(snap, indent=2) + "\n", encoding="utf-8")


def run_apply(policy: dict, rule_ids: set[str] | None = None,
              dry_run: bool = False) -> list[dict]:
    hold = STATE_DIR / "HOLD"
    if hold.exists() and not dry_run:
        return [{"ts": _now(), "id": r["id"], "action": r["action"],
                 "path": r["path"], "to": r.get("to"),
                 "why": r.get("why", ""), "state_before": "held",
                 "bytes": 0, "files": 0, "result": "held",
                 "verified": False, "detail": f"custodian HOLD active: {hold}",
                 "free_c_before": None, "free_c_after": None}
                for r in policy["rules"]
                if not rule_ids or r["id"] in rule_ids]
    receipts = []
    for r in policy["rules"]:
        if rule_ids and r["id"] not in rule_ids:
            continue
        rec = apply_rule(r, policy, dry_run=dry_run)
        receipts.append(rec)
        if not dry_run:
            record(rec)
    rows = plan(policy, measure_files=False)
    if not dry_run:
        write_status(policy, rows)
    return receipts


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _fmt_gb(n: int) -> str:
    return f"{n / 1e9:8.2f} GB"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="Core.custodian")
    ap.add_argument("command", choices=["plan", "apply", "status"])
    ap.add_argument("--policy", default=None)
    ap.add_argument("--rule", action="append", default=None,
                    help="limit to rule id (repeatable)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    policy = load_policy(args.policy)

    if args.command == "plan":
        rows = plan(policy)
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            print(f"C: free {_fmt_gb(free_bytes('C:\\'))}")
            for r in rows:
                print(f"  {r['state']:9s} {r['id']:24s} {_fmt_gb(r['bytes'])} "
                      f"{r['files']:>8d} f  {r['path']}")
                if r["detail"]:
                    print(f"            {r['detail']}")
        return 0

    if args.command == "status":
        if STATUS.exists():
            print(STATUS.read_text(encoding="utf-8"))
        else:
            print("no status yet; run `plan` or `apply`")
        print(f"C: free {_fmt_gb(free_bytes('C:\\'))}")
        return 0

    ids = set(args.rule) if args.rule else None
    receipts = run_apply(policy, rule_ids=ids, dry_run=args.dry_run)
    if args.json:
        print(json.dumps(receipts, indent=2))
    else:
        for rec in receipts:
            extra = ""
            if rec.get("freed_bytes"):
                extra = f" freed={_fmt_gb(rec['freed_bytes'])}"
            print(f"  {rec['result']:26s} {rec['id']:24s}{extra} {rec.get('detail','')}")
        print(f"C: free {_fmt_gb(free_bytes('C:\\'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
