"""Watcher-independent move reconciliation for God Mode's estate graph.

God Mode's ``EstateEventHandler`` only sees filesystem events while its daemon
is running, and the event buffer can overflow.  This module makes the graph
self-healing: on each pass it checks every indexed component (rows in
``components`` that carry a sha256) against what is actually on disk, and when a
path has vanished it looks for the same content (size, then sha256) anywhere
under the configured roots.  A content match becomes the same ``moved`` edge the
custodian bridge writes: ``change_log.path`` = new location,
``change_log.old_path`` = old location, plus a destination ``components`` row
and a ``superseded_by`` link on the old row.  A component that vanished without
any content match is logged as ``missing`` so nothing disappears silently.

Only additive writes; no deletes, no schema changes.  Scanning is bounded by the
roots given (default: the God Mode roots plus the estate archive/cache trees)
and skips VCS/build/virtualenv directories and junctions/reparse points so a
junction and its target are never double-counted.

CLI:  python -m Core.archaeology move-reconcile [--root DIR ...] [--dry-run]
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat as _stat
import time
from datetime import datetime, timezone

from Core.archaeology.godmode_bridge import (
    CHANGE_LOG_DDL,
    COMPONENTS_DDL,
    INDEX_DDL,
    _drive,
    _norm,
    god_db_path,
)

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "env",
             ".pytest_cache", ".mypy_cache", ".tox", ".hg", ".svn"}
DEFAULT_ROOTS = [
    "C:/Users/iamhu/Documents",
    "F:/EstateArchive",
    "F:/GitHub_Estate",
    "F:/Caches",
    "C:/Users/iamhu/FabricaUltima",
    "R:/FabricaUltima",
    "F:/FabricaUltima",
]
REPARSE = getattr(_stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
MAX_HASH_PER_SIZE = 15


def _is_link(entry) -> bool:
    try:
        if entry.is_symlink():
            return True
        st = entry.stat(follow_symlinks=False)
        return bool(getattr(st, "st_file_attributes", 0) & REPARSE)
    except OSError:
        return True


def walk_files(roots, errors=None, progress=None):
    """Yield (path, size) for regular files under roots, skipping links."""
    seen_roots = []
    for root in roots:
        r = _norm(root)
        if not r or not os.path.isdir(r):
            continue
        if any(r == s or r.startswith(s + "/") for s in seen_roots):
            continue
        seen_roots.append(r)
        _t0 = time.monotonic()
        _n = 0
        stack = [r]
        while stack:
            cur = stack.pop()
            try:
                it = os.scandir(cur)
            except OSError as exc:
                if errors is not None:
                    errors.append(f"{cur}: {exc}")
                continue
            with it:
                for e in it:
                    try:
                        if _is_link(e):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if e.name in SKIP_DIRS:
                                continue
                            stack.append(_norm(e.path))
                        elif e.is_file(follow_symlinks=False):
                            _n += 1
                            yield _norm(e.path), int(e.stat(follow_symlinks=False).st_size)
                    except OSError as exc:
                        if errors is not None:
                            errors.append(f"{e.path}: {exc}")
        if progress is not None:
            progress({"root": r, "files": _n, "seconds": round(time.monotonic() - _t0, 1)})


def _sha256(path: str) -> str | None:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def reconcile_moves(roots=None, db_path=None, dry_run: bool = False,
                    record_missing: bool = True, timeout: float = 30.0,
                    progress=None) -> dict:
    """Detect moves by content between indexed components and disk. Never raises
    on individual file errors; returns a summary."""
    roots = [_norm(r) for r in (roots if roots is not None else DEFAULT_ROOTS)]
    db = str(db_path or god_db_path())
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    generation = f"reconcile:{now}"
    summary = {"generation": generation, "roots": roots, "db": _norm(db),
               "vanished": 0, "moved": 0, "missing": 0, "new_files": 0,
               "scanned_files": 0, "hashed": 0, "candidates_capped": 0,
               "errors": [], "dry_run": bool(dry_run),
               "moves": [], "db_exists": os.path.exists(db)}
    if not summary["db_exists"]:
        summary["errors"].append(f"god_mode db missing: {db}")
        return summary

    conn = sqlite3.connect(db, timeout=timeout)
    try:
        rows = conn.execute(
            "SELECT id, path, sha256, size, superseded_by FROM components "
            "WHERE sha256 IS NOT NULL AND sha256 != '' AND path IS NOT NULL "
            "AND (status IS NULL OR status = 'active') "
            "AND (change_type IS NULL OR change_type NOT IN ('deleted', 'retired'))"
        ).fetchall()
        indexed = {}
        by_path = {}
        for cid, path, sha, size, sup in rows:
            p = _norm(path)
            try:
                chain = json.loads(sup or "[]")
            except Exception:
                chain = []
            indexed[cid] = {"id": cid, "path": p, "sha256": sha,
                            "size": int(size or 0), "chain": chain}
            by_path[p] = cid

        # Phase A: which indexed paths no longer exist?  An old row that already
        # points at a live successor was reconciled on an earlier pass.
        def _has_live_successor(c: dict) -> bool:
            for cid in c["chain"]:
                tgt = indexed.get(cid)
                if tgt and os.path.exists(tgt["path"]):
                    return True
            return False

        vanished = [c for c in indexed.values()
                    if not os.path.exists(c["path"]) and not _has_live_successor(c)]
        summary["vanished"] = len(vanished)
        if not vanished:
            return summary

        # Phase B: walk roots, hash only same-size candidates, match by sha256.
        want_sizes = {c["size"] for c in vanished if c["size"] >= 0}
        cands_by_size: dict[int, list[str]] = {}
        for path, size in walk_files(roots, summary["errors"], progress):
            summary["scanned_files"] += 1
            if path in by_path:
                continue
            if size in want_sizes:
                cands_by_size.setdefault(size, []).append(path)
            else:
                summary["new_files"] += 1

        # skip candidates already recorded as the successor of an indexed row
        claimed = set()
        for c in indexed.values():
            for cid in c["chain"]:
                tgt = indexed.get(cid)
                if tgt:
                    claimed.add(tgt["path"])
        # Also don't re-claim a file that is itself an indexed row.
        # Hash candidates at most once.  For each size bucket, try same-basename
        # candidates first and cap the total hashed per bucket so a common size
        # (thousands of tiny files) cannot make a pass unbounded.
        by_shasize: dict[tuple[int, str], str] = {}
        matches = {}
        wanted_names: dict[int, set[str]] = {}
        for c in vanished:
            wanted_names.setdefault(c["size"], set()).add(os.path.basename(c["path"]).lower())
        for size, cands in cands_by_size.items():
            names = wanted_names.get(size, set())
            pri = [x for x in cands if os.path.basename(x).lower() in names]
            rest = [x for x in cands if os.path.basename(x).lower() not in names]
            budget = MAX_HASH_PER_SIZE
            for cand in pri + rest:
                if cand in claimed:
                    continue
                if budget <= 0:
                    summary["candidates_capped"] += 1
                    break
                budget -= 1
                summary["hashed"] += 1
                h = _sha256(cand)
                if h and (size, h) not in by_shasize:
                    by_shasize[(size, h)] = cand
        for c in vanished:
            cand = by_shasize.get((c["size"], c["sha256"]))
            if cand and cand not in claimed:
                matches[c["id"]] = cand
                claimed.add(cand)
            elif c["size"] == 0:
                for alt in cands_by_size.get(0, []):
                    if alt not in claimed and os.path.basename(alt).lower() == os.path.basename(c["path"]).lower():
                        matches[c["id"]] = alt
                        claimed.add(alt)
                        break

        missing = [c for c in vanished if c["id"] not in matches]
        summary["missing"] = len(missing)
        summary["moved"] = len(matches)
        summary["moves"] = [{"id": c["id"], "from": c["path"], "to": matches[c["id"]]}
                            for c in vanished if c["id"] in matches]
        if dry_run:
            summary["missing_examples"] = [c["path"] for c in missing[:20]]
            return summary

        conn.execute(COMPONENTS_DDL)
        conn.execute(CHANGE_LOG_DDL)
        for ddl in INDEX_DDL:
            conn.execute(ddl)
        with conn:
            for c in vanished:
                new = matches.get(c["id"])
                if not new:
                    if not record_missing:
                        continue
                    have = conn.execute(
                        "SELECT 1 FROM change_log WHERE change_type='missing' AND "
                        "component_id=? AND path=? LIMIT 1", (c["id"], c["path"])).fetchone()
                    if not have:
                        conn.execute(
                            "INSERT INTO change_log (timestamp, change_type, component_id, "
                            "path, old_path, details) VALUES (?,?,?,?,?,?)",
                            (now, "missing", c["id"], c["path"], None,
                             json.dumps({"sha256": c["sha256"], "size": c["size"],
                                         "by": "reconcile", "generation": generation})))
                        conn.execute(
                            "UPDATE components SET status='missing', last_change=? WHERE id=?",
                            (now, c["id"]))
                    continue
                drive = _drive(new)
                comp_id = f"{drive}_{hashlib.md5(new.encode('utf-8')).hexdigest()[:12]}"
                have = conn.execute(
                    "SELECT 1 FROM change_log WHERE change_type='moved' AND component_id=? "
                    "AND path=? AND old_path=? LIMIT 1",
                    (comp_id, new, c["path"])).fetchone()
                if have:
                    continue
                meta = {"root": os.path.dirname(new).replace("\\", "/"),
                        "old_path": c["path"], "moved_by": "reconcile",
                        "generation": generation, "sha256": c["sha256"]}
                conn.execute(
                    "INSERT OR REPLACE INTO components (id, path, name, category, "
                    "subcategory, file_type, size, sha256, metadata, status, "
                    "drive, scan_time, last_change, change_type, capabilities_extracted, "
                    "capabilities_new) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (comp_id, new, os.path.basename(new), "moved", "reconcile",
                     os.path.splitext(new)[1].lower(), c["size"], c["sha256"],
                     json.dumps(meta), "active", drive, now, now, "moved", 0, 0))
                conn.execute(
                    "INSERT INTO change_log (timestamp, change_type, component_id, "
                    "path, old_path, details) VALUES (?,?,?,?,?,?)",
                    (now, "moved", comp_id, new, c["path"],
                     json.dumps({"sha256": c["sha256"], "size": c["size"],
                                 "by": "reconcile", "generation": generation,
                                 "old_component_id": c["id"]})))
                chain = list(c["chain"])
                if comp_id not in chain:
                    chain.append(comp_id)
                    conn.execute(
                        "UPDATE components SET superseded_by=?, change_type='moved', "
                        "last_change=? WHERE id=?", (json.dumps(chain), now, c["id"]))
    finally:
        conn.close()
    return summary
