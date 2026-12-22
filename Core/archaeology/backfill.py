"""Backfill the ledger from existing estate stores (read-only on those stores).

Primary source: ``god_mode_state.db`` components — full 64-char sha256 with
path, size, status and a proto-lineage (supersedes/superseded_by/canonical_path
columns already exist there and are carried through as hints, never as verdicts).

Deliberately NOT backfilled blindly: ``engine_state/assimilation_store.json``.
Two identity generations coexist in it (130,089 records keyed by a 16-char
sha256 prefix, 24,924 by full 64-char sha256); the legacy prefix cannot be
promoted to a content identity without hashing the file, so those records are
counted and reported, not merged.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Optional

from Core.archaeology.ledger import Ledger
from Core.archaeology.observer import _norm, _volume


def _parse_ts(value: str | None) -> Optional[float]:
    if not value:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(value)).timestamp()
    except Exception:
        return None


def backfill_from_catalog(ledger: Ledger, db_path: str = "god_mode_state.db",
                          *, limit: Optional[int] = None, actor: str = "archaeology-backfill") -> dict:
    db = Path(db_path)
    if not db.is_absolute():
        db = Path(__file__).resolve().parents[2] / db_path
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT path, name, size, sha256, metadata, status, assimilated_at, retired_at, "
        "supersedes, superseded_by, canonical_path, drive, scan_time, change_type "
        "FROM components WHERE length(sha256)=64 ORDER BY id"
    ).fetchall()
    con.close()
    now = time.time()
    new = existing = skipped = 0
    for i, r in enumerate(rows):
        if limit is not None and i >= limit:
            break
        if r["drive"] not in ("C:", "F:", "R:", "D:", "E:"):
            skipped += 1
            continue
        path = _norm(r["path"])
        root = ""
        mtime_ns = None
        try:
            meta = json.loads(r["metadata"] or "{}")
        except Exception:
            meta = {}
        if isinstance(meta, dict):
            root = _norm(meta.get("root", "") or "")
            if isinstance(meta.get("mtime"), (int, float)):
                mtime_ns = int(float(meta["mtime"]) * 1_000_000_000)
        res = ledger.record_occurrence(
            r["sha256"], path, root=root, volume=_volume(path),
            size=int(r["size"]) if r["size"] is not None else None,
            mtime_ns=mtime_ns, outcome=f"catalog:{r['status'] or 'unknown'}",
            ts=now, commit=False,
        )
        if res["new"]:
            new += 1
            ledger.add_event(
                "occurrence.new", r["sha256"], ts=now, t_source=_parse_ts(r["assimilated_at"]),
                actor=actor,
                detail={"path": path, "root": root, "source": "catalog_backfill",
                        "status": r["status"], "scan_time": r["scan_time"],
                        "supersedes": r["supersedes"], "superseded_by": r["superseded_by"],
                        "canonical_path": r["canonical_path"], "change_type": r["change_type"]},
                commit=False,
            )
            if (r["supersedes"] not in (None, "", "[]", "null")) or \
                    (r["superseded_by"] not in (None, "", "[]", "null")):
                ledger.add_event(
                    "lineage.catalog_hint", r["sha256"], ts=now, actor=actor,
                    detail={"supersedes": r["supersedes"], "superseded_by": r["superseded_by"],
                            "canonical_path": r["canonical_path"]}, commit=False,
                )
        else:
            existing += 1
        if (i + 1) % 1000 == 0:
            ledger._conn.commit()  # noqa: SLF001
    ledger._conn.commit()  # noqa: SLF001
    return {"catalog_rows": len(rows), "new": new, "existing": existing,
            "skipped": skipped, "db": str(db)}


def store_identity_report(store_path: str = "engine_state/assimilation_store.json") -> dict:
    """Count identity generations in the live store without loading it whole."""
    p = Path(store_path)
    if not p.is_absolute():
        p = Path(__file__).resolve().parents[2] / store_path
    if not p.exists():
        return {"exists": False}
    import re
    data = p.read_bytes()
    lens: dict[int, int] = {}
    for m in re.finditer(rb'"hash": "([0-9a-f]+)"', data):
        lens[len(m.group(1))] = lens.get(len(m.group(1)), 0) + 1
    return {"exists": True, "bytes": len(data),
            "hash_lengths": {str(k): v for k, v in sorted(lens.items())},
            "legacy_prefix_16": lens.get(16, 0), "full_sha256_64": lens.get(64, 0)}
