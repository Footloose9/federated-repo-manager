# INCR-023 — S4: worker presence ledger, capacity, work field, ready dispatch and check-in (2026-12-31)

Fourth slice of the INCR-018 assimilation plan. Prototype inputs: Project Brain control
plane checkout `C:/Users/iamhu/OpenClaw/project-brain-control-plane` (HEAD 82268637) —
`src/core/worker_presence.py`, `worker_capacity.py`, `work_field.py`, `ready_dispatch.py`,
`worker_return_custody.py`, `src/workers/check_in.py`.

## Verbatim prototype ports (`Core/coordination/`)

| Module | Prototype file | Tests |
|---|---|---|
| `worker_capacity.py` | `src/core/worker_capacity.py` — `evaluate_worker_capacity` (`PB_WORKER_CAPACITY_EVALUATION_V1`) | `Tests/test_worker_capacity.py` (ported) |
| `work_field.py` | `src/core/work_field.py` — `project_work_field` (`PB_WORK_FIELD_PROJECTION_V1`, honeycomb bundle regions) | `Tests/test_work_field.py` (ported) |
| `ready_dispatch.py` | `src/core/ready_dispatch.py` — ready-work index, dispatch queue, session context envelope, dispatch offer | `Tests/test_ready_dispatch.py` (ported) |
| `worker_return_custody.py` | `src/core/worker_return_custody.py` — `evaluate_exact_worker_return_custody` (`PB_EXACT_WORKER_RETURN_CUSTODY_V1`) | covered by S4 follow-ups |
| `worker_check_in.py` | `src/workers/check_in.py` — `validate_worker_check_in` (`PB_WORKER_CHECK_IN_V1`), `scheduler_worker_registry`, `dispatch_check_in` | used by `workers` |

Each file carries a provenance comment header; code, schema strings, validation order and
fail-closed reasons are unchanged.  The ported prototype tests pass unmodified apart from
the import path (**17 passed**).

## New: `Core/coordination/workers.py` — FU worker-presence ledger

The prototype persists presence in the brain store; Fabrica Ultima keeps the same object
shape on one JSON ledger `engine_state/worker_state.json` (schema
`fabrica.worker_state.v1`; lock `worker_state.lock`; append-only `events` list) with the
prototype's exact rules and reasons:

- `register_or_refresh(worker_check_in, subject_id, domain_id, heartbeat_at_utc,
  expires_at_utc, capacity_profile)` — validates the check-in via the ported
  `worker_check_in.validate_worker_check_in`, checks identity/expiry/capacity-profile
  (`PRESENCE_IDENTITY_INCOMPLETE`, `PRESENCE_TIMESTAMP_INVALID`,
  `PRESENCE_EXPIRY_MUST_BE_FUTURE`, `CAPACITY_PROFILE_WORKER_MISMATCH`,
  `MAX_ACTIVE_BATONS_INVALID`, `MAX_MUTATING_BATONS_INVALID`), scope-collision refusals
  (`WORKER_PRESENCE_SCOPE_COLLISION`), stores the presence object (`PB_WORKER_PRESENCE_V1`
  shape: worker/session/process ids, domain_scope, supported_capabilities, dispatch_mode,
  constraints, available_providers, max_active/max_mutating batons, heartbeat/expires,
  presence_status ACTIVE, authority_granted False, specialist_activation False,
  execution_authority False), returns `ACTIVE` with `presence_id` =
  `PB_WORKER_PRESENCE:<sha>`.
- `evaluate(worker_id, now_utc)` — read-only: `ABSENT` / `ACTIVE` (dispatch_eligible true)
  / `STALE_RECOVERY_CANDIDATE` (expired, `dispatch_eligible` false) / `STALE`; timestamp
  failures fail closed.
- `mark_expired_stale(worker_id, now_utc, observed_main_ref)` — explicit reconciliation:
  only a STALE_RECOVERY_CANDIDATE can be marked (`WORKER_PRESENCE_NOT_EXPIRED` otherwise);
  sets presence_status STALE, appends a `PB_SESSION_COORDINATION_EVENT_V1`
  `WORK_BLOCKED` event with deterministic `event_id` (`PB_COORD_EVENT:<sha>`), returns
  `WORKER_MARKED_STALE` (worker_authority_revoked False, lease_reassignment_performed
  False).
- `registry(now_utc)` — `PB_WORKER_PRESENCE_REGISTRY_V1` PASS: current workers,
  stale_workers, stale_recovery_candidates, worker_count.
- `profile(worker_id)` and `capacity(worker_id, active_batons, requested_mutation_class)` —
  the stored presence profile feeds the ported `evaluate_worker_capacity`
  (`CAPACITY_AVAILABLE` / `CAPACITY_FULL`; absent presence → `WORKER_PRESENCE_ABSENT`).
- `status()` — ledger summary (worker_count, worker ids, stale candidates, event count).

## Verification

- `Tests/test_workers.py` **4 passed** — register → evaluate ACTIVE → registry → capacity
  available/full/read-only; absent worker; expiry → STALE_RECOVERY_CANDIDATE → explicit
  stale mark + event + status; refusals (not expired, reference required, invalid
  check-in, profile mismatch, expiry ordering, max_mutating > max_active, scope collision).
- Ported prototype tests `Tests/test_worker_capacity.py`, `test_work_field.py`,
  `test_ready_dispatch.py` → **17 passed**.
- Focused set (workers, worker_capacity, work_field, ready_dispatch, batons,
  baton_decomposition, scope_leases, coordination_leases, steward) → **86 passed**.
- Live smoke on the estate: registered `hermes:s4-smoke` (expires in 4 s) → `ACTIVE`,
  registry worker_count 1 → after expiry `STALE_RECOVERY_CANDIDATE` → `mark_expired_stale`
  → `WORKER_MARKED_STALE` with `PB_COORD_EVENT:4a29a422e…`; ledger `worker_count 0`,
  `events 1`.

## Still open in S4 / next

- `portfolio_dispatch_broker.py` port (needs `workers.dispatch_check_in` +
  `ready_dispatch` + `dispatch_coordination` — all now present) and the store-coupled
  `worker_return.py` typed return flow (the custody evaluator is already ported);
  `worker_presence_sidecar` (SQLite registry) / `universal_worker_presence` /
  `service_owned_presence` not yet ported.
- Surface worker presence in the HUD (like `writers_lease_bound`) and a godmode criterion
  if the owner wants it; wire baton dispatch to the presence registry.
- **S5 — local hive supervisor** (multi-slot execution) remains.
