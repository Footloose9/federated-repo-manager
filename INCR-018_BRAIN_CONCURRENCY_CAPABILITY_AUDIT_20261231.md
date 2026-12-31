# INCR-018 — Brain-prototype concurrency & non-collision capability audit (2026-12-31)

Owner directive: recover the baton / lease / non-colliding-organisation capabilities built in
the prototype brains (Project Brain, Blueprint Genesis, Root Brain) that were never consumed
into Fabrica Ultima, audit everything related, and plan the assimilation so concurrent
workers cannot collide the way the 2026-12-31 suite/steward collisions did.

Machine-readable companion (58 modules, schemas + functions + prototype-test flags):
`Knowledge/PB_CONCURRENCY_CAPABILITY_AUDIT_20261231.json`.

## 1. Sources scanned

| Source | Path | State |
|---|---|---|
| Project Brain control plane (newest checkout) | `C:/Users/iamhu/OpenClaw/project-brain-control-plane` | HEAD `82268637` (2026-10-04) — 595 `.py` total, 125 in `src/core` |
| Project Brain control plane (older checkout) | `C:/Users/iamhu/Documents/RootBrainLocalGit/workspaces/Footloose9/project-brain-control-plane` | HEAD `860ca77b` (2026-09-30) |
| Project Brain canonical bare repo | `.../RootBrainLocalGit/canonical_restore_proofs/project-brain-control-plane.original-local.git` | same history |
| Brain artifacts materialised in FU | `Brains/artifacts/**` (68 files: handoffs, state, metadata) | catalogs only — **no control-plane code** |
| Blueprint Genesis R025 app | `C:/Users/iamhu/BlueprintGenesisRootBrain-R025` | installed app + state |
| Root Brain docs | `C:/Users/iamhu/Documents/ChatGPT/Root Brain` | docs/work |
| R: custody mirrors | `R:/BlueprintGenesis`, `R:/FabricaUltima` | custody dumps |
| Fabrica Ultima today | `Core/control_plane/*` (restored read models), `Core/recomposition/*` | see §3 |

The functional coordination core lives in the Project Brain checkout under `src/core`
(**58 modules** match the coordination/lease/baton/worker keywords, **50 have prototype
tests** in `tests/core/test_*.py`).

## 2. Prototype capability inventory (grouped)

**Protocol invariants (from `candidates/project-brain-v1/SKILL.md`):**
`SCHEDULE_CANDIDATE != TASK != LEASE != SPECIALIST ACTIVATION != EXECUTION AUTHORITY`;
capability ≠ authority; fail closed; specialist output is a candidate, deterministic
components lease/authorise/reject.

### A. Leases — the non-collision kernel
| Module | Role | Schema / API |
|---|---|---|
| `coordinator_lease_controller` | Coordinator-level lease state machine: classes `MASTER_WRITER`, `WORK_ITEM`, `REVIEW`; `acquire/heartbeat/release/recover`, `active_conflicts`, expiry, baseline checks | `HF_COORDINATOR_LEASE_STATE_V1` |
| `task_lease_frontier` | Task candidates → WORK_ITEM lease eligibility; `acquire_work_item_lease`, `revalidate_lease_authority`, `evaluate_execution_authority`, `register_task_candidate` | `PB_*` task/lease payloads |
| `lease_liveness` | Heartbeat, expiry evaluation, deterministic stale marking. Invariants: `LEASE_LIVENESS != EXECUTION_AUTHORITY`, `LEASE_STALE != TASK_TERMINAL`, **`STALE_LEASE != FREE_WORK_UNTIL_RECONCILED`** | `PB_BRAIN_NATIVE_LEASE_LIVENESS_V1`; `evaluate_work_item_lease_liveness`, `heartbeat_work_item_lease`, `mark_expired_…_stale`, `mark_unbounded_orphan_…_stale` |
| `task_claim_controller` | Durable task claim/advance state machine | — (`claim`, `advance`) |
| `worker_return_custody` | Exact, race-recheckable TASK/WORK_ITEM lease custody for typed worker return | `PB_EXACT_WORKER_RETURN_CUSTODY_V1` |
| `worker_return` | Epoch-safe typed return for evidence publication and work completion | `PB_TYPED_WORKER_RETURN_RESULT_V1` |

### B. Batons — the work unit and its continuity
| Module | Role | Schema |
|---|---|---|
| `baton_decomposition` | Deterministic coordination-only plan: one Work Baton → child Batons + join barrier; `plan_baton_decomposition`, `evaluate_baton_join` | `PB_WORK_BATON_V1`, `PB_BATON_DECOMPOSITION_PLAN_V1`, `PB_BATON_JOIN_BARRIER_V1` |
| `baton_continuity` | Checkpoint / release / resume for one durable baton; resumable task binding across workers; `find_resumable_task`, `release_baton_for_handoff`, `bind_resumable_task_to_worker`, `resume_released_baton` | `PB_BATON_CONTINUITY_TRANSITION_V1` |
| `baton_child_tasks` | Child TASK materialisation and claim for decomposed batons | `PB_BATON_CHILD_TASK_BRIDGE_V1` |
| `dispatch_baton` | Dispatch offer → non-authoritative baton candidate | `PB_DISPATCH_BATON_CANDIDATE_V1` |
| `dispatch_claim_transition` | Dispatch offer → durable TASK/work-lease transition | `PB_DISPATCH_CLAIM_TRANSITION_V1` |
| `dispatch_coordination` | Collision constraints for dispatch from the canonical Librarian projection | `PB_DISPATCH_COORDINATION_CONSTRAINTS_V1`, `PB_SESSION_CLERICAL_PROJECTION_V1` |

### C. Dispatch, scheduling, allocation
`ready_dispatch` (ready-work index, dispatch queue, session context envelope, dispatch
offer), `frontier_scheduler` + `knowledge_frontier` + `frontier_projection/persistence/
result_reconciliation/terminal_reconciliation/evaluation_result/event_processor`,
`worker_capacity` (`PB_WORKER_CAPACITY_EVALUATION_V1`), `work_field`
(`PB_WORK_FIELD_PROJECTION_V1`, honeycomb projection for adaptive allocation),
`stratified_work_field`, `portfolio_dispatch_broker` (Blueprint Genesis portfolio-level
broker), `root_first_worker_selection`, `root_maintenance_frontier(_service)`,
`milestone_frontier_materialization`, `local_validation_job_projection`.

### D. Worker presence / check-in
`worker_presence` (`PB_WORKER_PRESENCE_V1`, register/refresh/evaluate/stale/registry),
`worker_presence_sidecar` (`PB_WORKER_PRESENCE_REGISTRY_V1`), `role_adaptive_worker_checkin`,
`universal_worker_presence`, `service_owned_presence`, `worker_continuity` (`PB_WORKER_
CONTINUITY_DECISION_V1`), `worker_reselection`, `worker_role_adaptation`,
`worker_presence_enforcement`, `work_intent_presence_binding`.

### E. Coordination ledger, watcher, continuity
`local_coordination_bridge` (SQLite session-coordination projection), `session_clerical_
projection` (`PB_SESSION_CLERICAL_PROJECTION_V1`), `runtime_coordination_watcher`
(`PB_RUNTIME_COORDINATION_WATCH_*`), `session_continuation`
(`PB_SESSION_CONTINUATION_CAPSULE_V1`), `source_retirement_continuity`,
`awareness_continuity_composition`, `m3_continuity_evidence`,
`foreman_coordination_integration`, `foreman_lane_c_projection_handoff`.

### F. Local hive — multi-slot execution
`local_hive_service` (heartbeat/service-cycle/state), `local_hive_supervisor` (plan, worker
slot, work capsule), `local_hive_execution_loop`, `hive_capsule_executor`,
`persistent_hive_execution`, `configured_hive_provider`, `hive_catalog_source_guard`.

## 3. What Fabrica Ultima already has (and does not)

**Already restored (read-only / evidence-only models, `Core/control_plane/`):**
`blueprint_control_center` (federated read model — *projects* stale leases if handed them),
`portfolio_intent_liveness`, `resource_fabric`, `transition_assurance`, `state_synthesis`,
`capability_convergence`, `durable_learning_continuity`, `epistemic_integrity`,
`evidence_custody`, `candidate_admission`, `candidate_quarantine`,
`root_cause_effect_projection`, `trace_gap`. None of these can write lease/baton state —
they are projections over snapshots.

**Built natively in `Core/recomposition/` (not from PB):**
- single-flight pid locks: `weave._RefreshLock` (also reused as `steward_run.lock`),
  `suite` pid lock, `cycle_check._CycleLock`;
- advisory file-scope claims: `scope_intents.py` (R287) — `claim`/`release`/`check`, no
  enforcement, "not a lease";
- repair loop with spiral guards: `steward.py` (needs, backoff, streak, driver lease);
- witnesses/anchors: `witness.py` + owner Ed25519 anchor chain;
- pulse/debounce: `event_pulse.py`, `cycle_check.py`, `self_drive.py`;
- criteria & gaps: `godmode.py`, `trace_gap.py`.

**Gaps vs the prototype (the missing non-collision stack):**

| Capability | Prototype | FU today | Gap |
|---|---|---|---|
| Lease state machine (classes, TTL, heartbeat, recover, conflicts, baseline) | `coordinator_lease_controller` | pid lockfiles only | **no TTL/heartbeat/epoch/fencing; crashed holder's file looks alive only by pid reuse; no `active_conflicts`, no recover step** |
| Lease liveness & stale marking | `lease_liveness` | none (`_refreshlock` removes on release; dead pid → stolen) | **no `STALE_LEASE != FREE_WORK` rule; no unbound-orphan handling** |
| Work-item lease eligibility / acquisition / revalidation | `task_lease_frontier` | none | **no task candidate ↔ lease binding** |
| Claim transitions | `task_claim_controller`, `dispatch_claim_transition` | none | **no offer → claim → task lifecycle** |
| Baton unit / decomposition / join / continuity | `baton_*`, `dispatch_baton` | "increment" as prose only | **no durable baton record; no handoff checkpoints; no join barrier** |
| Collision constraints for dispatch | `dispatch_coordination` | advisory scope_intents only | **overlap reported but never enforced or fed into dispatch** |
| Worker presence / capacity / work field | `worker_*`, `work_field`, `ready_dispatch` | none (workers inferred by psutil cmdline in `cycle_check`) | **no registry, no capacity, no allocation field** |
| Typed worker return / custody | `worker_return`, `worker_return_custody` | none | **no epoch-safe return custody** |
| Coordination watcher / session bridge | `runtime_coordination_watcher`, `local_coordination_bridge` | event_pulse + steward needs | **no session-coordination projection or auto-rebind** |
| Local hive multi-slot execution | `local_hive_*`, `hive_capsule_executor` | single steward chain | **one slot only; no supervisor/executor** |

## 4. Assimilation plan (core outward, slice by slice)

**S1 — Lease kernel (do first).** Adopt `coordinator_lease_controller` + `lease_liveness` +
`task_lease_frontier` (+ their prototype tests) into a FU package (e.g.
`Core/coordination/coordination_leases.py` or a `Core/coordination/` package with full
provenance headers), keeping schemas. Bind our driver locks (weave refresh, suite,
steward_run, cycle_check) to a real lease ledger with holder identity, TTL, heartbeat,
recover and fencing token instead of bare pid files. Expose `leases` to the HUD, add a
trace-gap rule + godmode criterion (`all_writers_lease_bound`).
Acceptance: prototype tests ported & green; a killed holder's lease becomes STALE (not
FREE) and only recovers via `recover`; no two drivers hold `MASTER_WRITER`.

**S2 — Collision-free scope claims.** Replace advisory `scope_intents` internals with
lease-backed path claims + `dispatch_coordination` constraints: extending `claim` to return
a lease-backed claim and overlaps from `active_conflicts`; wire HUD/conflict reporting; give
concurrent Hermes/Codex workers a real claim protocol (still fail-open report unless
authority granted, per SPARTAN).
Acceptance: two claims on overlapping paths produce a deterministic conflict list; tests
ported from `test_dispatch_coordination`.

**S3 — Work batons in the steward.** Adopt `PB_WORK_BATON_V1` + `baton_decomposition` +
`baton_continuity` + `baton_child_tasks`: the increment = a paved baton with checkpoint /
release / resume, decomposition into child batons with a join barrier, child tasks.
Wire the steward's needs loop to materialise one baton per increment so a session can hand
off mid-baton (RootBrainLocalGit style) without losing authority or duplicating work.

**S4 — Worker presence, capacity, dispatch.** Adopt `worker_presence` (+ sidecar),
`worker_capacity`, `work_field`, `ready_dispatch`, `portfolio_dispatch_broker`,
`worker_return`/`worker_return_custody` → multi-worker dispatch of batons, capacity caps,
epoch-safe returns. This is what lets Hermes + Codex + scheduled drivers co-operate without
collision.

**S5 — Local hive supervisor.** Adopt `local_hive_service` / `supervisor` /
`execution_loop` / `hive_capsule_executor` / `runtime_coordination_watcher` for unattended
multi-slot local execution, with heartbeats and auto-rebind.

Provenance rule for every adopted module: keep the original schema strings + prototype
test name, add a header naming the source repo + commit `82268637`, and note where it was
adapted (e.g. `src.store.sqlite_store` → Fu's ledger/canonical_json).

## 5. Recommendation

Start with **S1 (lease kernel)** — it is small, pure (state dict in/out), has 50 sibling
prototype tests to port, and directly replaces our ad-hoc pid locks (the 2026-12-31
duplicate-steward and anchor-lag incidents are exactly lease liveness / recovery cases).
S1 also gives S2/S3 their foundation.
