# INCR-041 — Why the arbitrary-timeout monster re-entered, and the standing detector (2027-01-02)

Owner question: arbitrary timeouts are supposed to be slain automatically — how did
`github_intake` (300 s / 1800 s), `suite` (1200 s total) and the GitHub mirror (600 s)
slip through?

## Diagnosis (what existed vs what was missing)
- The monster class WAS reconciled once: `Knowledge/ARBITRARY_BOUNDS_RECONCILIATION_G6_5_20261220.md`
  (SLAY / RECONCILE / RETAIN doctrine) plus `Tests/test_arbitrary_bounds_reconciliation.py`.
- But that enforcement was a **fixed list of sites pinned by exact strings** (system.py,
  self_drive.py, god_mode*.py, spartan_full_adapter.py, …). Nothing scanned for NEW
  occurrences; the god-mode "monster slaying" is capability-gap based, not this defect class.
- The estate pipeline modules written afterwards (`Core/recomposition/github_intake.py`,
  `Core/recomposition/suite.py`, `Core/recomposition/github_estate.py::mirror`) introduced
  fresh literal total wall-clock timeouts on long work (`git ls-tree` 300/1800, `cat-file`
  600, `pytest` 1200, `git remote update` 600) and the suite stayed green — the class
  detector simply did not exist as a standing check.
- Result: these bounds fired during today's real load (openclaw ls-tree, full suite under
  dedupe+intake load) and each killed legitimate work at an arbitrary wall-clock mark.

## What changed (this increment)
1. **`ARBITRARY_BOUNDS_REGISTRY.json`** — tracked registry of every literal `timeout=<n>` on
   subprocess/thread/ipc waits in first-party code (currently 31 sites / 55 call lines).
   Each entry has class (transport | probe | metadata | cleanup | grandfathered | bounded_work),
   disposition and reason. **15 sites are OPEN debt** (legacy total timeouts pending
   conversion to idle/progress mechanisms, e.g. mirror git ops 600 s, ladder 600 s,
   custodian 1800 s, breathe 900 s, organism 2400/9000 s, dispatcher 300 s).
2. **`Tests/test_arbitrary_bounds_guard.py`** — standing detector (AST scan of first-party
   source, same skip set). The suite FAILS on any unregistered literal timeout, on stale
   registry entries, and if the progress-aware implementations regress (github_intake
   `_git_stream`, suite `_invoke_pytest`, no `timeout=1800` / total-cap pattern back).
   Because the suite is the closure gate (steward / godmode read its stamp), a new arbitrary
   timeout now turns the suite red automatically → visible, not silent.
3. Already converted to progress-aware earlier today (commits `d3927c0`, `90731fd`):
   `github_intake` streaming git with idle timeout (no total cap) + per-repo durable
   resume; `suite._invoke_pytest` streaming pytest with idle timeout; stall recorded as
   failed run.

## Remaining debt (tracked in registry, OPEN)
15 grandfathered literal bounds; the next audit pass (G6.6) converts or justifies each.
