# R233 — Bounded assimilation scan and frontier priority (2026-12-20)

## Problem (live evidence, cycles 286-287)

The R230 cache works: paths are remembered, unchanged files are skipped without
reads, and the store is saturated (129k+ records, 0-15 new per pass). But the
sweep budget counted only files needing distillation. With 228,073 of 230,106
candidates cached, every pass exhausted no distillation budget and walked the
entire ring:

- cycle 286: scanned 230,106, unchanged 228,072, +5 caps, cursor **65905 unchanged**,
  assimilation 55.3s.
- cycle 287: estate enumeration 49.2s, scanned 230,116, unchanged 228,073,
  +15 caps, cursor **65905 unchanged**, assimilation 66.4s.

Two costs compounded: (a) a saturated cache froze the rotating cursor and
stat-walked 230k paths every cycle; (b) candidate enumeration refreshed every
25 passes (~6h), so new frontier notes could wait up to 6h before entering the
candidate list.

## Change

1. `Core/assimilation.py`: `assimilate(..., max_scan=None)` bounds total
   candidates examined per pass (cached skips included). `max_files` still
   bounds files needing distillation. With `max_scan`, cached-only windows
   advance `next_offset` by at most the scan cap instead of wrapping the ring.
2. `Core/assimilation.py`: `newly_discovered_paths(previous, current)` returns
   paths absent from the prior enumeration, preserving sorted order.
3. `Core/autonomous_integration.py`: pass `max_scan=ASSIMILATION_FILE_BUDGET`
   (20,000) on the main sweep; paths newly discovered by an enumeration refresh
   are distilled immediately in a separate bounded pass (main cursor untouched).
   `ASSIMILATION_ENUM_REFRESH` 25 -> 4 passes (50s enumeration amortized to
   ~12s/cycle; frontier discovery lag <= ~1h instead of ~6h).

## Tests

`Tests/test_assimilation_cache.py` added before the patch and observed red
(`TypeError: unexpected keyword argument 'max_scan'`, missing helper), then
green:

- `test_scan_budget_bounds_cached_replay_and_advances_cursor` — cached replay
  with `distill` poisoned examines only `max_scan` paths and advances cursor
  0 -> 3 -> 6.
- `test_newly_discovered_paths_returns_only_unseen_in_order`.

Worktree suite: **258 tests OK, 93.569 s**; live `engine_state` hashes
byte-identical before/after. Receipt: `R:/FabricaUltima/historical/r233_bounded_scan_87453b863ad44eee/`
(`.predecessor/`, `RECOVERY.txt` with predecessor/successor hashes).

## Expected live effect

Each cycle stat-walks 20,000 candidates (~2-5s bound) and cursor advances
20,000; a full ring completes in ~12 passes (~3h at 15-min cadence). New
frontier paths found by a refresh are processed the same cycle. Rollback:
restore `.predecessor` copies over `Core/` and `git checkout -- Core/`.


## Live verification (cycle 288, 2026-12-20T15:39:41)

Merged as `888c858`. Main suite: **258 tests OK, 94.496 s**; live `engine_state`
hashes byte-identical before/after the suite.

First scheduled cycle on the merged code:

```
[Cycle 288] Assimilation: +0 knowledge caps (scanned 20000, dup 19732,
  unchanged 19732, estate 230116 files, cursor 85905) in 4.506s
[Cycle 288] Complete: ... time=16.91s
```

- `scanned` is exactly the 20,000 `max_scan` cap; `cursor` advanced
  65,905 -> 85,905 (was frozen across cycles 286-287).
- Assimilation time fell from 55.267 s / 66.351 s to **4.506 s** while the
  estate candidate list stayed at 230,116.
- `enum_passes` 50 -> 51; the next refresh is pass 52 (4-pass cadence).
- Whole cycle completed in 16.91 s (cycle 287 took ~106 s including a 49 s
  enumeration).

Status: closed and verified live.
