# R240 — Bounded Hypothesis Birth and Rejected-Hypothesis Pruning (closure)

## Problem
The cross-faculty synthesizer could report synthesis activity without any proven
parent route: Strategy 3 counted capability shells (1,599/cycle) while registering
zero morphisms, because it generated phantom capabilities with zero morphisms and
used random suffixes. Separately, terminal rejected hypotheses were never bounded:
the live store had 48,917 rejected morphisms (48,850 synthetic-identity, 47
rehydration-rejected) and the archive had grown to 105 MB.

## Change
- FabricaUltimaSynthesizer returns None (and births no capability and no morphism)
  unless at least one proven parent route contributed; existing source->target
  routes are not duplicated (idempotent per deterministic suffix).
- Synthesis suffixes are deterministic per cycle (`_c{cycle}_{i}_{j}`), replacing
  random integers, so replay/restart reproduces the same names.
- AutonomousReconciliationEngine.MAX_SYNTHESIS_PER_CYCLE = 64 explicitly bounds
  cross-faculty synthesis per cycle (and by recovery need when recovering).
- PersistenceManager._prune_rejected_hypotheses keeps at most 2,000 terminal
  rejected hypotheses, archives the excess into capabilities_archive.jsonl
  (reversibly), and never touches accepted/proven morphisms. It runs during
  heavy-save consolidation before dead-synthesis pruning.
- The cycle guard now asserts 0 <= synthesis_count <= MAX_SYNTHESIS_PER_CYCLE
  instead of demanding > 0.

## Tests
- Tests/test_r240_hypothesis_birth_policy.py (5 tests): no proven parent births
  nothing; proven parent births exactly one morphism and is idempotent; cap is
  explicit and bounded; pruning archives excess and keeps accepted; pruning is a
  no-op under cap.
- Updated Tests/test_self_actualization.py to the honest zero contract (bounded
  synthesis, no phantom `_synthesis` capabilities when synthesis is zero).

## Verified
- Isolated full suite: 306 tests OK (C:/fabricarun/suite_r240_main.log).
- Live cycle 317: synthesized_this_cycle = 0, proven_morphisms = 0,
  measured_fidelity = 0.0; consolidation pruned 47,088 rejected hypotheses and
  kept 2,000; archive rotated 105.0 MB -> 21.0 MB.
- Retained store: 2,000 rejected morphisms (1,982 synthetic-identity,
  18 rehydration-rejected); zero proven.
- Pre-image receipt: R:/FabricaUltima/historical/r240_bounded_hypothesis_birth_a11b1b86cb41b22c
  (Core/autonomous_integration.py, Core/mathematics/deep_cross_transfer.py,
  Core/persistence_manager.py; RECOVERY.txt requires owner approval).
- Commit: 0c2e717.
