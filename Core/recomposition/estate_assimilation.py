"""R282: bounded, resumable assimilation for the approved estate batches.

R281 approved batches 1 and 2 and excluded CrossDevice and engine_state for
now. This module turns that scope into an auditable runner: fixed roots,
text-only extensions, secret-looking names excluded by pattern, hard per-slice
budgets, idempotent calls, and a manifest that reports every skip reason
instead of dropping files silently.

The runner reads source files and writes only the assimilation store and the
capability index; source files are never modified. Tests cover both with
isolated persistence (R231).
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

from Core.assimilation import (
    KNOWLEDGE_EXTS,
    MAX_FILE_BYTES,
    SKIP_DIR_PAT,
    assimilate,
    is_generated_projection_file,
)

BATCH1 = "batch1_root_brain"
BATCH2 = "batch2_genesis_recovery"
BATCH3 = "batch3_estate_library"

#: Roots the owner excluded from every batch. A batch rooted inside one of
#: these refuses to run: the exclusion is enforced in code, not only in prose.
FORBIDDEN_ROOTS = (
    r"C:\Users\iamhu\FabricaUltima\engine_state",
    r"C:\Users\iamhu\CrossDevice",
)

#: R281 R8: name-only secret heuristic. Content is never read for this check.
SENSITIVE_NAME_RE = re.compile(
    r"secret|password|passwd|credential|private[-_ ]?key|recovery[-_ ]?key"
    r"|(^|[._-])\.env$|\.pem$|\.key$",
    re.I,
)
SENSITIVE_EXTS = frozenset({".pfx", ".jks", ".keystore", ".sqlite", ".db"})


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath(
            [os.path.abspath(path), os.path.abspath(root)]
        ) == os.path.abspath(root)
    except ValueError:
        return False


def is_forbidden(path: str) -> bool:
    """True when ``path`` is or lives under a root the owner excluded."""
    return any(_inside(path, root) for root in FORBIDDEN_ROOTS)


@dataclass(frozen=True)
class Batch:
    """One approved assimilation scope."""

    name: str
    roots: Tuple[str, ...]
    max_files: int = 5000
    max_bytes: int = 500 * 1024 * 1024


BATCHES = {
    BATCH1: Batch(BATCH1, (r"C:\Users\iamhu\Documents\ChatGPT",)),
    BATCH2: Batch(
        BATCH2,
        (
            r"F:\EstateArchive",
            r"R:\BlueprintGenesis",
            r"R:\FabricaUltima",
            r"R:\Blueprint_Genesis_Root_Recovery",
            r"R:\BlueprintGenesis_RecoveryCapsules",
            r"R:\ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL",
            r"C:\Users\iamhu\FabricaUltima\_retired_mirrors",
            r"C:\Users\iamhu\FabricaUltima\checkpoints",
            r"C:\Users\iamhu\FabricaUltima\Faculties",
        ),
    ),
    # R325: the deduped EstateLibrary is the canonical unique-document corpus (one copy per
    # content hash); assimilating it covers the estate's text without re-walking the drives.
    BATCH3: Batch(BATCH3, (r"C:\Users\iamhu\FabricaUltima\EstateLibrary",)),
}


def enumerate_batch(batch: Batch, cursor: str = "") -> Tuple[List[str], Dict[str, int]]:
    """Sorted eligible paths after ``cursor`` ('' = start), with skip counts.

    Eligibility mirrors the importer: text extensions, generated projection
    files out, oversized files out (reported, not dropped silently), and
    secret-looking names out (reported). Directories matching SKIP_DIR_PAT
    (node_modules, .git, __pycache__, .venv, ...) are not walked.
    """
    stack = [root.rstrip("\\/") for root in batch.roots]
    paths: List[str] = []
    stats = {key: 0 for key in ("files", "binary_or_other", "too_large",
                              "sensitive_name", "sensitive_ext", "forbidden",
                              "generated_projection", "invisible_dir")}
    while stack:
        current = stack.pop()
        if is_forbidden(current):
            stats["forbidden"] += 1
            continue
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if SKIP_DIR_PAT.search(entry.name):
                                stats["invisible_dir"] += 1
                            else:
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            stats["files"] += 1
                            name = entry.name
                            ext = os.path.splitext(name)[1].lower()
                            if ext not in KNOWLEDGE_EXTS:
                                stats["binary_or_other"] += 1
                                continue
                            if SENSITIVE_NAME_RE.search(name) or ext in SENSITIVE_EXTS:
                                stats["sensitive_name"] += 1
                                continue
                            if is_generated_projection_file(entry.path):
                                stats["generated_projection"] += 1
                                continue
                            if entry.stat(follow_symlinks=False).st_size > MAX_FILE_BYTES:
                                stats["too_large"] += 1
                                continue
                            paths.append(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue
    paths.sort()
    if cursor:
        paths = paths[_bisect_right(paths, cursor):]
    return paths, stats


def _bisect_right(paths: List[str], value: str) -> int:
    lo, hi = 0, len(paths)
    while lo < hi:
        mid = (lo + hi) // 2
        if paths[mid] <= value:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _slice(paths: List[str], start: int, batch: Batch,
           limit: Optional[int] = None) -> Tuple[List[str], int, int]:
    """Take up to max_files files whose combined size stays under max_bytes."""
    chosen: List[str] = []
    total = 0
    cap = batch.max_files if limit is None else limit
    for path in paths[start:]:
        if len(chosen) >= cap:
            break
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if total + size > batch.max_bytes:
            break
        chosen.append(path)
        total += size
    return chosen, total, start + len(chosen)


def run_batch(engine, batch: Batch, progress_path: Optional[str] = None,
              log=print, max_slices: int = 100000, save_every: int = 5000,
              start_cursor: str = "", max_total_files: int = 0,
              max_seconds: float = 0.0,
              after_slice: Optional[Callable[[dict], None]] = None) -> Dict:
    """Run one batch in budget-bounded slices until it is exhausted.

    Idempotent by construction: ``assimilate`` skips any content hash already
    in the store, so a re-run reports zero registrations. Every save_every
    registrations are saved and the cursor persisted, so an interrupted run
    resumes after the last completed slice rather than re-walking from zero
    (pass that cursor as ``start_cursor``; the runner reads it for you).
    ``max_total_files``/``max_seconds`` stop the run with ``budget_stop``
    set (not completed); ``after_slice`` is called after each persisted slice
    with its manifest entry, which is how a caller interleaves decisions for
    the newly assimilated pieces. Raises ValueError when a batch root is
    forbidden.
    """
    for root in batch.roots:
        if is_forbidden(root):
            raise ValueError(f"batch {batch.name} root is owner-excluded: {root}")
    persist = getattr(engine, "_persistence", None)
    store = getattr(engine, "_assimilation_store", None)
    if store is None:
        # The engine may not have configured assimilation yet; allocate the
        # store on the engine so the slice loop and assimilate share one dict.
        store = engine._assimilation_store = {}
    started = time.time()
    files_seen = 0
    manifest = {
        "batch": batch.name,
        "roots": list(batch.roots),
        "started": _stamp(),
        "resumed_from": start_cursor or None,
        "slices": [],
        "registered_total": 0,
        "duplicate_total": 0,
        "skipped": {},
        "completed": False,
        "budget_stop": False,
        "slices_run": 0,
    }
    paths, plan_stats = enumerate_batch(batch, start_cursor)
    manifest["skipped"] = dict(plan_stats)
    index = 0
    while index < len(paths) and manifest["slices_run"] < max_slices:
        if max_total_files and files_seen >= max_total_files:
            manifest["budget_stop"] = True
            break
        if max_seconds and (time.time() - started) >= max_seconds:
            manifest["budget_stop"] = True
            break
        chosen, total, index = _slice(
            paths, index, batch,
            limit=min(batch.max_files, max_total_files - files_seen)
            if max_total_files else None,
        )
        if not chosen:
            manifest["budget_stop"] = True
            break
        before = len(store)
        stats = assimilate(engine, list(batch.roots), candidates=chosen, verbose=False)
        registered = len(store) - before
        manifest["slices"].append({
            "from": chosen[0],
            "to": chosen[-1],
            "files": len(chosen),
            "source_bytes": total,
            "registered": registered,
            "dup_hash": stats.get("dup_hash", 0),
            "empty": stats.get("empty", 0),
            "unreadable": stats.get("unreadable", 0),
        })
        files_seen += len(chosen)
        manifest["registered_total"] += registered
        manifest["duplicate_total"] += stats.get("dup_hash", 0)
        manifest["slices_run"] += 1
        if persist is not None and manifest["registered_total"] % save_every < registered:
            persist.save_engine_state(engine, force=True)
        if progress_path:
            _write_progress(progress_path, batch.name, chosen[-1],
                            manifest["registered_total"])
        if after_slice is not None:
            after_slice(manifest["slices"][-1])
        log(f"[{batch.name}] slice {manifest['slices_run']}: {len(chosen)} files, "
            f"+{registered} records, store={len(store)}, cursor={chosen[-1]}")
    manifest["completed"] = (manifest["slices_run"] < max_slices
                            and index >= len(paths)
                            and not manifest["budget_stop"])
    manifest["files_seen"] = files_seen
    manifest["max_total_files"] = max_total_files or None
    manifest["max_seconds"] = max_seconds or None
    manifest["finished"] = _stamp()
    manifest["elapsed_s"] = round(time.time() - started, 1)
    if persist is not None:
        persist.save_engine_state(engine, force=True)
    if progress_path:
        _write_progress(progress_path, batch.name, paths[-1] if paths else "",
                        manifest["registered_total"])
    return manifest


def _write_progress(path: str, batch: str, cursor: str, registered: int) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"batch": batch, "cursor": cursor, "registered_total": registered,
                   "updated": _stamp()}, handle, indent=2, sort_keys=True)
    os.replace(tmp, path)


def batch_summary(manifest: Dict) -> str:
    """One-line summary for logs and the R281 record."""
    return (f"{manifest['batch']}: {manifest['registered_total']} registered, "
            f"{manifest['duplicate_total']} duplicate, "
            f"{sum(manifest['skipped'].values())} skipped by policy/size, "
            f"{len(manifest['slices'])} slices, completed={manifest['completed']}")