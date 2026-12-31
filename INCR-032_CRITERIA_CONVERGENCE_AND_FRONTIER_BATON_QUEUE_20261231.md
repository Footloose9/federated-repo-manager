# INCR-032 — Criteria convergence first pass (37 criteria) and frontier → baton queue (2026-12-31)

Two follow-throughs from INCR-031: start simplifying/converging the godmode criteria and
fidelity semantics as the owner directed (a missing or duplicated subsystem must not veto
the system's own work), and close the queue link frontier items → work batons.

## 1. Godmode criteria audit and first simplification

Audit: 38 criteria across L1–L9, every criterion listed in exactly one level, 33 in the
capability `GROUP` set (the 5 outside it are L4/L5/L7/L8/L9 self-* / adaptive / healing
criteria).  One criterion was an **exact duplicate**: `permanent_memory_verifiable` was
computed with the identical predicate and identical evidence as `permanent_memory_on_disk`
(`verifiable_ok = ok and now_ok  # same conditions as permanent_memory_on_disk`), so it
added no information and only inflated the criterion count.

- **Removed `permanent_memory_verifiable`** from `CRITERIA`, the L6 level list and the
  `evaluate()` body.  L6 now keeps `state_externally_anchored`; on-disk memory verifiability
  is already what `permanent_memory_on_disk` proves (ledger counts > 0 + NOW.md verified
  section).  Criteria: **38 → 37**; `trace_gap.json` → `verification` follows automatically
  (37 entries); `Tests/test_godmode.py` full evaluation → **6 passed** (5:48).

**Convergence policy adopted for the remaining passes** (root-kernel semantics outward):

1. no criterion may have a predicate identical to another — collapse to the canonical one;
2. a criterion that only restates a level's meaning is folded into that level's row rather
   than duplicated;
3. an uninitialised subsystem never vetoes (`uninitialised` is evidence, not FAIL) — already
   applied to `writers_lease_bound`, `coordination_ledgers_reconciled`, trace-gap G14/G15 in
   INCR-031; every new criterion must follow it;
4. **one fidelity definition**: `measured_fidelity` = proven morphisms / total (engine →
   `self_drive` proven-fidelity trend); `hypothesis_fidelity` is reported but never scored
   (`Core/self_drive.py::_summarize_trend` enforces this); godmode carries no separate
   fidelity score — its verdict is the tally (`achieved` ⇔ every criterion PASS) and the
   fidelity number other surfaces read is that single measured value.

Next audit candidates (not changed yet, need a decision each): `machine_human_translator`
vs `human_machine_translator` (near-pair, both gate on the same translation asset — one may
become the reverse-direction evidence inside the other); `github_intake_consumed` vs
`github_intake_digested` (two stages of one pipeline — could be one criterion with a stage
sub-status); `owner_truth_anchors_verified` vs `human_authority_final` (anchor presence vs
authority reservation — overlap likely in evidence).

## 2. Frontier → baton queue — `frontier.materialise(repo, limit=5)`

- Walks the current ranked frontier items (`engine_state/frontier_state.json`), in rank
  order, and opens one **OPEN** work baton per actionable item
  (`work_id = FRONTIER_ITEM:<object_id>`, collision scope `frontier:<key>`, capability
  `IMPLEMENT`, context `CTX:<object_id>`, completion criterion `frontier item no longer
  open: <object_id>`, source `engine_state/frontier_state.json`).
- Skips items already covered: a steward need covered by a live `STEWARD_ACTION:<action>`
  baton (any stage except CANCELLED), an existing non-cancelled `FRONTIER_ITEM:<object_id>`
  baton, or a `LATENT_OPPORTUNITY` item (it already *is* a ready baton).
- **Reconciles**: `FRONTIER_ITEM:*` batons whose object left the current frontier and are
  still OPEN / FORK_CANDIDATE are cancelled (`frontier_item_closed`).
- CLI: `python -B -m Core.recomposition frontier --action materialise [--limit N]`
  (syncs first, then materialises; `run` and `status` unchanged).
- Because `estate_catalog.build_catalog` already offers every OPEN baton and
  `hive.plan_from_estate` plans from that catalog, the queue is now one chain:
  **frontier item → OPEN baton → estate catalog → local hive plan → capsule → typed return →
  baton COMPLETE** (the baton boundary is closed; hive dispatch consumes these batons
  whenever presence slots exist).
- **Live run**: `frontier --action materialise --limit 2` → `sync ok`, 14 items, **opened 2**
  (`FRONTIER_ITEM:FRONTIER:FU:NEED:one_root`, `...:NEED:trace_gap`, both OPEN), skipped 1
  (`NEED:suite` already covered by the ACTIVE `STEWARD_ACTION:suite` baton), cancelled 0.

`Tests/test_frontier.py` **4 passed** (new test: opens 4 batons for 2 needs + 1 gap + 1
criterion, skips the existing-baton item, second call opens 0, a `STEWARD_ACTION` baton
covers its need, resolved inputs cancel the 4 closed batons and keep the cancelled stage);
focused frontier/trace/fresh-tree tests **9 passed**.

## Verification summary

- `Tests/test_godmode.py` → 6 passed with 37 criteria; `Tests/test_frontier.py` 4;
  `Tests/test_coordination_fresh_tree.py` + `Tests/test_trace_gap.py` included.
- Live: baton ledger now carries `STEWARD_ACTION:suite` (ACTIVE), and two OPEN
  `FRONTIER_ITEM:*` batons from the frontier queue; frontier state 14 items.

## Next

- Continue the criteria convergence audit (decide the three near-pair candidates above) and
  make the level rows express their meaning without duplicated criteria.
- Let `hive_cycle` / a steward action auto-materialise frontier items each cycle so the
  queue feeds itself; register a presence slot so the opened batons actually get planned.
- Wire the remaining S7 debt modules or retire them by decision; keep the debt ledger fresh.
