"""Shared model for the composite brains inside the one root brain.

A composite brain is a lineage inside Fabrica Ultima (the one root); it is not a second
root. Its custody stays where the estate already keeps it (C:, F:, R:). This package
holds the in-tree declaration of each brain and the small authoritative artifact set
materialised into the one tree — copied verbatim, never moved or deleted — so the
runtime can read the lineage directly.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_ID = "FABRICA_ULTIMA_M001"


def norm(p) -> str:
    return os.fspath(p).replace("\\", "/")


@dataclass(frozen=True)
class ArtifactSet:
    """Authoritative artifacts to materialise verbatim from one custody path.

    ``source`` is a custody directory or single file; ``dest`` is the directory under
    ``Brains/artifacts/<brain id>/`` (``"."`` for the brain root). The set is enumerated
    deterministically in sorted relative-path order so the materialised list is
    reproducible. Files above ``max_file_bytes`` are recorded as skipped, not copied.
    """

    source: str
    dest: str
    files: tuple[str, ...] | None = None
    max_file_bytes: int = 2_000_000


@dataclass(frozen=True)
class BrainSpec:
    """One composite brain: identity, custody locations, materialised artifact sets."""

    id: str
    name: str
    role: str
    locations: tuple[str, ...]      # custody locations; existence is observed, never walked
    repo_evidence: tuple[str, ...]  # in-tree evidence that this lineage is this brain
    artifact_sets: tuple[ArtifactSet, ...] = ()

    @property
    def module_rel(self) -> str:
        return f"Brains/{self.id}.py"

    @property
    def artifacts_rel(self) -> str:
        return f"Brains/artifacts/{self.id}"

    @property
    def catalog_rel(self) -> str:
        return f"Brains/catalogs/{self.id}.json"


def _dest_rel(aset: ArtifactSet, rel: str) -> str:
    rel = rel.replace("\\", "/")
    if rel.startswith("./"):
        rel = rel[2:]
    if aset.dest in ("", ".", "./"):
        return rel
    return f"{aset.dest.rstrip('/')}/{rel}"


def enumerate_set(aset: ArtifactSet) -> tuple[list[dict], list[dict]]:
    """List one artifact set: (items [{source, rel, bytes}], skipped [{source, reason}])."""
    src = Path(aset.source)
    items: list[dict] = []
    skipped: list[dict] = []
    if not src.exists():
        return items, [{"source": norm(src), "reason": "source_missing"}]
    if src.is_file():
        pairs = [(src, src.name)]
    elif aset.files is not None:
        pairs = [(src / rel, rel) for rel in aset.files]
    else:
        pairs = []
        for p in sorted(src.rglob("*")):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(src).parts
            if any(part in ("__pycache__", ".git") for part in rel_parts):
                continue
            pairs.append((p, "/".join(rel_parts)))
    for path, rel in pairs:
        if not path.is_file():
            skipped.append({"source": norm(path), "reason": "missing"})
            continue
        size = path.stat().st_size
        if size > aset.max_file_bytes:
            skipped.append({"source": norm(path), "reason": "too_large", "bytes": size})
            continue
        items.append({"source": norm(path), "rel": _dest_rel(aset, rel), "bytes": size})
    return items, skipped
