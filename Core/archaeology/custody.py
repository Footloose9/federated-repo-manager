"""Custody graph: every custodian move becomes a fingerprint-backed edge.

A move is recorded as one event (``custody.relocated`` or
``custody.archived``) plus occurrence rows for the *source* path and the
*destination* path, all sharing the generation
``custodian:<rule_id>:<manifest_sha256>``.  The event detail carries the
manifest path/digest, the quarantine path (the reversible copy), counts and
verification state.  Any content hash therefore resolves to where the bytes
were, where they live now, and where the reversible copy sits; any old path
resolves to the move that replaced it.

Payloads are crash-safe: if the ledger is busy when the move finishes the
payload is appended to ``engine_state/custodian/custody_pending.jsonl`` and
flushed later with :func:`flush_pending`.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Iterable, Optional

from Core.archaeology.ledger import Ledger

CUSTODY_KINDS = ("custody.relocated", "custody.archived",
                 "custody.junction_failed")
KIND_BY_ACTION = {"relocate": "custody.relocated", "archive": "custody.archived"}
PENDING_PATH = (Path(__file__).resolve().parents[2] / "engine_state"
                / "custodian" / "custody_pending.jsonl")


def _norm(path: str) -> str:
    return str(path).replace("\\", "/").rstrip("/")


def _volume(path: str) -> str:
    drive = os.path.splitdrive(str(path))[0]
    return drive.upper() if drive else ""


def generation_for(rule_id: str, manifest_sha256: str) -> str:
    return f"custodian:{rule_id}:{manifest_sha256}"


def _iter_rows(*, rule_id: str, action: str, src: str, dst: str, entries: Iterable[dict],
               manifest_sha256: str, ts: float, first_event: Optional[int]):
    """Yield source and destination occurrence rows for every manifest entry."""
    src_n, dst_n = _norm(src), _norm(dst)
    src_v, dst_v = _volume(src), _volume(dst)
    gen = generation_for(rule_id, manifest_sha256)
    for entry in entries:
        sha = entry.get("sha256") or entry.get("content_sha256")
        rel = str(entry.get("path") or "").replace("\\", "/").lstrip("/")
        if not sha or not rel:
            continue
        base = {"content_sha256": sha, "size": entry.get("bytes", entry.get("size")),
                "mtime_ns": entry.get("mtime_ns"), "generation": gen,
                "first_event": first_event, "ts": ts}
        yield {**base, "path": f"{src_n}/{rel}", "root": src_n, "volume": src_v,
               "outcome": f"custodian:{rule_id}:source"}
        yield {**base, "path": f"{dst_n}/{rel}", "root": dst_n, "volume": dst_v,
               "outcome": f"custodian:{rule_id}:destination"}


def _existing_event(led: Ledger, kind: str, gen: str) -> Optional[int]:
    row = led._conn.execute(  # noqa: SLF001 - same package
        "SELECT id FROM event WHERE kind=? AND json_extract(detail,'$.generation')=? "
        "ORDER BY id LIMIT 1", (kind, gen)).fetchone()
    return int(row["id"]) if row is not None else None


def record_move(*, rule_id: str, action: str, src: str, dst: str,
                quarantine_path: str, manifest_path: str, manifest_sha256: str,
                entries: Iterable[dict], result: str, verified: bool,
                files: Optional[int] = None, bytes_total: Optional[int] = None,
                actor: str = "custodian", ts: Optional[float] = None,
                ledger_path: Optional[str | Path] = None) -> dict:
    """Record one completed move; idempotent per (rule, manifest digest)."""
    now = float(ts if ts is not None else time.time())
    kind = KIND_BY_ACTION.get(action, f"custody.{action}")
    gen = generation_for(rule_id, manifest_sha256)
    if files is None or bytes_total is None:
        entries = list(entries)
        files = len(entries) if files is None else files
        bytes_total = (sum(int(e.get("bytes") or 0) for e in entries)
                       if bytes_total is None else bytes_total)
    detail = {
        "rule_id": rule_id, "action": action, "src": _norm(src), "dst": _norm(dst),
        "quarantine_path": _norm(quarantine_path),
        "manifest_path": _norm(manifest_path),
        "manifest_sha256": manifest_sha256, "generation": gen,
        "files": int(files), "bytes": int(bytes_total),
        "content_verified": bool(verified), "result": result,
    }
    led = Ledger(Path(ledger_path) if ledger_path else None)
    try:
        existing = _existing_event(led, kind, gen)
        if existing is not None:
            return {"event_id": existing, "kind": kind, "generation": gen,
                    "rows": 0, "new_rows": 0, "already_recorded": True}
        eid = led.add_event(kind, f"rule:{rule_id}", ts=now, actor=actor,
                            detail=detail, commit=False)
        rows = _iter_rows(rule_id=rule_id, action=action, src=src, dst=dst,
                          entries=entries, manifest_sha256=manifest_sha256,
                          ts=now, first_event=eid)
        counts = led.record_occurrences_bulk(rows, commit=False)
        led._conn.commit()  # noqa: SLF001
    except Exception:
        try:
            led._conn.rollback()  # noqa: SLF001
        except Exception:
            pass
        raise
    finally:
        led.close()
    return {"event_id": eid, "kind": kind, "generation": gen,
            "rows": counts["rows"], "new_rows": counts["new"]}


def enqueue_pending(payload: dict, path: Optional[str | Path] = None) -> bool:
    """Append one unrecorded move payload; returns True when persisted."""
    target = Path(path) if path is not None else PENDING_PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({**payload, "queued_at": time.time()}, sort_keys=True) + "\n")
        return True
    except OSError:
        return False


def flush_pending(ledger_path: Optional[str | Path] = None,
                  pending_path: Optional[str | Path] = None) -> dict:
    """Retry every queued move payload; leaves failures in place."""
    source = Path(pending_path) if pending_path is not None else PENDING_PATH
    out = {"flushed": 0, "remaining": 0, "errors": []}
    if not source.exists():
        return out
    lines = [ln for ln in source.read_text(encoding="utf-8").splitlines() if ln.strip()]
    left: list[str] = []
    for ln in lines:
        try:
            payload = json.loads(ln)
            payload.pop("queued_at", None)
            record_move(**payload, ledger_path=ledger_path)
            out["flushed"] += 1
        except Exception as exc:  # keep the payload for the next attempt
            left.append(ln)
            out["errors"].append(f"{type(exc).__name__}: {exc}")
    tmp = source.with_suffix(source.suffix + ".tmp")
    if left:
        tmp.write_text("\n".join(left) + "\n", encoding="utf-8")
        os.replace(tmp, source)
    else:
        try:
            source.unlink()
        except OSError:
            pass
    out["remaining"] = len(left)
    return out


def custody_events(ledger: Ledger, *, rule_id: Optional[str] = None,
                   generation: Optional[str] = None, limit: int = 500) -> list[dict]:
    sql = ("SELECT * FROM event WHERE kind IN (%s)"
           % ",".join("?" for _ in CUSTODY_KINDS))
    args: list = list(CUSTODY_KINDS)
    if rule_id is not None:
        sql += " AND json_extract(detail,'$.rule_id')=?"
        args.append(rule_id)
    if generation is not None:
        sql += " AND json_extract(detail,'$.generation')=?"
        args.append(generation)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    out = []
    for row in ledger._conn.execute(sql, args).fetchall():  # noqa: SLF001
        d = dict(row)
        try:
            d["detail"] = json.loads(d.get("detail") or "{}")
        except (TypeError, ValueError):
            pass
        out.append(d)
    return out


def trace(ledger: Ledger, *, sha: Optional[str] = None, path: Optional[str] = None,
          rule_id: Optional[str] = None, generation: Optional[str] = None,
          limit: int = 5000) -> dict:
    """Trace custody movements by content hash, path, rule, or generation."""
    if not any((sha, path, rule_id, generation)):
        raise ValueError("give sha, path, rule_id or generation")

    def _like(text: str) -> str:
        return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    occ: list[dict] = []
    # A path names either one file or a directory; a directory query traces
    # every file beneath it (prefix match), since a move is recorded per file.
    if path:
        p = _norm(path)
        occ = [dict(r) for r in ledger._conn.execute(  # noqa: SLF001
            "SELECT * FROM occurrence WHERE path=? OR path LIKE ? ESCAPE '\\' "
            "ORDER BY id LIMIT ?",
            (p, _like(p) + "/%", int(limit))).fetchall()]
    elif sha:
        occ = ledger.occurrence_rows(sha=sha, limit=limit)
    elif generation:
        occ = [dict(r) for r in ledger._conn.execute(  # noqa: SLF001
            "SELECT * FROM occurrence WHERE generation=? ORDER BY id LIMIT ?",
            (generation, int(limit))).fetchall()]
    elif rule_id:
        occ = [dict(r) for r in ledger._conn.execute(  # noqa: SLF001
            "SELECT * FROM occurrence WHERE generation LIKE ? ESCAPE '\\' "
            "ORDER BY id LIMIT ?",
            ("custodian:" + _like(rule_id) + ":%", int(limit))).fetchall()]

    # Narrow occurrences to the requested generation/rule when both were given.
    if occ and generation:
        occ = [o for o in occ if o.get("generation") == generation]
    elif occ and rule_id:
        occ = [o for o in occ
               if str(o.get("generation") or "").startswith("custodian:" + rule_id + ":")]

    events: list[dict] = []
    if generation or rule_id:
        events = custody_events(ledger, rule_id=rule_id,
                                generation=generation, limit=limit)
    else:
        generations = {o.get("generation") for o in occ
                       if str(o.get("generation") or "").startswith("custodian:")}
        for gen in sorted(generations):
            events.extend(custody_events(ledger, generation=gen, limit=limit))
    return {"query": {"sha": sha, "path": _norm(path) if path else None,
                      "rule_id": rule_id, "generation": generation},
            "occurrences": occ, "moves": events}
