# INCR-031 — S7 frontier chain ported and wired as the FU estate frontier; uninitialised ledgers no longer block godmode (2026-12-31)

Second half of INCR-030. Pulled the Project Brain frontier chain (13 modules, closure
resolved automatically), gave it a real FU entry point, and — per the owner's ruling that a
missing subsystem must not veto the software's own work — made uninitialised coordination
ledgers non-blocking in godmode and trace-gap.

## 1. S7 modules ported verbatim (`Core/coordination/`, provenance headers only)

`goals`, `frontier_projection`, `frontier_persistence`, `frontier_scheduler`,
`frontier_event_processor`, `frontier_result_reconciliation`,
`frontier_terminal_reconciliation`, `control`, `frontier_specialist_bridge`, `projection`,
`domain_module`, `bounded_context`, `bounded` — closure computed from the seed seven plus
`control`'s/bootstrap's deps (`frontier_specialist_bridge`, `projection`, `domain_module`,
`bounded_context`, `bounded`). Exported from `Core.coordination` (65 modules).

Ported prototype tests: `test_frontier_result_reconciliation`,
`test_frontier_terminal_reconciliation`, `test_frontier_specialist_bridge`,
`test_bootstrap_control`, `test_exchange_frontier_event_processor`,
`test_frontier_goals_dependencies_scheduler` → **30 passed** (with the earlier frontier
files: 63 in the focused run). `test_domain_module` was not ported: its fixture is the
prototype's `registry/domain-modules-v1.json` + `registry/specialists-v1.json` pointing at
the unported `hyperfabric_xrpl` specialist — out of scope, the module itself is ported.

## 2. FU entry point — `Core/recomposition/frontier.py` (`FU_FRONTIER_R001`)

`sync(repo)` (read-only inputs, deterministic, writes only its own store/state):

1. **inputs**: `engine_state/steward.json` (`needs`), `engine_state/trace_gap.json`
   (`gaps`, non-PASS `verification`), the baton ledger (`OPEN` / `FORK_CANDIDATE` batons);
2. **GOAL** `GOAL:FU_ESTATE_CONVERGENCE` (`goals.goal_object`, kind
   `CORE_CONSTITUTIONAL_INVARIANT`, success criteria = steward needs cleared + trace-gap
   gaps cleared + godmode tally all PASS, provenance = the three snapshots);
3. **FRONTIER_ITEMs** (`knowledge_frontier.frontier_object`) with deterministic ids
   `FRONTIER:FU:<NEED|GAP|CRITERION|BATON>:<key>` and per-kind value-vector presets over
   all 13 `VALUE_DIMENSIONS`:
   steward need → `RISK_SIGNAL` when its evidence reports failing tests else
   `BLOCKED_DEPENDENCY`; trace gap → `INFORMATION_GAP`; non-PASS criterion →
   `UNVERIFIED_CLAIM`; ready baton → `LATENT_OPPORTUNITY`;
4. **persist + project**: `ProjectBrainStore(engine_state/frontier_store.db)` (initialised)
   with `frontier_persistence.persist_goal` / `persist_frontier_item`; read back with
   `load_frontier_projection`; the authority-scoped durable projection
   (`frontier_projection.resolve_durable_frontier_projections`, RETRIEVE-gated) is
   exercised and recorded under `durable_projection` (authority decision + visible count);
5. **rank**: `knowledge_frontier.classify_value` band + the scheduler's priority-tuple
   order (band rank, time_sensitivity, dependency_leverage, goal_relevance, decision_impact,
   conflict_resolution_value, cross_domain_unlock_value, −costs, reversibility);
6. **state**: `engine_state/frontier_state.json` (`fabrica.frontier_state.v1`) — goal,
   counts by kind, ranked items (band, statement, provenance), `top` ids,
   `store_object_count`, `store_history_count` (superseded items kept by the store),
   `projection_digest`, `authority_effect NONE`.

`status(repo)` reads the state back (present / fresh ≤ 24 h / item_count / counts / top /
digest). CLI: `python -B -m Core.recomposition frontier --action status|run`. HUD:
`coordination_layer.frontier` (`present/fresh/item_count/counts/top`) + a `Frontier:` line
in `## Coordination layer (S5/S6)`.

**Live run**: `frontier --action run` → `ok true`, **14 open items**
(`BLOCKED_DEPENDENCY 7`, `UNVERIFIED_CLAIM 5`, `INFORMATION_GAP 2`), top
`FRONTIER:FU:NEED:suite`, `NEED:one_root`, `NEED:trace_gap`,
`NEED:decide_pending_pieces`, `NEED:godmode` (all `HIGH` band), store 15 objects
(1 GOAL + 14 items); HUD shows the same numbers.

`Tests/test_frontier.py` **3 passed**: sync builds goal + 5 typed items, persists 6 store
objects, ranks HIGH before MEDIUM, `missing_in_store == []`, idempotent re-sync keeps the
projection digest and store count; resolved inputs shrink the current frontier to 1 while
the store keeps 6 (history 5); an empty repo syncs a goal with 0 items and `status` on a
bare `engine_state` reports `present=False`.

## 3. A3 — an uninitialised coordination ledger is not drift (owner ruling)

- `godmode.writers_lease_bound`: no ledger yet → **PASS** with `uninitialised: true` and the
  note (was FAIL); present → unchanged (PASS / PARTIAL on stale or unbonded).
- `godmode.coordination_ledgers_reconciled`: absent baton / scope-lease ledgers are listed
  under `uninitialised`, not `errors`; errors still apply to present-but-invalid ledgers;
  pending stale candidates / unreconciled leases still make it PARTIAL.
- `trace_gap.detect`: rules **G14 / G15** skip an absent ledger instead of emitting
  `snapshot_missing`.
- `Tests/test_coordination_fresh_tree.py` **1 passed** (fresh tree → no G14/G15 gap, rule
  table still carries both); `Tests/test_godmode.py` full evaluation **6 passed** (4:35).

## Debt ledger after S7 (`assimilation --action run`)

coordination **65 modules → 31 reachable / 34 unreachable** (was 52 / 25 / 27);
prototype **243 → 54 ported / 189 unported / 140 portable now**, 21 reachable from FU.
New S7 modules still listed as debt (no FU consumer yet): `bounded`, `bounded_context`,
`control`, `domain_module`, `frontier_event_processor`, `frontier_result_reconciliation`,
`frontier_scheduler`, `frontier_specialist_bridge`, `frontier_terminal_reconciliation`,
`projection` — they need an event stream / results directory / specialist registry that
the FU estate does not yet produce; they stay visible in the ledger rather than being
called wired.

## Verification summary

- S7 ported prototype tests: **30 passed** (6 files); `Tests/test_frontier.py` 3;
  `Tests/test_coordination_fresh_tree.py` 1; focused frontier/trace/coordination set
  **63 passed**; `Tests/test_godmode.py` **6 passed**.
- Live: `frontier --action run` (14 items, store 15 objects), `assimilation --action run`
  (numbers above), HUD render carries `frontier` + `assimilation`.
- Suite is stale again (watched `.py` changed) and will re-run through the steward; R278
  fix from INCR-030 part 1 is in place.

## Next

- Feed ranked frontier items into baton creation / `hive_plan_from_estate` so frontier →
  baton → hive cycle is one queue (then `frontier_scheduler` usage becomes real).
- Wire the remaining S7 debt modules (event stream + results dir + specialist registry) or
  record them as retired-by-decision.
- Bigger convergence of godmode criteria / fidelity definitions as requested: next review
  pass to reduce duplicated/legacy criteria and let the root-kernel semantics drive them.
