# INCR-039 — Steward works the frontier queue live: converged estate, 7 frontier objects resolved (2026-12-31)

## What ran

The steward was driven live through its needs chain in two bounded `steward --action run` calls
(one was cut short by the tool's 590 s foreground limit during the `godmode` action; its
pidfile was stale, the dead holder was confirmed via `driver_leases.pid_alive` and the lock
was removed cleanly):

- run A (killed at 590 s): `trace_gap`, `suite` (no-op / fresh), `trace_gap`, `trace_gap` no-op,
  `decide_pending_pieces` (pending 11 → 0), `consume` (216 → all), `godmode` started;
- run B: `outward`, `hud`, `anchor` → **`converged True`, `needs_after []`, `ok` true**.

## Frontier queue effects observed live

- Baton ledger after convergence: **COMPLETE 16, CANCELLED 14, OPEN 7** (was 15 OPEN repair
  batons + others).  The 14 cancelled are the `FRONTIER_ITEM:*` repair duplicates superseded
  by completed steward actions (or by items gone from the snapshot, with closure events).
- Frontier store (`engine_state/frontier_store.db`): 35 `FRONTIER_ITEM` objects,
  **7 `RESOLVED` / 28 OPEN** — the closure-driven `WORK_COMPLETE` + `EVIDENCE_PUBLISHED`
  events produced by `frontier.materialise` and reconciled by
  `frontier_terminal_reconciliation.reconcile_terminal_frontiers` resolved 7 items live.
- After the steward converged, a fresh `frontier --action run` shows **10 items**
  (`LATENT_OPPORTUNITY 7` = the remaining ready batons, `UNVERIFIED_CLAIM 3`), scheduler PASS,
  top 3 `SCHEDULE_CANDIDATE` (authority ALLOW via `authority.self_grant`, eligible worker
  `steward:fu`).  Steward needs are again non-empty because this increment edited
  `steward.py`/`frontier.py` (suite stale) — the normal next-cycle behaviour.

## Fix — steward `frontier_loop` summary keys

The steward's `steward_run` summary collapsed the loop result through a dict comprehension
with a repeated `"cycle"` key (logged `{'cycle': 0, 'materialise': 3, 'status': 'PLAN_ONLY'}`
instead of the opened/cancelled counts and cycle status).  Replaced with an explicit summary:
`{status, opened, cancelled, cycle_status, capsules, returned, reason}`.

## Verification

- `Tests/test_steward.py`, `Tests/test_steward_batons.py`, `Tests/test_frontier.py`,
  `Tests/test_frontier_loop.py` → **28 passed** (48.89 s).
- Live: steward `converged True` / `needs_after []`; batons COMPLETE 16 / CANCELLED 14 /
  OPEN 7; frontier store 7 RESOLVED; fresh frontier 10 items, scheduler PASS.
