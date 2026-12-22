# R244 — Adversarial review: "archaeology fabric" + "concatenation fabric" over the estate

Owner-directed review, read-only with respect to all audited systems. Written 2026-12-21. No source, state store, ledger, snapshot or historical archive was modified. The live runtime was observed while running (checkpoints advanced cycle 630 → 639 during the review; engine_state 1.25 GB, 33 files; not stopped).

## 0. Proposal under review

1. Adopt a **historical direction**: drive clean Fabrica Ultima from recovered historical functionality.
2. Turn **Repository Archaeologist** + **Restoration Architect** into an **archaeology fabric** integrated into the live runtime, if they are not already, and let it examine the *entire estate* to find lost capabilities.
3. Add a **concatenation fabric** that tracks artifacts through time, space and events so the whole system can be mapped and gaps seen.
4. Then restore, synthesize, hybridize, distill and recompose what is found.
5. Question asked: adversarial review — what is wrong with this, what is missing, how should we actually go about it?

## 1. Measured estate (this review, C: roots + declared R:/F: roots)

| Root | Files | Size | Git repos | Character |
|---|---|---|---|---|
| `C:/Users/iamhu/FabricaUltima` | 6,205 | 2.79 GB | 1 | clean runtime, HEAD `c02907d` (R242/R243), tree clean |
| `C:/Users/iamhu/Documents/ChatGPT/Root Brain` | 1,140,000 | 55 GB | 296 | work products, OwnerCheckpoints, scripts |
| `C:/Users/iamhu/Documents/CLAWMAS_2026` | — | 3.0 GB | 29 | experiments, implementation snapshots, skills |
| `C:/Users/iamhu/.openclaw` | 24,000 | ~0.3 GB | 3 | workspace + skills |
| `R:/FabricaUltima` | 219,540 (walk truncated) | — | 0 | `canonical_encrypted`, `historical`, `quarantine`, `Quarantine_R142_R143` |
| `F:/FabricaUltima` | 203,394 (walk truncated) | — | 0 | `canonical`, `historical`, `quarantine` |
| `R:/Blueprint_Genesis_Root_Recovery` | 4,605 | — | 0 | recovery staging |
| `R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL` | 2,923 | — | 0 | staging |
| `R:/BlueprintGenesis_RecoveryCapsules` | 4,479 | — | 2 | capsules |
| `F:/CLAWMAS_2026` | 1,106 | — | 3 | secondary copy |

Git census over the four C: roots: **329 repos, 10,166 branches, 253 repos with >1 branch, 19 shallow clones, 27 repos with unmerged branches.**

Clean-estate runtime state at review time: `cycle_count.json` = 631 (live, still advancing); checkpoints retained: **only 10** (`checkpoint_cycle_630`…`639`); `engine_state/` = 1.25 GB across 33 files, dominated by `assimilation_store.json` 608 MB, `capabilities.json` 133 MB, `capabilities_archive.jsonl` 80 MB, `assimilation_path_index.jsonl` 94 MB, `assimilation_enum.json` 139 MB, `concept_store.json` 44 MB. `estate.db` exists but **has 0 tables**. `treasure_monster_ledger.jsonl` = 1,444 lines / 6.5 MB, timestamped per cycle, starting 2026-12-14T00:56.

Knowledge corpus: 185 markdown files, 159 of them R-numbered checkpoints (R109–R184+).

## 2. Findings — what is wrong with the proposal as stated

### F1. Scope inversion: the two skills address the smallest, easiest slice of the estate, called the whole estate
Repository Archaeologist is a per-repo, git-object-level tool: it compares a baseline against branches, classifies 10 branch classes, emits a hash-bound bundle, and never executes or mutates. Applied to the estate, its addressable population is **27 repos** with unmerged branches out of 329 repos across ~63 GB of material. The dominant historical mass is not git at all: `R:/FabricaUltima` (219k files) and `F:/FabricaUltima` (203k files) are **snapshot mirrors with zero git repos**, organized as `canonical* / historical / quarantine`. Restoration Architect is even narrower: it consumes a *verified* bundle and emits a literal-content patch plan, and it is contractually forbidden from applying it.

So "examine the entire estate with repository archaeologist and restoration architect" cannot mean what it sounds like. Git-branch archaeology is one extractor among at least four populations:
- (a) git branch fossils (27 repos, 10k branches);
- (b) snapshot generations on R:/F: (423k+ files, no git);
- (c) work-product corpora on C: (Root Brain 1.14M files / 55 GB, CLAWMAS experiments, `.openclaw` workspace);
- (d) single-file artifacts inside the clean repo itself (Knowledge R-docs, `_retired_mirrors`, manifests, state snapshots).

The proposal names only (a) and implicitly assumes (b)–(d) will follow. They do not follow; each needs its own extractor feeding a common ledger.

### F2. Both skills carry invariants that forbid the "restore it in the runtime" reading
`restoration-architect`: `source_repository_mutated: false`, `auto_merge_in_source: false`, `auto_delete_in_source: false`, `auto_application_required: true`, refuse `--output` inside the source repo, refuse to verify unless `verify_bundle(rederive=True)` re-derives the live report and refuses a forged bundle, `incomplete_history` must route to `candidate_for_human_choice`, and `branch_count_excluding_baseline == 0` → `no_fossils`. Repository Archaeologist: no execution of code from the examined repo, no automatic merge/delete/reset/prune, reports written outside the examined repo, deterministic census with receipt binding report digest to repo + baseline + engine, atomic no-overwrite publication.

Therefore the only lawful runtime integration is: **the skills are evidence producers and disposition planners that feed a gated, human-applied step**. A runtime component that imports them and then applies restorations would contradict their own contract and SPARTAN's authority boundary. Also worth stating plainly: neither skill is "peer" to the other; RA is a competition-frontier project (public RCs, judge console, offline exhibit, 67 tests) whose value to Fabrica Ultima is method, not code volume.

### F3. The existing ingest is not a concatenation fabric, and its headline numbers do not mean what the proposal assumes
Concrete code evidence:
- `EstateScanner` (`Core/autonomous_integration.py:291-334`) is a **`.py`-only, `max_files=500`** scanner with a path-substring skip list (`Local`, `AppData`, `Cache`, `Lib`, …). It is a demo fixture scanner, not an inventory.
- The real corpus path is the assimilation pipeline (`Core/assimilation.py`, R232–R236). Records are `schema: assimilation_record_v2` with `hash`, `content_sha256`, `size_bytes`, `line_count`, `doc_type`, `title`, `source_path`, `chunks`, structure (`symbols/imports/tests/sections/claims` with `path#Lx-Ly` citations, ast-parsed, never imported). Good: full-byte sha256, redaction, citations.
- **Provenance multiplicity is destroyed at ingest by design.** Dedupe is by content hash (`assimilation.py:589-593`): the same bytes at N paths collapse to one record holding the *first* path. Key collision (`assimilated.<title[:80]>.<hash[:8]>`) hits `dup_name` and the file is **dropped** entirely (`:594-597`). One record → one `source_path`. Copies, mirrors, snapshots and branches holding identical bytes become invisible as occurrences. In a 63 GB estate built out of mirrors and snapshots, that is exactly the information archaeology needs.
- **Records carry no time at all.** No mtime, no ctime, no event time. The only temporal data is `assimilation_path_index.jsonl` mapping path → `[size, mtime_ns, hash]`, last-write-wins, and `mtime` on Windows is copy time, not event time — R184 already recorded this failure mode (state files whose embedded scan time disagreed with their modification time). The store is chronologically flat.
- **Evidence records are counted as capabilities.** `capabilities_count = len(self.transfer_engine.capability_index)` (`autonomous_integration.py:2257`) and every assimilated blob registers a `Capability` (`assimilation.py:598-606`). Last checkpoints report `capabilities_count: 162,764`. That number is approximately *the number of ingested documents*, not the number of things the system can do. The honest executable inventory is on a different order: 18 `Faculties/*.py` modules, ~18 `Core/*.py` modules, 232 test files / ~1,890 test functions.
- **The lineage index contradicts the runtime.** `lineage_learning_index.json`: `schema_version 3`, `created_cycle 50`, `current_capabilities 42,722` (vs 162,764 live), `historical_cycles 1,033` (vs cycle 631), `historical_peaks.max_capabilities = 0`, `convergence_trajectory` only 50 points (cycles 1–50, values 10–18). It is stale, internally inconsistent, and cannot serve as the map.
- **Morphism mass is synthetic by construction.** `capabilities_archive.jsonl` records carry `"proven": false`, `"provenance": "synthetic-identity"`, `"analogical": true`, fidelity 0.6, and there is a `fidelity_is_measurement` flag. The last ledger line shows `measured_morphisms: 0`, `hypothesis_morphisms: 2000`, `fidelity: 0.0`, `hypothesis_fidelity: 0.99`. Honest labels — but a fabric that "finds capabilities" by tripping over the graph would be measuring the runtime's own synthetic output.

### F4. "Concatenation" is the wrong primitive; the ask is three different joins
The user's description — *track things through time and space and events* — is already precise, and it is not concatenation. It is:
- **Spatial join**: same content, many locations (copies, mirrors, snapshot mirrors, branches, work dirs) → needs occurrences, not one path.
- **Temporal join**: same artifact across generations (repo commit ↔ snapshot epoch ↔ Knowledge R-doc ↔ state cycle) → needs generation/supersession links and event times, distinct from file times.
- **Event join**: what happened, in what order, to which subject → needs an append-only event stream with subject references.

A concatenation fabric (appending text into one store) answers none of the three and is what the estate already accidentally built: 608 MB `assimilation_store.json` is a concatenated corpus whose topology was stripped on the way in. Building "a concatenation fabric" would be rebuilding that mistake at larger scope.

### F5. The missing concept is identity vs. generation, and the estate has no place to hold it
Both the archaeologist's thesis (same filename ≠ same content; same bytes ≠ same historical identity; clean tree ≠ integrated history) and R184's chronology classification (filename dates ≠ event chronology; mutable state ≠ historical event) converge on one absent object: an **occurrence**. Nothing in the clean estate records *that a given content was seen at this place, in this generation, at this event*. `assimilation_path_index.jsonl` is the nearest thing and it is a cache, not a record (overwritten, no history, no hash multiplicity).

### F6. Scope is unbounded and the stop rule is absent
"Examine the entire estate" over the measured roots is ~1.5M+ files, 60+ GB, 329 repos, 10,166 branches, plus two 200k-file snapshot mirrors. There is no declared boundary for the fabric, no per-cohort size budget, no stopping condition, and no single finished unit of work. R184 already established that the declared root set is a *boundary*, not proof of completeness. Without bounded cohorts this ends as a second never-finished 600 MB store.

### F7. No consumer, therefore no acceptance test, therefore no demonstrated capability
Nothing in the clean estate currently consumes a "restored" artifact: no back-test, no executable re-run, no import path. SPARTAN forbids stopping at source recovery — the rungs are **source recovery ≠ historical replay ≠ recomputed ≠ tested ≠ consumed ≠ demonstrated effect**. A fabric whose only output is a report about what exists fails at rung 1. This is the single biggest design gap in the proposal: it specifies producers (two skills, a fabric, an estate scan) and zero consumers.

### F8. No separation between "evidence" and "capability" ⇒ any recovered-capability count is undecidable
See F3. The registry does not distinguish an ingested markdown file from an importable function with a contract and a test. Until that split exists, "we found X lost capabilities" is not a falsifiable claim, and the standard the user wants (find lost capabilities → restore → demonstrate) cannot be closed out.

### F9. Concurrent live writer ⇒ corruption risk to any second pipeline
The runtime is writing now: cycle 630 → 639 during this review; `assimilation_store.json` is a 608 MB whole-file JSON rewritten by the live process; checkpoints are written per cycle; 10-checkpoint retention was observed (older checkpoints are gone). Any archaeology/concat stage that opens the same files for write, or reads a 608 MB JSON mid-rewrite, risks corrupting the live estate. It must be strictly read-only against live state, append-only in its own ledger, and never a second scheduler.

### F10. Retention already erases the history the fabric would need
Checkpoint evidence is retained for 10 cycles out of 639; the ledger is 1,444 lines of *cycle-aggregate summaries* whose `treasures`/`monsters` are strings like `"No synthesis"` and `"Resolved 45 transfer paths"`; `capabilities_archive.jsonl` is a sampled archive. So the system's own recent history is already partially gone, and the oldest records predate the clean reconstruction (ledger starts 2026-12-14, repo commits start later). A historical fabric that assumes the runtime's own trail is intact starts on sand.

### F11. Restoring "quarantine" or "retired" content as live would re-import the paused historical authority
`R:/FabricaUltima` and `F:/FabricaUltima` are explicitly `quarantine`/`historical`; the clean repo contains `_retired_mirrors`; SPARTAN: *preserve historical evidence without importing its authority*; the historical OS is quarantined and paused and must not be activated or repaired. Any disposition planner must therefore separate **lost** from **deliberately retired/superseded**, and quarantine is not a staging area for restoration. Restoration Architect's `archive_content_equivalent` / `archive_no_restoration` classes are the right vocabulary; the estate adds a new required class: `retired_by_authority_or_policy`.

### F12. Adversarial failure modes the design must make impossible
- *Synthetic self-confirmation*: 2,000 hypothesis morphisms and a synthetic fidelity of 0.99; a "capability" recovered only from the graph is an echo.
- *Duplicate inflation*: bytes repeated across R:/F: mirrors and 296 Root Brain repos would inflate "recovered" counts by orders of magnitude if occurrences are counted as capabilities.
- *Shallow/incomplete history*: 19 shallow clones; verdicts from incomplete history are forbidden (route to `candidate_for_human_choice`).
- *Auto-decision creep*: a runtime loop that "restores" without a human application step.
- *Second authority*: a new daemon, queue, scheduler or DB beside the existing engine, violating one causal lifecycle.
- *Cross-volume assumption*: R:/F: were outside the C:-only scan and were not part of the earlier declared-root baseline; any census must declare volume + root + timestamp per record or its negative results are not valid estate-wide.

## 3. What already exists and must be reused (do not rebuild)

| Existing asset | What it gives | How to use it |
|---|---|---|
| Assimilation ingest (R232–R236): full-byte sha256, ast/markdown/JSON structure, claims with `path#Lx-Ly`, redaction, R234 dir-mtime enumeration cache | Real content space layer, deterministic, citation-bearing | Leave the store as the *content* layer. Do not add a second text index. |
| `assimilation_path_index.jsonl` `[size, mtime_ns, hash]` | Cheap change detection, avoids re-hashing 60 GB | Become the *observation input* to an occurrence ledger. |
| `treasure_monster_ledger.jsonl` (1,444 lines, timestamped) | A proto event stream, already time-ordered | Extend schema with subject refs; do not start a new event log. |
| `checkpoint_cycle_*.json` | Per-cycle state with timestamps | Same; also fix retention (10 cycles) before it is relied on. |
| `lineage_learning_index.json` | Capability lineage concept | Recompute from the split capability model; fix `historical_peaks`/`convergence_trajectory` staleness. |
| Repository Archaeologist (`repository-archaeologist` + `-R217` snapshot): deterministic census, ancestry/merge-base classification, receipt binding, atomic publication, 10 branch classes | Git-fossil extractor + method | One extractor feeding the occurrence ledger, run per-repo in disposable clones, read-only. |
| Restoration Architect (`docs/RESTORATION_CONTRACT.md`, `tests/test_restoration_architect.py`): verification-before-disposition, trial merge in disposable clone, cumulative patch tree-hash proof, no-fossils / incomplete-history rules, patch path sanitisation | Disposition planner | Emits plans as files, never applies. Add `retired_by_authority_or_policy`. |
| R184 declared-root boundary, R175 reverse-chronological cohorting | Scope declaration + chronology discipline | Reuse for the cohort declarations; extend to R:/F: with per-volume receipts. |

## 4. What is actually missing — the gaps to build, in order

**G1 — Occurrence ledger (the real "concatenation fabric" first object).** Append-only JSONL (or SQLite) outside the live store, written as a sidecar during the existing ingest scan and by each new extractor. One line per `(content_sha256, path, root_id, volume, generation_ref)`:
`occurrence_id, content_sha256, size_bytes, path, root_id, volume, generation{kind: git_commit|snapshot_epoch|doc_R|cycle, id}, t_observed, observer, first_event_ref, status`.
Hash stays the identity anchor; occurrences are many-to-one. No timestamps inferred from mtime; mtime is recorded as a *fact about the file*, never as event time.
*Acceptance*: replaying existing `assimilation_path_index.jsonl` yields N occurrences with N ≥ number of hash-unique records; a known duplicate pair (same bytes at two paths, e.g. `_retired_mirrors` copy) appears as 2 occurrences / 1 content; a known `dup_name` drop is visible as an occurrence with no store record and a recorded reason.

**G2 — Unified event stream.** One append-only stream, subject-referenced, covering: ingest registrations, cycle boundaries (extend the ledger schema rather than creating a second log), checkpoint writes, git commits (repo, sha, author time vs observe time), Knowledge R-doc additions, restoration plans, human decisions. Every event carries both `t_source` (when the world says it happened) and `t_observed` (when we saw it). This is what makes "through time and events" true; right now neither exists in joinable form.

**G3 — Identity/lineage resolver.** Given a hash or path, produce: occurrences, first/last seen per root, moves/renames (same hash, new path), modifications (different hash, same path), branch ancestry, snapshot-epoch positions, and an explicit loss status: `LIVE_REFERENCED`, `ARCHIVED_OCCURRENCE`, `FOSSIL_BRANCH`, `RETIRED_BY_POLICY`, `LOST_WITH_EVIDENCE`, `UNKNOWN`. `LOST_WITH_EVIDENCE` requires: present in an earlier observation, absent in a later complete observation, and *referenced* by something still live (import, doc, test, manifest). That reference test is the only defensible way to say "lost capability" instead of "old file".

**G4 — Evidence/capability split.** Define `capability` narrowly: an importable callable/CLI with an input/output contract, a test, and at least one live consumer. Everything else is evidence/knowledge. Recompute counts honestly from the code (modules, tests, entrypoints), migrate `capabilities_archive.jsonl` into `hypothesis` vs `measured` with the existing `proven`/`fidelity_is_measurement` flags made authoritative, and rebuild `lineage_learning_index.json` from that. Until this lands, no number in the estate about capabilities is usable.

**G5 — Disposition planner over the resolver's output**, reusing Restoration Architect's contract and taxonomy, extended with `retired_by_authority_or_policy` and strict `incomplete_history` routing. It emits: evidence summary → classification → candidate patch/content restoration in a disposable clone → tree-hash proof → `human_application_required: true`. No application, no merge, no delete.

**G6 — Consumer + acceptance harness (the missing half of the proposal).** For 1–3 selected recoveries, run the full ladder with independent read-back: source recovery → replay in isolation → recompute → test → import by a live faculty → observed effect in a cycle. If a candidate cannot pass rung 5, it is *not* a recovered capability; it is evidence, and says so.

**G7 — Scale, retention and safety.** Append-only ledger (never a whole-file rewrite); per-cohort receipts (root, volume, time window, file count, hash count, exclusions); explicit stop rule per cohort; fix checkpoint retention or accept that only the ledger is history; read-only against the live store; no new scheduler/daemon/DB; a single new writer for the ledger only.

## 5. Recommended way to proceed (bounded increments, each a verification checkpoint)

**Increment 0 — cost/yield probe before committing to "whole estate".** Run nothing that writes; produce a one-page census of the four populations with per-population hash multiplicity estimate on a bounded sample (e.g. 2,000 files per population + one snapshot pair R:/F: canonical vs historical). Deliverable: measured estimate of (i) distinct contents, (ii) duplicate ratio, (iii) git-fossil candidate count, (iv) files with live references. Decision point: whether the fabric's first cohort is a git cohort or a snapshot cohort. *From this review's numbers the snapshot/quarantine pair on R:/F: is the larger target; the 27 unmerged-branch repos are the higher-quality target. Both are small enough to start this week; "the entire estate" is not.*

**Increment 1 — occurrence ledger over the existing scan.** Sidecar writer, deterministic, no change to ingest behaviour; backfill from `assimilation_path_index.jsonl` + one bounded re-walk. Tests: duplicate pair → 2 occurrences; `dup_name` drop recorded; hash identity preserved; ledger append-only. Checkpoint: replay diff against current store (expected: zero store changes).

**Increment 2 — capability split + honest counts.** Narrow capability definition, migrate archive flags, recompute lineage index. Checkpoint: numbers change and the change is explained line by line (e.g. 162,764 → evidence records + M real capabilities).

**Increment 3 — one git cohort through the archaeologist**, one repo with unmerged branches, disposable clone, bundle verified with `rederive=True`, occurrences + events emitted into the ledgers. Checkpoint: bundle digest bound; zero source mutation verified.

**Increment 4 — one snapshot cohort through the resolver** (R:/F: canonical vs historical pair), producing loss candidates with live-reference evidence. Checkpoint: `LOST_WITH_EVIDENCE` list, each with an occurrence pair and a live referrer; `RETIRED_BY_POLICY` separated.

**Increment 5 — first end-to-end recovery through the consumer harness.** Pick the single best candidate; restoration plan in disposable clone; test; import; observed effect. Checkpoint: demonstrated effect or an explicit "not recoverable — evidence only".

**Explicit non-goals at every step:** no restoration applied to source, no historical runtime activated, no quarantine promoted, no second store/daemon/scheduler, no verdict over incomplete history, no capability claim resting on synthetic morphisms.

## 6. Direct answers to the four questions asked

- *Does the historical direction make sense?* Yes, and it is the correct direction: the estate's actual history — 423k+ snapshot files on R:/F:, 1.14M Root Brain files, 329 repos, 159 R-docs — is far larger than the clean repo, and the reuse-first doctrine makes it the primary source.
- *Can we use Repository Archaeologist and Restoration Architect for it?* Yes, but only as two extractors/planners among four populations, and only inside their own contracts: read-only, bundle-verified, plan-only, human-applied. They cannot carry "the entire estate", and integrating them as auto-restorers would break their invariants and the authority boundary.
- *Is an archaeology fabric the right thing?* The right thing is narrower and more useful: an **occurrence + event + lineage** layer over the existing ingest, with the two skills as producers and a disposition planner on top. "Fabric" is fine as a name for that layer; it should be a *stage*, not a new pipeline.
- *Is a concatenation fabric needed?* Not as concatenation. Concatenation is what already happened (608 MB store, provenance collapsed, no time). What is missing is identity-with-occurrences and a real event stream. Build G1–G3, not a bigger blob.

## 7. Open items / unverified

- `R:/FabricaUltima` and `F:/FabricaUltima` walks were time-truncated (25 s each); their file counts are lower bounds. Their internal layout (`canonical*`/`historical`/`quarantine`) and the presence/absence of snapshot epochs inside are not yet enumerated.
- The 27 unmerged-branch repos and 19 shallow clones were counted, not listed or inspected; which are upstream clones/fixtures vs. Fabrica/CLAWMAS-owned is unresolved.
- Whether any consumer exists that imports capabilities programmatically (beyond `autonomous_integration`'s own registration) was not traced.
- `estate.db` (0 tables) — whether it is a planned or abandoned artifact is unverified.
- Checkpoint retention (10 cycles) was observed empirically, not read from code; the retention rule itself is unverified.
- No tests were run for this review; all findings are static/read-only observation.
