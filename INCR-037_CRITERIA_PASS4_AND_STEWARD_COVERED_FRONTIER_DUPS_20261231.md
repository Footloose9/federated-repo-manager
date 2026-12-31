# INCR-037 — Criteria convergence pass 4 (35 → 33, 9 → 8 levels) and steward-covered frontier dups (2026-12-31)

## 1. Criteria convergence — pass 4

Two more pairs that only restated each other were folded:

- **`self_drive_steward` folded into `self_healing`** — both read the same `steward.status`
  facts (`present`, `fresh`, `ok`, `converged`, `actions_ok >= 1`, `converged_runs >= 1`).
  One criterion now asks "does the system itself detect stale state, drive the repair chain
  without being told what to run, and report inconsistencies it repairs"; the redundant
  `L5 SELF_DIRECTED` level was merged with `SELF_HEALING`, and the levels renumbered
  **L1…L8** (FOUNDATION, FUNCTIONING, ESTATE_CONSUMED, SELF_PERFECTION, SELF_AUDIT,
  SELF_HEALING, DEFINITIVE_DEFINITIONS_INTEGRATION, ADAPTIVE_CRITERIA).
- **`estate_every_piece_decided` folded into `estate_disposition_mapped`** — the ledger
  piece-decision counts (`decided_subjects`, `distinct_hashes`, `pending_pieces`) are now
  part of the census-disposition criterion: `FAIL` when the decision ledger is unknown or
  has pending pieces, `PASS` when ledger complete and census dispositions ok, `PARTIAL`
  when the ledger is complete but the census map is stale/incomplete.
- A concurrently added criterion (`witness_chain_anchored`, with the deception work from the
  parallel worker, now in the same `godmode.py`) was placed in **L5 SELF_AUDIT** so every
  criterion still belongs to exactly one level.

Result: **33 criteria**, 8 levels, every criterion in exactly one level, `GROUP` 29.
Progression: 38 → 37 → 35 → 34 → (witness added 35) → **33**.
`Tests/test_godmode.py` full evaluation → **6 passed** (2:55).

## 2. Steward-covered frontier duplicates are cancelled

`frontier.materialise` reconcile loop now distinguishes two fates for an OPEN
`FRONTIER_ITEM:*` baton:

- **item left the frontier snapshot** → cancel (`frontier_item_closed`) and write the
  closure events → terminal reconciliation resolves the store object (unchanged);
- **item still open but covered by a live `STEWARD_ACTION:<action>` baton** (same repair
  action) → cancel the duplicate (`covered_by_steward_action`) **without** any closure event
  (the item is not resolved; the steward's own baton owns the work).

`Tests/test_frontier.py` new test asserts the duplicate `FRONTIER_ITEM:FRONTIER:FU:NEED:suite`
baton is cancelled with 0 events written while `NEED:godmode` stays OPEN; existing
open/reconcile test still passes (closure wins over coverage when the item is gone).

## 3. Live state

- `frontier --action materialise --limit 2`: 31 frontier items (grew with the parallel
  deception/G16 work), opened 1, **cancelled 1 duplicate** (steward-covered), 30 skipped.
- HUD rendered.

## Verification

- `Tests/test_frontier.py` (5), `Tests/test_frontier_loop.py` (3), `Tests/test_trace_gap.py`
  → **12 passed**; `Tests/test_godmode.py` → **6 passed**.
- Live materialise run above; HUD rendered.
