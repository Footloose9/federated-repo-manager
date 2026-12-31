# INCR-029 — Adversarial review at S6 close and next recovery priorities (2026-12-31)

Read-only review of what the S1–S6 recovery actually integrated versus what it only ported,
measured against the live estate and against the Project Brain prototype (`C:/Users/iamhu/
OpenClaw/project-brain-control-plane`, HEAD 82268637).  Machine ledger of every prototype
module: `Knowledge/PB_ASSIMILATION_LEDGER_20261231.json` (243 modules, per-module cluster /
ported / reachable / prototype-test flag).  No code changed by this review.

## 1. What is true right now (snapshot 2026-12-31T13:05Z)

- `Core/coordination/` holds **52 modules**; **8 FU files import it** (`cli`, `cycle_check`,
  `godmode`, `scope_intents`, `steward_batons`, `suite`, `trace_gap`,
  `engine_state/estate_operating_hud`).  Following imports transitively, **25 modules are
  reachable from FU entry points; 27 are not** (only their own tests exercise them).
- Prototype inventory: **243 modules** under `src/`; **41 ported by name** (incl. aliases
  `check_in → worker_check_in`, `interface → worker_interface`), **202 unported**, of which
  **144 have every `src.*` dependency already ported** (mechanically portable today).
- Live steward run (background, pid 22072): opened **`STEWARD_ACTION:suite`** baton (ACTIVE,
  holder `steward:fu`), presence `steward:fu` ACTIVE, `suite_run.lock` held by pytest pid
  22988.  This is the first live pass through the INCR-028 bridge; it settles on suite exit
  (typed return on rc 0, checkpoint on rc 1).
- Last completed full suite (`test_run.json` 11:54:53Z): **1234 tests, 1233 passed, 1
  failed** — `Tests/test_custodian.py::TestRelocate::test_source_gone_destination_present_
  still_needs_junction` (junction-relocation race; the documented flake class under estate
  load — isolation verdict pending).
- `trace_gap.json`: `ok true`, gaps `G05 source_newer_than_stamp`, `G07 one_root_drift`;
  verification non-PASS: `suite_green UNKNOWN` (suite in flight), `github_estate_mirrored
  FAIL`, `one_root_one_runtime PARTIAL`, `self_drive_steward PARTIAL`, `self_healing
  PARTIAL` — a non-converged window while the suite and a parallel cycle are running, not a
  code verdict.

### Prototype clusters (243 modules)

| cluster | total | ported | reachable from FU | unported |
|---|---|---|---|---|
| baton_dispatch_task (batons, dispatch, claims, workers, foreman) | 46 | 16 | 6 | 30 |
| frontier_goal_scheduler (goals, frontier loop, work graph/taxonomy) | 47 | 5 | 0 | 42 |
| hive_execution_runtime (hive, store, provider, epoch, watcher) | 29 | 14 | 5 | 15 |
| memory_epistemic_awareness | 27 | 0 | 0 | 27 |
| autonomy_validation (validation pipeline, evidence, autonomy) | 24 | 0 | 0 | 24 |
| product_portal_commercial (M5–M7 product surface, portal, commercial) | 34 | 0 | 0 | 34 |
| human_gates_support | 15 | 0 | 0 | 15 |
| other | 21 | 6 | 4 | 15 |

## 2. Adversarial findings (severity ordered)

**F1 [HIGH] Port ≠ assimilation — two parallel worlds, one inert.**
27 of 52 coordination modules are unreachable from any FU entry point: `authorization`,
`completion_replenishment_driver`, `current_source_state_bundle`, `dependencies`,
`frontier_authority`, `frontier_evaluation_result`, `hive_catalog_source_guard`,
`knowledge_frontier`, `local_coordination_bridge`, `local_hive_execution_loop`,
`local_hive_service`, `persistent_hive_execution`, `portfolio_intent_liveness`,
`ready_work_source`, `runtime_epoch_attachment_projection`, `session_clerical_projection`,
`task_claims`, `task_lease_frontier`, `universal_worker_presence`, `windows_host_resources`,
`work_field`, `work_intent_presence_binding`, `work_replenishment`, `worker_presence`,
`worker_presence_enforcement`, `worker_presence_sidecar`, `worker_return`.
The store-backed prototype world (`ProjectBrainStore` SQLite) exists only for its tests;
the live estate runs the JSON-ledger world (`batons`, `workers`, `scope_leases`,
`worker_returns`, `driver_leases`).  Every further port deepens this museum, and "ported"
currently overstates integration.  *Repair:* publish assimilation debt (reachable vs
ported) as a live metric; require every new port to name its FU entry point in the same
increment; decide wire / supersede / retire per dead module.

**F2 [HIGH] Dispatch authority is caller-supplied.**
`estate_catalog.build_catalog` sets `authority_state: ALLOW` solely when the caller passes
`granted_capabilities` strings; nothing in FU produces those grants, and the prototype's
producer (`frontier_implement_grant_transition`, human-gated, frontier-version scoped) is
unported.  FU does have its own grant semantics (`Core/recomposition/authority.py`: a
self-grant is a recorded application of the owner's standing authorization, never new
authority), but `estate_catalog` does not read it.  The prototype itself warns that a
caller-supplied ALLOW proves nothing.  *Repair:* make `estate_catalog` take grant evidence
from FU authority (or port the frontier grant transition behind the human gate), and record
the grant refs in the catalog record.

**F3 [HIGH] The frontier loop is not operational.**
42 of 47 frontier/goal/scheduler modules are unported (`goals`, `frontier_projection`,
`frontier_persistence`, `frontier_scheduler`, `frontier_event_processor`, `control`,
`frontier_result_reconciliation`, `frontier_terminal_reconciliation`, `goal_closure_*`,
`milestone_frontier_materialization`, `work_graph_analysis`, `work_landscape_projection`,
`work_taxonomy`, `work_priority_preference`, `stratified_work_field`, …).  The ported
pieces (`knowledge_frontier`, `dependencies`, `ready_work_source`, `work_replenishment`,
`frontier_authority`) are dead.  "Frontier discovery" today derives only from steward needs
and the HUD — there is no goal→dependency→frontier→scheduler→event→reconcile loop in FU.

**F4 [MED] Baton / dispatch claim gap.**
`batons.py` is a ledger with manual lifecycle plus the hive capsule path (activate → typed
return); the prototype's durable claim transitions are unported (`baton_continuity` with
check-point/release/resume custody, `baton_child_tasks` + `baton_child_task_apply` child
TASK materialisation, `dispatch_claim_transition` / `dispatch_claim_apply`,
`dispatch_baton`, `task_terminal_reconciliation`).  Consequence: hive capsules create no
durable TASK/work-lease claim; scope leases exist only when an actor calls
`scope_intents.claim`, not when work is dispatched.

**F5 [MED] `hive_cycle` has no scheduler or real provider registered.**
`hive_cycle` is reachable only through the CLI (`hive --action run-cycle`); no steward
action or cycle hook triggers it.  `provider_from_registry` is wired, but the estate has no
provider connection registry file, so a live run is echo-only until one is configured.

**F6 [MED] Criterion fragility on a clean tree.**
`coordination_ledgers_reconciled` FAILs when `baton_state.json` / `scope_lease_state.json`
are absent; on a fresh checkout that has never run the new subsystems the criterion fails
for "never used", not "unreconciled".  Same trait as `writers_lease_bound` (G14) from S1.
Worth an explicit not-yet-initialised semantics or lazy creation.

**F7 [MED] Duplicate semantics = drift surface.**
Worker presence (`workers.py` JSON ledger vs `worker_presence.py` store + sidecar SQLite),
typed return (`worker_returns.py` baton ledger vs `worker_return.py` store),
coordination projection (`scope_intents._projection` vs `session_clerical_projection`),
baton lifecycle (`batons.py` ledger vs `baton_decomposition` + unported `baton_continuity`).
Docstrings name the flow each serves, but nothing enforces a canon.  A declared canon
table with a machine check is the zero-drift remedy.

**F8 [LOW] Custodian junction flake.**
One failure in 1234 under load (`test_source_gone_destination_present_still_needs_
junction`), consistent with the documented timing/filesystem flake class; isolation verdict
pending.

**F9 [INFO] Snapshot churn.**
`G05`/`G07` and the PARTIAL/UNKNOWN verification entries are freshness verdicts during an
in-flight suite and parallel cycle, not defects.

## 3. Coverage and classification of the 202 unported prototype modules

**Mechanically portable now (144):** all `src.*` dependencies are already in
`Core/coordination` (or stdlib).  Largest: `project_subtree_seed_apply` (907),
`epistemic_awareness` (814), `worker_focus_memory` (740), `project_milestone_completion`
(711), `baton_child_tasks` (595), `runtime_coordination_watcher` (554), `capsules` (525),
`frontier_implement_grant_transition` (514), `autonomous_change_executor` (464),
`goal_closure_transition` (446), `milestone_frontier_materialization` (435),
`work_landscape_projection` (426), `worker_continuity` (367), `worker_reselection` (335),
`baton_continuity` (310), `work_graph_analysis` (307), `foreman_orchestrator` (280),
`frontier_result_reconciliation` (279), `session_continuation` (247),
`evidence_custody` (173), `goals` (152), `frontier_projection` (94), …

**Candidate order of recovery (necessity-ranked):**

- **A. Reconcile first (small, makes the rest honest)** — A1 assimilation-debt metric
  (ledger in `engine_state` + HUD field + informational godmode/trace-gap evidence);
  A2 canon table for F7 duplicates; A3 fresh-tree semantics for F6.
- **B. S7 — frontier loop** (`goals`, `frontier_projection`, `frontier_persistence`,
  `frontier_scheduler`, `frontier_event_processor`, `control`,
  `frontier_result_reconciliation`, `frontier_terminal_reconciliation`): the missing
  "discover the frontier" machine; connects the already-ported `knowledge_frontier`,
  `dependencies`, `frontier_authority`.  Must land with an FU entry point (CLI/HUD status +
  criterion) — otherwise it becomes more debt.
- **C. S8 — dispatch claims + durable baton continuity** (`baton_continuity`,
  `baton_child_tasks`, `baton_child_task_apply`, `baton_handoff_apply`,
  `dispatch_claim_transition`, `dispatch_claim_apply`, `dispatch_baton`,
  `task_terminal_reconciliation`) **together with a grant producer** (port
  `frontier_implement_grant_transition` or bind `Core/recomposition/authority.py`): real
  dispatch must be lease/claim-bound and authority-sourced (F2, F4).
- **D. S9 — foreman orchestration** (`foreman_orchestrator`, `foreman_control_loop`,
  `foreman_promotion_decision`, `foreman_promotion_pipeline`, `foreman_failure_recovery`,
  `foreman_work_priority`, `foreman_coordination_integration`) as the supervisor layer over
  hive + steward.
- **E. S10 — validation & evidence** (`evidence_custody`, `local_evidence_store`,
  `local_evidence_discovery`, `local_validation_job_projection`,
  `autonomous_validation_pipeline`, `autonomous_validation_handoff`,
  `autonomous_change_executor`, `local_autonomy_dogfood`, `native_candidate_verification`).
- **F. S11 — worker continuity / adaptation / SDK** (`worker_continuity`,
  `worker_reselection`, `worker_role_adaptation`, `role_adaptive_worker_checkin`,
  `root_first_worker_selection`, `service_owned_presence`, `capsules`, `worker_sdk`,
  `retry_cancellation`, `state_cursor`, `trace_context`,
  `adaptive_memory_orchestration`, `worker_focus_memory`, `catalog_bound_worker_focus_bridge`).
- **G. S12 — memory & epistemic** (`memory_projection`, `memory_governor`,
  `epistemic_awareness`, `metacognitive_self_model`, `epistemic_integrity`,
  `session_continuation`, `awareness_continuity_composition`).
- **H. S13 — work topology / prioritisation** (`work_graph_analysis`,
  `work_landscape_projection`, `work_taxonomy`, `work_priority_preference`,
  `work_graph_store_projection`, `stratified_work_field`, `project_milestone_completion`,
  `goal_closure_dependencies/transition/work_source`, `ready_work_catalog_composition`).

**Deprioritise / likely retire without porting (no FU consumer; PB-product- or
PB-genesis-specific):** `product_portal_commercial` cluster (34: `local_alpha_*`,
`private_beta*`, `commercial_*`, `portal_*`, `local_developer_portal` (2996 lines),
`soho_*`, `operator_actions`, `human_gate_decision`, `candidate_*`, `product_profiles`,
`managed_brain_service_topology`, …); `runtime_epoch_*` genesis/redecision modules
(FU has its own continuation/witness/owner gate); `vault`/`key_*`/`crypto_provider`/
`sqlcipher_container` security-storage (FU has its own protected-effect/rollback floor);
`agentic_hatch/runtime`; `hyperfabric_*`; `brain_network_protocol`.  Each stays recorded in
the ledger with `ported: false` so the omission is visible rather than silent.

## 4. Next increment (recommended)

**INCR-030 = A1 + S7**: assimilation-debt metric (reachable/ported, ledger written to
`engine_state/pb_assimilation_ledger.json`, HUD `coordination_layer.assimilation` +
trace-gap evidence) **and** the S7 frontier chain ported with one FU entry point
(`frontier --action status|run` or similar) that reads a real FU goal/frontier ledger and
surfaces in HUD/godmode — immediately followed by **S8 with the grant producer** before any
live hive dispatch is allowed to claim ALLOW.

## 5. This review changed nothing

Read-only: no code edits, no ledger writes other than the new
`Knowledge/PB_ASSIMILATION_LEDGER_20261231.json` artifact and this record.
