"""God Mode bridge: mirror a custodian move into god_mode_state.db.

God Mode watches the estate with a filesystem watcher, which only sees moves
made while its daemon is running and only ever records the destination
(``on_moved`` keeps ``old_path`` on one row, and the window before/after the
junction is invisible to it).  Custodian moves are made deliberately, often
offline, and are recorded per file in the archaeology ledger; this bridge puts
the same edge into the God Mode graph so that both graphs answer "where did
this go?" for every file in the move, across C:, F: and R: alike.

It writes only additively: one ``change_log`` row per file (change_type
``moved``, path=destination, old_path=source) and the destination
``components`` row (same id scheme as ``god_mode_continuous.EstateComponent``).
Re-running for the same generation is a no-op.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPONENTS_DDL = (
    "CREATE TABLE IF NOT EXISTS components (id TEXT PRIMARY KEY, path TEXT, "
    "name TEXT, category TEXT, subcategory TEXT, file_type TEXT, size INTEGER, "
    "sha256 TEXT, metadata TEXT, status TEXT, value_score REAL, "
    "assimilated_at TEXT, retired_at TEXT, supersedes TEXT, superseded_by TEXT, "
    "drive TEXT, scan_time TEXT, last_change TEXT, change_type TEXT, "
    "capabilities_extracted INTEGER DEFAULT 0, capabilities_new INTEGER DEFAULT 0)")
CHANGE_LOG_DDL = (
    "CREATE TABLE IF NOT EXISTS change_log (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "timestamp TEXT, change_type TEXT, component_id TEXT, path TEXT, old_path TEXT, "
    "details TEXT)")
INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_change_log_comp ON change_log(component_id)",
    "CREATE INDEX IF NOT EXISTS idx_change_log_time ON change_log(timestamp)")


def god_db_path() -> Path:
    """God Mode's state database (override with GOD_MODE_STATE_DB for tests)."""
    return Path(os.environ.get("GOD_MODE_STATE_DB") or (ROOT / "god_mode_state.db"))


def _norm(p: str) -> str:
    return str(p).replace("\\", "/").rstrip("/")


def _drive(path: str) -> str:
    head = _norm(path).split(":", 1)[0]
    return head + ":"


def _read_manifest(manifest_path: str) -> list[dict]:
    rows: list[dict] = []
    with open(manifest_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def record_move(*, rule_id: str, action: str, src: str, dst: str,
                quarantine_path: str, manifest_path: str, manifest_sha256: str,
                generation: str | None = None, db_path: str | None = None,
                timeout: float = 30.0) -> dict:
    """Add the move edge to God Mode's graph. Returns counts, never partial."""
    entries = _read_manifest(manifest_path)
    generation = generation or f"custodian:{rule_id}:{manifest_sha256}"
    src_n, dst_n = _norm(src), _norm(dst)
    now = datetime.now().isoformat()
    db = str(db_path or god_db_path())
    if not os.path.exists(db):
        return {"error": f"god_mode db missing: {db}", "moved": 0}
    comps = 0
    events = 0
    skipped = 0
    conn = sqlite3.connect(db, timeout=timeout)
    try:
        conn.execute(COMPONENTS_DDL)
        conn.execute(CHANGE_LOG_DDL)
        for ddl in INDEX_DDL:
            conn.execute(ddl)
        with conn:
            for e in entries:
                rel = str(e.get("path") or "").replace("\\", "/")
                if not rel:
                    continue
                old = f"{src_n}/{rel}"
                new = f"{dst_n}/{rel}"
                drive = _drive(new)
                comp_id = f"{drive}_{hashlib.md5(new.encode('utf-8')).hexdigest()[:12]}"
                have = conn.execute(
                    "SELECT 1 FROM change_log WHERE component_id=? AND change_type='moved' "
                    "AND path=? AND old_path=? AND details LIKE ? LIMIT 1",
                    (comp_id, new, old, f'%"generation": "{generation}"%')).fetchone()
                if have:
                    skipped += 1
                    continue
                meta = {"root": dst_n, "rel_path": rel, "old_path": old,
                        "mtime": (float(e.get("mtime_ns") or 0) / 1e9),
                        "moved_by": "custodian", "rule_id": rule_id,
                        "generation": generation, "manifest_path": _norm(manifest_path),
                        "manifest_sha256": manifest_sha256,
                        "quarantine_path": _norm(quarantine_path), "action": action}
                conn.execute(
                    "INSERT OR REPLACE INTO components (id, path, name, category, "
                    "subcategory, file_type, size, sha256, metadata, status, "
                    "value_score, assimilated_at, retired_at, supersedes, superseded_by, "
                    "drive, scan_time, last_change, change_type, capabilities_extracted, "
                    "capabilities_new) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (comp_id, new, os.path.basename(rel), "moved", "custodian",
                     os.path.splitext(rel)[1].lower(), int(e.get("bytes") or 0),
                     e.get("sha256") or "", json.dumps(meta), "active", None,
                     None, None, None, None, drive, now, now, "moved", 0, 0))
                comps += 1
                details = {"sha256": e.get("sha256") or "", "size": int(e.get("bytes") or 0),
                           "by": "custodian", "rule_id": rule_id, "action": action,
                           "generation": generation, "manifest_sha256": manifest_sha256,
                           "quarantine_path": _norm(quarantine_path)}
                conn.execute(
                    "INSERT INTO change_log (timestamp, change_type, component_id, "
                    "path, old_path, details) VALUES (?,?,?,?,?,?)",
                    (now, "moved", comp_id, new, old, json.dumps(details)))
                events += 1
                # The old-path row, when God Mode has one, points at its successor.
                old_id = f"{_drive(old)}_{hashlib.md5(old.encode('utf-8')).hexdigest()[:12]}"
                row = conn.execute("SELECT superseded_by FROM components WHERE id=?",
                                   (old_id,)).fetchone()
                if row:
                    try:
                        chain = json.loads(row[0] or "[]")
                    except Exception:
                        chain = []
                    if comp_id not in chain:
                        chain.append(comp_id)
                        conn.execute("UPDATE components SET superseded_by=?, change_type='moved', "
                                     "last_change=? WHERE id=?",
                                     (json.dumps(chain), now, old_id))
    finally:
        conn.close()
    return {"moved": comps, "events": events, "skipped": skipped,
            "generation": generation, "db": _norm(db)}
