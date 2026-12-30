"""Estate occurrence walk: bounded, deterministic, resumable hashing sweep.

``cohort`` proves what a population looks like in a bounded sample; this module
walks declared roots *completely* in resumable slices. Each call examines at
most ``max_files`` enumerated files starting at ``offset`` in deterministic
(sorted) enumeration order, hashes them (skipping files above
``max_file_bytes``), and records the occurrences through the observer. The
receipt says whether the slice was cut short, and ``next_offset`` names the
offset that continues the same tree; a slice that ends with
``next_offset is None`` has covered its root.

Read-only on observed sources: files are opened for reading to hash them and
never written; the only writes go to the append-only archaeology ledger.
Re-walking is idempotent: the same path with the same bytes records no new
occurrence and no new occurrence event. A root that is absent reports
``exists=False``, ``complete=False`` and event ``walk.missing``; a slice that
expires before its first file reports ``next_offset == offset`` (no progress
was made) rather than claiming coverage.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable, Optional

from Core.archaeology.cohort import DEFAULT_EXCLUDES, iter_files, sha256_file
from Core.archaeology.ledger import Ledger
from Core.archaeology.observer import ArchaeologyObserver

WALKER = "archaeology.walk.v1"
WALK_OUTCOME = "walk"
OBSERVER_CHUNK = 500
DEFAULT_MAX_FILE_BYTES = 64 * 1024 * 1024

# Declared census source locations (same set the cohort probe uses by default).
# These are locations of the ONE root — its live tree, archives, mirrors and historical
# work — never separate roots. The single root identity is declared by
# Core/recomposition/one_root.py (engine_state/one_root.json).
DECLARED_ROOTS = (
    "C:/Users/iamhu/FabricaUltima",
    "C:/Users/iamhu/Documents/ChatGPT/Root Brain",
    "C:/Users/iamhu/Documents/CLAWMAS_2026",
    "C:/Users/iamhu/.openclaw",
    "R:/FabricaUltima",
    "F:/FabricaUltima",
    "R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL",
)


def _norm(path: str) -> str:
    return str(path).replace("\\", "/").rstrip("/")


def _check_roots(roots: list[str]) -> list[str]:
    norm = [_norm(r) for r in roots if str(r).strip()]
    for i, a in enumerate(norm):
        for b in norm[i + 1:]:
            al, bl = a.lower(), b.lower()
            if al == bl or al.startswith(bl + "/") or bl.startswith(al + "/"):
                raise ValueError(f"overlapping roots in one walk: {a!r} and {b!r}")
    return norm


def _walk_one(ledger: Ledger, root: str, *, offset: int, max_files: Optional[int],
              budget_seconds: Optional[float], max_file_bytes: int,
              max_depth: Optional[int], excludes: Iterable[str], actor: str,
              emit_events: bool, workers: int = 1, ts: Optional[float]) -> dict:
    root_norm = _norm(root)
    root_os = os.path.normpath(root)
    obs = ArchaeologyObserver(ledger, roots=[root_norm], actor=actor)
    started = time.monotonic()
    deadline = started + float(budget_seconds) if budget_seconds is not None else None
    exists = os.path.isdir(root_os)
    new = modified = duplicate = 0
    enumerated_seen = hashed = skipped_big = skipped_unreadable = 0
    skipped_entries = 0
    truncated_by_limit = truncated_by_deadline = False

    if exists:
        stream = iter_files([root_os], max_depth=max_depth, excludes=excludes, deadline=deadline)
        if workers > 1:
            # Latency-bound volumes (R:/FabricaUltima: ~40-100 ms per small-file
            # open) gain ~19x from bounded concurrent hashing. Notes are applied
            # in enumeration order, so the ledger rows are identical to workers=1.
            batch: list[tuple[str, os.stat_result]] = []
            batch_size = int(workers) * 4

            def _hash_one(item):
                try:
                    return sha256_file(item[0])
                except OSError:
                    return None

            with ThreadPoolExecutor(max_workers=int(workers)) as pool:
                def _drain() -> None:
                    nonlocal hashed, new, modified, duplicate, skipped_unreadable
                    if not batch:
                        return
                    digests = list(pool.map(_hash_one, batch))
                    for (bpath, bst), digest in zip(batch, digests):
                        if digest is None:
                            skipped_unreadable += 1
                            continue
                        obs.note(bpath, digest, size=bst.st_size,
                                 mtime_ns=bst.st_mtime_ns,
                                 outcome=WALK_OUTCOME, root=root_norm)
                        hashed += 1
                        if hashed % OBSERVER_CHUNK == 0:
                            res = obs.flush(ts=ts)
                            new += res["new"]
                            modified += res["modified"]
                            duplicate += res["duplicate"]
                    batch.clear()

                for index, (path, st) in enumerate(stream):
                    if index < offset:
                        skipped_entries += 1
                        if deadline is not None and time.monotonic() > deadline:
                            truncated_by_deadline = True
                            break
                        continue
                    if max_files is not None and enumerated_seen >= max_files:
                        truncated_by_limit = True
                        break
                    if deadline is not None and time.monotonic() > deadline:
                        truncated_by_deadline = True
                        break
                    enumerated_seen += 1
                    if int(st.st_size) > int(max_file_bytes):
                        skipped_big += 1
                        continue
                    batch.append((path, st))
                    if len(batch) >= batch_size:
                        _drain()
                _drain()
        else:
            for index, (path, st) in enumerate(stream):
                if index < offset:
                    skipped_entries += 1
                    if deadline is not None and time.monotonic() > deadline:
                        truncated_by_deadline = True
                        break
                    continue
                if max_files is not None and enumerated_seen >= max_files:
                    truncated_by_limit = True
                    break
                if deadline is not None and time.monotonic() > deadline:
                    truncated_by_deadline = True
                    break
                enumerated_seen += 1
                if int(st.st_size) > int(max_file_bytes):
                    skipped_big += 1
                    continue
                try:
                    digest = sha256_file(path)
                except OSError:
                    skipped_unreadable += 1
                    continue
                obs.note(path, digest, size=st.st_size, mtime_ns=st.st_mtime_ns,
                         outcome=WALK_OUTCOME, root=root_norm)
                hashed += 1
                if hashed % OBSERVER_CHUNK == 0:
                    res = obs.flush(ts=ts)
                    new += res["new"]
                    modified += res["modified"]
                    duplicate += res["duplicate"]
        if deadline is not None and not truncated_by_limit and time.monotonic() >= deadline:
            truncated_by_deadline = True

    res = obs.flush(ts=ts)
    new += res["new"]
    modified += res["modified"]
    duplicate += res["duplicate"]

    complete = bool(exists) and (not truncated_by_limit) and (not truncated_by_deadline)
    exhausted = (not truncated_by_limit) and (not truncated_by_deadline)
    receipt = {
        "root": root_norm,
        "exists": bool(exists),
        "offset": int(offset),
        "workers": int(workers),
        "skipped_entries": skipped_entries,
        "enumerated_seen": enumerated_seen,
        "hashed": hashed,
        "new": new,
        "modified": modified,
        "duplicate": duplicate,
        "skipped_big": skipped_big,
        "skipped_unreadable": skipped_unreadable,
        "truncated_by_limit": truncated_by_limit,
        "truncated_by_deadline": truncated_by_deadline,
        "complete": complete,
        "next_offset": None if (exhausted or not exists) else int(offset) + enumerated_seen,
        "elapsed_s": round(time.monotonic() - started, 3),
    }
    canonical = json.dumps(receipt, sort_keys=True, separators=(",", ":"))
    receipt["receipt_digest"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if emit_events and root_norm:
        kind = "walk.complete" if complete else "walk.slice"
        if not exists:
            kind = "walk.missing"
        ledger.add_event(kind, root_norm, ts=ts, actor=actor, detail=dict(receipt))
    return receipt


def walk(ledger: Ledger, roots: Iterable[str], *, offset: int = 0,
         max_files: Optional[int] = None, budget_seconds: Optional[float] = None,
         max_file_bytes: int = DEFAULT_MAX_FILE_BYTES, max_depth: Optional[int] = None,
         excludes: Iterable[str] = DEFAULT_EXCLUDES, actor: str = "archaeology",
         emit_events: bool = True, workers: int = 1,
         ts: Optional[float] = None) -> dict:
    """Walk each declared root within fixed bounds; return a receipt per root.

    ``offset`` is the number of enumerated files to skip in sorted order and
    ``max_files`` caps how many files this slice examines after the offset.
    To continue a truncated root, call again with ``offset=next_offset``.
    ``emit_events=False`` suppresses only the walk receipt events; occurrence
    events are always recorded by the observer.
    """
    if int(offset) < 0:
        raise ValueError("offset must be >= 0")
    if max_files is not None and int(max_files) < 0:
        raise ValueError("max_files must be >= 0")
    if budget_seconds is not None and float(budget_seconds) < 0:
        raise ValueError("budget_seconds must be >= 0")
    if int(workers) < 1:
        raise ValueError("workers must be >= 1")
    norm_roots = _check_roots(list(roots))
    receipts = [
        _walk_one(ledger, root, offset=int(offset),
                  max_files=None if max_files is None else int(max_files),
                  budget_seconds=budget_seconds, max_file_bytes=int(max_file_bytes),
                  max_depth=max_depth, excludes=excludes, actor=actor,
                  emit_events=emit_events, workers=int(workers), ts=ts)
        for root in norm_roots
    ]
    totals = {k: sum(r[k] for r in receipts) for k in
              ("enumerated_seen", "hashed", "new", "modified", "duplicate",
               "skipped_big", "skipped_unreadable")}
    totals["roots"] = len(receipts)
    totals["all_complete"] = all(r["complete"] for r in receipts)
    return {
        "walker": WALKER,
        "offset": int(offset),
        "max_files": None if max_files is None else int(max_files),
        "budget_seconds": None if budget_seconds is None else float(budget_seconds),
        "max_file_bytes": int(max_file_bytes),
        "roots": receipts,
        "totals": totals,
    }


def coverage(ledger: Ledger, root: str) -> dict:
    """Summarise walk receipts recorded for a root in the ledger (read-only)."""
    root_norm = _norm(root)
    complete = ledger.events(subject=root_norm, kind="walk.complete", limit=100000)
    slices = ledger.events(subject=root_norm, kind="walk.slice", limit=100000)
    missing = ledger.events(subject=root_norm, kind="walk.missing", limit=100000)
    rows = sorted(complete + slices + missing,
                  key=lambda r: (r.get("ts") or 0.0, r.get("id") or 0))
    latest_complete = None
    for r in rows:
        if r["kind"] == "walk.complete":
            latest_complete = r
    last = rows[-1] if rows else None
    return {
        "root": root_norm,
        "receipts": len(rows),
        "complete_receipts": len(complete),
        "slice_receipts": len(slices),
        "missing_receipts": len(missing),
        "ever_complete": latest_complete is not None,
        "latest_complete_ts": latest_complete.get("ts") if latest_complete else None,
        "latest_kind": last["kind"] if last else None,
        "latest_ts": last.get("ts") if last else None,
        "latest_next_offset": (last.get("detail") or {}).get("next_offset") if last else None,
    }
