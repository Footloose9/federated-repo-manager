# R238 — Durable Executable Proof (closure)

Date: 2026-12-20

## Problem
Restored morphisms were rehydrated with `transfer_function=lambda x: x  # placeholder`
(`Core/persistence_manager.py:542`), so no proof could survive a restart and every
fresh independent acceptance pass would reject restored work. The placeholder also
misrepresented provenance.

## Change
- `Core/mathematics/transfer_spec.py` (new): data-only `fu-transfer-spec-v1` declarative
  spec (`prefix`/`suffix` affine string template). `compile_spec()` validates and compiles;
  stored specs are never code and no pickle/`str(function)` is evaluated.
- `Core/mathematics/deep_cross_transfer.py`, `Core/autonomous_integration.py`,
  `Core/cloud_glory_augmenter.py`: generated morphisms now carry a declarative
  `transfer_spec` in metadata and a matching executable transform.
- `Core/persistence_manager.py`: `_rehydrate_morphism()` rebuilds transforms from specs on
  load; spec-less legacy morphisms are permanently marked
  `acceptance_state=rejected`, `acceptance_reason=no_recoverable_spec`,
  `provenance=unrehydratable`, `proven=False`; `_revalidate_rehydrated()` re-runs
  independent acceptance on rehydrated accepted morphisms and demotes any that fail.
- `Tests/test_r238_durable_executable_proof.py` (new): fresh-process proof (save → new
  process → load → re-evaluate), tampered-spec demotion, legacy rejection, generated-spec
  coverage.

## Verification
- Worktree suite: 291 passed. Main isolated suite: **291 passed in 59.2s**.
- Merge: `f2f41f6` (branch commit `39a426f`).
- Live five-root cycle: **cycle 309** (`cycle_count.json`), status `last_error: null`,
  `proven_morphisms: 0`, `measured_fidelity: 0.0`. No accepted rehydrated morphs existed
  to revalidate; the path is proven by the new fresh-process tests.
- Scheduled task `BlueprintGenesis-M001-SelfDrive-Autonomous` is **Ready** and carries all
  five assimilation roots (Core, Scripts, Tests, Knowledge, Root Brain).
- Path index: 277,222 rows, 277,222 unique paths, 0 duplicates. 1,468 hashless entries
  (1,451 zero-byte files, 16 one-/two-byte files, 1 128,001-byte entry) recorded for
  follow-up reconciliation.
- Custody receipt (4 preimages, main-matched hashes, RECOVERY.txt with owner-approval
  language): `R:/FabricaUltima/historical/r238_durable_executable_proof_1048036f0beb721f/`.

## Honest status
`proven_morphisms` remains 0 and `measured_fidelity` 0.0. R238 makes proof durable; it
does not yet create a task-grounded route to establish proof (R239) or controlled
hypothesis birth (R240).
