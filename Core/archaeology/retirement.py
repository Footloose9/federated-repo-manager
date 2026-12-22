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
    custody = {c.rstrip("/") for c in custody_roots}
    live = {l.rstrip("/") for l in live_roots}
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
        roots = {r[0].rstrip("/") for r in ledger._conn.execute(  # noqa: SLF001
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
