# R235 — Determinism, Sweep Anchors, Truthful Reconciliation, Pre-Persistence Redaction

Date: 2026-12-20. Branch `r235-determinism-reconciliation` merged at `7c386be` on base `d7927a3`.

## What changed

1. **Deterministic morphism fidelity.** New `Core/determinism.py` exposes `stable_unit_interval(*parts)` (SHA-256 first 8 bytes as a 64-bit fraction in [0,1)). Both `hash(c1.name + c2.name)`-derived fidelity expressions in `Core/autonomous_integration.py` now use it. Identical inputs produce identical fidelity across processes and `PYTHONHASHSEED` values. Morphism input is also sorted by `(faculty, name)` in `build_semantic_morphisms` so pair selection is input-order independent.
2. **Sweep anchor.** `resolve_sweep_start(candidates, sweep_after)` uses `bisect_right` on the sorted candidate list with wraparound. `assimilate(..., sweep_after=...)` resolves its start position by last processed path, so insertions/deletions before the cursor neither skip nor repeat work. `stats` reports `next_offset` and `sweep_after`. `assimilation_cursor.json` persists `sweep_after`, and `self_drive` restores and passes it.
3. **Truthful counters.** `assimilate()` now distinguishes `vanished` (stat failed) and `unreadable` (`distill` returned `DISTILL_UNREADABLE`), only `empty` for genuinely blank files, and never indexes vanished/unreadable paths. `reconcile_assimilation(engine)` is a read-only report over the four stores (store records/hashes, path index rows/empty rows, unindexed candidates, hash drift both directions, Assimilation-faculty capabilities vs store keys).
4. **Redaction before persistence.** `redact_text` and `redact_structure` strip sensitive keys recursively and replace credential-shaped substrings (key/value pairs, Bearer tokens, `sk-`, GitHub, AWS, Slack, private-key blocks) before any record enters the store; title/source_path also redacted. Redaction is applied again to the final body.

## Verification

- R235 spec: `Ran 9 tests ... OK` in worktree (determinism across subprocesses, sweep anchor insertion/delete/wrap coverage, vanished/unreadable accounting, four-store reconciliation, pre-persistence redaction).
- Worktree full suite: `Ran 270 tests in 76.437s OK`.
- Main isolated suite after merge: `Ran 270 tests in 89.600s OK` (`SUITE_RESULT tests=270 failures=0 errors=0 skipped=0 ok=True`).
- Live cycle 295 ran after merge (56.2 s wall, 55.0 s engine): cursor `225905` with `sweep_after` populated, `enum_passes 58`, estate `230121 files`, assimilation `+1 knowledge caps (scanned 20000, dup 19947, unchanged 19947)` in `0.953s`.
- Live read-only reconciliation (cycle 295): store 130,089 records / 130,089 distinct hashes; path index 228,959 paths / 228,959 rows / 866 empty rows / 130,086 distinct hashes; candidates 230,121 with 1,162 unindexed; store-hashes-missing-index 22; index-hashes-missing-store 19; Assimilation capabilities 137,002 vs store 130,089 → 6,916 capabilities-without-store, 3 store-without-capability.

## Honest limits / next rounds

- `reconcile_assimilation` reports drift; it does not mutate stores. The 6,916 orphaned capabilities and 19 stale index hashes remain open for a subsequent cleanup round.
- Redaction covers key/value and credential-shaped text in this process; it is not a substitute for secret scanning of pre-existing records.
- R236 (real content extraction: `.py`, `Core/`, `Scripts/`, `Tests/`, `Docs/`, full-file hash + chunk offsets, claims/citations, redaction before persistence) and R237 (concept closure, retire synthetic exercise-probe fidelity masquerade, independent morphism acceptance check) remain queued.
- Custody: preimages under `R:/FabricaUltima/historical/r235_determinism_reconciliation_6bf81d7abb1ed9e9/.predecessor/`; post-implementation hashes in `ADDENDUM_R235_POST_IMPLEMENTATION.md`. Do not apply without owner approval.
