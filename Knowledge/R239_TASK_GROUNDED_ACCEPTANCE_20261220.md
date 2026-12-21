# R239 — Task-Grounded Acceptance (closure)

Date: 2026-12-20

## Problem
Proof must not come from built-in probe strings or trivial wrappers around identity.
Before R239 the store held tens of thousands of motionless `proven` morphisms whose
"evidence" was synthetic; honest reclassification in R237 made the measured counts zero
but left no task-grounded route to establish proof for a genuinely non-trivial transform.

## Change
- `Core/autonomous_integration.py`: `independent_acceptance_check()` now accepts a
  morphism only with real task evidence (`task_id`, `input`) and independent probes.
  Identity returns `identity_no_transform`; missing/empty evidence returns
  `no_task_evidence` with fidelity `None`. Accepted metadata records `acceptance_scheme`,
  `acceptance_reason`, `task_evidence_count`, `task_evidence_digest`, `accepted`,
  `accepted_probe_count`, `distinct_outputs`, and `accepted_task_evidence`.
  `accept_for_registration()` marks rejected morphisms terminal; accepted morphisms are
  non-synthetic and no longer dead-end pruned. Added `_acceptance_task_evidence()` and
  `task_evidence_from_estate_roots(..., limit=5)`.
- `Core/mathematics/transfer_spec.py`: declared unary operations
  (`upper`, `lower`, `strip`, `swapcase`) and consistent constant-affix rejection so
  trivial wrappers cannot satisfy acceptance.
- `Core/persistence_manager.py` (follow-up `5c518fa`): rehydrated accepted morphisms
  revalidate against `engine._acceptance_task_evidence()` first, then estate task
  evidence; when none exists the evidence keyword is omitted so `no_task_evidence`
  remains detectable. Rejected rehydrated morphisms are demoted.
- Tests: new `Tests/test_r239_task_grounded_acceptance.py` (9 tests); R237/R238 and
  self-drive/self-actualization specs updated to assert the honest zero
  (`measured_morphisms == 0`, `proven_morphisms == 0`, no `latest_synthesis_count > 0`
  assertion).

## Verification
- Worktree full suite: **301 tests OK in 92.0s** (`C:/fabricarun/suite_r239_full.log`).
- Main isolated suite after merge: **301 tests passed in 58.2s**, 0 failures/errors/skips
  (`C:/fabricarun/suite_r239_main.log`, `SUITE_RESULT tests=301 ... ok=True`).
- Commits: `2891159` (R239), merge `4685407`; follow-up `5c518fa`, merge `0605f1a`.
- Live state after merge: cycle **314**; during closure the scheduled driver completed
  cycle **315** (`cycle_count.json`) with `last_error: null`. Latest status:
  `proven_morphisms: 0`, `measured_fidelity: 0.0`. Latest trend line:
  `hypothesis_fidelity: 0.99` (synthetic hypothesis score, not measured), total
  morphisms **48,902**, `synthesized_this_cycle: 1,599`.
- Custody receipts: `R:/FabricaUltima/historical/r239_task_grounded_acceptance_8f3c2d17a9b4e561/`
  (preimages for `autonomous_integration.py`, `transfer_spec.py`) and
  `R:/FabricaUltima/historical/r239_followup_rehydration_evidence_4bf41f4b67e996e7/`
  (preimage for `persistence_manager.py`, sha256 pinned, RECOVERY.txt with “Do not apply
  without owner approval.”).

## Honest status
`proven_morphisms` remains **0** and `measured_fidelity` **0.0**. R239 establishes a
non-trivial, task-grounded acceptance path; it does not manufacture proof. The store is
still accumulating unproven synthesis (1,599 new morphisms in the latest cycle) and R240
must bound and label hypothesis birth rather than treat volume as progress.
