# Root global security-convergence checkpoint — R002

Date: 2026-11-11  
Status: `GLOBAL_CHECKPOINT_SUCCESSOR_R004_HARDENING_RECORDED`  
Supersedes: `ROOT_GLOBAL_SECURITY_CONVERGENCE_CHECKPOINT_R001_20261111`

## New durable result

The next implementation lane from R001 is complete as an isolated software
candidate: P-256/R118 registrar R004.

R004 closes the remaining software gaps identified in the convergence plan:

- explicit timezone-aware trusted-time input is required for expiry decisions;
- recovery-generation rollback is rejected;
- audit covers every database row, including rogue namespaces;
- row/body identity and timestamps are cross-checked;
- stored signatures are reverified against the configured issuer pin;
- non-advancing heads fail audit.

Verification: `8/8` focused tests, `155/155` full local tests, `6/6` Windows
candidate tests, and Python compilation on both environments all pass. The
implementation and receipt remain owner-local,
software-only, rollbackable, and unqualified for native authority.

## Current Root boundary

Root remains `LOCAL_GENESIS_RECORDED_BOUNDED` with authority `NONE` and
cryptographic currentness `NOT_ESTABLISHED`. The existing M001 event remains
the only genesis. Issuer custody, monotonic witness, native registrar adoption,
and protected Store mutation remain unestablished.

PB remains current at Epoch 024 with store-hash match, zero Ready Work, zero
materialized human gates, Foreman PASS, and Hive PASS.

The real protected-head API surface remains preserved, but its current Android,
file, and simulated-TPM backends are not qualified independently protected
hardware currentness.

## Next order

1. Compare R004 with the exact existing R118/G2B source owner.
2. Use R004 as the behavioral registrar input for the bounded local development
   lane.
3. Continue read-only qualification of one named TPM/TBS or Android
   secure-element backend in parallel.
4. Stop at the separate disposable protected-CAS human gate.
5. Qualify G1 issuer custody separately.
6. Perform native R118 adoption and cold readback only after the prior gates
   pass.

No owner input is needed at this stage. Root currently exposes zero actionable
human gates.
