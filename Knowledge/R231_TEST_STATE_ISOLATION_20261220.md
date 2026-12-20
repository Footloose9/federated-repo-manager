# R231 — Test state isolation (2026-12-20)

## Problem (observed during R230 verification)

The full test suite constructs `AutonomousReconciliationEngine()` via
`create_system()`; `Core/autonomous_integration.py` creates
`PersistenceManager()` with no argument, and the default state base is the live
checkout (`C:/Users/iamhu/FabricaUltima/engine_state`). Running the suite
therefore read and wrote live engine state and stalled for >285 s at
`test_system.TestSystemFacade.test_create_system` while restoring the large
live state. R230's verification had to wrap `PersistenceManager.__init__`
externally to keep tests isolated; that wrapper was a workaround, not a fix.

## Change (test-only; no Core edit)

- New `Tests/_test_state.py`: creates a per-process temp base
  (`fabrica_test_state_*`), registers `atexit` cleanup, and wraps
  `Core.persistence_manager.PersistenceManager.__init__` so a default
  construction uses the temp base while explicit `base_path` arguments pass
  through unchanged.
- Every test module that constructs an engine (`create_system(`,
  `AutonomousReconciliationEngine(`, or `PersistenceManager(`) imports
  `_test_state` at module top: 10 existing modules plus the new regression spec.
- New `Tests/test_state_isolation.py`:
  - `test_default_persistence_manager_does_not_use_live_state`
  - `test_modules_that_construct_engines_import_state_isolation`

## TDD evidence

- RED: `pytest -q Tests/test_state_isolation.py` → `2 failed` (default
  PersistenceManager pointed at live `engine_state`; 10 modules missing the
  isolation import).
- GREEN: `pytest -q Tests/test_state_isolation.py` → `2 passed`.

## Verification

- Direct `python -B -m unittest discover -s Tests -v` in the R231 worktree
  (no external wrapper): **255 tests, OK, 133.0 s**.
- Live `engine_state/` files (`cycle_count.json`, `self_drive_status.json`,
  `assimilation_cursor.json`, `self_drive_scheduler.log`) byte-identical
  before/after the suite (sha256/size match; cycle_count remained 240).
- Explicit-base tests (`test_assimilation_cursor_persistence.py`,
  `test_self_drive.py`) continue to pass through the wrapper unchanged.

## Closure (2026-12-20 ~04:13 ET)
- Merged `r231-test-isolation` into `main` as `f846533` (`--no-ff`, branch commit `af07a5d`), on top of `522f60f`.
- Main-checkout verification via direct `python -B -m unittest discover -s Tests -v` with no external wrapper: **255 tests, OK, 38.5 s** (0 failures/errors).
- Live `engine_state` files (`cycle_count.json`, `self_drive_status.json`, `assimilation_cursor.json`, `self_drive_scheduler.log`) byte-identical before/after the suite.
- No `Core/` files changed; rollback = `git revert -m 1 f846533`.
