# INCR-016 — Spiral loop guards: no invisible failed retries, bounded repeats, backoff, one driver (2026-12-31)

Owner directive: take the turn/loop out of the repair cycles, using the spiral-motivation
research and the software already built for loop prevention; audit everything related so the
fix integrates it instead of re-inventing it; repair from the core outward.

## 1. Audit — existing material related to loops / oscillation / convergence

**Research already on disk (deductive, no code):**
- `Knowledge/EVOLUTIONARY_SPIRAL_R085_20261218.md` — fixed point vs period>1 recurrence;
  a strictly increasing scalar potential on every non-terminal transition excludes cycles;
  bounded potential alone does not imply termination.
- `Knowledge/FEEDBACK_STABILITY_R086_20261218.md` — stale observation destabilises feedback
  (one-event delay `e(k+1)=e(k)−α·e(k−1)` has unit-modulus roots at α=1; coupling can
  destabilise even when parts are stable).
- `Knowledge/HERE_NOW_CAUSAL_SPIRAL_R130_20261218.md` — recurrence of a phase is not
  progress; progress = same phase + evidenced improvement; no clock-based authority.
- `Knowledge/DISTRIBUTED_CORRECTION_R087`, `MOTIVATION_CAUSAL_PRIORITY_R134` — correction
  ordering and causal priority (priority is not authority).

**Loop/convergence machinery already in the software:**
| Mechanism | Where | Role | Was integrated in this fix? |
|---|---|---|---|
| pid-stamped refresh lock, stale-holder takeover | `Core/recomposition/weave.py::_RefreshLock` | single-flight weave refresh | yes — now parameterised by `name=` and reused as the steward driver lease |
| weave stat fast path + fixed-point digest loop | `weave.py` | idle no-op; ≤3 re-derivations | already live |
| suite pid lock + busy skip | `Core/recomposition/suite.py` | one test run at a time | already live |
| `_CycleLock` + `_busy()` + `STEWARD_MAX_STEPS=4` | `Core/recomposition/cycle_check.py` | pulse tick skips while a steward/suite runs | already live (pulse layer only) |
| event debounce (20 s), source-only roots, clean-tick silence | `Core/recomposition/event_pulse.py` | avoid self-triggering on outputs and edit storms | already live |
| activity-driven delivery + `EventsLostCoalescer` cooldown | `Core/event_daemon.py` | no fixed polling; bounded overflow warnings | already live (inside self_drive) |
| `--skip-if-other-driver`, watch-on-change | `Core/self_drive.py` | one engine driver; no clock counter | already live |
| needs/signature snapshot, `stop_reason`, `escalations` | `Core/recomposition/steward.py` | surfaced repair state | extended here (streak, backoff, lease, potential) |
| advisory scope intents ledger | `Core/recomposition/scope_intents.py` (R287) | concurrent-editor visibility | advisory only, not a lease — not reused for enforcement |
| trace-gap falsifiable predictions | `Core/recomposition/trace_gap.py` | predicted non-PASS must be observed | already live |
| Faculties coordination/governor/bestiary/scheduler, `Core/learning_framework.py`, `gadfly_gate`, `vicreg_monitor` | `Faculties/`, `Core/` | protocol-level facades / learning checks | audited: no repair-driver loop guard there; nothing to wire for this defect |

## 2. What actually turned (the 2026-12-31 loop)

1. **CLI lied about failures.** `weave --action run` (also one-root / brains / trace-gap run)
   printed the result JSON and returned exit 0 even when `ok: false`. My README f-string
   regression made every blender build fail (`NameError: MICRO`); steward logged `weave ok
   rc 0` and retried the broken action 8 times in 13 minutes (08:02:55–08:15:09).
2. **No memory of a stalled repeat.** `steward.run()` compared the full needs+evidence
   signature before/after a step; evidence from *other* needs drifts every probe (digests,
   ages), so `no_progress` never fired and the loop ran until the build was fixed.
3. **No backoff after a failed action.** Every new caller (pulse tick, manual run, sibling
   session) immediately retried the same broken action.
4. **No single-driver lease.** Two `steward --action run` chains overlapped (observed
   08:29–08:45); `cycle_check._busy()` only protects the pulse layer.

In spiral terms: an invisible failure plus a drifting observation plus unbounded retry is a
cycle, not a spiral — no potential strictly increases on its transitions (R085), and the
action was re-taken on a stale read (R086).

## 3. Changes (core outward)

1. **`Core/recomposition/cli.py`** — exit codes now carry the verdict:
   `weave --action run`, `one-root --action run`, `brains --action run`,
   `trace-gap --action run` return `0` iff the result's `ok` is true, else `1`
   (status/verify branches unchanged). A failed repair is visible to steward/cycle_check.
2. **`Core/recomposition/weave.py`** — `_RefreshLock(es, wait_s, name="weave_refresh.lock")`:
   the lock filename is a parameter so one implemented pid lease serves both refresh and
   steward; default behaviour unchanged.
3. **`Core/recomposition/steward.py`**
   - `_driver_lock(repo)` — non-blocking single-driver lease
     `engine_state/steward_run.lock` (same pid-stamped stale-tolerant lease as weave).
     If another live driver holds it, `run()` returns
     `{skipped: true, stage: "driver_busy", stop_reason: "driver_busy"}` without acting.
   - `_recent_failure(repo, action)` + `step()` — if the most recent logged attempt of the
     action failed and is younger than `FAIL_BACKOFF_S = 120 s`, step returns
     `acted: None, backoff_s`; `run()` stops with `stop_reason: "action_backoff"` and an
     `action_backoff` escalation instead of retrying a broken action.
   - `run()` — spiral guards: (a) streak guard — the same action still needed with
     **identical evidence** `MAX_ACTION_STREAK = 3` times → `stop_reason:
     "spiral_action_streak"` + `repair_spiral_streak` escalation; evidence that moves (real
     progress, e.g. `pending: 125→124`) resets the streak so legitimate long convergence
     still runs; (b) hard ceiling `MAX_RUN_STEPS = 48` → `stop_reason:
     "spiral_step_ceiling"`; (c) the run log row now records `attempts` per action and
     `potential {needs_before, needs_after}` (the spiral observable).
4. **`Tests/test_steward.py`** — +4 tests: streak stops a stall whose unrelated evidence
   drifts; failed-action backoff across runs (and expiry); concurrent run skipped by the
   driver lease; CLI run actions exit non-zero on failure.

## 4. Verification

- `pytest Tests/test_steward.py -q` → **14 passed** (30 s).
- Focused set `test_steward, test_cycle_check_root, test_suite_stamp, test_scope_intents,
  test_weave_runtime, test_weave_refresh_efficiency` → **65 passed** (25 s).
- Live CLI: `weave --action run` (idle) → rc 0; `steward --action status` readable.
- **Live cycle with the guards active** (2026-12-31 09:03–09:33Z): the suite returned a
  stale failure at 09:03:54 (rc 1 from an in-flight test edit) → steward stopped with
  `stop_reason: action_failed`; the next run hit the guard and returned
  `stop_reason: action_backoff` + `action_backoff` escalation (`retry_after_s: 77.0`) with
  `potential {needs_before: 6, needs_after: 6}` instead of re-running the suite; the fresh
  suite then passed and the same driver ran `suite → one_root → brains → trace_gap →
  decide_pending_pieces → godmode → outward → hud` and converged at 09:32:58Z with
  `potential {needs_before: 6, needs_after: 0}`.
- Full suite after the change: `test_run.json` ok **1203 passed** (09:23:41Z).
  (One earlier full-run failure — `test_knowledge_layer_sync` — passed 10/10 standalone
  and was green in the next full run: an intermittent/order-sensitive test to watch, not
  touched here.)

## 5. Still open from the audit (next)

- Other steward actions (proof-engine, math-bridge, physics-bridge, scm-sync, consume,
  self-challenge runs) still return exit 0 regardless of their result — make their CLI exit
  codes truthful in the same way (one small helper).
- `cycle_check` has its own bounded repair round; it inherits these guards via `steward`
  but its own repare logic should report driver_busy/backoff cleanly (already skips busy).
- event_pulse/self_drive repair bursts have debounce only; a cooldown on repeated repair
  triggers could be added from the same constants if bursts recur.
- Faculties (governor/scheduler/bestiary) remain protocol facades, not consumed by the
  repair drivers — leave unless the owner wants them wired.

## 6. Follow-up (same day): the rest of the run actions are truthful too

The §5 bullet "other run actions still exit 0" is now closed — every steward repair action
reports its verdict through rc:

- `physics-bridge --action run` → `0 iff valid` (all laws pass)
- `math-bridge --action run` → `0 iff valid`
- `proof-engine --action run` → `0 iff present and no INVALIDATED verdict`
- `scm-sync --action sync` → `0 iff ok`
- `self-challenge --action run` → `0 iff ok` (ValueError still exits 2)

(`consume --action run` returns counts, not a verdict; an error raises and exits non-zero
naturally — left as-is.)

Test: `Tests/test_steward.py::test_cli_remaining_run_actions_exit_nonzero_on_failure`
(picture: physics/math `valid` false→1 true→0; proof invalidated→1, attested→0; scm-sync
ok false→1 true→0; self-challenge ok false→1 true→0). `Tests/test_steward.py` → 15 passed.
