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

## 5. Steward loop wiring — `Core/coordination/hive_cycle.run_cycle` (first working chain)

`run_cycle(es, hive_id, cycle_id, current_main_ref, provider, subject_id, domain_id,
granted_capabilities, priorities, projection, max_active_slots, dry_run, presence_ttl_s,
context_materializer, max_executions, now_utc)` wires the whole chain on the FU estate:

1. `hive.plan_from_estate` — baton-ledger catalog (OPEN/FORK_CANDIDATE batons) + ACTIVE
   presence slots + scope-intent projection → ported `plan_local_hive` capsules;
2. for each capsule: registers a derived hive-slot presence (`PB_WORKER:HIVE:<hive>:<slot>`,
   deterministic check-in from the capsule: domain, capabilities, providers, TTL), activates
   the source baton for that worker (`OPEN`/`FORK_CANDIDATE` → `ACTIVE`), executes the
   capsule with the ported `execute_hive_capsule` over the supplied provider (default
   context materializer = capsule context refs as PROJECT_PRIVATE items, content = the ref
   string — never invents file content; a real `context_materializer` may be passed), then
   records the FU typed return (`worker_returns.record_worker_return`, `result_ref =
   capsule:<execution_result_id>`, evidence = execution id + answer SHA-256) which completes
   the baton and attaches the return.
3. Result `FABRICA_HIVE_CYCLE_RESULT_V1`: PASS when every planned capsule executed and its
   return recorded; PARTIAL when some row failed (row status names the step:
   `NO_SOURCE_BATON`, `PRESENCE_REFUSED`, `ACTIVATION_REFUSED`, `BATON_NOT_AVAILABLE`,
   `EXECUTION_REFUSED`, `EXECUTION_EXCEPTION`, `RETURN_REFUSED`); `FAIL_CLOSED` on plan
   failure or missing provider; `PLAN_ONLY` on dry_run.
4. CLI: `python -B -m Core.recomposition hive --action run-cycle --main-ref <ref>
   --provider echo [--dry-run --hive-id --cycle-id --domain --grant --max-slots]`. Only the
   deterministic `EchoProvider` is wired to the CLI; any other provider fails closed
   `PROVIDER_UNSUPPORTED` until the configured provider registry is wired to `run_cycle`.

Tests `Tests/test_hive_cycle.py` **3 passed**: dry run plans without mutation; missing
provider fails closed; full cycle with `EchoProvider` → PASS, 2 executed, 2 returned,
batons COMPLETE with `result_ref capsule:…`, `worker_returns.status` count 2, registry
shows 4 presences (2 base + 2 derived hive-slot workers). Live CLI dry run on the estate:
`plan_status PASS`, 0 open batons / 0 live slots → `PLAN_ONLY`.

## Still open after this slice

- Steward integration: have `Core/recomposition/steward.py` materialise one baton per
  increment from its needs and drive `hive_cycle.run_cycle` (provider choice, concurrency
  across slots, per-cycle result folded into steward_run).
- Real providers behind `run_cycle` (port `configured_hive_provider` wiring to the CLI or a
  Hermes/model provider adapter) — the ported provider modules exist; the CLI exposes echo
  only.
- HUD/godmode for hive cycles (capsules executed / returns recorded) if wanted.
