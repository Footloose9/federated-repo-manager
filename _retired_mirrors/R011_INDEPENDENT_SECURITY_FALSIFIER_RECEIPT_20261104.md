# Blueprint Genesis - R011 Independent Security Falsifier Receipt

**Status:** OWNER_LOCAL_NONCANONICAL_READ_ONLY_REVIEW. Not a Root/PB native receipt, accepted trust, authorized hardware operation, or replacement for an independent security auditor.
**Scope:** Additional noncolliding source review and one disposable rollback test on The_Launchpad. Historical R011 package is unchanged.

## Pinned R011 evidence

- Checkpoint: `BLUEPRINT_GENESIS_M001_TRUST_CHAIN_R011_20261105/R011_TRUST_CHAIN_FEASIBILITY_CHECKPOINT.json`, SHA-256 `431104AD93A9C3FF996AD4D497FF190A14B3352898E6CF42E23BC326EB4E4582`.
- Manifest: `BLUEPRINT_GENESIS_M001_TRUST_CHAIN_R011_20261105/MANIFEST.json`, SHA-256 `EAC5FE736301D8A309EEB8AE7F1BE15880237A40313A70F6D1D203FD9C91DA1D`.
- Integrity receipt: SHA-256 `03658932F05A90C873CCE12A3999405909DEF61D322A4FFE8680CA7F16D32130`.
- Independently rehashed six manifest-listed artifacts plus 31 source-lineage records, all matched.
- Root native readback: M001 Epoch 1/Generation 0, authority NONE, cryptographic currentness NOT_ESTABLISHED, Stage A public signature true, detached Stage B verification false, issuer custody false, Witness false, registrar false.
- PB native readback: CURRENT Epoch 024, Store match; no protected effect in this review.

## Finding F1: Host wall-clock disagreement (unqualified freshness)

Two direct observations in the same review:
- ChatGPT user-local time source: `2026-11-04T18:42:22-05:00`.
- The_Launchpad Windows host: `2026-11-05T01:42:39.9403354-05:00`.
- Approximate discrepancy: host reported ~7 hours ahead of the user-local source.
- Windows Time service: STOPPED, startup MANUAL; `w32tm /query /status` reported the service was not started (`0x80070426`).

**Consequence:** The current Windows host wall clock is NOT independently qualified for delegation `issued_at`, `expires_at`, TTL, freshness or timestamp-based authority decisions. The comparison establishes a discrepancy, not which reference is correct. Obtain independently verifiable trusted-time provenance and verify source/offset before a native expiry assertion. A TPM counter is monotonic state, not an automatic wall-clock source.

## Finding F2: SQLite nonce registry is not anti-rollback custody

Source under test:
`work/MRS3_M001_TRUST_CONTRACT_R016_ISOLATED/m001_delegated_attestor_r016.py`
SHA-256 `1885F5973B54C5AD9D8517B756962C6E8B4615B620377A59B4ABA14FA99E52EB`.

Exact helper invoked: `_consume_nonce(path, nonce, now)`. Disposable SQLite database only, created under a temporary directory and removed automatically. No Founder signing, native Witness, provider keys, Root/PB Store, or registrar operations.

Observed sequence:
1. First nonce consumption on the disposable database: ACCEPTED.
2. Duplicate consumption on unchanged database: refused `NONCE_REPLAY`.
3. Restore the disposable database to its pre-consumption bytes.
4. Repeat the nonce: ACCEPTED after rollback.

**Consequence:** This is a verified limitation of an intentionally SYNTHETIC/NONCANONICAL helper, not a newly diagnosed production exploit. The SQLite nonce register proves local idempotency only within its existing rollback domain; it cannot qualify as a separate rollback-resistant consumed-event Witness. Require protected monotonic state outside the domain being restored and cold independent readback.

## Finding F3: Provider presence, synthetic policy flags and archived proofs

- Microsoft Platform Crypto Provider / Pluton provider listings do not prove current protected issuer key existence, non-exportability, independent attestation, or exact M001 signing.
- `certutil -csplist` returned `E_NOTIMPL` in R011; that limits this enumeration path, not all provider implementations.
- The R011 issuer-binding verifier uses synthetic fixture booleans and cannot authorize real cryptographic custody.
- R016 uses an injected `Policy.now` (synthetic), not a demonstrated native trusted clock.
- R014 validates a public Founder-possession receipt but does not establish independent operational issuer custody.
- Archived Android StrongBox evidence is not live key/device possession; an independently issued live challenge is required.
- Historical ordinary TPM NV evidence is `TPM_NT_ORDINARY`; a genuine monotonic counter type and independent rollback behavior are not established.
- R011 preserved the historical R002 negative fixture: it expects recovery absence while newer evidence reports recovery presence. That failure is a stale predecessor expectation, not a new current Store corruption claim.

## Suggested smallest next engineering and qualification steps

1. Independent security review of the currently selected issuer acceptance contract, provider/key-attestation evidence and issuer-vs-Founder separation.
2. Read-only trusted-time diagnosis against an independently reliable reference; explicitly classify host clock trust for TTL and expiry checks. Do NOT silently start a service, change system time or alter security policy.
3. Read-only verification of selected TPM/Witness API semantics and independent rollback domain. Do not classify an ordinary NV object or local SQLite as a monotonic Witness.
4. If actual qualified effect owners and separate native gate exist, propose one isolated non-Founder disposable provider test and a separately gated disposable Witness test; require source receipts, cold verifier, reset/restore refusals, recovery, and rollback.
5. Root acceptance remains blocked until issuer custody, Witness, registrar and native effect-side adoption are independently proven. Keep the learning-consumer integration parked unless its predicate changes.

## Non-effects

No persistent test daemon, worker, lease, claims, key generation, signature, TPM write, Witness increment, time-service start, clock change, Root/PB Store mutation, registrar adoption, or automation restart. Only the present additive receipt is written. This receipt is a candidate for the existing Fabrica Ultima learning and Trace Gap ingestion; its presence is NOT a native acknowledgment.

**Reusable principle:** Local duplicate-request refusal does not imply rollback-resistant replay protection; cryptographic freshness cannot be inferred from an unqualified wall clock.
