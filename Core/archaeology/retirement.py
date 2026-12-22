"""F: consolidation plan — proof before retirement, never deletion here.

Governing rule: do not retire unresolved dependencies; preserve exact history
and restore custody, distinguish copies from active references, and verify the
actual retirement postcondition. This module only *classifies* occurrences on
F: against the ledger:

  redundant_with_custody : bytes also held under R: (or the live repo)
  active_referenced      : a live text file still names the file -> blocked
  preserve_required      : unique on F: -> custody copy needed first

``execute`` does not exist on purpose: consolidation is a protected effect and
is applied only after independent verification of the postcondition.
"""
from __future__ import annotations

import os
from typing import Iterable

from Core.archaeology.ledger import Ledger
from Core.archaeology.resolver import live_text_corpus, referenced_in


def consolidation_plan(ledger: Ledger, *, f_root: str = "F:/FabricaUltima",
                       custody_roots: Iterable[str] = ("R:/FabricaUltima",),
                       live_roots: Iterable[str] = (),
                       reference_check_limit: int = 200) -> dict:
    def _norm_root(x) -> str:
        return str(x).replace("\\", "/").rstrip("/")

    f_root = _norm_root(f_root)
    custody = {_norm_root(c) for c in custody_roots}
    live = {_norm_root(l) for l in live_roots}
    rows = ledger._conn.execute(  # noqa: SLF001
        "SELECT content_sha256 AS h, COUNT(*) AS n, MIN(path) AS sample_path "
        "FROM occurrence WHERE root=? GROUP BY content_sha256 ORDER BY h",
        (f_root,)).fetchall()
    total_hashes = len(rows)
    corpus = live_text_corpus(list(live)) if live else ""
    classes: dict[str, list[str]] = {
        "redundant_with_custody": [], "active_referenced": [], "preserve_required": [],
    }
    checked = 0
    for h, _n, sample in rows:
        roots = {_norm_root(r[0]) for r in ledger._conn.execute(  # noqa: SLF001
            "SELECT DISTINCT root FROM occurrence WHERE content_sha256=?", (h,)).fetchall()}
        has_custody = bool(roots & (custody | live))
        if not has_custody:
            classes["preserve_required"].append(h)
            continue
        if checked < reference_check_limit:
            checked += 1
            name = os.path.basename(str(sample).replace("\\", "/"))
            if corpus and name and len(name) >= 4 and referenced_in(name, corpus):
                classes["active_referenced"].append(h)
                continue
        classes["redundant_with_custody"].append(h)
    return {
        "f_root": f_root,
        "total_hashes_on_f": total_hashes,
        "counts": {k: len(v) for k, v in classes.items()},
        "samples": {k: v[:10] for k, v in classes.items()},
        "reference_checks_performed": checked,
        "executable": False,
        "postcondition_requirements": [
            "every redundant hash has a verified custody occurrence outside F:",
            "no active reference names any consolidated path",
            "post-consolidation census of F: shows only preserved + blocked classes",
        ],
    }


def verify_postcondition(plan: dict, after_counts: dict) -> dict:
    """Compare a post-consolidation census with the plan it executed."""
    expected_preserved = plan["counts"]["preserve_required"] + plan["counts"]["active_referenced"]
    remaining = after_counts.get("hashes_remaining_on_f")
    ok = remaining is not None and remaining <= expected_preserved
    return {"ok": bool(ok), "expected_at_most": expected_preserved,
            "observed_remaining": remaining}


def verify_custody(ledger: Ledger, *, f_root: str = "F:/FabricaUltima",
                   custody_roots: Iterable[str] = ("R:/FabricaUltima",),
                   live_roots: Iterable[str] = (), limit=None, workers: int = 1,
                   record_event: bool = False, actor: str = "archaeology",
                   ts=None) -> dict:
    """Fresh-hash verification of the custody copies behind F: redundancy.

    For every content hash recorded on ``f_root`` that also has a recorded
    occurrence under ``custody_roots`` or ``live_roots`` (the same holder set
    ``consolidation_plan`` uses), open the recorded custody path(s) now, hash
    the bytes, and compare with the ledger hash. Read-only on every source:
    files are only opened for reading; nothing is deleted, merged or decided.
    Verdicts per hash: ``verified`` (a custody path exists now and its bytes
    still hash to the ledger hash), ``custody_file_missing`` (no recorded
    custody path exists on disk), ``custody_bytes_changed`` (paths exist but
    their bytes now hash differently), ``unverifiable`` (the path could not be
    read). A hash is verified only by its own bytes; a ledger row alone never
    counts. ``workers > 1`` hashes different custody files concurrently; the
    report is identical to ``workers == 1``.
    """
    import hashlib as _hashlib
    import json as _json
    import os as _os
    import sys as _sys
    import time as _time
    from concurrent.futures import ThreadPoolExecutor

    from Core.archaeology.cohort import sha256_file

    def _norm(x: str) -> str:
        return str(x).replace("\\", "/").rstrip("/")

    f_norm = _norm(f_root)
    holders = sorted({_norm(c) for c in custody_roots if str(c).strip()} |
                     {_norm(l) for l in live_roots if str(l).strip()})
    started = _time.monotonic()
    q = ledger._conn.execute  # noqa: SLF001
    rows = q("SELECT content_sha256 FROM occurrence WHERE root=? "
             "GROUP BY content_sha256 ORDER BY content_sha256", (f_norm,)).fetchall()
    hashes_on_f = [r[0] for r in rows]
    marks = ",".join("?" for _ in holders) or "''"
    candidates: list[tuple[str, list[str]]] = []
    if holders:
        # One pass over the holder rows (index on root), not one query per hash:
        # ``WHERE content_sha256=? AND root IN (...)`` is planned as a scan of
        # each holder root's whole index, which is quadratic over the estate.
        wanted = set(hashes_on_f)
        by_hash: dict[str, list[str]] = {}
        for h, path in q(
                "SELECT content_sha256, path FROM occurrence WHERE root IN (%s) "
                "ORDER BY content_sha256, root, id" % marks, holders).fetchall():
            if h in wanted:
                by_hash.setdefault(str(h), []).append(str(path))
        for h in hashes_on_f:
            paths = by_hash.get(str(h))
            if paths:
                candidates.append((str(h), paths))
    candidate_total = len(candidates)
    if limit is not None:
        candidates = candidates[:int(limit)]

    def _check(item):
        h, paths = item
        saw_missing = saw_changed = saw_unreadable = False
        for p in paths:
            real = p.replace("/", _os.sep)
            try:
                got = sha256_file(real)
            except FileNotFoundError:
                saw_missing = True
                continue
            except IsADirectoryError:
                saw_missing = True
                continue
            except OSError:
                saw_unreadable = True
                continue
            if got == h:
                return h, "verified", p
            saw_changed = True
        if saw_unreadable and not (saw_missing or saw_changed):
            return h, "unverifiable", paths[0]
        if saw_changed:
            return h, "custody_bytes_changed", paths[0]
        if saw_missing:
            return h, "custody_file_missing", paths[0]
        return h, "unverifiable", paths[0]

    counts = {"verified": 0, "custody_file_missing": 0,
              "custody_bytes_changed": 0, "unverifiable": 0}
    samples: dict[str, list[dict]] = {k: [] for k in counts}
    progress_every = 5000
    results = []
    if workers > 1 and candidates:
        with ThreadPoolExecutor(max_workers=int(workers)) as pool:
            for res in pool.map(_check, candidates):
                results.append(res)
                if len(results) % progress_every == 0:
                    print("[custody] %d/%d %.0fs" % (len(results), len(candidates),
                          _time.monotonic() - started), file=_sys.stderr, flush=True)
    else:
        for i, c in enumerate(candidates):
            results.append(_check(c))
            if (i + 1) % progress_every == 0:
                print("[custody] %d/%d %.0fs" % (i + 1, len(candidates),
                      _time.monotonic() - started), file=_sys.stderr, flush=True)
    for h, verdict, path in results:
        counts[verdict] += 1
        if len(samples[verdict]) < 5:
            samples[verdict].append({"sha256": h, "custody_path": path})
    report = {
        "f_root": f_norm,
        "custody_roots": sorted({_norm(c) for c in custody_roots if str(c).strip()}),
        "live_roots": sorted({_norm(l) for l in live_roots if str(l).strip()}),
        "hashes_on_f": len(hashes_on_f),
        "candidates": candidate_total,
        "checked": len(results),
        "counts": counts,
        "samples": samples,
        "limit": None if limit is None else int(limit),
        "workers": int(workers),
        "elapsed_s": round(_time.monotonic() - started, 3),
        "executable": False,
        "deletion_performed": False,
        "authority_effect": "NONE",
    }
    canon = _json.dumps({k: v for k, v in report.items() if k != "elapsed_s"},
                        sort_keys=True, separators=(",", ":"))
    report["report_digest"] = _hashlib.sha256(canon.encode("utf-8")).hexdigest()
    if record_event:
        ledger.add_event("custody.verified", f_norm, ts=ts, actor=actor,
                         detail={k: report[k] for k in
                                 ("f_root", "hashes_on_f", "candidates", "checked",
                                  "counts", "limit", "workers", "report_digest")})
    return report
