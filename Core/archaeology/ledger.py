"""Append-only archaeology ledger (SQLite).

Two historically distinct things live here:

* ``occurrence`` — one row per (content_sha256, path, generation): the same
  bytes can occur at many paths, in many generations. Rows are immutable
  except ``last_seen`` (re-sighting).
* ``event`` / ``decision`` — strictly append-only. No update, no delete API.

A file that changes content keeps its old occurrence row and gains a new one;
the later row is the current one. Nothing infers event time from file mtime:
mtime is stored as a fact about the file, ``t_source`` on events is only set
when the world itself states a time (commit author date, document date).
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

SCHEMA_VERSION = "archaeology_ledger_v1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS occurrence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_sha256 TEXT NOT NULL,
    path TEXT NOT NULL,
    root TEXT NOT NULL DEFAULT '',
    volume TEXT NOT NULL DEFAULT '',
    size INTEGER,
    mtime_ns INTEGER,
    first_seen REAL NOT NULL,
    last_seen REAL NOT NULL,
    first_event INTEGER,
    outcome TEXT NOT NULL DEFAULT '',
    generation TEXT NOT NULL DEFAULT '',
    UNIQUE(content_sha256, path, generation)
);
CREATE INDEX IF NOT EXISTS idx_occ_hash ON occurrence(content_sha256);
CREATE INDEX IF NOT EXISTS idx_occ_path ON occurrence(path);
CREATE INDEX IF NOT EXISTS idx_occ_root ON occurrence(root);
CREATE TABLE IF NOT EXISTS event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    t_source REAL,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'runtime',
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_ev_subject ON event(subject);
CREATE INDEX IF NOT EXISTS idx_ev_kind ON event(kind);
CREATE TABLE IF NOT EXISTS decision (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    subject TEXT NOT NULL,
    disposition TEXT NOT NULL,
    basis TEXT NOT NULL DEFAULT '{}',
    actor TEXT NOT NULL DEFAULT 'runtime'
);
CREATE INDEX IF NOT EXISTS idx_dec_subject ON decision(subject);
"""


def default_ledger_path() -> Path:
    """Ledger location. Tests are redirected by FABRICA_TEST_STATE_BASE so a
    test never touches the live ledger; FABRICA_ARCHAEOLOGY_LEDGER overrides."""
    override = os.environ.get("FABRICA_ARCHAEOLOGY_LEDGER")
    if override:
        return Path(override)
    test_base = os.environ.get("FABRICA_TEST_STATE_BASE")
    if test_base:
        return Path(test_base) / "archaeology_ledger.db"
    return Path(__file__).resolve().parents[2] / "engine_state" / "archaeology_ledger.db"


class Ledger:
    """Durable occurrence/event ledger. One writer at a time (SQLite locking)."""

    def __init__(self, path: Optional[str | Path] = None, *, readonly: bool = False):
        self.path = Path(path) if path is not None else default_ledger_path()
        self.readonly = readonly
        if not readonly:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self.path), timeout=10.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout=10000")
        if not readonly:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(_SCHEMA)
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)",
                (SCHEMA_VERSION,),
            )
            self._conn.commit()

    # -- writes -----------------------------------------------------------
    def add_event(self, kind: str, subject: str, *, ts: Optional[float] = None,
                  t_source: Optional[float] = None, actor: str = "runtime",
                  detail: Optional[dict] = None, commit: bool = True) -> int:
        if self.readonly:
            raise PermissionError("ledger opened read-only")
        cur = self._conn.execute(
            "INSERT INTO event(ts, t_source, kind, subject, actor, detail) "
            "VALUES(?,?,?,?,?,?)",
            (float(ts if ts is not None else time.time()), t_source, kind,
             subject, actor, json.dumps(detail or {}, sort_keys=True)),
        )
        if commit:
            self._conn.commit()
        return int(cur.lastrowid)

    def add_decision(self, subject: str, disposition: str, *, basis: Optional[dict] = None,
                     actor: str = "runtime", ts: Optional[float] = None) -> int:
        if self.readonly:
            raise PermissionError("ledger opened read-only")
        cur = self._conn.execute(
            "INSERT INTO decision(ts, subject, disposition, basis, actor) VALUES(?,?,?,?,?)",
            (float(ts if ts is not None else time.time()), subject, disposition,
             json.dumps(basis or {}, sort_keys=True), actor),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def record_occurrence(self, content_sha256: str, path: str, *, root: str = "",
                          volume: str = "", size: Optional[int] = None,
                          mtime_ns: Optional[int] = None, outcome: str = "",
                          generation: str = "", ts: Optional[float] = None,
                          commit: bool = True) -> dict:
        """Idempotent insert. Returns {new, id, previous_sha256}."""
        if self.readonly:
            raise PermissionError("ledger opened read-only")
        now = float(ts if ts is not None else time.time())
        row = self._conn.execute(
            "SELECT id, content_sha256 FROM occurrence "
            "WHERE content_sha256=? AND path=? AND generation=?",
            (content_sha256, path, generation),
        ).fetchone()
        if row is not None:
            self._conn.execute("UPDATE occurrence SET last_seen=? WHERE id=?",
                               (now, row["id"]))
            if commit:
                self._conn.commit()
            return {"new": False, "id": int(row["id"]), "previous_sha256": None}
        prev = self._conn.execute(
            "SELECT content_sha256 FROM occurrence WHERE path=? AND generation=? "
            "ORDER BY id DESC LIMIT 1",
            (path, generation),
        ).fetchone()
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO occurrence(content_sha256, path, root, volume, size, "
            "mtime_ns, first_seen, last_seen, outcome, generation) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (content_sha256, path, root, volume, size, mtime_ns, now, now,
             outcome, generation),
        )
        if commit:
            self._conn.commit()
        if cur.rowcount == 0:  # lost a race; treat as existing
            row = self._conn.execute(
                "SELECT id FROM occurrence WHERE content_sha256=? AND path=? AND generation=?",
                (content_sha256, path, generation),
            ).fetchone()
            return {"new": False, "id": int(row["id"]) if row else 0,
                    "previous_sha256": None}
        prev_sha = str(prev["content_sha256"]) if prev is not None else None
        return {"new": True, "id": int(cur.lastrowid), "previous_sha256": prev_sha}

    # -- reads ------------------------------------------------------------
    def counts(self) -> dict:
        q = self._conn.execute
        occ = q("SELECT COUNT(*) FROM occurrence").fetchone()[0]
        hashes = q("SELECT COUNT(DISTINCT content_sha256) FROM occurrence").fetchone()[0]
        events = q("SELECT COUNT(*) FROM event").fetchone()[0]
        decisions = q("SELECT COUNT(*) FROM decision").fetchone()[0]
        roots = {r[0]: r[1] for r in q(
            "SELECT root, COUNT(*) FROM occurrence GROUP BY root ORDER BY 2 DESC").fetchall()}
        return {"occurrences": occ, "distinct_hashes": hashes,
                "redundant_occurrences": occ - hashes, "events": events,
                "decisions": decisions, "by_root": roots}

    def record_occurrences_bulk(self, rows: Iterable[dict], *,
                                commit: bool = True) -> dict:
        """Insert or refresh many occurrence rows in one transaction.

        Each row carries content_sha256, path and optional root, volume, size,
        mtime_ns, outcome, generation, first_event, ts.  Existing rows only
        refresh last_seen.  Returns {"rows": processed, "new": inserted}.
        """
        if self.readonly:
            raise PermissionError("ledger opened read-only")
        now = time.time()
        before = int(self._conn.execute(
            "SELECT count(*) FROM occurrence").fetchone()[0])

        def params() -> Iterator[tuple]:
            for row in rows:
                ts = float(row.get("ts") if row.get("ts") is not None else now)
                yield (row["content_sha256"], row["path"], row.get("root", ""),
                       row.get("volume", ""), row.get("size"), row.get("mtime_ns"),
                       ts, ts, row.get("first_event"), row.get("outcome", ""),
                       row.get("generation", ""))

        processed = 0

        def counted() -> Iterator[tuple]:
            nonlocal processed
            for item in params():
                processed += 1
                yield item

        try:
            self._conn.executemany(
                "INSERT INTO occurrence(content_sha256, path, root, volume, size, "
                "mtime_ns, first_seen, last_seen, first_event, outcome, generation) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(content_sha256, path, generation) "
                "DO UPDATE SET last_seen=excluded.last_seen",
                counted(),
            )
            after = int(self._conn.execute(
                "SELECT count(*) FROM occurrence").fetchone()[0])
            if commit:
                self._conn.commit()
        except Exception:
            try:
                self._conn.rollback()
            except Exception:
                pass
            raise
        return {"rows": processed, "new": after - before}

    def occurrence_rows(self, *, sha: Optional[str] = None, path: Optional[str] = None,
                        root: Optional[str] = None, limit: int = 1000) -> list[dict]:
        sql = "SELECT * FROM occurrence WHERE 1=1"
        args: list[Any] = []
        if sha:
            sql += " AND content_sha256=?"
            args.append(sha)
        if path:
            sql += " AND path=?"
            args.append(path)
        if root:
            sql += " AND root=?"
            args.append(root)
        sql += " ORDER BY id LIMIT ?"
        args.append(int(limit))
        return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    def current_for_path(self, path: str, generation: str = "") -> Optional[dict]:
        r = self._conn.execute(
            "SELECT * FROM occurrence WHERE path=? AND generation=? ORDER BY id DESC LIMIT 1",
            (path, generation)).fetchone()
        return dict(r) if r is not None else None

    def modifications(self, limit: int = 200) -> list[dict]:
        rows = self._conn.execute(
            "SELECT path, generation, COUNT(DISTINCT content_sha256) AS n FROM occurrence "
            "GROUP BY path, generation HAVING n > 1 ORDER BY n DESC LIMIT ?",
            (int(limit),)).fetchall()
        return [dict(r) for r in rows]

    def events(self, *, subject: Optional[str] = None, kind: Optional[str] = None,
               limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM event WHERE 1=1"
        args: list[Any] = []
        if subject:
            sql += " AND subject=?"
            args.append(subject)
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        sql += " ORDER BY id LIMIT ?"
        args.append(int(limit))
        out = []
        for r in self._conn.execute(sql, args).fetchall():
            d = dict(r)
            try:
                d["detail"] = json.loads(d["detail"])
            except Exception:
                pass
            out.append(d)
        return out

    def close(self) -> None:
        try:
            self._conn.commit()
        finally:
            self._conn.close()
