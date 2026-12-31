# INCR-030 — R278 synthesis-convergence diagnosis/fix and the assimilation-debt ledger (2026-12-31)

First half of INCR-029's recommended increment: unblock the suite (0) and make the recovery
debt a measured, visible number (A1/A2).  The S7 frontier chain follows as the second half.

## 0. R278 — suite red on a real failure, now diagnosed and fixed honestly

`Tests/test_r278_idempotent_synthesis.py::test_synthesis_converges_to_zero_after_pairs_are_
covered` failed in isolation with counts `[17,5,5,4,4,1,1,1,1,1,1,1]`.

- **Diagnosis (reproduced):** each cycle mints exactly one new stable-name synthesis for a
  newly covered pair — `lexicon_<module>_synthesis` for the members of this session's ~50
  new `Core/coordination` modules (…`coordinator_leases`, `current_source_state_bundle`,
  `dependencies`, `dispatch_coordination`, `driver_leases`, `estate_catalog`,
  `frontier_authority`, `hive`, `hive_capsule_executor`, `hive_cycle`, …).  The engine
  scans `ROOT/Core` as its estate, so the added modules added a finite set of pairs; the
  idempotence guard itself is intact (80 distinct `_synthesis` names, zero
  `_synthesis_synthesis`).  Run with a bounded loop: **converges to 0 after 51 cycles**
  (counts `[17,5,5,4,4,…,1,0]`), not 12 — the test's fixed 12-cycle horizon was calibrated
  against a smaller `Core`.
- **Fix:** the test now loops up to 200 cycles and stops at the first zero, asserting
  "reaches zero" and "no synthesis of synthesis" — the stated property — with the measured
  convergence noted in a comment.  The synthesis code itself was not changed.  `pytest
  Tests/test_r278_idempotent_synthesis.py -q` → **3 passed** (31.97 s).

## 1. A1 — `Core/recomposition/assimilation_ledger.py` (INCR-029 F1 made visible)

Read-only scan (except `run()` writing its ledger):

- **coordination graph** — all modules in `Core/coordination`, FU importers that reference
  `Core.coordination` (outside `Core/coordination` and `Tests`), and the transitive
  reachability closure over the package's relative imports → `reachable` /
  `unreachable` / `importers`.
- **prototype inventory** — every module under the Project Brain checkout (`src/**`):
  path, lines, first docstring line, cluster (same 7-cluster taxonomy as INCR-029),
  `ported` (same name or alias `check_in→worker_check_in`, `interface→worker_interface`),
  `fu_module`, `prototype_test`, `deps`, and `portable_now` = unported + all `src.*`
  deps ported (an unresolvable `src.*` import is marked `MISSING:` so it is not portable).
- **debt numbers** — `coordination_modules/reachable/unreachable/reachable_ratio`,
  `prototype_modules/ported/unported/portable_now/reachable_from_fu`.
- `run()` writes `engine_state/pb_assimilation_ledger.json`; `status()` reads it back
  (`present`, `age_s`, `fresh` ≤ 24 h, debt, unreachable list).
- CLI: `python -B -m Core.recomposition assimilation --action run|status [--proto-root …]`.
- HUD: `coordination_layer.assimilation` (`present/fresh/debt/unreachable`) and a
  `Assimilation debt:` line + reachable-debt module list in `## Coordination layer (S5/S6)`.

**Live run (13:2xZ):** `ok true` — coordination 52 modules, **25 reachable, 27 unreachable**
(ratio 0.4808); prototype 243 modules, **41 ported, 202 unported, 144 portable now**,
15 reachable from FU; unreachable list identical to INCR-029.  HUD render shows the same
numbers and the unreachable list.  Deliberately **no new godmode criterion** yet: a gate on
this metric would repeat the fresh-tree fragility (INCR-029 F6) and the metric semantics
(bounded debt vs. gate) is an owner decision.

`Tests/test_assimilation_ledger.py` **3 passed**: reachability follows relative imports,
ignores `Tests/`; prototype flags (`ported`, `portable_now`, unresolved dep, absent root);
`run()`/`status()` round-trip incl. corrupt-ledger error path.

## 2. A2 — declared canon table (duplicate semantics, INCR-029 F7)

| concern | estate canon (live) | prototype reference (not wired) | rule |
|---|---|---|---|
| worker presence | `workers.py` → `engine_state/worker_state.json` | `worker_presence.py`, `worker_presence_sidecar.py`, `universal_worker_presence.py` (ProjectBrainStore / SQLite) | the estate registers/refreshes only through `workers.py`; store versions run only inside prototype-store flows and tests |
| typed worker return | `worker_returns.py` (baton ledger) | `worker_return.py` (store-backed TASK/LEASE custody) | baton flow is the estate canon; store flow is for a real ProjectBrainStore frontier flow if adopted |
| coordination projection | `scope_intents.projection()` (intent ledger) | `session_clerical_projection.py` | planner input always comes from `scope_intents.projection()` |
| baton lifecycle | `batons.py` ledger (+ `baton_decomposition` pure planner via `batons.decompose`) | `baton_continuity.py` (unported), `baton_child_tasks.py` (unported) | ledger canon; store-backed continuity joins when S8 lands |
| lease ledgers | `coordination_lease_state.json` (driver) + `scope_lease_state.json` (claims) | `ProjectBrainStore` `LEASE` objects | `lease_reconcile` reports both; canon = JSON ledgers |

## 3. A3 — open owner decision (not changed)

Fresh-tree semantics for `writers_lease_bound` (G14) and `coordination_ledgers_reconciled`
(G15): a tree where the ledgers were never created currently FAILs the criteria.  Options:
(i) keep FAIL (current), (ii) treat "absent and never initialised" as N/A/PARTIAL with an
explicit `uninitialised` state, (iii) have the drivers lazily create empty ledgers.  This
touches what a godmode PASS means, so it is left for the owner rather than changed here.

## Next (second half of INCR-030)

**S7 — frontier chain** (`goals`, `frontier_projection`, `frontier_persistence`,
`frontier_scheduler`, `frontier_event_processor`, `control`,
`frontier_result_reconciliation`, `frontier_terminal_reconciliation`) ported **with an FU
entry point and a real consumer** (a `frontier` CLI/HUD/G15-style status over a FU goal /
frontier ledger), so per the ledger's rule it does not add to the 27 unreachable modules.

## Verification summary

- `Tests/test_r278_idempotent_synthesis.py` → 3 passed (was failing).
- `Tests/test_assimilation_ledger.py` → 3 passed.
- `assimilation --action run` on the live estate: numbers above; HUD rendered.
- No `.py` edit outside `Core/recomposition/{assimilation_ledger,cli}.py`,
  `engine_state/estate_operating_hud.py` and the two test files; the suite is stale again
  (watched `.py` changed) and will re-run through the steward.
