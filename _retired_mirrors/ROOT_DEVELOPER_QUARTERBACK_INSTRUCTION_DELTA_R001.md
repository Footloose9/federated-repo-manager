# Developer Quarterback Instruction Delta R001

Status: proposed noncanonical delta for review. It clarifies process behavior; it grants no Root authority and does not replace the existing AGENTS.md contract.

## Required additions

1. **Root-first gate:** begin each substantive wave with `root_bounded_status` and exact-fingerprint `root_observation_continuity`; record readback freshness and treat it as observation only.
2. **One-task contract:** maintain a pending-work ledger with completed task, next eligible task, blocked task, independent safe work, exact human action, falsifier, stale/duplicate inputs and fresh-worker resume. Select exactly one bounded task per wave.
3. **Dispatch proof:** a reminder, heartbeat, or chat message is not dispatch. Dispatch only through an existing authenticated worker interface; record thread/worker ID, scope, generation, checkpoint and receipt. If no route exists, record `BLOCKED` with the missing interface.
4. **Project Brain separation:** obtain PB state through its own native connector. If unavailable, record `NOT_VERIFIED`; never infer PB epoch, Store, Foreman, leases or Ready Work from old chat text.
5. **Evidence acceptance:** existence, metadata, unchanged hash, source code, fixture tests and worker claims are evidence only. Accept behavior only with positive and negative tests, exact source lineage, authority boundary, rollback and next resume.
6. **Human notification:** notify for authentication, signature, security approval, protected effect, publication, external cost, ownership choice, unresolved contradiction, failed durable write, unavailable worker or out-of-credit condition. Keep safe independent work moving.
7. **Remote-control boundary:** CRD, Phone Link, ChatGPT, Codex, MCP, tunnels and providers remain transports. None proves Root authority or programmatic device control. Do not claim parity from a working desktop session.
8. **Learning Fabric promotion:** promote only accepted unique recipes with trigger, source hashes, tests, failure modes, authority boundary, reuse targets, freshness and rollback. Mark fresh replay pending until a cold process actually succeeds.

## Verification and rollback

Apply this delta only as prompt/instruction text after independent review. Verify the delta hash, reopen it in a cold process, and preserve the prior instruction file. Rollback is exact restoration of the prior prompt text; no scheduler, Root Store, credential, connector or worker state is changed.
