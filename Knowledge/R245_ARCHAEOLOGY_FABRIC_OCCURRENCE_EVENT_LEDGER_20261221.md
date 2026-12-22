# R245 — Archaeology fabric: occurrence ledger, event stream, honest capability inventory, disposition/retirement planning

Owner-directed, built and run in the live cycle. 2026-12-21. Clean source only; no historical authority imported; no restoration applied; nothing deleted or merged anywhere.

## 1. What was built (all new, all in the clean repo)

| Module | Role |
|---|---|
| `Core/archaeology/ledger.py` | Append-only SQLite ledger: `occurrence(content_sha256, path, root, volume, size, mtime_ns, first_seen, last_seen, outcome, generation)`, `event`, `decision`, `meta`. Occurrence rows are immutable except `last_seen`; events/decisions have no update/delete API. One durable commit per ingest pass. Default path `engine_state/archaeology_ledger.db`; tests are redirected by `FABRICA_TEST_STATE_BASE`. |
| `Core/archaeology/observer.py` | `ArchaeologyObserver`: buffered `note()` per ingest pass; emits `occurrence.new` and `occurrence.modified` (keeps the old row as history); `observe_cycle()` emits `cycle.complete`. Observation time only; file mtime is stored as a fact, never promoted to event time. |
| `Core/archaeology/cohort.py` | Bounded deterministic enumeration (`max_depth`, excludes, deadline), `sha256_file`, `probe_population` (deterministic stride sample, duplicate groups), `compare_maps` (earlier vs later hash-set diff). |
| `Core/archaeology/resolver.py` | Identity/lineage reads: multiplicity distribution, duplicate groups, path lineage, identity report, `loss_candidates(earlier_root, later_root)` (hash absent from the later observation), `live_text_corpus` + `referenced_in` (does anything living still name the file). |
| `Core/archaeology/capabilities.py` | AST-only inventory (nothing imported): `executable module` (≥1 public callable), `tested module`, `consumed module`, `entrypoint`. |
| `Core/archaeology/planner.py` | Disposition classifier only: `restoration_candidate`, `candidate_for_human_choice`, `requires_human_merge_resolution`, `archive_content_equivalent`, `archive_no_restoration`, `retired_by_authority_or_policy`. `incomplete_history` always routes to `candidate_for_human_choice`; `restoration_candidate` always `human_application_required: true`. |
| `Core/archaeology/retirement.py` | F: consolidation **plan** only (`executable: false`): `redundant_with_custody`, `active_referenced`, `preserve_required`, plus postcondition requirements. No delete/execute path exists. |
| `Core/archaeology/gitfossil.py` | Repository Archaeologist recomposed: read-only git-plumbing census (local branches vs baseline; classes `baseline_tip`, `tree_identical_to_baseline`, `merged_ancestor`, `fast_forward_ahead`, `ahead_of_baseline`, `diverged_unmerged`), digest over decision fields, atomic no-overwrite bundle outside the examined repo, `verify_bundle(rederive=True)` that re-runs the census and rejects forgery/moved head. Refuses to execute examined code; no merge/delete/reset/prune/checkout. |
| `Core/archaeology/backfill.py` | Read-only backfill from `god_mode_state.db` components (full 64-char sha256 only); `store_identity_report` counts hash generations in the live store without loading it. |
| `Core/archaeology/cli.py`, `__main__.py` | `python -m Core.archaeology {status,verify,backfill,probe,duplicates,path,identity,capabilities,retire-plan,git-census,git-verify,loss}`. |

## 2. Integration into the live runtime (one lifecycle, no new scheduler)

- `AutonomousReconciliationEngine.__init__` creates `self._archaeology_observer` with the ledger beside its other state (`_persistence.state_dir/archaeology_ledger.db`), so test isolation follows `PersistenceManager` automatically.
- `Core.assimilation.assimilate()` notifies the observer on the `dup_hash`, `dup_name` and `registered` branches and calls `flush()` once per pass (`_archaeology_last_flush`). Copies and title-collision drops are now recorded occurrences with outcomes; unchanged paths are skipped (they were recorded on first sight).
- `run_cycle()` appends `cycle.complete` with the cycle's counts.
- Every hook is try/except-isolated: an observer fault can never break ingestion or a cycle. `ARCHAEOLOGY_ENABLED` defaults True on the engine.
- The live watch process (`self_drive_watch.cmd` → `pythonw -B -m Core.self_drive … --watch`) was restarted at a light-cycle checkpoint (after checkpoint 709) so the new code is active. After restart the engine re-enumerated 347,600 candidates (estate enumeration restored) and is recording `occurrence.new` / `cycle.complete` with `actor="runtime"`.

## 3. Evidence from the first real runs

**Backfill** (`god_mode_state.db` → ledger): 13,240 catalog rows read → **12,544 new occurrences, 6,355 distinct content hashes, 6,189 redundant occurrences (49.6 % of occurrences are duplicate content), 18,895 events**; 693 already present; 3 skipped. By root: FabricaUltima 3,922 + Core 8 + Faculties 13 + Knowledge 197; F:/FabricaUltima 2,621; R:/FabricaUltima 2,669; R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL 2,819; Root Brain OwnerCheckpoints 278 / custody 7 / work 10.

**Duplicate structure** (from ledger): e.g. LICENSE bytes ×46 (`_retired_mirrors/LICENSE_*`), empty-file hash ×35 (test DBs, WAL, stderr files), `local_genesis_r048_r002.py` ×21 across staging workspaces. 3,278 hashes are unique; 1,935 appear twice; the tail runs to 46 copies.

**Capability inventory** (honest, AST-only): **56 modules** under `Core/` + `Faculties/`; **673 public callables**; **55 test files**; tiers: **51 executable modules, 36 test-covered, 31 consumed by another module, 8 entrypoints**. Compare with the runtime's `capabilities_count` = **162,818** in cycle 697 (which counts assimilation records: `len(transfer_engine.capability_index)`), and `lineage_learning_index.json`'s stale `current_capabilities: 42,722` at `historical_cycles: 1,033` vs cycle 710.

**Store identity split** (correction to R244, which assumed one full-sha256 generation): `engine_state/assimilation_store.json` holds two identity generations — **130,089 records keyed by a 16-char sha256 prefix (`hash` field) and 5,263 (now ~24,924 in places) keyed by full 64-char sha256**, with `content_sha256` present only on the newer records. A legacy prefix cannot be promoted to content identity without hashing the file, so backfill did not merge them; `verify` and the ledger use full 64-char sha256 only. Consequence: content that matches a legacy-prefix record is re-distilled under a full hash and appears twice in the store — the ledger now keeps the two as one content with multiple occurrences.

**Probe (Increment 0, bounded deterministic stride samples; `truncated: true` where the walk hit its 20 s budget)**:

| Root | Enumerated (budget) | Sampled | Distinct | Duplicate files | Dup. ratio |
|---|---|---|---|---|---|
| `C:/Users/iamhu/FabricaUltima` | 4,051 (complete) | 250 | 239 | 22 | 0.092 |
| `C:/Users/iamhu/Documents/CLAWMAS_2026` | 7,887 (complete) | 249 | 248 | 2 | 0.008 |
| `C:/Users/iamhu/.openclaw` | 13,760 (complete) | 250 | 241 | 12 | 0.050 |
| `C:/Users/iamhu/Documents/ChatGPT/Root Brain` | 410,110 (truncated) | 80 | 79 | 2 | 0.025 |
| `R:/FabricaUltima` | 3,584 (truncated) | 80 | 80 | 0 | 0.000 |
| `F:/FabricaUltima` | 4,865 (truncated) | 80 | 80 | 0 | 0.000 |

R: and F: walks are time-truncated by the read-only probe (network-volume velocity), so their sample is tiny relative to 219k / 203k known files; the catalog backfill, not the probe, is the coverage evidence for those volumes.

**Git cohort** — `C:/Users/iamhu/Documents/ChatGPT/Root Brain` (own estate): 73 local branches, 1 baseline tip + **72 `fast_forward_ahead`** (branches ahead of HEAD, not merged), `fossil_candidates: 72`. Bundle written to `engine_state/git_bundles/rootbrain_20261221` — `report_digest 927f93a3…044603`, `report_sha256 ed301778…0455c2a`, 73 `git.branch_observed` events appended, `git-verify --bundle …` → `ok: true` with live re-derivation. Earlier survey: 329 git repos across the four C: roots, 10,166 branches, 27 with unmerged branches, 19 shallow.

**F: retirement plan** (read-only classification of ledger occurrences under `F:/FabricaUltima`, custody `R:/FabricaUltima`, live `C:/Users/iamhu/FabricaUltima`, 200 reference checks): 2,308 distinct hashes on F: → **2,294 `redundant_with_custody`, 12 `active_referenced`, 2 `preserve_required`**; `executable: false`. Nothing on F: was touched. Consolidation remains gated on: verified custody for every redundant hash (fresh hash check, not catalog trust), no active reference, and a post-consolidation census matching the expected remaining set (`verify_postcondition`).

**Loss analysis**: `F:/FabricaUltima` vs `R:/FabricaUltima` → 3 hashes absent from R: (all `god_mode_state.db` snapshots), every one routed to `candidate_for_human_choice` with `incomplete_history: true` because the later observation is a partial catalog slice, not a complete census. The planner refuses to call these lost.

## 4. Tests and verification

- `Tests/test_archaeology.py`: 22 tests — occurrence vs content identity, idempotent re-observe, modification keeps history, cycle events, read-only refusal, engine assimilation hook (registered + identical-bytes copy = 2 occurrences / 1 hash), resolver multiplicity/loss, probe/compare, capability tiers on a fixture, all planner dispositions, retirement classification, store identity generations, git census classification, bundle refusal inside repo, bundle tamper detection, emit events, engine observer wiring in isolated state.
- Full discovery: `python -B -m unittest discover -s Tests` → **Ran 340 tests in 122 s — OK** (318 pre-existing + 22 archaeology tests).
- Isolated end-to-end cycle (import of `Tests._test_state`): cycle 1 wrote `occurrence.new` and `cycle.complete` into the temporary ledger, live ledger untouched by size.
- Live activation verified: after the restart, the scheduler log shows the full 347,600-candidate enumeration and the ledger receives `actor="runtime"` events.

## 5. Operational note (recorded honestly)

One verification script was run without importing the test-state harness and therefore executed a single engine cycle against the live `engine_state` (cycle 697). It wrote no store record (no `assimilated.note.*` key exists in the store), one temp-estate occurrence and one temp event were appended to the archaeology ledger and have been removed; `assimilation_enum.json` was briefly overwritten with a 1-candidate list and was restored by the engine's own 4-pass enumeration refresh (347,600 candidates). Lesson recorded: any script that constructs the engine must import the test-state harness first, not merely set the environment variable.

## 6. What this does not yet do (open, in order)

1. **Full-estate observation** — the live observer records per ingest pass (dup_hash / dup_name / registered), so coverage grows with the existing sweep. The 347k-candidate estate ring already completed an enumeration; paths already unchanged in `assimilation_path_index.jsonl` from legacy runs will be recorded only if they pass through a distillation branch again, so a one-off `ledger walk` of the declared roots (bounded, hashing) is still needed for complete occurrence coverage of the estate — not yet built into the cycle.
2. **F: consolidation** — plan exists; custody verification pass (fresh hashes for 2,294 candidate hashes on R:) and owner-approved execution not performed.
3. **Git fossils beyond Root Brain** — the other 26 unmerged-branch repos and the snapshot mirrors on R:/F: are unexamined cohorts; the extractor is ready, the cohorts are declared per run.
4. **Restoration ladder** — no `restoration_candidate` has yet been carried through: disposable-clone plan → test → import → observed cycle effect. The planner is ready; the patch-application harness is not built and, by contract, requires a human step.
5. **Capability regeneration** — `lineage_learning_index.json` and the checkpoint's `capabilities_count` still report the inflated evidence-as-capability number; the honest inventory exists as a tool but the runtime counters were not rewritten (no behaviour change without owner direction).
