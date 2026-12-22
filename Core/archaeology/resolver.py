"""Identity and lineage resolver over the archaeology ledger.

Answers, for one content hash or one path: where else does this content occur,
did this path change, what is missing from a later generation, and does
anything still living refer to it. Read-only.
"""
from __future__ import annotations

import os
from typing import Iterable, Optional

from Core.archaeology.ledger import Ledger
from Core.archaeology.cohort import iter_files, DEFAULT_EXCLUDES

TEXT_EXT = {".py", ".md", ".json", ".jsonl", ".txt", ".xml", ".ps1", ".sh",
            ".cfg", ".ini", ".toml", ".yaml", ".yml", ".csv", ".html", ".js"}


def multiplicity_distribution(ledger: Ledger) -> dict[int, int]:
    """{occurrence_count: number_of_hashes}. 1 means unique, >1 means copies."""
    rows = ledger._conn.execute(  # noqa: SLF001 - ledger-owned read
        "SELECT n, COUNT(*) FROM (SELECT content_sha256 AS h, COUNT(*) AS n "
        "FROM occurrence GROUP BY content_sha256) GROUP BY n ORDER BY n"
    ).fetchall()
    return {int(r[0]): int(r[1]) for r in rows}


def duplicate_groups(ledger: Ledger, limit: int = 20, min_occ: int = 2) -> list[dict]:
    rows = ledger._conn.execute(  # noqa: SLF001
        "SELECT content_sha256 AS h, COUNT(*) AS n FROM occurrence GROUP BY h "
        "HAVING n >= ? ORDER BY n DESC, h LIMIT ?", (int(min_occ), int(limit))).fetchall()
    out = []
    for r in rows:
        occ = ledger.occurrence_rows(sha=r[0], limit=500)
        out.append({"sha256": r[0], "occurrences": int(r[1]),
                    "roots": sorted({o["root"] or "?" for o in occ}),
                    "paths": [o["path"] for o in occ[:8]]})
    return out


def path_lineage(ledger: Ledger, path: str) -> list[dict]:
    rows = ledger._conn.execute(  # noqa: SLF001
        "SELECT * FROM occurrence WHERE path=? ORDER BY id", (path,)).fetchall()
    return [dict(r) for r in rows]


def identity_report(ledger: Ledger, sha: str) -> dict:
    occ = ledger.occurrence_rows(sha=sha, limit=2000)
    roots = sorted({o["root"] for o in occ})
    gens = sorted({o["generation"] for o in occ if o["generation"]})
    return {"sha256": sha, "occurrences": len(occ), "roots": roots, "generations": gens,
            "paths": [o["path"] for o in occ],
            "first_seen": min((o["first_seen"] for o in occ), default=None),
            "last_seen": max((o["last_seen"] for o in occ), default=None)}


def loss_candidates(ledger: Ledger, *, earlier_root: str, later_root: str,
                    limit: int = 500) -> list[dict]:
    """Hashes recorded under earlier_root with no occurrence under later_root.

    This is a *candidate* set only: absent from the later observation is not a
    verdict of loss (the later observation may be partial). Classification is
    the disposition planner's job.
    """
    rows = ledger._conn.execute(  # noqa: SLF001
        "SELECT e.content_sha256 AS h, MIN(e.path) AS p FROM occurrence e "
        "WHERE e.root=? AND NOT EXISTS (SELECT 1 FROM occurrence l "
        "WHERE l.content_sha256=e.content_sha256 AND l.root=?) "
        "GROUP BY e.content_sha256 ORDER BY MIN(e.id) LIMIT ?",
        (earlier_root, later_root, int(limit))).fetchall()
    out = []
    for r in rows:
        elsewhere = ledger._conn.execute(  # noqa: SLF001
            "SELECT COUNT(*) FROM occurrence WHERE content_sha256=? AND root<>?",
            (r[0], earlier_root)).fetchone()[0]
        out.append({"sha256": r[0], "earlier_path": r[1],
                    "occurrences_anywhere": int(elsewhere)})
    return out


def live_text_corpus(roots: Iterable[str], *, max_files: int = 20000,
                     max_bytes: int = 64_000_000) -> str:
    """One pass over live text files; lowercased blob for reference checks."""
    parts: list[str] = []
    seen = total = 0
    for p, _st in iter_files(roots, excludes=DEFAULT_EXCLUDES):
        if seen >= max_files or total >= max_bytes:
            break
        if os.path.splitext(p)[1].lower() not in TEXT_EXT:
            continue
        try:
            if os.path.getsize(p) > 4_000_000:
                continue
            with open(p, "r", encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        seen += 1
        total += len(text)
        parts.append(text.lower())
    return "\n".join(parts)


def referenced_in(token: str, corpus: str) -> bool:
    if not token or len(token) < 4:
        raise ValueError("token too short to be evidence of reference")
    return token.lower() in corpus


def find_referrers(token: str, roots: Iterable[str], *, limit: int = 20,
                   max_files: int = 20000) -> list[str]:
    """Find live text files that mention ``token`` (e.g. a filename or symbol)."""
    if not token or len(token) < 4:
        raise ValueError("token too short to be evidence of reference")
    needle = token.lower()
    hits: list[str] = []
    seen = 0
    for p, _st in iter_files(roots, excludes=DEFAULT_EXCLUDES):
        if seen >= max_files:
            break
        ext = os.path.splitext(p)[1].lower()
        if ext not in TEXT_EXT:
            continue
        try:
            if os.path.getsize(p) > 4_000_000:
                continue
            with open(p, "r", encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        seen += 1
        if needle in text.lower():
            hits.append(p.replace("\\", "/"))
            if len(hits) >= limit:
                break
    return hits
