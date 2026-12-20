# R237 — Concept resolution closure and honest proof (closure)

Date: 2026-12-20
Status: MERGED, LIVE-VERIFIED, CLOSED
Commits: `5063882` (independent acceptance + concept resolution), `7ff1ce8` (immediate resolution pass + proof endpoint persistence)
Merges: `9b44708`, `100d91f`; merged HEAD `100d91f`
Custody receipt: `R:/FabricaUltima/historical/r237_concept_closure_honest_proof_abac99d6d3dc8908/` (four preimages hash-verified: autonomous_integration.py, concept_model.py, deep_cross_transfer.py, persistence_manager.py).

## Outcome

### Honest proof
- `independent_acceptance_check` is a separate harness (held-out probes, structural rules) from the synthetic exercise. It rejects identity, self-transfer, contract mismatch (unified/text channels compatible), nondeterminism, partial/non-total functions, constant/degenerate maps, empty outputs, and edge failures.
- Only independently accepted morphisms carry `proven: true` and `provenance: independent-acceptance`; synthetic exercise results are labeled `synthetic-fidelity`/`exercise-provenance` and never score measured fidelity.
- Auto-generated cross-faculty morphisms are real adapter transforms (`t_adapter(s(x))`), not identity copies. Meta-learner pattern morphisms and relaxation seeds are born unproven (`pattern-probe-unaccepted`, `synthetic-transfer-seed`) and enter registration only as hypotheses; `accept_for_registration` applies the independent check before they can score.
- Rejected morphisms get terminal `acceptance_state: rejected` so they do not requeue forever.
- `_prune_dead_synthesis` protects endpoints of independently accepted morphisms so proof is not deleted as dead-end synthesis.

### Concept resolution closure
- `ConceptEntry` gains `resolution` and `resolution_attempts`, serialized and round-tripped.
- `ConceptDictionary.resolve_unresolved(terms, records_by_title)` deterministically accepts only an explicit definitional sentence about the term found in the cited assimilation record (source_ref preserved, SOURCE_ASSERTED). Without such evidence it sets `closed_insufficient_evidence` while leaving the epistemic state UNRESOLVED — nothing is fabricated. Terminal dispositions are not re-attempted.
- The Strategy 3.6 pass runs immediately while any pending (canonical None, no disposition) concepts exist, then returns to the periodic interval.

## Live verification
- Main isolated suite: `SUITE_RESULT tests=287 failures=0 errors=0 skipped=0 ok=True` (47.689s). Worktree suite: Ran 287 tests in 74.915s OK.
- Live cycle 302 (first R237 cycle): 46,520 exercised; 871 accepted; 45,649 rejected; measured 0.90 from freshly generated transforms. Before the prune guard was deployed, persistence consolidation pruned 1,456 dead-end synthesized morphisms, including those 871, so disk retained only rejected restored identities.
- Live cycle 303 (with guard + immediate resolution): `Concept resolution: attempted 87670, resolved 9, closed 87661, pending 0` (39.2s pass); `Exercise: 0 morphs exercised, 0 accepted, 0 rejected`; measured fidelity 0.0; proven_morphisms 0.
- Persisted concept store: 96,277 entries; 8,607 canonical; 87,661 closed_insufficient_evidence; 9 resolved_from_record. Examples: automation, bun, componentization (all with cited assimilated source_refs).
- Persisted morphisms: 45,140 all rejected synthetic-identity (restored legacy functions are placeholder identities; no real transfer function was serialized historically and they fail independent acceptance).
- Trend channel now shows the honest worse number: cycle 302 measured 0.9 (871 ephemeral), cycle 303 measured 0.0 (0 proven). Hypothesis channel 0.99 remains barred from scoring.

## Consequence / limitation recorded honestly
All pre-existing `exercise-probe` proven claims were synthetic and are now rejected. Since synthesized morphisms are born only from proven inbound parents (Option 2), zero persistent proven morphisms means no new synthesized morphism is born after cycle 303 until independent discovery creates a fresh accepted transfer. This is the truthful state; no evidence credit is fabricated to keep the displayed number high.
