# INCR-034 — Criteria convergence pass 3 (34), frontier scheduler wired, S7 debt reduced (2026-12-31)

## 1. Criteria convergence — pass 3 (35 → 34 criteria)

`human_authority_final` folded into `owner_truth_anchors_verified`: both answer the owner-
sovereignty question (truth anchors verified by hash/phrase **and** authority reserved to the
human with protected effects declared + standing authorization).  One criterion now carries
both halves in evidence (`anchors_ok`, `authority_reserved`, `protected_effects`,
`standing_authorization`); `human_authority_final` removed from `CRITERIA`, L1, GROUP and
`evaluate()`.

Progression so far: 38 → 37 (exact duplicate `permanent_memory_verifiable`, INCR-032) →
35 (translator directions merged, github intake+digest staged, INCR-033) → **34**.
Every criterion is in exactly one level, 30 in `GROUP`; `Tests/test_godmode.py` full
evaluation → **6 passed** (5:07).

## 2. `frontier_scheduler` wired — the S7 scheduler now runs on the estate frontier

`frontier.sync()` runs the ported `frontier_scheduler.propagate_new_knowledge` over the top
5 ranked items, feeding it the FU goal state (`GOAL:FU_ESTATE_CONVERGENCE`), an empty
dependency set, and the workers currently in the FU presence registry, with
`authority_decision="DENY"` — the honest verdict because the estate has **no frontier
authority grants yet** (never an invented ALLOW).  Each evaluated item records the causal
stage trail (`GOAL_RELEVANCE_REEVALUATION` → `DEPENDENCY_PROPAGATION` → `READINESS` →
`AUTHORITY_AND_PRIORITY` → `WORKER_DISCOVERY`) and its verdict
(`NOT_AUTHORIZED` / `HIGH_VALUE_BUT_NOT_AUTHORIZED`, status `BLOCKED`).

- `state.scheduler` holds status / authority_decision / worker_count / per-item verdicts;
  `frontier.status()` exposes `scheduler_status` and `scheduler_verdicts`.
- **Live**: frontier 21 items, scheduler PASS, top 5 (`NEED:suite`, `NEED:one_root`,
  `NEED:trace_gap`, …) all `BLOCKED` under DENY — the estate now *sees* that its own
  high-value frontier is value-ranked but not authorized to self-schedule until a grant
  producer exists (the next honest gap).
- Debt: `frontier_scheduler` left the unreachable set → coordination **32 / 65 reachable**,
  unreachable 33 = **27 active** + 6 reference; prototype 243 → 54 ported / 189 unported /
  140 portable now.  HUD rendered.

`Tests/test_frontier.py` updated for the scheduler assertions (**4 passed**; with
`test_frontier_loop`, `test_assimilation_ledger`, `test_coordination_fresh_tree` → 10 passed).

## 3. Provider registry — decision, not faked

No real local hive provider exists on the estate yet; shipping an echo adapter as
`engine_state/providers.json` would let `frontier_loop.run_once` "complete" batons with
non-work answers.  `run_once` therefore stays **PLAN_ONLY** until an operator configures a
real `STDIO_ADAPTER` entry; the registry path and `provider_from_registry` are wired and
tested (INCR-033), and `engine_state/providers.json` is the documented drop-in location.

## Next

- Grant producer: port/bind a human-gated frontier IMPLEMENT grant
  (`frontier_implement_grant_transition` or FU `authority.py`) so the scheduler's DENY can
  turn ALLOW for authorized items — then `propagate_new_knowledge` returns
  `SCHEDULE_CANDIDATE` with eligible workers and the loop can execute.
- Remaining active S7 debt: `frontier_event_processor`,
  `frontier_result_reconciliation`, `frontier_terminal_reconciliation` (need an event /
  results feed from hive cycles).
- Set up a real provider registry so execution follows planning.
