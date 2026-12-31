# INCR-036 — Unreachable debt fully decided (active 0, reference 31), closure-proof frontier reconciliation, provider execution guard (2026-12-31)

## 1. Store-backed world declared reference — every unreachable module now has a decision

The 24 remaining active-debt modules were the ProjectBrainStore-backed world.  They are
superseded on the FU estate by the ledger-native modules and are now declared **reference**
in `assimilation_ledger.REFERENCE_MODULES` (reason per module, in the ledger):

- store-backed durable hive / runtime → superseded by `frontier_loop` + `hive_cycle` + `hive`:
  `local_hive_service`, `local_hive_execution_loop`, `persistent_hive_execution`,
  `local_coordination_bridge`, `worker_presence_sidecar`, `worker_presence_enforcement`,
  `universal_worker_presence`, `worker_presence`, `session_clerical_projection`,
  `runtime_epoch_attachment_projection`, `windows_host_resources`,
  `work_intent_presence_binding`;
- store-backed claims / returns / replenishment → superseded by `scope_leases`, `workers`,
  `worker_returns`, `lease_reconcile`, `estate_catalog`, `frontier_loop`:
  `task_claims`, `task_lease_frontier`, `worker_return`, `frontier_authority`,
  `frontier_evaluation_result`, `hive_catalog_source_guard`, `current_source_state_bundle`,
  `ready_work_source`, `work_replenishment`, `completion_replenishment_driver`,
  `portfolio_intent_liveness`, `work_field`.

Result (`assimilation --action run`): coordination **34 / 65 reachable**, unreachable 31 =
**0 active + 31 reference** (was 24 active + 7 reference); prototype 243 → 54 ported / 189
unported / 140 portable now.  The reference modules stay ported and tested here; none is
undecided or silently unreachable.  HUD rendered with `unreachable 31 = active 0 + reference 31`.

## 2. Provider execution guard — an answer provider never closes a repair item

- `frontier_loop.run_once`: when a provider registry exists **and** OPEN `FRONTIER_ITEM:*`
  repair batons are queued, execution is deferred (`provider.kind = registry_deferred`,
  status PLAN_ONLY, reason `REPAIR_FRONTIER_ITEMS_NEED_STEWARD_EXECUTOR`): a repair need is
  closed only when the steward action actually clears it, never by an LLM text answer.
- Generic (non-repair) work batons still execute normally with the registry provider
  (test: `WORK:X` capsule executed by a real stdio adapter, 1 returned, baton COMPLETE).
- No provider registry is shipped on the estate (`engine_state/providers.json` absent) —
  decision recorded, not faked: an echo/LLM adapter would make batons look complete without
  work.

## 3. Closure-proof frontier reconciliation (moved to the closure point)

`frontier.materialise` — when a `FRONTIER_ITEM:*` baton's item is no longer in the frontier
snapshot (i.e. the need was actually cleared) — cancels the baton **and** writes the
`WORK_COMPLETE` + no-follow-on `EVIDENCE_PUBLISHED` events to
`engine_state/frontier_events.jsonl`, then runs `frontier_terminal_reconciliation.
reconcile_terminal_frontiers` (resolves the `FRONTIER_ITEM` object in the frontier store)
and `frontier_result_reconciliation.reconcile_missing_frontier_results` over
`engine_state/frontier_results/`.

Verified in `Tests/test_frontier.py`: resolving 4 inputs → sync + materialise cancels 4
batons, writes 8 events, terminal reconciliation `RECONCILED` with `frontiers_resolved = 4`,
and the `FRONTIER:FU:NEED:suite` / `FRONTIER:FU:GAP:G05` store objects become
`frontier_status: RESOLVED`; result reconciliation `NO_ACTION`/`PASS`.

## 4. Criteria

No change this pass — 34 criteria; the audit found no further exact duplicates and the
remaining candidates (`local_language_model_bridge`, `small_concept_model_synced`,
`adaptive_criteria`, `definitive_definitions_integrated`, …) each check a distinct surface.

## Verification

- Focused set: `Tests/test_frontier.py`, `Tests/test_frontier_loop.py`,
  ported `test_frontier_terminal_reconciliation` / `test_frontier_result_reconciliation`,
  `Tests/test_assimilation_ledger.py`, `Tests/test_steward.py` → **39 passed** (71.74 s).
- Live: `frontier_loop.run_once` → PLAN_ONLY, 21 frontier items, 5 batons opened, presence
  ACTIVE, provider none; assimilation debt 34/65 reachable, active 0, reference 31; HUD
  rendered.

## Next

- The frontier queue now holds one baton per open item (7 + 5 opened); the steward action
  path is the executor — let the steward work through the queued `FRONTIER_ITEM` NEED/CALL
  actions via `STEWARD_ACTION:<action>` mapping (one queue, one executor).
- Real provider registry for generic answer capsules (when an operator configures one).
- Optional: fold remaining criteria that restate level meaning; 34 currently.
