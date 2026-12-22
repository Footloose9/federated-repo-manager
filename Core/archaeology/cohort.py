"""Cohorts: bounded, deterministic enumeration, hashing and population probes.

Read-only against every observed root. A cohort is declared by (root, window,
file count, exclusions) and yields a receipt so a negative result is bounded
and reproducible instead of implied.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import Iterable, Iterator, Optional

DEFAULT_EXCLUDES = frozenset({
    "__pycache__", ".git", "node_modules", ".venv", "venv", ".pytest_cache",
    ".mypy_cache", ".idea", ".obsidian",
})


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def iter_files(roots: Iterable[str | Path], *, max_depth: Optional[int] = None,
               excludes: Iterable[str] = DEFAULT_EXCLUDES,
               deadline: Optional[float] = None) -> Iterator[tuple[str, os.stat_result]]:
    """Deterministic traversal: roots in order, directory entries sorted."""
    ex = set(excludes)
    for root in roots:
        root = str(root)
        if not os.path.isdir(root):
            continue
        root_depth = root.rstrip("/\\").count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            if deadline is not None and time.monotonic() > deadline:
                return
            depth = dirpath.count(os.sep) - root_depth
            dirnames[:] = sorted(d for d in dirnames if d not in ex)
            if max_depth is not None and depth >= max_depth:
                dirnames[:] = []
            if not filenames:
                continue
            # Reuse the directory-scan metadata the OS already returned: on wide
            # directories a per-file stat() costs orders of magnitude more than
            # the cached DirEntry fields (R:/FabricaUltima: 69s -> 1.7s / 1500).
            try:
                with os.scandir(dirpath) as it:
                    entries = {e.name: e for e in it}
            except OSError:
                entries = {}
            for name in sorted(filenames):
                e = entries.get(name)
                if e is None:
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                if not e.is_file():
                    continue
                yield os.path.join(dirpath, name), st


def scan_map(root: str, *, limit: Optional[int] = None, deadline: Optional[float] = None) -> dict:
    """Map path -> {sha256, size, mtime_ns} for a bounded deterministic slice."""
    out: dict[str, dict] = {}
    for i, (p, st) in enumerate(iter_files([root], deadline=deadline)):
        if limit is not None and i >= limit:
            break
        try:
            h = sha256_file(p)
        except OSError:
            continue
        out[p.replace("\\", "/")] = {"sha256": h, "size": st.st_size,
                                     "mtime_ns": st.st_mtime_ns}
    return out


def probe_population(root: str, *, sample: int = 300, enumerate_budget_s: float = 20.0,
                     max_file_bytes: int = 20_000_000) -> dict:
    """Deterministic stride sample of a root: what fraction of files are copies?

    Enumerates up to a time budget, then hashes every k-th file so the sample
    is reproducible for the same tree.
    """
    t0 = time.monotonic()
    paths: list[tuple[str, int]] = []
    truncated = False
    deadline = t0 + enumerate_budget_s
    for p, st in iter_files([root], deadline=deadline):
        if st.st_size <= max_file_bytes:
            paths.append((p, st.st_size))
        if time.monotonic() >= deadline:
            break
    if time.monotonic() >= deadline:
        truncated = True
    total = len(paths)
    if total == 0:
        return {"root": root, "exists": os.path.isdir(root), "enumerated": 0,
                "truncated": truncated, "sampled": 0}
    stride = max(1, total // sample)
    picked = paths[::stride][:sample]
    by_hash: dict[str, list[str]] = {}
    for p, _ in picked:
        try:
            h = sha256_file(p)
        except OSError:
            continue
        by_hash.setdefault(h, []).append(p.replace("\\", "/"))
    dup_groups = {h: ps for h, ps in by_hash.items() if len(ps) > 1}
    dup_files = sum(len(ps) for ps in dup_groups.values())
    return {
        "root": root, "exists": True, "enumerated": total, "truncated": truncated,
        "sampled": sum(len(ps) for ps in by_hash.values()), "stride": stride,
        "distinct_hashes": len(by_hash), "duplicate_groups": len(dup_groups),
        "duplicate_files": dup_files,
        "duplicate_file_ratio": round(dup_files / max(1, len(by_hash)), 4) if len(by_hash) else 0.0,
        "largest_groups": [ps[:4] for ps in sorted(dup_groups.values(), key=len, reverse=True)[:3]],
        "elapsed_s": round(time.monotonic() - t0, 2),
    }


def hash_index_map(index: dict[str, str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path, h in index.items():
        out.setdefault(h, []).append(path)
    return out


def compare_maps(earlier: dict[str, str], later: dict[str, str]) -> dict:
    """Diff two path->sha maps. ``lost`` = hash seen earlier and absent later."""
    eh = set(earlier.values())
    lh = set(later.values())
    lost_hashes = sorted(eh - lh)
    gained_hashes = sorted(lh - eh)
    lost_paths = sorted(p for p, h in earlier.items() if h in set(lost_hashes))
    return {
        "earlier_paths": len(earlier), "later_paths": len(later),
        "earlier_hashes": len(eh), "later_hashes": len(lh),
        "lost_hashes": lost_hashes, "lost_paths": lost_paths,
        "gained_hashes": gained_hashes,
        "common_hashes": len(eh & lh),
    }
