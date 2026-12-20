# R004 / P4 — Source-bound evidence, Trace Gap, HUD and observational shadow

Classification: OWNER_LOCAL_VERIFIED_CANDIDATE. Root/PB authority effect NONE.

## Basis and scope

This isolated worktree is a parallel target-first successor to commit
28ac1f570849f6875219d69e4dcbf1d31654cd74.
R003/P3 was reused as a verified source donor. The new evidence importer
operates in the SAME GreenfieldRoot disposable SQLite Store as the test-only
issuer, executor, receipts and Librarian. It creates no second live Brain.
The original QB worktree was not modified.

## Implemented

- src/target_evidence_import.py: source-pinned portable P3 evidence import,
  six sources, 85 records, 182 comparable historical assertions, idempotent
  mapping, semantic contradiction quarantine, atomic rollback and cold
  cross-source integrity verification. No past task/grant promotion.
- src/target_evidence_view.py: typed historical component/task projections,
  candidate dependency graph, Trace Gap, bounded owner HUD and
  observational status comparison. All historical content is noncanonical.
- data/p4_bundle_manifest.json: exact allowed source identities, schemas and
  SHA pins, with no raw document bodies.
- scripts/bootstrap_local_evidence.py: one-time local rehydration of separately
  stored owner evidence with source pin checks and no network.
- scripts/p4_smoke.py: source-bound owner-test intent, Ed25519 test
  authorization, simulated effect, durable receipt/learning acknowledgment
  and enriched read-only HUD.
- scripts/p4_cold_driver.py: two-process test-only offline preparation and
  independent cold signature/receipt/ACK/event-chain verification.
- tests/test_target_evidence_p4.py: 23 adversarial/integration tests.

## Privacy and portability

The frozen historical source documents and R003 native observation snapshot
are EXCLUDED from Git by .gitignore patterns data/frozen/ and data/native/.
Disposable SQLite files are also excluded. Do NOT force-add or publish these
owner-local materials. An independent device needs a separately carried local
evidence bundle restored through the explicit bootstrap utility.

Pinned bundle manifest SHA-256:
67D896BCF6C93E07E017FE6A102242C914050EA2657B8A4FD41D0D3596B8CF09.

## Tests and evidence

- Inherited greenfield issuer/workflow regressions: 9/9 PASS.
- New R004 integrated evidence, Trace Gap and HUD tests: 23/23 PASS.
- Combined branch suite: 32/32 PASS.
- Prior separate R003 P3 donor tests: 35/35 PASS (not counted again).
- Frozen historical import: six source files, 85 records, 182 comparable
  assertions; zero conflicts in actual frozen inputs.
- Deliberately injected contradictions quarantine and cause REVIEW_REQUIRED.
- R022 historic census: 26 components, BOUNDED_NOT_EXHAUSTIVE.
- R006 historical actions: 13, none automatically selected as native work.
- Declared source dependencies: four; independently mechanically verified
  causal effects: ZERO. Do not confuse declared labels with proven edges.
- Independent cold process: stored Ed25519 test-only decision, source scope,
  simulated effect receipt and durable ACK reverified; test event chain held.
- Target/read-only historical source-status comparison: PASS with explicit
  NOT_BEHAVIORAL_EQUIVALENCE and NO_NATIVE_AUTHORITY classifications.
- No network, paid provider, production service, live task/lease, credential
  or canonical Root/PB mutation. An independent short-lived Windows PSAPI
  evidence-projection probe measured current-process working set at 25,735,168
  bytes before and 27,095,040 bytes after; NOT a resident-service budget or
  production performance guarantee. Earlier cold receipt retained RSS unavailable.

## Next distinct engineering task

Qualify a bounded non-authoritative behavioral shadow using the SAME inputs
against actual legacy read-only planning and projection semantics. Do not
mistake matching status counts for behavioral equivalence. Continue to
qualify real issuer trust, effect-owner authorization, canonical-state
migration, independent physical recovery and Human Principal cutover
as separate safety gates. The old stack remains reversible until genuine
native acceptance of its replacement.

## Reproduction

Use Python 3.12 from the branch root:

    C:\Python312\python.exe -B -m unittest discover -s tests -p "test_*.py" -v

The cold driver requires a separate owner-local proof home and an explicitly
chosen read-only native observation file. It must never target canonical
Root/PB Stores or live services.
