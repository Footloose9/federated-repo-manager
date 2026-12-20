"""Root-owned, read-only work discovery for the local convergence line.

This module deliberately consumes explicit Root-owned source files only.  It
does not import Project Brain, contact OpenClaw, create a scheduler, acquire a
lease, or claim protected authorization.  Discovery, engineering eligibility,
dispatch authorization, and protected effect admission remain separate.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


_PROTECTED_WORDS = re.compile(
    r"\b(sign|signing|publish|publication|wallet|trading|credential|customer|protected|issuer|witness|admission|financial)\b",
    re.IGNORECASE,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _source_ref(path: Path, source_kind: str, occurrence: int, expected_sha256: str | None) -> dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "source_kind": source_kind,
        "sha256": _sha256(path),
        "bytes": stat.st_size,
        "last_write_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        "occurrence": occurrence,
        "expected_sha256": expected_sha256,
    }


def default_root_source_specs(root_dir: str | Path) -> list[dict[str, Any]]:
    """Return the existing Root-owned sources used by the bounded proof."""

    root_dir = Path(root_dir).resolve()
    return [
        {"path": root_dir / "docs" / "ROOT_BRAIN_MILESTONE_MAP_R002.md", "source_kind": "ROOT_MILESTONE_MAP"},
        {"path": root_dir / "docs" / "ROOT_BRAIN_PROCESS_IMPROVEMENT_REGISTER_R001.md", "source_kind": "ROOT_PROCESS_REGISTER"},
        {"path": root_dir / "work" / "ROOT_MILESTONE_CHECKPOINT_R004.json", "source_kind": "ROOT_MILESTONE_CHECKPOINT"},
        {"path": root_dir / "work" / "ROOT_SOVEREIGN_MESH_COCKPIT_STATE_PACKET_R011.json", "source_kind": "ROOT_COCKPIT_PACKET"},
    ]


def _generation(value: Any) -> int | None:
    if isinstance(value, dict):
        for key in ("generation", "root_generation"):
            if isinstance(value.get(key), int):
                return value[key]
        for key in ("root_observation", "root_observation_gate", "root_status"):
            found = _generation(value.get(key))
            if found is not None:
                return found
    return None


def _split_markdown_row(line: str) -> list[str]:
    return [part.strip() for part in line.strip().strip("|").split("|")]


def _candidate(
    *,
    title: str,
    action: str,
    goal: str,
    problem: str,
    dependencies: str,
    acceptance: str,
    authority_gate: str,
    rollback: str,
    source_kind: str,
    provenance: dict[str, Any],
) -> dict[str, Any] | None:
    title = str(title).strip()
    action = str(action).strip()
    if not title or not action:
        return None
    semantic = "|".join(
        _normalize(value)
        for value in (title, action, goal, problem, dependencies, acceptance, authority_gate, rollback)
    )
    work_key = hashlib.sha256(semantic.encode("utf-8")).hexdigest().upper()
    protected = bool(_PROTECTED_WORDS.search(" ".join((action, authority_gate, acceptance))))
    return {
        "candidate_id": f"ROOT-WORK-{work_key[:20]}",
        "work_key": work_key,
        "title": title,
        "action": action,
        "goal": goal,
        "problem": problem,
        "dependencies": dependencies,
        "acceptance": acceptance,
        "authority_gate": authority_gate,
        "rollback": rollback,
        "source_kind": source_kind,
        "provenance": [provenance],
        "classification": "DISCOVERED",
        "eligibility": {
            "discoverable": True,
            "bounded_engineering_eligible": not protected,
            "protected_effect_eligible": False,
            "dispatch_authorized": False,
            "dispatch_refusal": "ROOT_NATIVE_AUTHORITY_NOT_ESTABLISHED",
        },
    }


def _markdown_candidates(text: str, source_kind: str, provenance: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not re.match(r"^\|\s*(R\d+[a-z]?|PI-\d+)\s*\|", line):
            continue
        fields = _split_markdown_row(line)
        if len(fields) < 7:
            continue
        identifier, scope, prerequisites, action, acceptance, gate, rollback = fields[:7]
        item = _candidate(
            title=f"{identifier}: {scope}",
            action=action,
            goal=scope,
            problem="",
            dependencies=prerequisites,
            acceptance=acceptance,
            authority_gate=gate,
            rollback=rollback,
            source_kind=source_kind,
            provenance={**provenance, "record_id": identifier},
        )
        if item:
            candidates.append(item)
    return candidates


def _json_candidates(value: dict[str, Any], source_kind: str, provenance: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    ledger = value.get("pending_work_ledger")
    if isinstance(ledger, dict):
        action = ledger.get("next_eligible_task") or ledger.get("next_eligible_work")
        item = _candidate(
            title=f"{source_kind}: next eligible work",
            action=action or "",
            goal=str(value.get("milestone") or value.get("bounded_task") or "Root-owned source-bound work"),
            problem=str(value.get("challenge_close", {}).get("capability_gap", "")),
            dependencies=str(value.get("blocked_task") or ""),
            acceptance=str(value.get("acceptance") or value.get("next_resume") or ""),
            authority_gate=str(value.get("authority_gate") or value.get("authority_boundary") or ""),
            rollback=str(value.get("rollback") or ""),
            source_kind=source_kind,
            provenance={**provenance, "record_id": "pending_work_ledger"},
        )
        if item:
            candidates.append(item)
    if isinstance(value.get("milestone"), str):
        challenge = value.get("challenge_close") if isinstance(value.get("challenge_close"), dict) else {}
        item = _candidate(
            title=f"Milestone: {value['milestone']}",
            action=str(challenge.get("capability_gap") or "Reconcile the source-bound milestone and its next safe action."),
            goal=str(value["milestone"]),
            problem=str(challenge.get("falsification") or ""),
            dependencies=str(challenge.get("unknowns") or ""),
            acceptance=str(value.get("acceptance") or ""),
            authority_gate=str(value.get("authority_gate") or ""),
            rollback=str(value.get("rollback") or ""),
            source_kind=source_kind,
            provenance={**provenance, "record_id": "milestone"},
        )
        if item:
            candidates.append(item)
    return candidates


def _declared_hash_mismatches(path: Path, value: dict[str, Any]) -> list[dict[str, Any]]:
    declared = value.get("sha256")
    if not isinstance(declared, dict):
        return []
    root_dir = path.parent.parent if path.parent.name.lower() == "work" else path.parent
    mismatches: list[dict[str, Any]] = []
    for relative_path, expected in sorted(declared.items()):
        if not isinstance(expected, str):
            continue
        referenced = Path(relative_path)
        full = referenced.resolve() if referenced.is_absolute() else (root_dir / referenced).resolve()
        actual = _sha256(full) if full.is_file() else "MISSING"
        expected_upper = expected.upper()
        if actual != expected_upper:
            mismatches.append(
                {
                    "declared_path": str(relative_path),
                    "expected_sha256": expected_upper,
                    "actual_sha256": actual,
                    "reason": "DECLARED_SOURCE_MISSING" if actual == "MISSING" else "DECLARED_SOURCE_HASH_MISMATCH",
                }
            )
    return mismatches


def discover_root_work(
    source_specs: Iterable[dict[str, Any] | str | Path],
    *,
    max_age_seconds: float | None = None,
) -> dict[str, Any]:
    """Discover deterministic Root work candidates from explicit source files.

    Missing files, hash mismatches, stale generations, and malformed inputs are
    rejected into the receipt.  No rejected source contributes a candidate.
    """

    accepted_sources: list[dict[str, Any]] = []
    rejected_sources: list[dict[str, Any]] = []
    grouped: dict[str, dict[str, Any]] = {}
    occurrences: dict[str, int] = {}

    for raw in source_specs:
        spec = {"path": raw} if isinstance(raw, (str, Path)) else dict(raw)
        path = Path(spec["path"]).resolve()
        source_kind = str(spec.get("source_kind") or "ROOT_SOURCE")
        key = str(path)
        occurrence = occurrences.get(key, 0) + 1
        occurrences[key] = occurrence
        if not path.is_file():
            rejected_sources.append({"path": str(path), "source_kind": source_kind, "reason": "SOURCE_MISSING"})
            continue

        try:
            source_hash = _sha256(path)
            expected_hash = spec.get("expected_sha256")
            if expected_hash and source_hash != str(expected_hash).upper():
                rejected_sources.append({"path": str(path), "source_kind": source_kind, "reason": "SOURCE_HASH_MISMATCH", "actual_sha256": source_hash, "expected_sha256": str(expected_hash).upper()})
                continue
            age = datetime.now(timezone.utc).timestamp() - path.stat().st_mtime
            if max_age_seconds is not None and age > max_age_seconds:
                rejected_sources.append({"path": str(path), "source_kind": source_kind, "reason": "SOURCE_STALE", "age_seconds": round(age, 3), "max_age_seconds": max_age_seconds})
                continue

            ref = _source_ref(path, source_kind, occurrence, expected_hash)
            if path.suffix.lower() == ".json":
                value = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(value, dict):
                    raise ValueError("JSON_ROOT_NOT_OBJECT")
                actual_generation = _generation(value)
                expected_generation = spec.get("expected_generation")
                if expected_generation is not None and actual_generation != expected_generation:
                    rejected_sources.append({"path": str(path), "source_kind": source_kind, "reason": "STALE_GENERATION", "actual_generation": actual_generation, "expected_generation": expected_generation})
                    continue
                declared_mismatches = _declared_hash_mismatches(path, value)
                if declared_mismatches:
                    rejected_sources.append({"path": str(path), "source_kind": source_kind, "reason": "STALE_DECLARED_SOURCES", "mismatches": declared_mismatches})
                    continue
                candidates = _json_candidates(value, source_kind, ref)
            else:
                candidates = _markdown_candidates(path.read_text(encoding="utf-8"), source_kind, ref)
            accepted_sources.append({**ref, "generation": _generation(value) if path.suffix.lower() == ".json" else None, "candidate_count": len(candidates)})
            for item in candidates:
                existing = grouped.get(item["work_key"])
                if existing:
                    existing["provenance"].extend(item["provenance"])
                else:
                    grouped[item["work_key"]] = item
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            rejected_sources.append({"path": str(path), "source_kind": source_kind, "reason": "SOURCE_UNREADABLE", "detail": type(exc).__name__})

    candidates = sorted(grouped.values(), key=lambda item: item["candidate_id"])
    for item in candidates:
        item["provenance"] = sorted(item["provenance"], key=lambda ref: (ref["path"], ref["occurrence"], ref.get("record_id", "")))
        item["provenance_count"] = len(item["provenance"])
    status = "PASS" if accepted_sources and not rejected_sources and candidates else "PARTIAL" if accepted_sources and candidates else "BLOCKED"
    return {
        "schema": "BG_ROOT_OWNED_WORK_DISCOVERY_R001",
        "status": status,
        "source_count": len(accepted_sources),
        "rejected_source_count": len(rejected_sources),
        "accepted_sources": accepted_sources,
        "rejected_sources": rejected_sources,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "authority_boundary": {
            "root_currentness": "NOT_ESTABLISHED",
            "protected_effects_authorized": False,
            "dispatch_authorized": False,
            "project_brain_runtime_invoked": False,
            "openclaw_invoked": False,
            "scheduler_created": False,
        },
        "rollback": "Remove only this derived discovery receipt or harness; preserve all source files and predecessor checkpoints.",
    }
