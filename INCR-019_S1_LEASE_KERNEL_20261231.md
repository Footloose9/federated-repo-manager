# INCR-019 — S1 lease kernel: Project Brain leases bound to the Fabrica Ultima drivers (2026-12-31)

Owner-directed first slice of the INCR-018 assimilation plan. The prototype inputs are
the Project Brain control-plane modules named in `INCR-018` (checkout
`C:/Users/iamhu/OpenClaw/project-brain-control-plane`, HEAD 82268637).

## What was adopted (new package `Core/coordination/`)

| Module | Ported from (prototype) | Notes |
|---|---|---|
| `Core/coordination/coordinator_leases.py` | `src/core/coordinator_lease_controller.py` | Schema `HF_COORDINATOR_LEASE_STATE_V1`; lease classes `MASTER_WRITER` / `WORK_ITEM` / `REVIEW`; `acquire` / `heartbeat` / `release` / `recover`, `active_conflicts`, baseline + state-version checks, identical refusal reasons. Prototype CLI print/SystemExit → `LeaseError` + returned result dicts. |
| `Core/coordination/lease_liveness.py` | `src/core/lease_liveness.py` | Schema `PB_BRAIN_NATIVE_LEASE_LIVENESS_V1`; `evaluate` (read-only HEALTHY / STALE_RECOVERY_CANDIDATE / INACTIVE) and the explicit `mark_expired_stale` reconciliation. Invariants kept: `LEASE_LIVENESS != EXECUTION_AUTHORITY`, `LEASE_STALE != TASK_TERMINAL`, **`STALE_LEASE != FREE_WORK_UNTIL_RECONCILED`**. |
| `Core/coordination/task_claims.py` | `src/core/task_claim_controller.py` | Schema `HF_TASK_CLAIM_STATE_V1`; CLAIM (ATTACHED_TO_EXISTING / ALREADY_COMPLETE) and ADVANCE transitions through COMPLETE. |
| `Core/coordination/driver_leases.py` | new binding layer using the kernel | One ledger `engine_state/coordination_lease_state.json` mutated under `coordination_lease_state.lock` (pid-stamped, stale-holder takeover); TTL, holder `pid:<n>`, `acquire/heartbeat/release/status`, explicit recovery of expired or dead-holder leases (recorded `stale_reason` `LEASE_EXPIRED` / `HOLDER_DEAD`). |

**Faithful extension: STALE blocks its scope.** The prototype's `active_conflicts` only
looked at `state == ACTIVE`, which would let a new acquire jump over a STALE lease and
break the invariant. Here `BLOCKING = (ACTIVE, "STALE")`: a STALE lease keeps blocking
its scope until an explicit `recover` (which passes `exclude=<predecessor>`) supersedes
it. This was caught by the ported liveness test.

## Driver bindings (core outward)

The existing pid-stamped lock files stay the immediate gate; each driver now also leases
its scope in the ledger (holder = `pid:<n>`, TTL sized to the driver's wall-clock
ceiling, released on the existing release path):

- `weave._RefreshLock` — scope `weave_refresh.lock` (900 s) — this also covers
  `steward._driver_lock`, which reuses `_RefreshLock(name="steward_run.lock")`;
- `suite._acquire_lock/_release_lock` — scope `suite_run.lock` (1800 s);
- `cycle_check._CycleLock` — scope `<cycle lock name>` (3600 s), ledger in
  `<root>/engine_state` (created only when `es` is passed, as `main` now does).

A conflict with a live lease holder returns "busy" (the caller gives the pid file back —
same answer the pid gate already gave); a lease whose holder pid is dead or whose TTL
expired is recovered by an explicit recorded RECOVER (old lease → STALE with reason) —
never silently stolen. If the ledger cannot be read/written the pid lock alone still
gates (degraded mode, no behaviour change).

## Verification

- `Tests/test_coordination_leases.py` — 19 tests, all green: coordinator acquire /
  conflict / READ_RECONCILE_ONLY / heartbeat / release / recover (expiry + dead holder) /
  validation reasons; liveness HEALTHY → stale candidate → explicit mark → STALE still
  blocks → recover; task claims claim / attach / complete / refusals; driver ledger
  roundtrip, live-holder conflict → `acquire_for_lock` False, dead-holder and expired
  recovery, heartbeat extension; weave lock and suite lock lease-bound round trips.
- Focused regression set (`test_coordination_leases`, `test_weave_refresh_efficiency`,
  `test_weave_views`, `test_suite_stamp`, `test_cycle_check_root`, `test_steward`,
  `test_weave_runtime`) — **87 passed**.
- Live smoke: `weave --action run` on the real estate left
  `engine_state/coordination_lease_state.json` with the `weave_refresh.lock` lease
  acquired and RELEASED (state_version 4, nothing active/stale afterwards).

## Follow-ups (not in this slice)

- Surface `driver_leases.status()` in the HUD and add the godmode criterion /
  trace-gap rule for "every writer holds a lease" (the S1 acceptance mentioned them).
- Heartbeats for long runs (suite/steward hold their lock for the whole run; TTL is
  currently the ceiling, a heartbeat tick could keep TTL short).
- S2: lease-backed scope claims + dispatch collision constraints (`dispatch_coordination`).
