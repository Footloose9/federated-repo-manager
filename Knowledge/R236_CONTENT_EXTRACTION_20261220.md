# R236 — Real content extraction, structure, and citations (closure)

Date: 2026-12-20
Status: MERGED, LIVE-VERIFIED, CLOSED

## Outcome
Assimilation now reads repository code as inert text. `.py` files join `KNOWLEDGE_EXTS`; parsing uses in-process `ast.parse` only (never imported, never executed). Records are structured as `assimilation_record_v2` with full-file hashing, bounded chunks (`MAX_CHUNK_CHARS = 4000`, `MAX_STORED_CHUNKS = 4`, full count reported), symbol extraction for modules/classes/functions/imports/tests, and stable section citations (`#L<start>-L<body_line>`). Extraction caps: `MAX_EXTRACT_ITEMS = 200`. Secret redaction runs before hashing/persistence and also covers quoted JSON/YAML `"key": "value"` pairs.

## Commits
- Implementation commit: `99b3281` — R236: real content extraction with full-file hashing, structured records, and citations.
- Merge commit: `f183f98` — Merge R236: real content extraction, structured records, citations.
- Follow-up commit: `c3b1095` — R236: include code roots in scheduled driver and force full persistence on one-shot exit.
- Follow-up merge: `db209cc` — Merge R236 follow-up: driver content roots and forced full save.

## Verification
- Post-merge isolated suite on main: `Ran 279 tests in 53.732s` — `OK` (`tests=279 failures=0 errors=0 skipped=0 ok=True`).
- `py_compile`/AST syntax check passed for `Core/assimilation.py` and `Core/self_drive.py`.
- Live cycle 300 with code roots (`Core`, `Scripts`, `Tests`, `Knowledge`, Root Brain):
  - `[Cycle 300] Assimilation estate enumeration: 344867 candidates in 13.7s`
  - `[Cycle 300] Assimilation: +2290 knowledge caps (scanned 20000, dup 17442, unchanged 14452, estate 344867 files, cursor 125184) in 129.140s`
- Persisted after cycle 300: store `132379`, capabilities `140157`, `assimilation_record_v2` `2290` (all `doc_type=python`, all chunked with at least one chunk), cursor cycle `300`, path index `234706` rows, `index_hashes_missing_store = 0`.

## Deliberate contract change
Two pre-existing specs assumed `.py` files were skipped as non-knowledge. Under R236 eligibility they are read as inert text, so the fixtures were changed to non-eligible `.log` files:
- `Tests/test_assimilation_cache.py`: `skip.py` → `skip.log`.
- `Tests/test_assimilation_sweep.py`: `code.py` (with `print('no')`) → `code.log` (with `no`).
This is an intentional contract change, not a relaxation of invariant coverage: `.log` still proves non-knowledge extensions are skipped.

## Defects found and fixed during live verification
1. Scheduled one-shot driver was saving only the light path: cursor and path index advanced, but `assimilation_store.json` and `capabilities.json` were not flushed unless the periodic heavy-save interval fired. A 2,108-record cycle at ~17:34 was therefore lost from the store while remaining in the index.
2. Fixed in `c3b1095`: `Core/self_drive.py` now calls `PersistenceManager.save_engine_state(engine, force=True)` after a one-shot run. The custody receipt was extended with `.predecessor/Core_self_drive.py` and `RECOVERY.txt` notes the extra preimage.
3. Rebuilt the path index from its last row per path and removed rows whose hash was absent from the store (12,551 stale rows), then reran a live cycle; after cycle 300, index rows missing from the store = 0.
4. Updated the actual scheduled task `BlueprintGenesis-M001-SelfDrive-Autonomous` via UAC-elevated PowerShell to pass `Core`, `Scripts`, `Tests`, `Knowledge`, and Root Brain as assimilation roots; the XML blueprint in `Scripts/` matches this change.

## Known limits (unchanged, explicit)
- Extraction remains bounded: at most 4 stored chunks of 4000 chars per file and 200 extracted items; full chunk counts/offsets are reported.
- `.py` is inert data only; no import or execution occurs.
- Fidelity remains unproven for R237: the numbers still derive from synthetic exercise-probe provenance and are not independent acceptance evidence.

## Custody
Receipt: `R:/FabricaUltima/historical/r236_content_extraction_bcc047e69dfb933c/` — includes preimages for `Core/assimilation.py`, `Core/self_drive.py`, `system.py`, hash manifest, and `RECOVERY.txt` ("Do not apply without owner approval.").
