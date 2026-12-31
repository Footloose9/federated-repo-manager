# INCR-025 — S5: local hive supervisor — multi-slot non-colliding planning + capsule executor (2026-12-31)

Fifth slice of the INCR-018 assimilation plan. Prototype inputs: Project Brain control
plane checkout `C:/Users/iamhu/OpenClaw/project-brain-control-plane` (HEAD 82268637) —
`src/core/local_hive_supervisor.py`, `src/core/hive_capsule_executor.py`,
`src/workers/interface.py`.

## Verbatim prototype ports (`Core/coordination/`)

| Module | Prototype file | Tests (ported) |
|---|---|---|
| `local_hive_supervisor.py` | `src/core/local_hive_supervisor.py` — `plan_local_hive` (`PB_LOCAL_HIVE_PLAN_V1`), `PB_LOCAL_HIVE_WORK_CAPSULE_V1`, `PB_LOCAL_HIVE_WORKER_SLOT_V1`; slots validated, each accepted offer folded into the in-cycle projection so later slots never get colliding work, terminal work retired from the catalog, capsules carry bounded context and no authority; only the `portfolio_dispatch_broker` import path changed | `Tests/test_local_hive_supervisor.py` → **12 passed** |
| `hive_capsule_executor.py` | `src/core/hive_capsule_executor.py` — `build_capsule_prompt`, `execute_hive_capsule` (capsule → `WorkerRequest` → provider, fail-closed on scope/capability mismatch) | `Tests/test_hive_capsule_executor.py` → **9 passed (+2 subtests)** |
| `worker_interface.py` | `src/workers/interface.py` — `WorkerScope` / `WorkerRequest` / `WorkerResult`, `ModelProvider` protocol, `validate_context`, `run_worker`, `EchoProvider` | exercised by the capsule executor tests |

## New: `Core/coordination/hive.py` — FU glue from the live ledgers

- `slots_from_state(es, now_utc, max_slots=None)` — one `PB_LOCAL_HIVE_WORKER_SLOT_V1` per
  **ACTIVE** worker presence in `engine_state/worker_state.json` (expired / stale rows
  excluded, deterministic worker_id order); kind `REASONING_PROVIDER_NEUTRAL` for workers
  with advertised capabilities; incomplete rows are skipped. The produced slots pass the
  planner's `_validate_slot`.
- `slot_from_presence(row, slot_kind?, privacy_locality?)` — explicit single-row builder.
- `project_from_scope_intents(base)` — the live scope-intent ledger as
  `PB_SESSION_CLERICAL_PROJECTION_V1` (new public `scope_intents.projection(base)`), the
  planner's coordination input.
- `plan(**kwargs)` — pass-through to `local_hive_supervisor.plan_local_hive`.

## CLI

`python -B -m Core.recomposition hive --action slots` — live slots from the presence
ledger; `--action plan --input plan.json` — runs the ported `plan_local_hive(**input)`
(fail-closed exits 1).

## Verification

- `Tests/test_hive.py` **3 passed** — slots from state (only active, ordered, capped),
  incomplete presence rows refused, scope-intent projection for the planner.
- Ported prototype tests: supervisor **12**, capsule executor **9** → **21 passed**.
- Focused set (hive, local_hive_supervisor, hive_capsule_executor, workers,
  worker_returns, portfolio_dispatch_broker, scope_intents, scope_leases,
  coordination_leases, batons) → **97 passed (+2 subtests)**.
- Live CLI: `hive --action slots` on the estate → `{"engine": "HIVE_R001", "slots": []}` —
  correct: the two earlier smoke presences have expired (one STALE, one
  STALE_RECOVERY_CANDIDATE) so no slot is offered.

## Remaining (honest scope)

The prototype's durable execution layer needs pieces not yet in FU — deliberately not
invented here:
- `local_hive_execution_loop.py`, `persistent_hive_execution.py`, `local_hive_service.py`
  (cycle loop, commit/reconcile against the SQLite brain store, presence sidecar,
  `LocalCoordinationBridge`), `configured_hive_provider.py` / `json_stdio_provider.py`
  (provider registry), `worker_presence_sidecar.py`, `hive_catalog_source_guard.py` +
  `ready_work_source` / `current_source_state_bundle` / `frontier_authority` (source
  currentness + frontier authority model).
- FU-side next candidates: port `current_source_state_bundle` + `hive_catalog_source_guard`
  once the current-source bundle model lands; wire `hive.slots_from_state` + a FU catalog
  builder (from batons/ready work) into a live dispatch cycle; HUD/godmode visibility for
  presence + hive slots.
