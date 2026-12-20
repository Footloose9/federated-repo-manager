# R230 — Assimilation Path-Index Cache and Sweep Efficiency

Date: 2026-12-20
Branch: `r230-assimilation-cache` (worktree `C:/Users/iamhu/FabricaUltima_r230`)
Base: `b319f23` (main)

## Problem

The self-drive cycle re-read and re-hashed unchanged estate files on every
pass. Cycle 228 reported 5,000 files scanned with 4,928 `dup_hash` entries
(98.6% duplicate) and assimilation taking 89.889 s of a 102.45 s cycle.
Scoped Defender exclusions reduced cycle 230 to 42.5 s
(enumeration 7.1 s, assimilation 13.1 s), but the engine still re-read the
same unchanged files each pass.

## Change

- `Core/assimilation.py`: `assimilation_roots_key`, path-index lookup and
  `remember(path, st, content_hash)`; new `stats['unchanged']`; sweep budget
  counts only paths that still need distillation (`processed = 0` loop).
- `Core/persistence_manager.py`: new persisted artefacts
  `engine_state/assimilation_enum.json` and
  `engine_state/assimilation_path_index.jsonl`; `_save_assimilation_cursor`
  persists the roots-keyed path index.
- `Core/autonomous_integration.py`: `_assimilation_enum_roots_key`,
  `_assimilation_enum_dirty`, `_assimilation_path_index`,
  `_assimilation_index_dirty`; roots-key wiring invalidates the cache when
  roots or depth change.
- `Tests/test_assimilation_cache.py`: new red-first suite.
- Test import isolation: `a117842` and `589ae97` make all test modules resolve
  `Core.*` from their own checkout, so worktree tests do not import the live
  repo's Core.

Commits: `901a5d9`, `a117842`, `589ae97`.

## Verification (worktree, 2026-12-20)

- Targeted assimilation suites: 20 passed (cache, sweep, pacing, cursor
  persistence).
- Full suite in worktree: **244 tests OK** in 139.9 s.
- Synthetic 2,000-document duplicate-content corpus, budget 500:
  - baseline (main, unpatched): 0.1217 s, scanned 500, registered 0,
    dup_hash 500, unchanged None, next_offset 500
  - R230: 0.0253 s, scanned 2,000, registered 0, dup_hash 2,000,
    unchanged 2,000, next_offset 0
  - index reports unchanged skips and one pass covers the 2,000-file ring.
- Receipt: `R:/FabricaUltima/historical/r230_assimilation_cache_29780adea94bad9a/`
  (predecessor hashes, successor hashes, RECOVERY.txt).

## Deployment status

Held in the isolated worktree through the R229 autonomy-review window
(stand-down: no live pacing, budget, exercise, scheduler, or Core edits
before the R229 review at 02:10 ET). Merge into main follows a passing
R229 review, then a full main-checkout suite and scheduled-cycle
observation of the live cache artefacts.
