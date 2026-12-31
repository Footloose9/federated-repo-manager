# INCR-020 — S1 follow-ups: writer-lease visibility (HUD / godmode / trace-gap G14) and lease heartbeats (2026-12-31)

Follow-up to `INCR-019` (S1 lease kernel).  Two items were listed there as not yet done:
surface the driver lease ledger in the HUD + a godmode criterion / trace-gap rule for
"every writer holds a lease", and mid-run heartbeats for the long-hold drivers.  Both are
now in.

## 1. One shared report — `driver_leases.writers_report(es, now=None)`

Single source of truth used by the HUD, godmode and trace-gap so the three cannot disagree:

- `present` — the ledger `engine_state/coordination_lease_state.json` exists;
- `active` — HEALTHY leases (id, scope, holder role, holder instance, expiry);
- `stale_ids` — leases whose liveness is STALE_RECOVERY_CANDIDATE (expired, unreconciled);
- `live_locks` — driver pid lock files (`weave_refresh.lock`, `suite_run.lock`,
  `steward_run.lock`) whose holder pid is alive;
- `unbonded` — a live lock holder with no ACTIVE lease on that scope;
- `ok` = present and no stale lease and no unbonded holder.

New public helpers in `Core/coordination/driver_leases.py`: `pid_alive`, `writers_report`,
`Heartbeat`, `start_heartbeat`.

## 2. Visibility

- **HUD** (`engine_state/estate_operating_hud.py`): new `_coordination_leases_view()`
  projected into the model as `coordination_leases` (ledger, state_version,
  updated_at_utc, active leases, stale ids, live_locks, unbonded, ok, counts) and rendered
  as a `## Driver leases (S1)` section (lease table when active, unbonded/stale notes).
  Rendered live: `state_version 6`, active 0, stale 0, ok true; `EXCELSIOR/OPERATING_HUD.md`
  has the section.  (HUD is an `engine_state/` script — untracked like the other estate
  runtime files.)
- **godmode** (`Core/recomposition/godmode.py`): new criterion `writers_lease_bound`
  (L2 FUNCTIONING, in GROUP):
  *PASS* when the ledger exists and every live writer lock holder owns its lease and no
  stale lease remains; *PARTIAL* when the ledger exists with unbonded/stale entries;
  *FAIL* when the ledger is absent.
- **trace-gap** (`Core/recomposition/trace_gap.py`): new rule **G14**
  `coordination_lease_state.json → writers_lease_bound` (engine
  `Core.coordination.driver_leases`); gap kinds `writer_lease_unbound`,
  `lease_stale_unreconciled`, `writer_lease_ledger_invalid`.  `trace_gap.detect()` now
  returns 14 rules and no G14 gap on the live estate (ok true).

## 3. Heartbeats for long-hold drivers

`driver_leases.Heartbeat` (daemon thread) renews a held lease every `max(5 s, ttl/3)` via
the normal `heartbeat` transition; `stop()` is called on release and the next wait returns
without a final write, so a released lease is never re-extended.  Bound into the three
lock bindings:

- `weave._RefreshLock` (also `steward._driver_lock` via `_RefreshLock`);
- `suite._acquire_lock/_release_lock` (module-level `_HEARTBEATS` map);
- `cycle_check._CycleLock`.

A FAIL_CLOSED answer from the ledger stops renewing (the lease is gone/expired).

## Verification

- `Tests/test_coordination_leases.py` → **22 passed**: the previous 19 plus
  `test_writers_report_flags_unbonded_lock_and_stale_lease`,
  `test_heartbeat_thread_renews_lease`,
  `test_writers_lease_bound_criterion_and_rule_registered`; the weave-lock test now also
  asserts `writers_report` sees the live lock holder lease-bound.
- Focused regression set (coordination_leases, weave_runtime, weave_views, trace_gap,
  estate_operating_hud, hud_presence, scope_intents, estate_disposition) → **91 passed**.
- `Tests/test_godmode.py` → **6 passed** (full godmode evaluation, 3:46).
- Live: HUD render shows the `## Driver leases (S1)` section; `trace_gap.detect()` has 14
  rules, no G14 gap.

## Next

- **S2** — lease-backed scope claims + dispatch collision constraints
  (`dispatch_coordination` prototype logic) so concurrent editors' claims are real
  lease-backed leases with deterministic conflicts.
- **S3** — work batons in the steward (decomposition/join, checkpoint/release/resume).
