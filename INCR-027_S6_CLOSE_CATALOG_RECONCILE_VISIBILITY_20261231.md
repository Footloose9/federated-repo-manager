# INCR-027 — S6 close: guard integration tests, FU estate catalog → hive plan, unified lease reconcile, coordination visibility (2026-12-31)

Closes items 1–4 of the INCR-026 next list; item 5 (steward loop wiring) is the remaining
step and is specified at the end.

## 1. Prototype guard integration tests ported (item 1)

`Tests/test_hive_catalog_source_guard_integration.py` — the prototype
`tests/core/test_hive_catalog_source_guard.py` with only import paths changed
(`src.core.*` → `Core.coordination.*`, `tests.core.test_local_hive_service` →
`test_local_hive_service`, the ported `LocalHiveServiceTests` fixture). Exercises
`run_local_hive_service_cycle` against a real `ProjectBrainStore` SQLite database with the
bound source-currentness contract: stale bundle refused before planning/store writes
(`HIVE_SOURCE_BUNDLE_MAIN_STALE`, `HIVE_BOUND_CURRENT_SOURCE_UNQUALIFIED`), missing
observation refused, catalog rebind refused before currentness, current bundle plans
normally, ready-work material lineage checked. → **20 passed**.

## 2. FU estate catalog + live plan (item 2)

- **`Core/coordination/estate_catalog.py`** — `build_catalog(es, current_main_ref,
  domain_id, priorities, granted_capabilities, stages)` materialises
  `PB_PORTFOLIO_READY_WORK_CATALOG_V1` from the FU baton ledger: every `OPEN` /
  `FORK_CANDIDATE` baton is one work record (`readiness READY`, `occupation_state FREE`,
  capability/context/completion/collision read from the baton, `work_quantum = work_id`,
  `provenance_refs = [baton_id]`, deterministic `catalog_id`, `source_state_ref` from the
  ledger state version + record ids). **Never invents authority**: `authority_state ALLOW`
  only when all of the baton's `authority_prerequisites` appear in the caller-supplied
  `granted_capabilities`; otherwise `DENY` (and a record with dependencies is
  `BLOCKED/UNSATISFIED`). `ACTIVE`, `RELEASED_FOR_HANDOFF`, `COMPLETE`, `CANCELLED`
  batons are not offered.
- **`hive.plan_from_estate(es, hive_id, cycle_id, current_main_ref, worker_slots=None,
  domain_id, granted_capabilities, priorities, projection=None, max_active_slots=None)`** —
  one local-hive plan from live ledgers: estate catalog + presence slots
  (`slots_from_state`, only ACTIVE workers) + scope-intent projection → ported
  `plan_local_hive`.
- CLI: `python -B -m Core.recomposition hive --action plan-estate --main-ref <ref>
  [--hive-id --cycle-id --domain --grant --max-slots]` (fail-closed exits 1).
- `Tests/test_estate_catalog.py` **2 passed**: catalog offers only open batons, DENY → ALLOW
  with grant, deterministic id; `plan_from_estate` with two live presence workers, two
  non-colliding batons and an empty projection → `PASS`, `capsule_count 2`, capsules
  `["WORK:A","WORK:B"]`, `authority_granted False`, `provider_calls_performed False`; no
  presence at a later time → no slots.

## 3. Unified lease reconcile (item 3)

**`Core/coordination/lease_reconcile.py`** — read-only view over the three lease surfaces:
`driver_leases` (S1 ledger), `scope_leases` (S2 ledger) and prototype store-backed `LEASE`
objects in a `ProjectBrainStore` SQLite DB (`list_objects(object_types=["LEASE"])`, counts
by `lease_status`). `reconcile(es, store_db=None, now=None)` → `FU_LEASE_RECONCILE_V1`
with active/stale per ledger, store counts, `unreconciled` entries (stale driver/scope
leases awaiting explicit recovery) and `ok`; `status()` is the compact summary.
`Tests/test_lease_reconcile.py` **3 passed** (empty ok; stale scope + driver ledgers
reported unreconciled; store lease objects counted).

## 4. Coordination visibility (item 4)

- **HUD** (`engine_state/estate_operating_hud.py`): `_coordination_layer_view()` → model
  `coordination_layer` (workers registry summary + stale candidates + events; baton stage
  counts, open ready batons, plans; scope-lease ledger state/active paths/stale; lease
  reconcile summary; live hive slots) rendered as `## Coordination layer (S5/S6)`.
  Live render: workers 0 active (2 events), batons `{COMPLETE: 2}`, scope claims 0,
  reconcile ok true, hive slots 0.
- **godmode**: new criterion **`coordination_ledgers_reconciled`** (L2 FUNCTIONING, GROUP):
  PASS = worker registry PASS, baton ledger present, scope-lease ledger present, reconcile
  engine present, no stale presence candidate and no unreconciled lease; PARTIAL = ledgers
  readable but stale entries await explicit recovery; FAIL = any ledger missing/unreadable.
- **trace-gap**: new rule **G15** `worker_state.json → coordination_ledgers_reconciled`
  (engine `Core.coordination.lease_reconcile`), gap kind `coordination_ledger_unreconciled`.
  `detect()` now has 15 rules.
- **Live reconciliation**: the leftover smoke presence `hermes:s4-return-smoke` was expired
  → `mark_expired_stale(observed_main_ref="main:S6-reconcile")` → `WORKER_MARKED_STALE`
  (events 2, registry count 0, stale candidates []); reconcile ok true.

## Verification

- New/ported tests in this slice: guard integration **20**, estate_catalog **2**,
  lease_reconcile **3**.
- Focused set (lease_reconcile, estate_catalog, hive, guard ×2, local_hive_supervisor,
  trace_gap, estate_operating_hud, hud_presence, scope_intents, scope_leases,
  coordination_leases, workers, batons, baton_decomposition) → **122 passed**.
- `Tests/test_godmode.py` full evaluation → **6 passed** (5:08).
- `trace_gap.detect()` → 15 rules; at check time the only gaps were transient from
  concurrent worker activity (G05/G07 weave digest drift, G14 vanished on re-read when the
  cycle lease completed) — G15 had no gap.

## Remaining: item 5 — steward loop wiring (next)

Chain to wire: steward need → baton (`batons.open_baton` with the need's objective/scopes)
→ presence slot (`workers.register_or_refresh` or existing session presence) →
`hive.plan_from_estate` → capsule execution (`hive_capsule_executor.execute_hive_capsule`
over a real provider) → `worker_returns.record_worker_return` (or store-backed
`worker_return.record_worker_return`) → baton COMPLETE → steward need cleared. Needs the
hive worker identity question resolved (capsule check-in worker_id
`PB_WORKER:HIVE:<hive>:<slot>` vs presence ledger worker_id `worker:<actor>`) — plan:
register a hive slot presence derived from the slot's source presence for the cycle, or
make `slots_from_state` emit check-ins consistent with the presence worker_id. Then a
`Core/coordination/hive_cycle.py` `run_cycle()` + CLI `hive --action run-cycle` and
steward integration.
