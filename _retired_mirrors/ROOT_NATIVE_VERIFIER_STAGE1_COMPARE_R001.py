#!/usr/bin/env python3
"""Brain-native exact-candidate verification with trusted, allowlisted profiles.

The verifier is intentionally authority-neutral. It verifies an already-materialized
candidate and writes evidence; it never merges, promotes, activates, or mutates
canonical Project Brain state.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping, Sequence

from src.core.evidence_custody import write_custody_manifest

REQUEST_SCHEMA = "PB_NATIVE_VERIFICATION_REQUEST_V1"
DISPOSITION_SCHEMA = "PB_NATIVE_VERIFICATION_DISPOSITION_V1"
RECEIPT_SCHEMA = "PB_NATIVE_VERIFICATION_RECEIPT_V1"
PROFILE_OPENCLAW_CUSTODY = "OPENCLAW_SERVICE_CUSTODY_V2"

ALLOWED_DISPOSITIONS = {
    "READY_AS_PARENT",
    "READY_WITH_NONBLOCKING_FINDINGS",
    "REPAIR_REQUIRED_BEFORE_NEXT_STAGE",
    "CANDIDATE_INVALID",
}

TRUSTED_VERIFIER_SURFACES = {
    "src/core/native_candidate_verification.py",
    "tools/pb_native_candidate_verify.py",
    "tools/pb_native_verification_probes/openclaw_service_custody_v1.py",
}

_OPENCLAW_CUSTODY_COMPILE = (
    "src/core/agent_runtime_adapter.py",
    "src/core/openclaw_runtime_adapter.py",
    "src/core/openclaw_brain_service.py",
    "src/core/openclaw_service_custody.py",
)

_OPENCLAW_CUSTODY_TESTS = (
    "tests/core/test_openclaw_service_custody.py",
    "tests/core/test_openclaw_brain_service.py",
    "tests/core/test_openclaw_runtime_adapter.py",
    "tests/core/test_agent_runtime_adapter.py",
    "tests/core/test_local_runtime_currentness.py",
    "tests/bootstrap/test_runtime_epoch_successor.py",
    "tests/core/test_worker_continuity.py",
    "tests/core/test_task_execution_authority_gate.py",
    "tests/core/test_materialization_continuity.py",
)


class NativeVerificationError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandEvidence:
    check_id: str
    argv: tuple[str, ...]
    returncode: int
    stdout_sha256: str
    stderr_sha256: str
    stdout_excerpt: str | None = None
    stderr_excerpt: str | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "check_id": self.check_id,
            "argv": list(self.argv),
            "returncode": self.returncode,
            "state": "PASS" if self.returncode == 0 else "FAIL",
            "stdout_sha256": self.stdout_sha256,
            "stderr_sha256": self.stderr_sha256,
        }
        if self.stdout_excerpt is not None:
            out["stdout_excerpt"] = self.stdout_excerpt
        if self.stderr_excerpt is not None:
            out["stderr_excerpt"] = self.stderr_excerpt
        return out


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value)).hexdigest()


def _bounded(text: str, limit: int = 4000) -> str:
    value = text or ""
    if len(value) <= limit:
        return value
    half = max(1, (limit - 32) // 2)
    return value[:half] + "\n...[TRUNCATED MIDDLE]...\n" + value[-half:]


def _run(argv: Sequence[str], cwd: Path, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(argv),
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        shell=False,
        check=False,
        timeout=timeout,
    )


def _git(repo: Path, *args: str) -> str:
    proc = _run(("git", *args), repo, timeout=120)
    if proc.returncode != 0:
        raise NativeVerificationError("GIT_INSPECTION_FAILED")
    return proc.stdout.strip()


def _one_sha(value: Any, field: str) -> str:
    if not isinstance(value, str) or len(value) != 40 or any(c not in "0123456789abcdef" for c in value):
        raise NativeVerificationError(field + "_INVALID")
    return value


def validate_request(request: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(request, Mapping):
        raise NativeVerificationError("REQUEST_NOT_OBJECT")
    if request.get("schema") != REQUEST_SCHEMA:
        raise NativeVerificationError("REQUEST_SCHEMA_MISMATCH")
    required = (
        "repository_full_name",
        "candidate_worktree_path",
        "candidate_commit",
        "candidate_tree",
        "expected_parent",
        "verification_profile",
        "required_evidence_level",
        "trusted_verifier_commit",
    )
    for field in required:
        if not isinstance(request.get(field), str) or not request[field]:
            raise NativeVerificationError(field.upper() + "_REQUIRED")
    candidate_commit = _one_sha(request["candidate_commit"], "CANDIDATE_COMMIT")
    candidate_tree = _one_sha(request["candidate_tree"], "CANDIDATE_TREE")
    expected_parent = _one_sha(request["expected_parent"], "EXPECTED_PARENT")
    trusted_verifier_commit = _one_sha(request["trusted_verifier_commit"], "TRUSTED_VERIFIER_COMMIT")
    if request["verification_profile"] != PROFILE_OPENCLAW_CUSTODY:
        raise NativeVerificationError("VERIFICATION_PROFILE_UNSUPPORTED")
    if request["required_evidence_level"] != "LEVEL_1_LOCAL_DETERMINISTIC":
        raise NativeVerificationError("EVIDENCE_LEVEL_UNSUPPORTED")
    source_refs = request.get("source_refs", [])
    if not isinstance(source_refs, list) or any(not isinstance(x, str) or not x for x in source_refs):
        raise NativeVerificationError("SOURCE_REFS_INVALID")
    return {
        **dict(request),
        "candidate_commit": candidate_commit,
        "candidate_tree": candidate_tree,
        "expected_parent": expected_parent,
        "trusted_verifier_commit": trusted_verifier_commit,
        "source_refs": sorted(set(source_refs)),
    }


def _provenance(candidate: Path, request: Mapping[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    findings: list[dict[str, Any]] = []
    if not candidate.is_dir() or not (candidate / ".git").exists():
        raise NativeVerificationError("CANDIDATE_WORKTREE_INVALID")
    head = _git(candidate, "rev-parse", "HEAD")
    tree = _git(candidate, "show", "-s", "--format=%T", "HEAD")
    parents = _git(candidate, "show", "-s", "--format=%P", "HEAD").split()
    status = _git(candidate, "status", "--porcelain")
    if head != request["candidate_commit"]:
        findings.append({"code": "CANDIDATE_HEAD_MISMATCH", "severity": "BLOCKING", "observed": head})
    if tree != request["candidate_tree"]:
        findings.append({"code": "CANDIDATE_TREE_MISMATCH", "severity": "BLOCKING", "observed": tree})
    if parents != [request["expected_parent"]]:
        findings.append({"code": "CANDIDATE_PARENT_MISMATCH", "severity": "BLOCKING", "observed": parents})
    if status:
        findings.append({"code": "CANDIDATE_WORKTREE_DIRTY", "severity": "BLOCKING"})
    changed_raw = _git(candidate, "diff", "--name-only", request["expected_parent"] + ".." + request["candidate_commit"])
    changed = sorted(x.replace("\\", "/") for x in changed_raw.splitlines() if x.strip())
    touched_verifier = sorted(set(changed) & TRUSTED_VERIFIER_SURFACES)
    if touched_verifier:
        findings.append({
            "code": "CANDIDATE_TOUCHES_TRUSTED_VERIFIER_SURFACE",
            "severity": "BLOCKING",
            "paths": touched_verifier,
            "requires": "INDEPENDENT_VERIFIER_BOOTSTRAP",
        })
    return changed, findings


def _command(check_id: str, argv: Sequence[str], candidate: Path, timeout: int = 300) -> CommandEvidence:
    try:
        proc = _run(argv, candidate, timeout=timeout)
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        return CommandEvidence(
            check_id=check_id,
            argv=tuple(argv),
            returncode=proc.returncode,
            stdout_sha256=hashlib.sha256(stdout.encode()).hexdigest(),
            stderr_sha256=hashlib.sha256(stderr.encode()).hexdigest(),
            stdout_excerpt=_bounded(stdout) if proc.returncode else None,
            stderr_excerpt=_bounded(stderr) if proc.returncode else None,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        return CommandEvidence(
            check_id=check_id,
            argv=tuple(argv),
            returncode=124,
            stdout_sha256=hashlib.sha256(stdout.encode()).hexdigest(),
            stderr_sha256=hashlib.sha256(stderr.encode()).hexdigest(),
            stdout_excerpt=_bounded(stdout),
            stderr_excerpt=_bounded(stderr + "\nTIMEOUT"),
        )


def _profile_commands(
    candidate: Path,
    verifier_repo: Path,
    request: Mapping[str, Any],
) -> list[tuple[str, tuple[str, ...], int]]:
    commands: list[tuple[str, tuple[str, ...], int]] = [
        (
            "GIT_DIFF_CHECK",
            ("git", "diff", "--check", request["expected_parent"] + ".." + request["candidate_commit"]),
            120,
        ),
        (
            "TRUSTED_PROBE:OPENCLAW_SERVICE_CUSTODY_V2",
            (
                sys.executable,
                str(verifier_repo / "tools" / "pb_native_verification_probes" / "openclaw_service_custody_v1.py"),
                "--candidate",
                str(candidate),
            ),
            180,
        ),
    ]
    for rel in _OPENCLAW_CUSTODY_COMPILE:
        if (candidate / rel).exists():
            commands.append(("PY_COMPILE:" + rel, (sys.executable, "-m", "py_compile", rel), 120))
    for rel in _OPENCLAW_CUSTODY_TESTS:
        if not (candidate / rel).is_file():
            commands.append(("REQUIRED_TEST_PRESENT:" + rel, (sys.executable, "-c", "import sys;sys.exit(3)"), 30))
        else:
            test_path = Path(rel)
            commands.append((
                "UNIT:" + rel,
                (
                    sys.executable,
                    "-m",
                    "unittest",
                    "discover",
                    "-s",
                    test_path.parent.as_posix(),
                    "-p",
                    test_path.name,
                    "-v",
                ),
                300,
            ))
    return commands


def verify_candidate(
    *,
    request: Mapping[str, Any],
    verifier_repo: Path,
    receipt_dir: Path,
) -> dict[str, Any]:
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        req = validate_request(request)
    except NativeVerificationError as exc:
        return {
            "schema": DISPOSITION_SCHEMA,
            "status": "FAIL_CLOSED",
            "disposition": "CANDIDATE_INVALID",
            "reason": str(exc),
            "authority_granted": False,
            "authority_effect": "NONE",
            "promotion_performed": False,
            "control_plane_effect": "VALIDATION_EVIDENCE_ONLY",
        }

    verifier_repo = verifier_repo.resolve()
    candidate = Path(req["candidate_worktree_path"]).resolve()
    receipt_dir = receipt_dir.resolve()

    try:
        verifier_head = _git(verifier_repo, "rev-parse", "HEAD")
        verifier_status = _git(verifier_repo, "status", "--porcelain")
    except NativeVerificationError:
        verifier_head = None
        verifier_status = "UNAVAILABLE"
    findings: list[dict[str, Any]] = []
    if verifier_head != req["trusted_verifier_commit"]:
        findings.append({
            "code": "TRUSTED_VERIFIER_COMMIT_MISMATCH",
            "severity": "BLOCKING",
            "expected": req["trusted_verifier_commit"],
            "observed": verifier_head,
        })
    if verifier_status:
        findings.append({
            "code": "TRUSTED_VERIFIER_WORKTREE_DIRTY",
            "severity": "BLOCKING",
            "status_excerpt": _bounded(verifier_status, 1000),
        })

    try:
        changed_paths, provenance_findings = _provenance(candidate, req)
        findings.extend(provenance_findings)
    except NativeVerificationError as exc:
        return {
            "schema": DISPOSITION_SCHEMA,
            "status": "FAIL_CLOSED",
            "disposition": "CANDIDATE_INVALID",
            "reason": str(exc),
            "authority_granted": False,
            "authority_effect": "NONE",
            "promotion_performed": False,
            "control_plane_effect": "VALIDATION_EVIDENCE_ONLY",
        }

    checks: list[dict[str, Any]] = []
    if not any(row["code"] in {"CANDIDATE_HEAD_MISMATCH", "CANDIDATE_TREE_MISMATCH", "CANDIDATE_PARENT_MISMATCH", "CANDIDATE_WORKTREE_DIRTY"} for row in findings):
        for check_id, argv, timeout in _profile_commands(candidate, verifier_repo, req):
            evidence = _command(check_id, argv, candidate, timeout)
            checks.append(evidence.as_dict())
            if evidence.returncode != 0:
                findings.append({
                    "code": "VERIFICATION_CHECK_FAILED",
                    "severity": "BLOCKING",
                    "check_id": check_id,
                    "returncode": evidence.returncode,
                })

    blocking = [row for row in findings if row.get("severity") == "BLOCKING"]
    nonblocking = [row for row in findings if row.get("severity") == "NONBLOCKING"]
    if any(row["code"].startswith("CANDIDATE_") and row["code"] != "CANDIDATE_TOUCHES_TRUSTED_VERIFIER_SURFACE" for row in blocking):
        disposition = "CANDIDATE_INVALID"
    elif blocking:
        disposition = "REPAIR_REQUIRED_BEFORE_NEXT_STAGE"
    elif nonblocking:
        disposition = "READY_WITH_NONBLOCKING_FINDINGS"
    else:
        disposition = "READY_AS_PARENT"

    basis = {
        "candidate_commit": req["candidate_commit"],
        "candidate_tree": req["candidate_tree"],
        "expected_parent": req["expected_parent"],
        "verification_profile": req["verification_profile"],
        "trusted_verifier_commit": req["trusted_verifier_commit"],
        "checks": checks,
        "findings": findings,
        "disposition": disposition,
    }
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "receipt_id": _stable("PB_NATIVE_VERIFICATION_RECEIPT", basis),
        "observed_at_utc": observed_at,
        "repository_full_name": req["repository_full_name"],
        "candidate_commit": req["candidate_commit"],
        "candidate_tree": req["candidate_tree"],
        "expected_parent": req["expected_parent"],
        "candidate_worktree_path": str(candidate),
        "changed_paths": changed_paths,
        "verification_profile": req["verification_profile"],
        "required_evidence_level": req["required_evidence_level"],
        "trusted_verifier_commit": req["trusted_verifier_commit"],
        "checks": checks,
        "blocking_findings": blocking,
        "nonblocking_findings": nonblocking,
        "source_refs": req["source_refs"],
        "disposition": disposition,
        "authority_granted": False,
        "authority_effect": "NONE",
        "promotion_performed": False,
        "candidate_modified": False,
        "canonical_state_modified": False,
        "control_plane_effect": "VALIDATION_EVIDENCE_ONLY",
    }
    envelope = {"receipt": receipt, "receipt_sha256": hashlib.sha256(_canonical(receipt)).hexdigest()}
    receipt_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = receipt_dir / (receipt["receipt_id"].replace(":", "_") + ".json")
    tmp = receipt_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(envelope, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(receipt_path)
    branch = _git(candidate, "branch", "--show-current") or "DETACHED"
    custody_path, custody_manifest = write_custody_manifest(
        evidence_dir=receipt_dir,
        repository_full_name=req["repository_full_name"],
        branch=branch,
        expected_commit=req["candidate_commit"],
        profile=req["verification_profile"],
        required_level=req["required_evidence_level"],
    )

    return {
        "schema": DISPOSITION_SCHEMA,
        "status": "PASS" if disposition in {"READY_AS_PARENT", "READY_WITH_NONBLOCKING_FINDINGS"} else "FAIL_CLOSED",
        "disposition": disposition,
        "candidate_commit": req["candidate_commit"],
        "verification_profile": req["verification_profile"],
        "receipt_id": receipt["receipt_id"],
        "receipt_path": str(receipt_path),
        "receipt_sha256": envelope["receipt_sha256"],
        "custody_manifest_path": str(custody_path),
        "custody_id": custody_manifest["custody_id"],
        "custody_manifest_sha256": custody_manifest["manifest_sha256"],
        "blocking_findings": blocking,
        "nonblocking_findings": nonblocking,
        "authority_granted": False,
        "authority_effect": "NONE",
        "promotion_performed": False,
        "candidate_modified": False,
        "canonical_state_modified": False,
        "control_plane_effect": "VALIDATION_EVIDENCE_ONLY",
    }
