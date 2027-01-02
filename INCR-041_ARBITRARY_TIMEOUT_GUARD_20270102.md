# INCR-041 — Why the arbitrary-timeout monster re-entered, and the standing detector (2027-01-02)

Owner question: arbitrary timeouts are supposed to be slain automatically — how did
`github_intake` (300 s / 1800 s), `suite` (1200 s total) and the GitHub mirror (600 s)
slip through?

## Diagnosis (what existed vs what was missing)
- The monster class WAS reconciled once: `Knowledge/ARBITRARY_BOUNDS_RECONCILIATION_G6_5_20261220.md`
  (SLAY / RECONCILE / RETAIN doctrine) plus `Tests/test_arbitrary_bounds_reconciliation.py`.
- But that enforcement was a **fixed list of sites pinned by exact strings** (system.py,
  self_drive.py, god_mode*.py, spartan_full_adapter.py, …). Nothing scanned for NEW
  occurrences; the god-mode "monster slaying" is capability-gap based, not this defect class.
- The estate pipeline modules written afterwards (`Core/recomposition/github_intake.py`,
  `Core/recomposition/suite.py`, `Core/recomposition/github_estate.py::mirror`) introduced
  fresh literal total wall-clock timeouts on long work (`git ls-tree` 300/1800, `cat-file`
  600, `pytest` 1200, `git remote update` 600) and the suite stayed green — the class
  detector simply did not exist as a standing check.
- Result: these bounds fired during today's real load (openclaw ls-tree, full suite under
  dedupe+intake load) and each killed legitimate work at an arbitrary wall-clock mark.

## What changed (this increment)
1. **`ARBITRARY_BOUNDS_REGISTRY.json`** — tracked registry of every literal `timeout=<n>` on
   subprocess/thread/ipc waits in first-party code (currently 31 sites / 55 call lines).
   Each entry has class (transport | probe | metadata | cleanup | grandfathered | bounded_work),
   disposition and reason. **15 sites are OPEN debt** (legacy total timeouts pending
   conversion to idle/progress mechanisms, e.g. mirror git ops 600 s, ladder 600 s,
   custodian 1800 s, breathe 900 s, organism 2400/9000 s, dispatcher 300 s).
2. **`Tests/test_arbitrary_bounds_guard.py`** — standing detector (AST scan of first-party
   source, same skip set). The suite FAILS on any unregistered literal timeout, on stale
   registry entries, and if the progress-aware implementations regress (github_intake
   `_git_stream`, suite `_invoke_pytest`, no `timeout=1800` / total-cap pattern back).
   Because the suite is the closure gate (steward / godmode read its stamp), a new arbitrary
   timeout now turns the suite red automatically → visible, not silent.
3. Already converted to progress-aware earlier today (commits `d3927c0`, `90731fd`):
   `github_intake` streaming git with idle timeout (no total cap) + per-repo durable
   resume; `suite._invoke_pytest` streaming pytest with idle timeout; stall recorded as
   failed run.

## Resolution of the 15 legacy OPEN sites (same day, 2027-01-02)
- **SLAYED (timeout removed — local/quick work)**: `Core/archaeology/cli.py` git get-url (10 s);
  `Core/custodian.py` robocopy /L scan (1800 s); `Core/recomposition/godmode.py` git grep (30 s);
  `Scripts/arm/organism.py` breathe child (2400 s) and finalize child (9000 s — the children bound
  themselves via `--total-seconds` and their own step idle bounds);
  `Scripts/blueprint_genesis_launcher.py` Windows Hello prompt (30 s — user-driven wait).
- **RECONCILED to progress-aware idle stream** (`Core/stream_run.py::run_stream`, kills only after
  N s with no stdout/stderr byte): `Core/recomposition/event_pulse.py` cycle (600→idle 300);
  `Core/recomposition/github_digest.py` cat-file (600→idle 300);
  `Core/recomposition/github_estate.py` mirror update/clone (600→idle 300, `--progress` streaming)
  and rev-parse head (60→idle 60); `Core/archaeology/ladder.py` clone/verify (600→idle 600);
  `Scripts/arm/breathe.py` consume (900→idle 900); `Scripts/federated_local_dispatcher.py` act
  (300→idle 300); `Scripts/witness_event_hook.py` refresher (420→idle 420).
- **RETAINED as transport (external network waits, doctrine-permitted)**: `Core/archaeology/cli.py`
  `gh pr list` (30 s); `Scripts/federated_local_dispatcher.py` `gh api` dispatch (60 s).

Registry after the pass: 18 registered sites, **open debt 0**; all classes in
(transport | metadata | probe | cleanup); `Tests/test_arbitrary_bounds_guard.py` green.

## Monster system wired in (2027-01-02)
- **`Core/arbitrary_bounds.py`** — the class detector, widened to three bound shapes:
  `call_timeout` (any call with literal `timeout=<n>` keyword, not only subprocess),
  `timeout_default` (function parameter named *timeout*/*deadline* with a numeric default)
  and `timeout_constant` (module constant named *TIMEOUT*/*DEADLINE*).
  Sanctioned mechanisms: `Core.stream_run.run_stream(..., idle_timeout=N)`,
  a parameter named `idle_timeout`, or `timeout=None`.
- **`ARBITRARY_BOUNDS_REGISTRY.json` v2** — 63 registered sites, every one with class
  (transport | db_lock | probe | metadata | cleanup | tool | bounded_work | policy) and a
  causal reason; `open_debt 0` (`evaluate()` fails if open_debt != 0).
- **Refactored to idle bounds in this pass**: `Core/recomposition/cycle_check.py`
  (`SUBPROCESS_TIMEOUT` → `SUBPROCESS_IDLE_S=420`, `_run_cli` streams via `run_stream`);
  `Scripts/arm/finalize.py::_run` (5400 total → idle 5400); `Core/recomposition/weave.py`
  `_run`/`build_scene` (1200/600 total → idle); `Core/recomposition/suite.py` parameter
  renamed `idle_timeout` (semantics were already idle).
- **Wired where the system checks itself**:
  1. `Tests/test_arbitrary_bounds_guard.py` (rewired to `Core.arbitrary_bounds.evaluate`) —
     runs in every suite run (the closure gate steward/godmode read).
  2. **Adaptive godmode criterion** `arbitrary_bounds_slain` (probe `arbitrary_bounds_clean`
     in `Core/recomposition/adaptive.py`, registered rev 1 in
     `engine_state/criteria_adaptive.jsonl`) — evaluated on every `godmode` run alongside the
     owner's criteria; FAILs on any unregistered bound, stale registry entry, missing reason
     or non-zero open debt.
  (The `Faculties/bestiary.py` faculty remains the qualification/defect classifier; the
  monster-class rules live in the G6.5 doctrine doc + this detector + registry + suite +
  adaptive criterion.)
