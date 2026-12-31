# INCR-021 — S2: lease-backed scope claims and dispatch collision constraints (2026-12-31)

Second slice of the INCR-018 assimilation plan.  Prototype inputs: Project Brain control
plane checkout `C:/Users/iamhu/OpenClaw/project-brain-control-plane` (HEAD 82268637) —
`src/core/dispatch_coordination.py`; the S1 kernel in `Core/coordination/` (INCR-019/020).

## New modules

- **`Core/coordination/scope_leases.py`** (FU binding, new)
  - Path-scope claims on the S1 lease kernel: each claimed path becomes a `WORK_ITEM`
    lease in its own ledger `engine_state/scope_lease_state.json`
    (`HF_COORDINATOR_LEASE_STATE_V1`, lock `scope_lease_state.lock`, reusing
    `driver_leases._LedgerLock` now parameterised by lock name).
  - `scope_id` = normalised repo-relative path (lower-case, `/`); `holder_role` =
    `scope_claim`; `holder_instance_id` = `actor:<actor>`; TTL from the claim.
  - Overlap = prefix-by-path-component (same rule as `scope_intents.scopes_overlap`). A
    foreign ACTIVE/STALE overlapping lease answers `CONFLICT`; an EXPIRED foreign
    overlapping lease is superseded by an explicit RECOVER (predecessor marked STALE with
    `LEASE_EXPIRED`) — never silently free. Same-actor claims may overlap their own scope
    (a worker can claim a folder then a file inside it); an exact same-path re-claim
    reuses the lease (`reused: true`). Release closes the actor's lease(s) on the path.

- **`Core/coordination/dispatch_coordination.py`** (prototype port, verbatim semantics)
  - `PB_DISPATCH_COORDINATION_CONSTRAINTS_V1` over `PB_SESSION_CLERICAL_PROJECTION_V1`:
    `derive_dispatch_collision_constraints(projection, session_id=...)` →
    `denied_collision_scopes`, `active_other_work`, `coordination_state_ref`;
    `apply_coordination_constraints(check_in, projection)` merges existing denied scopes.
    All fail-closed reason strings kept.

## Wiring into the advisory scope-intent ledger (`Core/recomposition/scope_intents.py`)

- `claim()` now **leases each claimed path** (`_bind_leases`) on the S2 ledger: the returned
  payload gains `lease` (`{ledger, granted:[{path, lease_id, recovered_from}],
  conflicted:[{path, conflicting_lease_ids}], lease_backed, status}`) and `lease_backed`.
  Overlap reporting (intent vs intent) is unchanged and still never blocks the claim; the
  lease layer records which paths were granted and which collided.
- `release()` closes the intent's granted leases (`_release_leases`) before marking the
  intent released.
- `status()` adds `lease_ledger` (`present`, `state_version`, `active`, `stale` counts).
- **`constraints(actor, base=None)`** — builds the projection from the live intent ledger
  (`_projection`: active intents → active work intents with their `collision_scopes`,
  released/expired → terminal work) and runs the ported derivation: the result's
  `denied_collision_scopes` are the paths another worker must not touch while other
  actors' claims are live. Read-only; never grants authority, never creates a claim/lease.
- CLI: `python -B -m Core.recomposition scope --action constraints --actor <who>`.

## Verification

- `Tests/test_scope_leases.py` — **17 tests** (new): scope-lease acquire/conflict on same
  and overlapping paths, same-actor overlap, idempotent reuse, release, expiry → STALE →
  explicit recovery, lease ledger status; scope_intents claim lease-backed + release closes
  lease, overlapping claim marks `conflicted`, `constraints()` denies other actors' scopes
  only, released claims are terminal not denied; dispatch_coordination derive/fail-closed/
  apply merge.
- `Tests/test_scope_intents.py` (existing, 14) still green — advisory contract unchanged.
- Focused set (scope_leases, scope_intents, coordination_leases, trace_gap,
  estate_operating_hud, hud_presence, steward) → **76 passed**.
- Live smoke on the real estate: a claim of `Core/coordination/scope_leases.py` by
  `hermes:s1-smoke` created a granted lease, `constraints("codex:w1")` returned
  `denied_collision_scopes: ["core/coordination/scope_leases.py"]`; after `release` the
  lease is `RELEASED` and the denied list is empty again.

## Next

- **S3** — work batons in the steward: `PB_WORK_BATON_V1`, `baton_decomposition` (child
  batons + join barrier), `baton_continuity` (checkpoint/release/resume),
  `baton_child_tasks` — one baton per increment, handoff-safe across sessions.
- Later: HUD `constraints`/scope-lease projection if the owner wants the denied scopes
  visible there too; S4 worker presence/dispatch; S5 hive supervisor.
