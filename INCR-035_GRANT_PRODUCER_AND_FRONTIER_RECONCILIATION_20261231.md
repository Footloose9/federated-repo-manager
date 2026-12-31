# INCR-035 — FU grant producer for frontier scheduling, frontier events → reconciliation chain, event processor retired as reference (2026-12-31)

## 1. Grant producer — `frontier.fu_authority_decision()` (FU `authority.self_grant`)

`frontier.sync()` no longer evaluates the scheduler with a blanket `DENY`: each ranked item
gets its authority decision from the FU authority module, the estate's own grant producer:

| frontier kind | mapped FU effect | grant outcome |
|---|---|---|
| `RISK_SIGNAL`, `UNVERIFIED_CLAIM` | `repo.test` | ALLOW (self-grantable) |
| `INFORMATION_GAP` | `repo.read` | ALLOW (self-grantable) |
| `BLOCKED_DEPENDENCY`, `LATENT_OPPORTUNITY` | `repo.write_reversible` | ALLOW (self-grantable) |
| anything mapped to a protected effect | — | `REVIEW_REQUIRED` (owner gate; never self-granted) |
| unmapped kind | — | `DENY` |

The decision is the recorded-form `delegated_self_grant` returned by
`Core/recomposition/authority.self_grant(effect, object_id)` under the owner's standing
authorization (`STANDING_AUTHORIZATION`), deterministic and revocable — no new authority,
no widening (`widens_scope: false`).  `REVIEW_REQUIRED` (`OwnerGrantRequired`) stays the
human gate for protected effects.  Each scheduler row records `authority_decision`,
`effect`, `grant_id` and the five causal stages.

**Live**: frontier 21 items, scheduler PASS — the top items (`NEED:suite`, `NEED:one_root`,
`NEED:trace_gap`, `NEED:decide_pending_pieces`, …) are **`SCHEDULE_CANDIDATE`**, authority
`ALLOW` (`repo.write_reversible` / `repo.test`), eligible workers `["steward:fu"]` (the
steward presence in domain `fu-estate` is the compatible worker).  The estate can now
schedule its own reversible repair frontier; protected effects still require the owner.

`Tests/test_frontier.py` asserts the ALLOW decision, the `repo.test` effect, a real
`grant_id`, the five causal stages, and (no compatible worker in the bare test repo)
`BLOCKED` status.

## 2. Frontier events → terminal frontier reconciliation (hive cycle returns)

`frontier_loop.run_once` now feeds the ported reconciliation chain from executed capsules:

- a returned `FRONTIER_ITEM:` capsule writes `engine_state/frontier_events.jsonl`:
  a `WORK_COMPLETE` event (work_id, return_id, result_ref, observed_main_ref, authority
  effect NONE) and a no-follow-on `EVIDENCE_PUBLISHED` evaluation
  (`frontier_evaluation_complete: true`, `follow_on_candidates: []`, `related_refs: [work_id]`);
- a result record `engine_state/frontier_results/<work>.json` (`FU_FRONTIER_RESULT_V1`);
- then `frontier_terminal_reconciliation.reconcile_terminal_frontiers(store, events,
  current_main_ref)` runs over the frontier store and `frontier_result_reconciliation.
  reconcile_missing_frontier_results(...)` runs over the results dir;
- frontier items now carry `work_quantum = FRONTIER_ITEM:<object_id>` so the terminal
  reconciliation can match the hive completion event.

**Verified in the registry-provider test**: 1 capsule executed → 2 events written →
terminal reconciliation `RECONCILED`, `frontiers_resolved = 1` → the
`FRONTIER:FU:NEED:one_root` store object becomes `frontier_status: RESOLVED`;
result reconciliation `NO_ACTION` (empty awaiting list).  In PLAN_ONLY runs no events are
written (nothing executed).

## 3. S7 debt — `frontier_event_processor` retired as reference

`frontier_event_processor` (PB exchange-promotion pipeline, needs control /
specialist bridge / runtime-epoch context the FU estate does not produce) is declared
**reference** in `assimilation_ledger.REFERENCE_MODULES` (reason recorded in the ledger).

Debt after this slice (`assimilation --action run`): coordination **34 / 65 reachable**
(was 32), unreachable 31 = **24 active** + **7 reference**; prototype 243 → 54 ported /
189 unported / 140 portable now.  Module `frontier_scheduler`,
`frontier_terminal_reconciliation`, `frontier_result_reconciliation` are now reachable;
`frontier_event_processor`, `frontier_specialist_bridge`, `control`, `projection`,
`domain_module`, `bounded`, `bounded_context` are reference; the 24 active debt items are
the ProjectBrainStore-backed hive/service/worker-return chain (used only by its ported
tests) plus `task_claims`, `task_lease_frontier`, `runtime_epoch_attachment_projection`,
`work_field`, `windows_host_resources`, `universal_worker_presence`,
`portfolio_intent_liveness`, `current_source_state_bundle`, `ready_work_source`,
`work_replenishment`, `completion_replenishment_driver`, `worker_presence*`,
`local_coordination_bridge`, `session_clerical_projection`, `hive_catalog_source_guard`,
`local_hive_service`/`persistent_hive_execution`/`local_hive_execution_loop`,
`worker_return` — the store-backed world that has no FU entry point by design until the
store-backed flow is adopted.

## Verification

- `Tests/test_frontier.py` 4, `Tests/test_frontier_loop.py` 2 (+ reconciliation asserts),
  ported `test_frontier_terminal_reconciliation` / `test_frontier_result_reconciliation`,
  `Tests/test_assimilation_ledger.py` 3 → **24 passed** in the focused run.
- Live: `frontier --action run` (21 items, scheduler PASS: top 4 `SCHEDULE_CANDIDATE`,
  ALLOW, workers `["steward:fu"]`), `assimilation --action run` (34/65 reachable, 24 active
  + 7 reference), HUD rendered.

## Next

- Real provider registry (`engine_state/providers.json`) so the `SCHEDULE_CANDIDATE`
  frontier items are actually executed by a local adapter; then `frontier_loop` completes
  batons and the terminal reconciliation resolves the frontier items live.
- Decide the store-backed world: one FU entry point for `local_hive_service` /
  `persistent_hive_execution` / store-backed `worker_return`, or retire it as reference.
- Continue the criteria convergence audit (34 criteria currently).
