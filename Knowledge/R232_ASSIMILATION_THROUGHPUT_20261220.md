# R232 — Assimilation throughput and empty-document index (2026-12-20)

## Problem
- R230's path-index cache only helps on the second pass. At cycle 245 the sweep cursor was 106,000 of 230,094 candidates; the first pass was advancing 5,000 candidates per 15-minute scheduled cycle, so cache hits were still ~25 cycles (~6.2 h) away.
- Blank knowledge docs returned `distill() is None` and were never recorded in the path index, so they were re-read on every sweep even after the cursor wrapped.
- A read-only benchmark over the live next window (candidates 106,000..126,000) measured 5,000 docs in 4.22 s and 20,000 docs in 16.34 s (~1,200 docs/s) with no new registrations (dedup by content hash).

## Change (Core edits; receipt r232_assimilation_throughput_1942a3bcabfba418)
- `Core/autonomous_integration.py`: `ASSIMILATION_FILE_BUDGET` default 5,000 → 20,000. First-pass remaining window 124,094 shrinks from ~25 cycles to ~7 cycles; cycle cost grows by ~12 s, well inside the 900 s PT15M cadence. After the wrap, cached unchanged paths do not consume budget.
- `Core/assimilation.py`: record blank docs in the path index with sentinel `EMPTY_DOC_INDEX_HASH = ''`; on replay with matching size+mtime they count as `unchanged` and `empty` and are not distilled again. The sentinel never satisfies `known_hashes`, so a changed blank (size/mtime differs) is re-examined and the store remains the only evidence for real content.

## Tests (TDD)
- Added `test_empty_document_is_indexed_and_not_reread` in `Tests/test_assimilation_cache.py`: red against the former code (blank path absent, distill re-read), green after the change (2 unchanged, 1 empty, 0 registered, distill poisoned).
- Focused suites: `test_assimilation_cache.py` 9 tests OK; `test_assimilation_pacing.py` 3 tests OK.

## Rollback
- Receipt: `R:/FabricaUltima/historical/r232_assimilation_throughput_1942a3bcabfba418/` (predecessor copies + hashes + `RECOVERY.txt`).
- Restore the two predecessor files if successor hashes match; or `git revert -m 1 <merge-sha>` after merge.

## Status
- Worktree-only pending human merge gate.

## Closure (2026-12-20)
- Merged to main as `c60c6df` (`Merge R232: accelerate assimilation first pass and cache empty docs`).
- Main full suite on the merged tree: `Ran 256 tests in 71.320s` — OK.
- Superseded in cadence by R233 (bounded scan) and R234 (incremental enumeration); R232's budget increase and blank-doc sentinel remain active.
