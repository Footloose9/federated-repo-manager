# Root protected-gate sequence R001

This is an owner-local, noncanonical execution plan. It does not authorize any protected effect.

## Dependency order

### 1. Existing-event package review — current stopping point

Review the disposable existing-event qualification successor against the fresh Root readback, exact live Store, recovery copy, and frozen R004 safety stops. Reproduce positive and negative tests, including Store/recovery substitution, namespace/reparse collision, witness-appearance overclaim, and authority overclaim.

Acceptance: separate reviewer records acceptance of the exact repaired package bytes and negative cases. Current local evidence: the independent review found repair gaps; the repaired candidate now passes 26 tests and cold verification fails closed as `ROOT_EXISTING_EVENT_QUALIFICATION_SUCCESSOR_COLD_VERIFY_PASS_FAIL_CLOSED`, but fresh-worker replay and separate security acceptance are still pending.

### 2. Qualified issuer custody and trust

Only after step 1: construct a fresh owner-preparation action bound to the accepted package, exact existing event, current Store/recovery hashes, public-key identity, signer/writer/reviewer separation, non-exportability evidence, custody/recovery procedure, and explicit disposable scope.

Acceptance: an independent reviewer verifies the exact source and custody evidence; the effect-side issuer qualification records the key identity and public binding without treating a provider listing or encrypted PEM alone as proof.

### 3. Independent monotonic anti-rollback witness

Only after the issuer contract is accepted: qualify a separately protected consumed-event witness outside the same rollback domain. Preferred candidate: an independently reviewed TPM-backed NV counter plus a non-exportable signing key, or an equivalent separately protected device. The witness must prove monotonicity, replay rejection, recovery behavior, and exact binding to the versioned policy/release envelope.

Acceptance: independent positive/negative tests show increment, replay refusal, rollback detection, cold recovery, and no false success when the witness is unavailable.

### 4. Native Root registrar adoption

Only after steps 1–3: use an actual authenticated Root effect-side adapter to ingest the accepted attestation and witness envelope, verify current Store/recovery identity, and record adoption. The current Original Root MCP cannot perform this; it exposes read-only status/readiness/continuity only.

Acceptance: the Root-native readback itself changes to the adopted/current state and independently reports the exact event, issuer, witness, policy revision, and receipt. A local checkpoint or ChatGPT/Codex response cannot satisfy this step.

### 5. Scoped Root delegation and constituent admission

Only after native adoption: create the exact versioned delegation envelope with target constituent, capabilities, scope, TTL, replay/epoch rules, deny-by-default behavior, rollback, and owner approval. Admit one constituent at a time and verify the Root-native readback.

Acceptance: Root reports the scoped delegation/admission; the constituent receives only the declared capabilities; out-of-scope, stale, replayed, and revoked requests fail closed.

## Human action boundary

No immediate human action is currently ready. The next actionable human gate is after the separate security review accepts the existing-event qualification successor. At that point the Founder reviews and authorizes the exact, freshly hashed owner-preparation action; no password or private key is sent to ChatGPT/Codex.

## Non-regression rules

- Do not replay genesis or create a second Store, issuer, witness, registrar, scheduler, or Root.
- Do not bypass `BASELINE_POLICY_CONFLICT_STOP`.
- Do not treat the VeraCrypt copy, DPAPI/CNG, provider key listing, local hash, plugin, or project membership as Root authority.
- Preserve all prior artifacts, hashes, dirty worktrees, and rollback paths.
