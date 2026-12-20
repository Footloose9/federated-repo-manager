# R234 — Incremental directory-mtime estate enumeration (2026-12-20)

## Problem
R233 bounded warm-cache assimilation to 20,000 candidate scans per pass (cycle 288:
scanned 20000, 4.506 s, whole cycle 16.91 s), but the full estate enumeration still
walked the entire tree: cycle 287 logged `Assimilation estate enumeration: 230116
candidates in 49.2s`. A probe of `engine_state/assimilation_enum.json` showed the
42.2 MB candidate list parses in 0.36 s; the 49 s cost is the recursive scandir walk
plus per-file stat of ~230k files. Refresh runs every 4 assimilation passes.

## Change
`Core/assimilation.py` adds `enumerate_candidates_with_cache(roots, max_depth, dir_cache)`
and `_scan_directory_direct(dirpath)`:

- Each cache entry stores a directory's own `mtime_ns`, the eligible files directly in
  it (extension and `MAX_FILE_BYTES` filters applied) and its non-skipped subdirs.
- A refresh stats every cached directory (one stat per directory, 43,684 dirs in the
  probe) and reuses the cached files/subdirs when `mtime_ns` is unchanged. Any entry
  add/remove/rename changes the directory's mtime, so only that directory is rescanned;
  a change in a child directory is caught when the walk reaches that child.
- `Core/autonomous_integration.py` keeps `_assimilation_dir_cache`, invalidates it when
  assimilation roots change, and uses the cached enumerator at refresh.
- `Core/persistence_manager.py` persists `dir_cache` alongside `candidates` in
  `assimilation_enum.json` (compact JSON) and restores it on load.

## Evidence (worktree, 2026-12-20)
- Probe on the configured roots (`Knowledge`, `Root Brain`), non-elevated token:
  first enumeration 46.09 s, 228,729 accessible candidates, 43,684 directories;
  persisted cache 99.8 MB (write 0.96 s, load 0.66 s); warm second enumeration
  **1.42 s**, identical candidate list (32x faster). The live scheduled task sees
  1,389 additional files under directories that deny listing to the non-elevated
  probe token; the first live refresh populates those under the task token.
- Red → green: 3 new tests failed before implementation (ImportError for
  `enumerate_candidates_with_cache`; `dir_cache` absent from persisted enum), then
  `14 tests OK 0.359 s` in `Tests/test_assimilation_cache.py`.
- Worktree full suite: **261 tests OK 74.954 s**; live `engine_state` hashes
  byte-identical before/after.

## Caveats
- Directory mtime tracks entry changes, not file-content changes; content/size changes
  of an existing candidate remain detected by the assimilation path index (R230).
  An existing candidate that grows past `MAX_FILE_BYTES` stays listed until its
  directory changes, at which point the size filter excludes it.
- ACL changes on a directory without an mtime change are not tracked until the next
  directory entry change.

## Closure (2026-12-20)
- Merged to main as `8e660c3` (`Merge R234: cache estate enumeration by directory mtime`).
- Main full suite on merged tree: `Ran 261 tests in 58.437s` — OK; live `engine_state`
  hashes byte-identical before/after.
- Live cycle 289 (first merged run, refresh pass 52): `Assimilation estate enumeration:
  230119 candidates in 21.2s`; `dir_cache` persisted with 44,768 directories
  (`assimilation_enum.json` 100.7 MB); cycle total 30.57 s (saves the 21.2 s refresh
  cost for the next three passes). Warm replay against the persisted live cache in the
  non-elevated probe token: 1.38 s for 44,170 reachable directories (the probe token
  cannot stat 598 directories that the scheduled-task token captured). Next warm live
  refresh is pass 56 (cycle 293).
