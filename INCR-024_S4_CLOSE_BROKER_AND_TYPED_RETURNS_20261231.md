# INCR-024 — S4 close: portfolio dispatch broker port and typed worker return flow (2026-12-31)

Closes the S4 items left open in `INCR-023`. Prototype inputs: Project Brain control plane
checkout `C:/Users/iamhu/OpenClaw/project-brain-control-plane` (HEAD 82268637) —
`src/core/portfolio_dispatch_broker.py`, `src/core/worker_return.py`.

## 1. `Core/coordination/portfolio_dispatch_broker.py` — prototype port

Copied verbatim except the three import paths (now the FU coordination package):
`apply_coordination_constraints` (S2 port), `ready_dispatch` builders (S4 port),
`dispatch_check_in` / `validate_worker_check_in` (S4 port). `offer_portfolio_work`,
`build_portfolio_work_intent_event`; schemas `PB_PORTFOLIO_DISPATCH_BROKER_RESULT_V1`,
`PB_PORTFOLIO_READY_WORK_CATALOG_V1`, `PB_PORTFOLIO_CATALOG_CURRENTNESS_OBSERVATION_V1`.
- **`Tests/test_portfolio_dispatch_broker.py`** — the prototype's own 14 tests, imports
  adjusted → **14 passed**.

## 2. `Core/coordination/worker_returns.py` — typed worker return flow (FU adaptation)

The prototype `worker_return.py` wraps custody evaluation over TASK/LEASE store rows, a
runtime-epoch manifest and a frontier authority grant and commits the mutation in one
SQLite transaction; that store does not exist in Fabrica Ultima yet. The FU flow keeps the
same result schema (`PB_TYPED_WORKER_RETURN_RESULT_V1`) and payload schema
(`PB_TYPED_WORKER_RETURN_V1`) on the FU work unit — the baton — and the FU worker identity
check — the presence ledger:

`record_worker_return(es, baton_id, worker, result_ref, evidence_refs, artifacts?,
summary?, now_utc?, dry_run?, custody_view?)`
1. worker presence must evaluate **ACTIVE** at return time (`workers.evaluate`) — ABSENT /
   STALE / STALE_RECOVERY_CANDIDATE → `WORKER_PRESENCE_NOT_ACTIVE` (with presence_status);
2. baton must exist, be ACTIVE (OPEN / FORK_CANDIDATE → `BATON_NOT_ACTIVE`, COMPLETE →
   `BATON_ALREADY_COMPLETE`) and held by this worker (`LEASE_WORKER_MISMATCH`);
3. `result_ref` + a non-empty `evidence_refs` list of non-empty strings are required →
   `EVIDENCE_REQUIRED`;
4. optional `custody_view` (mapping of the ported evaluator's keyword arguments) runs
   `worker_return_custody.evaluate_exact_worker_return_custody`; anything but
   `PASS_CUSTODY_ONLY` → `CUSTODY_REFUSED` (with custody_status / custody_reason); a
   malformed view → `CUSTODY_VIEW_INVALID`;
5. `dry_run=True` → `RETURN_VALIDATED` (no mutation);
6. otherwise the baton is completed and the typed return record attached →
   `RETURN_RECORDED` (`return_id = PB_TYPED_WORKER_RETURN:<sha>`, session/process ids from
   the presence row, checkpoint_ref, baton_state_version, `custody_status`
   `NOT_EVALUATED_NO_FRONTIER_TASK_LEASE_VIEW` when no view was supplied,
   authority_granted False, authority_effect NONE).

`batons.complete(..., return_record=None)` now attaches the record in the same locked
write (`baton["returns"]`). `worker_returns.status(es)` lists recorded returns.

## Verification

- `Tests/test_worker_returns.py` **5 passed** — dry run validates without mutation; record
  completes the baton + attaches the return + status lists it + a second return is refused
  `BATON_ALREADY_COMPLETE`; presence refusals (expired → STALE_RECOVERY_CANDIDATE, unknown
  → ABSENT, present non-holder → LEASE_WORKER_MISMATCH); evidence refusals (empty result,
  empty/blank evidence); OPEN baton → BATON_NOT_ACTIVE; custody view invalid / refused
  (`FRONTIER_NOT_BOUND`) / non-mapping.
- `Tests/test_portfolio_dispatch_broker.py` **14 passed** (ported).
- Focused set (worker_returns, portfolio_dispatch_broker, workers, worker_capacity,
  work_field, ready_dispatch, batons, baton_decomposition, scope_leases,
  coordination_leases, steward) → **104 passed**.
- Live smoke on the estate: presence `hermes:s4-return-smoke` ACTIVE → baton
  `WORK:S4-CLOSE-SMOKE` opened → activated → dry run `RETURN_VALIDATED` → record
  `RETURN_RECORDED` (`PB_TYPED_WORKER_RETURN:e8fc47c04bc…`, mutation_performed True,
  custody `NOT_EVALUATED_NO_FRONTIER_TASK_LEASE_VIEW`), `worker_returns.status` count 1,
  baton COMPLETE.

## Remaining (honest scope)

- The prototype's store-coupled chain — `worker_return.py` verbatim (runtime-epoch
  manifest attachment, frontier authority grant, SQLite store transaction) and the
  `worker_presence_sidecar` (SQLite presence registry), `universal_worker_presence`,
  `service_owned_presence` — needs the FU frontier/TASK/LEASE store (S5/S6); the custody
  evaluator is already ported and runs through `custody_view`.
- Optional visibility: worker presence + baton counts in the HUD, godmode criterion for
  presence; wiring `ready_dispatch` / `portal` to the live FU presence + baton ledgers.

## Next

- **S5 — local hive supervisor** (multi-slot execution: hive slot ledger, dispatch loop
  over presence/batons/ready work, supervisor run/stop).
