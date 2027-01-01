# INCR-040 — Git mirror spill guard + F: fill root cause (2027-01-01)

Owner question: why was F: at 100%, and how do we stop it happening again — in spiral terms
(increments as checkpoints on a strictly-improving spiral, nested/recursive reuse of what exists).

## 1. Root cause (observed, not inferred)
- F: 512 GB exFAT mirror drive; `F:/GitHub_Estate` holds bare mirrors (17 repos) of the owner's GitHub estate.
- `Core/recomposition/github_estate.py::mirror()` runs `git remote update --prune` / `git clone --mirror`
  per repo with a 600 s timeout and **no free-space gate**.
- `openclaw` is 21.2 GB remotely. `git` writes a `tmp_pack_*` in `objects/pack` while packing; an
  interrupted/timed-out/killed fetch leaves it behind forever (git never removes abandoned tmp packs).
- Found 17 orphaned `tmp_pack_*` files = **60.2 GB**: F:/GitHub_Estate 27.2 GB (openclaw 19.7 GB +
  3.0 + 1.65 + others), R:/GitHub_Estate 12.8 GB, R:/GitHub_Estate_main 20.2 GB. All deleted.
- A **hung git.exe (pid 3696, started 2026-12-31 16:51, elevated)** was still alive — the interrupted
  mirror run itself. It kept every later sweep from being conclusive.
- Result after cleanup: F: 29 GB free (from 3.7 GB), R: 126 GB free (from 95 GB).
- F: file content totals 274 GB vs 449 GB used: ~175 GB is exFAT cluster slack (~1.45 M small files)
  plus a few denied dirs. Deleting small dupes recovers whole clusters.

## 2. Prevention (deterministic, three layers)
1. **`Scripts/arm/git_spill_guard.py`** — sweep: only `objects/pack/tmp_pack*`/`tmp_idx*` under the
   mirror roots from `engine_state/github_mirrors.json` + known roots; skipped entirely when any
   `git` process is alive (conservative); only files idle > 30 min; clears ReadOnly; appends
   `engine_state/git_spill_guard.jsonl` with bytes freed. Run hourly by the task
   `FabricaUltima-SpillGuard` and by the organism on every breath (`spill_freed_bytes` in organism.jsonl).
2. **`github_estate.mirror()`** — free-space gate before every repo op: need
   `max(1 GiB, 2.5 × remote size_kb)`; insufficient → repo recorded in `failed` as
   `insufficient_space` and skipped (openclaw on F: needs 54 GB → skipped at 31 GB free;
   small repos pass). After every attempt (success or failure) `_clean_tmp_packs(target)` removes
   any tmp pack it left behind. **Owner decision 2027-01-01: mirror root moved to
   `R:/GitHub_Estate`** (126 GB free; manifest rewritten for the 3 good repos already there —
   agent-conformance-lab, hermes-agent, openclaw; verified by cloning `acpx.git` into R:
   `ok: true, mirrored: 4`). The 14 remaining small repos clone on the next full mirror run
   (done 2027-01-01 14:09–14:14Z: 17/17 ok, failed [], 0 tmp packs left). `F:/GitHub_Estate`
   removed by owner decision 2027-01-01: 1,127 files / 3.47 GB freed (`engine_state/mirror_f_cleanup.jsonl`).
3. **Kill the hung process** before sweeping so the guard is not blocked.

## 3. Spiral / nested-reuse audit (what exists; nothing re-invented)
- Spiral knowledge: `Knowledge/EVOLUTIONARY_SPIRAL_R085` (strictly increasing potential excludes
  cycles), `HERE_NOW_CAUSAL_SPIRAL_R130` (recurrence of a phase is not progress), `FEEDBACK_STABILITY_R086`.
- Loop guards already live: `INCR-016_SPIRAL_LOOP_GUARDS` — steward lease/backoff/streak, `weave` lock,
  `suite` pid lock, `cycle_check._CycleLock`, cli exit codes reflect verdicts, one driver (`self_drive`).
- Nested/recursive knowledge: `Knowledge/RECURSIVE_SEED_TREE_DEVELOPMENT_R152`,
  `RECURSIVE_ADVERSARIAL_INTELLIGENCE_R161`, `RECURSIVE_PURPOSE_POTENTIALITY_R135`, `RECURSIVE_REASONING_R092`.
- Rollback/continuation: `Core/continuation.py` regenerates `Knowledge/NOW.md` from observed state
  (no chat memory); `Core/persistence_manager.py`, archaeology ledger append-only decisions
  (`Core/archaeology/ledger.py`), `assimilation_ledger.py`.
- Increment convention: `INCR-0NN_*.md` at repo root (32 notes) — each increment = one checkpoint
  (change + evidence), never a loop back.
- This guard is an increment of the same shape: it repairs, records evidence (jsonl), and makes
  the repair repeatable (recursive self-application) without any new store, vault or index.
