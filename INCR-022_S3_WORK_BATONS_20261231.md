# INCR-022 — S3: work batons — ledger, continuity (checkpoint/release/resume), fork/join (2026-12-31)

Third slice of the INCR-018 assimilation plan.  Prototype inputs: Project Brain control
plane checkout `C:/Users/iamhu/OpenClaw/project-brain-control-plane` (HEAD 82268637) —
`src/core/baton_decomposition.py` and `src/core/baton_continuity.py` + the
`PB_WORK_BATON_V1` shape of `baton_child_tasks.py`.

## Ported verbatim

- **`Core/coordination/baton_decomposition.py`** — the prototype file with a provenance
  header only: `PB_BATON_DECOMPOSITION_PLAN_V1`, `PB_WORK_BATON_V1`,
  `PB_BATON_JOIN_BARRIER_V1`, `PB_BATON_JOIN_EVALUATION_V1`; `plan_baton_decomposition`,
  `evaluate_baton_join`; every validation order and fail-closed reason unchanged.
- **`Tests/test_baton_decomposition.py`** — the prototype's own 11 tests, import path
  adjusted → **11 passed**.

## New: `Core/coordination/batons.py` — the FU baton ledger & continuity

The prototype binds batons to its brain store TASK/LEASE rows and worker check-in
contract; Fabrica Ultima keeps the same schemas and transition semantics on one JSON
ledger `engine_state/baton_state.json` (schema `fabrica.baton_state.v1`, lock
`baton_state.lock` via the shared `driver_leases._LedgerLock`):

- **Baton shape** (`make_baton`): `PB_WORK_BATON_V1` with work_id, objective,
  collision_scopes, required_capabilities, authority_prerequisites, bounded_context_refs,
  completion_criteria, evidence_requirement, checkpoint_requirement,
  temporary_role_expectation; always `offer_grants_authority: False`,
  `authority_effect: NONE`, `control_plane_effect: COORDINATION_ONLY`; deterministic
  `baton_id` (`PB_WORK_BATON:<sha>`).
- **Lifecycle** (schema `PB_BATON_CONTINUITY_TRANSITION_V1`):
  `open_baton` (OPEN) → `activate(worker)` (ACTIVE, own holder; OPEN **or FORK_CANDIDATE**)
  → `checkpoint(worker, data, note)` (appends a checkpoint, `checkpoint_ref`, stays ACTIVE)
  → `release_for_handoff(worker, checkpoint_ref?)` (RELEASED_FOR_HANDOFF, pinned to the
  latest checkpoint; `HANDOFF_IDENTITY_INCOMPLETE` without one) → `resume(worker)`
  (distinct replacement worker required: `REPLACEMENT_WORKER_MUST_BE_DISTINCT`;
  keeps checkpoint_ref; `resume_count`/`handoff_count` continuity counters) →
  `complete(worker, result_ref)` (COMPLETE) or `cancel`.
  Refusals keep prototype-style reasons (`BATON_NOT_FOUND`, `BATON_NOT_OPEN`,
  `BATON_NOT_ACTIVE`, `BATON_NOT_RELEASED`, `LEASE_WORKER_MISMATCH`, `RESULT_REF_REQUIRED`).
- **Fork / join**: `decompose(parent_id, child_specs, join_condition=None)` runs the ported
  plan over the stored parent baton, records child batons (stage `FORK_CANDIDATE`, parent
  link in `fork_join`) and the join barrier in `plans[parent_id]`, sets the parent's
  `fork_join` PARENT block; a fail-closed plan is passed through unchanged (nothing
  recorded). `child_returns(es, parent_id)` builds the ported `child_returns` payload from
  the ledger's COMPLETE children; `join(parent_id, returns=None)` runs
  `evaluate_baton_join` (JOIN_PENDING → JOIN_READY, never implies parent completion) and
  records `join_condition_verified` on JOIN_READY.
- Read views: `status()` (counts by stage, baton summaries, plans), `get(baton_id)`.
- No lease and no authority are created here (scope claims stay in `scope_leases`).

## CLI (`python -B -m Core.recomposition baton …`)

`--action status|show|open|activate|checkpoint|release|resume|complete|cancel|decompose|join`
with `--baton-id`, `--worker`, `--work-id`, `--objective`, `--scope`/`--capability`/
`--criteria`/`--context`, `--note`, `--result-ref`, `--checkpoint-file`, `--specs-file`;
fail-closed results exit 1.

## Verification

- `Tests/test_batons.py` **5 passed** (baton shape/no authority; full
  open→activate→checkpoint→release→(same-worker refused)→resume→complete lifecycle and
  continuity counters; all refusals; decompose → children recorded → JOIN_PENDING →
  complete children → JOIN_READY recorded; invalid child spec fails closed with nothing
  recorded) + ported `Tests/test_baton_decomposition.py` **11 passed** → 16.
- Focused set (batons, baton_decomposition, coordination_leases, scope_leases,
  scope_intents, steward) → **79 passed**.
- Live CLI smoke on the estate: opened a baton for work_id `INCR-022`
  (`PB_WORK_BATON:74fd8cd23ff9f6…`), activate (`hermes:s3`), checkpoint, release for
  handoff, resume by the same worker → refused `REPLACEMENT_WORKER_MUST_BE_DISTINCT`,
  resume by `codex:next` → `BATON_RESUMED`; status `counts {ACTIVE: 1}` (completed after
  this commit with `result_ref = commit hash`).

## Follow-ups

- Port the store-coupled parts of the prototype `baton_continuity` / `baton_child_tasks`
  (TASK/LEASE store rows, worker check-in validation) once S4 lands the worker presence /
  dispatch model — the FU ledger already carries the same continuity semantics.
- Wire the baton ledger into the HUD / trace-gap (optional visibility).
- S4: worker presence/capacity/dispatch (presence registry, capacity, work field,
  ready dispatch, portfolio broker, typed worker returns) → then S5 hive supervisor.
