# INCR-033 — Criteria convergence pass 2 (35 criteria), automatic frontier → hive loop, reference-debt split (2026-12-31)

## 1. Criteria convergence — pass 2 (37 → 35 criteria)

Decisions on the three near-pairs named in INCR-032:

- **`human_machine_translator` merged into `machine_human_translator`** — both gated on the
  same `has_tr = callable(to_machine, to_human, from_human)`; the reverse direction is the
  same translator asset.  One criterion now asks both directions and carries the
  `human_to_machine` sub-evidence (`from_human`, `semantic_equivalence: NOT_INFERRED`,
  `CANDIDATE_INTERPRETATION`); `human_machine_translator` removed from `CRITERIA`, L1, GROUP
  and `evaluate()`.
- **`github_intake_digested` folded into `github_intake_consumed`** — two stages of one
  pipeline.  The single criterion asks intake *and* digest: `FAIL` when intake is absent /
  incomplete-file (with the github-intake run note), `PASS` only when intake is complete and
  every file is digested + routed, `PARTIAL` otherwise, with `intake_stage` / `digest_stage`
  in evidence.
- **`owner_truth_anchors_verified` + `human_authority_final` kept as two criteria** —
  distinct mechanisms (owner anchors verified by hash/phrase vs the authority module's
  protected-effect + standing-authorization declaration); no overlap in predicate.

Result: **35 criteria**, every one in exactly one level, 31 in `GROUP`.  `Tests/test_godmode.py`
full evaluation → **6 passed** (6:06).

## 2. Automatic frontier → baton → hive loop (`Core/recomposition/frontier_loop.py`)

`run_once(repo, limit=5, provider_registry=None, provider_id=None, main_ref, now)`:
1. `frontier.sync(repo)` — rebuild the frontier from the steward / trace-gap / baton snapshots;
2. `frontier.materialise(repo, limit)` — open batons for the top actionable items, cancel
   closed ones;
3. `ensure_hive_slot_presence(repo)` — standing local hive slot worker `hive:slot:local`
   (subject `SUBJ:FU_HIVE`, domain `FABRICA_ULTIMA`, capability `IMPLEMENT`, TTL 6 h) so
   `hive.slots_from_state` offers one slot;
4. run `hive_cycle.run_cycle` with the scope-intent projection of the repo:
   - **provider registry present** (argument path or `engine_state/providers.json`) →
     `provider_from_registry` + real execution (capsules execute, typed returns complete the
     batons);
   - **no provider** → `dry_run=True`: **PLAN_ONLY** — the queue plans capsules but nothing
     is "completed" by a fake echo answer.

Wired into `steward.run()`: `_frontier_loop(repo)` runs once at the start of every steward
run (best effort, never blocks the repair chain); `frontier_loop` summary (`status`,
`opened`, `cycle.status`, `capsule_count`, `returned`) is written into the `steward_run`
row and returned result.

**Live run**: `run_once('.', limit=5)` → frontier 16 items (`BLOCKED_DEPENDENCY 7`,
`UNVERIFIED_CLAIM 5`, `INFORMATION_GAP 2`, `LATENT_OPPORTUNITY 2`), materialise opened the
next queued batons, `hive:slot:local` presence ACTIVE, provider none → **PLAN_ONLY**;
baton ledger now has 7 OPEN batons (`FRONTIER_ITEM:NEED:one_root`, `NEED:trace_gap`,
`NEED:decide_pending_pieces`, `NEED:godmode`, `NEED:outward`, `NEED:hud`,
`CRITERION:github_estate_mirrored`), 1 ACTIVE (`STEWARD_ACTION:suite`), 2 COMPLETE.

`Tests/test_frontier_loop.py` **2 passed**: plan-only run → 1 baton opened, PLAN_ONLY, PASS
plan with 1 capsule on 1 slot, 0 executed/returned, baton stays OPEN, second run opens 0;
registry provider run → real stdio adapter executes the capsule → `PASS`, 1 returned, the
frontier baton COMPLETE with its return attached.  `Tests/test_steward.py` +
`Tests/test_steward_batons.py` → **20 passed** with the loop hook.

## 3. Debt ledger: reference vs active debt (S7 retirement decision)

`assimilation_ledger.REFERENCE_MODULES` declares six S7-closure-only modules as
**reference** (ported and tested, not a target for FU estate wiring): `bounded`,
`bounded_context`, `control`, `domain_module`, `frontier_specialist_bridge`, `projection`
(each with its reason recorded in the ledger).  Debt now reports both:

- coordination 65 modules → **31 reachable**, 34 unreachable = **28 active** (store-backed
  chain + `frontier_scheduler` / `frontier_event_processor` /
  `frontier_result_reconciliation` / `frontier_terminal_reconciliation` awaiting an event
  stream and results directory) + **6 reference**;
- prototype 243 → 54 ported / 189 unported / 140 portable now.

HUD `Assimilation debt:` line now shows `unreachable N = active A + reference R` and the
`Frontier:` line shows 16 items; HUD rendered.  `Tests/test_assimilation_ledger.py` **3
passed**.

## Verification summary

- `Tests/test_godmode.py` 6 passed (35 criteria); `Tests/test_frontier_loop.py` 2;
  `Tests/test_steward.py` + `test_steward_batons.py` 20; `Tests/test_assimilation_ledger.py` 3.
- Live: steward hook present; frontier 16 items; 7 OPEN queued batons; `hive:slot:local`
  presence ACTIVE; assimilation ledger refreshed with active/reference split; HUD rendered.
