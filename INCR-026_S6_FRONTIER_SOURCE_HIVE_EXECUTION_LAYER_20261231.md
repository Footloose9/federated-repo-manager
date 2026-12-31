# INCR-026 — S6: frontier / source-currentness chain and durable hive execution layer (2026-12-31)

Sixth slice of the INCR-018 assimilation plan — the dependency chain named in INCR-025 as
the blocker for everything after S5. Prototype inputs: Project Brain control plane checkout
`C:/Users/iamhu/OpenClaw/project-brain-control-plane` (HEAD 82268637).  Every module is a
verbatim copy with a provenance header and only its import paths changed to the FU
`Core/coordination` package; every ported prototype test passes with only import paths /
`patch(...)` targets rewritten.

## Ported modules (`Core/coordination/`, 29 new files)

**Currentness / frontier chain**
`frontier_authority.py` (security), `dependencies.py`, `ready_work_source.py`,
`current_source_state_bundle.py`, `hive_catalog_source_guard.py`, `knowledge_frontier.py`,
`task_lease_frontier.py`, `authorization.py`, `work_replenishment.py`,
`completion_replenishment_driver.py`, `portfolio_intent_liveness.py`,
`frontier_evaluation_result.py`, `runtime_epoch_attachment_projection.py`,
`session_clerical_projection.py`, `work_intent_presence_binding.py`.

**Durable store / bridge / presence**
`sqlite_store.py` (`ProjectBrainStore`), `local_coordination_bridge.py`,
`worker_presence_sidecar.py`, `worker_presence.py` (prototype store version — FU's own
presence ledger is `workers.py`), `worker_presence_enforcement.py`,
`universal_worker_presence.py`.

**Hive execution layer**
`configured_hive_provider.py`, `provider_connection_manager.py`, `json_stdio_provider.py`,
`local_hive_service.py` (`run_local_hive_service_cycle`), `local_hive_execution_loop.py`,
`persistent_hive_execution.py`.

**Typed worker return (prototype, store-backed)**
`worker_return.py` — `record_worker_return` with the exact TASK/LEASE/frontier custody
evaluation, evidence SHA-256 check, runtime-epoch manifest attachment and SQLite store
mutation.  This supersedes the FU-adapted `worker_returns.py` (INCR-024) for flows that
have a real store-backed frontier/TASK/LEASE; `worker_returns.py` stays the baton-ledger
flow for the estate ledger.

**Host resources**
`windows_host_resources.py` (`observe_windows_host_resources`).

All 49 modules are exported from `Core.coordination.__init__`.

## Tests (all ported, all green)

- New to this slice: `test_frontier_authority`, `test_ready_work_source`,
  `test_current_source_state_bundle`, `test_local_hive_service`,
  `test_local_hive_execution_loop`, `test_persistent_hive_execution`,
  `test_configured_hive_provider`, `test_worker_return`, `test_worker_presence_sidecar`,
  `test_local_coordination_bridge`, `test_worker_presence_enforcement`,
  `test_worker_presence`, `test_task_lease_frontier`, `test_knowledge_frontier`,
  `test_work_replenishment`, `test_windows_host_resources`,
  `test_universal_worker_presence`, `test_work_intent_presence_binding`,
  `test_session_clerical_projection`, `test_completion_replenishment_driver`,
  `test_portfolio_intent_liveness` → **175 passed** across these files (26 + 64 + 85).
- `Tests/test_hive_catalog_source_guard.py` — FU-written (the prototype test file needs the
  full service fixture): **3 passed** — BROKER material-lineage pass is coordination-only;
  not-qualified / catalog main mismatch / inactive binding refused; CURRENT_SOURCE_STATE_BUNDLE
  pass is bounded-read-only; stale bundle main, forged content-bound ref, wrong subject
  scope and unsupported schema refused.
- Broad coordination selection over `Tests` (`-k "coordination or workers or … or hive or
  frontier or …"`): **252 passed, 2 subtests passed**.
- Note: for `Tests/test_current_source_state_bundle.py` one in-test `import` and for the
  two `unittest.mock.patch("src…")` test files the module path was rewritten too.

## What this unlocks (next, in dependency order)

1. **`hive_catalog_source_guard` prototype test** — now possible with the ported
   `LocalHiveServiceTests` fixture; and the store-backed `local_hive_service` cycle can be
   driven against a live estate SQLite store (`ProjectBrainStore`).
2. **FU catalog builder** — materialise `PB_PORTFOLIO_READY_WORK_CATALOG_V1` + currentness
   observation from the FU estate (batons/scope claims/ledger) so `plan_local_hive` can run
   a real cycle against `engine_state/`.
3. **Coordinator lease kernel on the store** — prototype `coordinator_lease_controller`
   store path vs the FU `coordinator_leases.py` ledger (already ported); reconcile into
   one durable store-backed lease table (`ProjectBrainStore` has lease records for
   `worker_return`).
4. **HUD / godmode visibility** for the coordination layer (writers_lease_bound exists;
   add worker presence, baton counts, hive slots, frontier currentness).
5. **Parallel worker sessions** — with leases, scope claims, batons, presence, and the hive
   planner/executor ported, the estate can run multiple non-colliding worker slots; the
   remaining gap is wiring the FU dispatcher (steward needs → baton → presence → plan →
   execute → typed return).

## Honest notes

- Ported prototype modules are self-contained copies; they do not implicitly replace the
  FU-native ledger modules (`workers.py`, `batons.py`, `scope_leases.py`,
  `worker_returns.py`).  Where both exist the docstrings state which is authoritative for
  which flow.
- Windows host resource observation uses ctypes/psutil-like stdlib probing; the ported
  test passes on this host.
