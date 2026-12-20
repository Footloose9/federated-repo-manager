# AGENT_TO_AGENT_PROTOCOL_v1

**Project:** Hyperfabric Evolution  
**Workstream:** 16 — Agent-to-Agent Protocol  
**Status:** PRE-ADOPTION REVISION 2 / PROPOSED FOR MASTER ADOPTION  
**Document revision:** 2  
**Target protocol version:** 1.0.0  
**Protocol family:** Hyperfabric Control Fabric  
**Scope:** Machine-readable program-control communication semantics. This specification does **not** define scheduler/runtime, queues, storage, deployment topology, checkpoint implementation, or incident recovery.

---

## 1. Purpose

`AGENT_TO_AGENT_PROTOCOL_v1` defines the deterministic message contract used by the Hyperfabric Control Fabric for tasks, workstream handoffs, project events, approvals/human gates, artifact provenance, dependency resolution, and Master-level decision proposals.

The protocol exists so that program state can be reconstructed and validated from machine-readable records rather than from conversation history.

### 1.1 Normative principles

1. The Control Fabric is the program system of record; chats are reasoning/review interfaces.
2. Execution-critical orchestration is deterministic.
3. Every schema is explicitly versioned.
4. XRPL issued assets are identified by full `(currency, issuer)` identity; ticker-only identity is invalid.
5. Automation fails closed on ambiguous, malformed, unauthorized, stale, conflicting, or unverifiable state.
6. A0–A3 work may become autonomously dispatchable.
7. A4 low-risk commits are not automatically enabled in the initial control architecture.
8. A5 is a human/architectural gate.
9. A6 is an execution/signing/capital gate.
10. Specialist workstreams may propose Master-level decisions but may not self-adopt them.
11. Material artifacts carry identity, producer/task provenance, source dependencies, maturity, validation state, and SHA-256.
12. Hashes prove bytes, not truth; validation and maturity remain separate concepts.

---

# 2. Protocol namespace and versioning

## 2.1 Protocol identifier

All v1 messages MUST include:

```json
{
  "protocol": "hyperfabric-control-fabric",
  "protocol_version": "1.0.0"
}
```

## 2.2 Canonical schema identifiers

| Envelope | `schema_id` | `schema_version` |
|---|---|---|
| Task | `urn:hyperfabric:schema:task-envelope` | `1.0.0` |
| Workstream handoff | `urn:hyperfabric:schema:handoff-envelope` | `1.0.0` |
| Project event | `urn:hyperfabric:schema:project-event` | `1.0.0` |
| Approval / human gate | `urn:hyperfabric:schema:approval-envelope` | `1.0.0` |

## 2.3 Semantic-version compatibility policy

- **Major version** change: incompatible unless the consumer explicitly declares support.
- **Minor version** change: backward-compatible additive changes only; new fields MUST be optional or carried under `extensions`.
- **Patch version** change: clarifications or defect corrections that do not change the set of conformant messages or their normative semantics.
- A producer MUST NOT emit a schema version outside a consumer's declared supported range when the consumer's capabilities are known.
- A consumer receiving an unsupported **major** version MUST fail closed with `SCHEMA_MAJOR_UNSUPPORTED`.
- Unknown top-level fields are invalid in v1 unless placed under `extensions`.
- Unknown **required** extensions are incompatible and MUST be rejected.
- Unknown **optional** extensions MAY be ignored after the base envelope validates.

---

# 3. Canonical encoding and integrity

## 3.1 JSON rules

Wire objects MUST be valid UTF-8 JSON and MUST obey:

- duplicate JSON object keys are invalid;
- `NaN`, `Infinity`, and non-JSON numeric values are invalid;
- financially meaningful decimal quantities MUST be strings, not binary floating-point JSON numbers;
- no implicit coercion of strings to booleans, integers, timestamps, IDs, or enums;
- timestamps MUST be UTC RFC 3339 in the canonical v1 form `YYYY-MM-DDTHH:mm:ss.sssZ` with exactly three fractional-second digits;
- producers MUST NOT emit alternate RFC 3339 representations for protocol timestamp fields in v1;
- all SHA-256 strings emitted by v1 producers MUST be 64 uppercase hexadecimal characters.

## 3.2 Canonical JSON digest

For message-integrity and idempotency comparisons, implementations MUST use the **RFC 8785 JSON Canonicalization Scheme (JCS)**. No alternate or merely "equivalent" canonicalization algorithm is permitted for v1.

The canonical byte sequence is the UTF-8 encoding of the RFC 8785 JCS output.

`content_sha256` is calculated as uppercase hexadecimal SHA-256 over the RFC 8785 canonical byte sequence of the complete envelope **excluding the `content_sha256` field itself**. The `idempotency_key` field remains present when `content_sha256` is calculated.

`content_sha256` establishes byte-semantic integrity of the canonical envelope. It does **not** authenticate the producer. Producer authentication is an identity/trust concern and may later use transport or application signatures without changing the base semantic schema.

---

# 4. Identifier conventions

## 4.1 Message and correlation IDs

UUIDv7 is the canonical v1 identifier primitive for new protocol objects. The UUID portion MUST use the lowercase, hyphenated canonical textual representation.

| Object | Format |
|---|---|
| Message | `msg_<uuidv7>` |
| Correlation | `corr_<uuidv7>` |
| Event | `evt_<uuidv7>` |
| Handoff | `hnd_<uuidv7>` |
| Approval | `apr_<uuidv7>` |
| Artifact logical ID | `art_<uuidv7>` |
| Agent/service instance | `inst_<uuidv7>` |
| Decision proposal | `dpr_<uuidv7>` |
| Dependency | `dep_<uuidv7>` |

Task IDs retain the Master program convention:

```text
HF-<two-digit-workstream>-<sequence>
```

Example: `HF-16-001`.

## 4.2 Correlation and causation

Every envelope MUST include `correlation_id`.

- A root message creates a new `correlation_id`.
- All messages generated as part of the same logical work chain retain that `correlation_id`.
- `causation_id` MUST reference the immediate causal `message_id` when one exists.
- Root messages use `causation_id: null`.

A correlation ID is not an authorization token and MUST never be treated as one.

## 4.3 Idempotency keys

**All four canonical v1 envelope families MUST include `idempotency_key`, including `PROJECT_EVENT`.**

Canonical form:

```text
idem:<64-uppercase-hex-sha256>
```

The key MUST be derived deterministically as:

```text
idempotency_key = "idem:" + UPPERCASE_HEX(
    SHA256(
        UTF8(
            RFC8785_JCS(idempotency_material)
        )
    )
)
```

The idempotency material MUST contain exactly the semantic fields defined below. It MUST NOT include `message_id`, `created_at`, `producer`, `consumers`, `content_sha256`, or the `idempotency_key` itself. Correlation, causation, expiry, context, artifacts, and source dependencies are semantic inputs and therefore are included.

For v1 idempotency material, array order is normative. Reordering an array inside a semantic object constitutes different semantic material unless the schema for that field explicitly defines another normalization rule.

### 4.3.1 TASK material

```text
idempotency_material = {
  "family": "TASK",
  "correlation_id": correlation_id,
  "causation_id": causation_id,
  "expires_at": expires_at,
  "context": context,
  "task": task,
  "artifacts": artifacts,
  "source_dependencies": source_dependencies
}
```

Any semantic change to an existing task definition that is intended to remain the same logical task MUST increment `task.task_version`. A retry after `FAILED` MUST also increment `attempt` as specified in §8.6.

### 4.3.2 HANDOFF material

```text
idempotency_material = {
  "family": "HANDOFF",
  "correlation_id": correlation_id,
  "causation_id": causation_id,
  "expires_at": expires_at,
  "context": context,
  "handoff": handoff,
  "artifacts": artifacts,
  "source_dependencies": source_dependencies
}
```

A retransmission of the same handoff preserves `handoff_id` and all idempotency-material fields. Any semantic change to the handoff body, expiry, correlation/causation chain, context, artifact references, or source dependencies is a revised handoff and MUST use a new `handoff_id`.

### 4.3.3 PROJECT_EVENT material

```text
idempotency_material = {
  "family": "PROJECT_EVENT",
  "correlation_id": correlation_id,
  "causation_id": causation_id,
  "expires_at": expires_at,
  "context": context,
  "event": event,
  "artifacts": artifacts,
  "source_dependencies": source_dependencies
}
```

`event_id` and `occurred_at` are part of the immutable event semantic object. A retransmission of the same event MUST preserve the entire idempotency material, including `event_id`, `occurred_at`, correlation/causation, context, expiry, artifacts, and source dependencies. A newly asserted event is a new semantic event and therefore receives a new `event_id` and idempotency key.

### 4.3.4 APPROVAL REQUEST material

```text
idempotency_material = {
  "family": "APPROVAL_REQUEST",
  "correlation_id": correlation_id,
  "causation_id": causation_id,
  "expires_at": expires_at,
  "context": context,
  "approval": approval,
  "artifacts": artifacts,
  "source_dependencies": source_dependencies
}
```

### 4.3.5 APPROVAL DECISION material

```text
idempotency_material = {
  "family": "APPROVAL_DECISION",
  "correlation_id": correlation_id,
  "causation_id": causation_id,
  "expires_at": expires_at,
  "context": context,
  "approval": approval,
  "artifacts": artifacts,
  "source_dependencies": source_dependencies
}
```

### 4.3.6 APPROVAL REVOCATION material

```text
idempotency_material = {
  "family": "APPROVAL_REVOCATION",
  "correlation_id": correlation_id,
  "causation_id": causation_id,
  "expires_at": expires_at,
  "context": context,
  "approval": approval,
  "artifacts": artifacts,
  "source_dependencies": source_dependencies
}
```

Two implementations given the same conformant semantic objects above MUST produce the same v1 idempotency key.

---

# 5. Principal identity and trust model

## 5.1 Stable principal vs runtime instance

The protocol distinguishes:

1. **principal identity** — stable logical actor;
2. **instance identity** — specific process/session/container/runtime instance;
3. **workstream identity** — organizational ownership;
4. **XRPL account identity** — ledger account, when relevant;
5. **signing authority identity** — separate security-plane authority, never implied by agent identity.

These identities MUST NOT be conflated.

## 5.2 Principal reference

Canonical v1 structure:

```json
{
  "principal_id": "hf.ws16.protocol-designer",
  "principal_type": "AGENT",
  "instance_id": "inst_01994e57-7b46-7b63-a118-8e55f74d6d81",
  "workstream_id": "16"
}
```

### `principal_type` enum

- `HUMAN`
- `AGENT`
- `SERVICE`
- `CONTROLLER`
- `VALIDATOR`
- `WORKSTREAM`

### Trust rule

A message MUST NOT be trusted because the producer self-declares an authority level. Authorization is resolved against the Control Fabric's trusted principal/authority registry.

No v1 envelope contains private keys, wallet seeds, recovery phrases, signing credentials, bearer tokens, or equivalent secrets.

## 5.3 Consumer reference

Each semantic consumer is one of:

```json
{
  "principal_id": "hf.program-controller",
  "required": true
}
```

or:

```json
{
  "workstream_id": "00",
  "required": true
}
```

or a registered logical role:

```json
{
  "role_id": "MASTER_ARCHITECTURE",
  "required": true
}
```

Wildcard unauthenticated consumers are not permitted for control actions.

---

# 6. Common v1 types

## 6.1 Workstream reference

```json
{
  "workstream_id": "16",
  "name": "Agent-to-Agent Protocol"
}
```

`workstream_id` MUST be a two-character string in `00` through `18` for the current program registry.

## 6.2 Task reference

```json
{
  "task_id": "HF-16-001",
  "task_version": 1,
  "parent_task_id": null
}
```

`task_version` is a monotonically increasing integer for the semantic task revision. It is distinct from `project-event-v1.event.subject.subject_version`, which versions the Control Fabric state record for that subject. A change to task definition or a retry revision after `FAILED` increments `task_version`; ordinary task-state events may advance `subject_version` without redefining the task body.

## 6.3 XRPL asset identity

Native XRP:

```json
{
  "kind": "XRP",
  "currency": "XRP",
  "issuer": null,
  "display": "XRP"
}
```

Issued asset:

```json
{
  "kind": "ISSUED",
  "currency": "414E4F4E00000000000000000000000000000000",
  "issuer": "rPqwWemVGUx92bnu8UxnqzU1ovgxtXMKJ5",
  "display": "ANON"
}
```

Validation rules:

- `kind == XRP` requires `currency == XRP` and `issuer == null`.
- `kind == ISSUED` requires non-empty `currency` and issuer r-address.
- `display` is metadata only and MUST NOT participate in asset equality.
- An issued asset represented only by a ticker/display field is invalid: `AMBIGUOUS_ASSET_IDENTITY`.

## 6.4 Artifact reference

```json
{
  "artifact_id": "art_01994e57-7b46-7b63-a118-8e55f74d6d82",
  "name": "AGENT_TO_AGENT_PROTOCOL_v1",
  "locator": {
    "type": "REPO_PATH",
    "value": "specs/control/AGENT_TO_AGENT_PROTOCOL_v1.md"
  },
  "media_type": "text/markdown",
  "sha256": "0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF",
  "maturity": "DRAFT",
  "validation_state": "VERIFIED",
  "schema": null,
  "source_dependencies": []
}
```

### `locator.type` enum

- `REPO_PATH`
- `PROJECT_SOURCE`
- `URI`
- `LOGICAL_ONLY`

The protocol defines artifact identity and provenance but not the physical storage/retrieval implementation.

### `maturity` enum

- `DRAFT`
- `VALIDATED`
- `CANONICAL`
- `SUPERSEDED`
- `REJECTED`

### `validation_state` enum

- `UNVALIDATED`
- `SCHEMA_VALID`
- `SEMANTIC_VALID`
- `VERIFIED`
- `REJECTED`

An artifact's hash, validation state, and maturity are independent.

## 6.5 Source dependency reference

```json
{
  "dependency_id": "dep_01994e57-7b46-7b63-a118-8e55f74d6d83",
  "kind": "ARTIFACT",
  "ref_id": "art_01994e57-7b46-7b63-a118-8e55f74d6d82",
  "required_state": "VERIFIED",
  "status": "RESOLVED",
  "sha256": "0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF"
}
```

### `kind` enum

- `TASK`
- `ARTIFACT`
- `DECISION`
- `WORKSTREAM`
- `PROJECT_EVENT`
- `APPROVAL`
- `LEDGER_SNAPSHOT`

### `status` enum

- `UNRESOLVED`
- `RESOLVED`
- `BLOCKED`
- `SUPERSEDED`

A producer may **claim** a dependency is resolved, but the Control Fabric validator determines whether the required state/evidence is actually satisfied.

## 6.6 Ledger snapshot reference

When exact ledger state is material:

```json
{
  "ledger_index": 106694469,
  "ledger_hash": "6D68954EC7AD735998D5E988EF596473943A05E66A8DD8B49B36CC8E51196556"
}
```

No schema may silently substitute a different ledger for a required pinned snapshot.

---

# 7. Common envelope header

All four canonical envelope types share these fields:

```json
{
  "protocol": "hyperfabric-control-fabric",
  "protocol_version": "1.0.0",
  "schema_id": "urn:hyperfabric:schema:...",
  "schema_version": "1.0.0",
  "message_kind": "...",
  "message_id": "msg_<uuidv7>",
  "created_at": "2026-09-02T07:36:00.000Z",
  "expires_at": null,
  "producer": {},
  "consumers": [],
  "correlation_id": "corr_<uuidv7>",
  "causation_id": null,
  "idempotency_key": "idem:<sha256>",
  "context": {
    "project_id": "hyperfabric-evolution",
    "workstream_id": "16",
    "task_id": "HF-16-001"
  },
  "artifacts": [],
  "source_dependencies": [],
  "content_sha256": "<64-uppercase-hex>",
  "extensions": {}
}
```

### Required common fields

All fields above are required except:

- `expires_at` may be `null` only where the specific envelope permits it;
- `causation_id` may be `null` for root messages;
- `context.task_id` may be `null` for project-wide events not tied to one task;
- `artifacts`, `source_dependencies`, and `extensions` may be empty arrays/objects.

---

# 8. A. `task-envelope-v1`

## 8.1 Purpose

Dispatches one explicit unit of program work to a logical consumer under deterministic constraints.

`message_kind` MUST equal `TASK`.

## 8.2 Required task object

```json
{
  "task": {
    "task_id": "HF-16-001",
    "task_version": 1,
    "parent_task_id": null,
    "title": "Specify Control Fabric message envelopes",
    "workstream_id": "16",
    "state": "READY",
    "autonomy_class": "A2",
    "task_type": "DRAFT",
    "priority": "HIGH",
    "objective": "Produce deterministic v1 message schemas.",
    "constraints": [],
    "acceptance_criteria": [],
    "allowed_operations": [],
    "forbidden_operations": [],
    "expected_outputs": [],
    "dependencies": [],
    "resume_state_after_gate": null,
    "attempt": 1
  }
}
```

## 8.3 Enums

### `state`

- `BACKLOG`
- `READY`
- `ACTIVE`
- `AWAITING_EVIDENCE`
- `AWAITING_REVIEW`
- `VERIFIED`
- `DONE`
- `BLOCKED`
- `HUMAN_GATE`
- `FAILED`
- `SUPERSEDED`

### `autonomy_class`

- `A0`
- `A1`
- `A2`
- `A3`
- `A4`
- `A5`
- `A6`

### `task_type`

- `OBSERVE`
- `ANALYZE`
- `DRAFT`
- `VERIFY`
- `REVIEW`
- `PROPOSE`
- `IMPLEMENT`
- `COMMIT`
- `EXECUTE`

### `priority`

- `LOW`
- `NORMAL`
- `HIGH`
- `CRITICAL`

`CRITICAL` changes scheduling priority only. It does not bypass autonomy or approval policy.

## 8.4 Task acceptance criteria structure

Each acceptance criterion SHOULD be machine-testable when possible:

```json
{
  "criterion_id": "AC-01",
  "description": "All four required v1 envelopes are defined.",
  "verification_type": "SCHEMA_VALIDATION",
  "required": true
}
```

`verification_type` enum:

- `SCHEMA_VALIDATION`
- `HASH_VERIFICATION`
- `DETERMINISTIC_TEST`
- `EVIDENCE_CHECK`
- `HUMAN_REVIEW`
- `POLICY_CHECK`

## 8.5 Task validation rules

1. `task.task_id` MUST equal `context.task_id`.
2. `task.workstream_id` MUST equal `context.workstream_id` unless the task is a formally routed cross-workstream task authorized by the Control Fabric.
3. A0–A3 MAY be autonomous subject to policy.
4. A4 MUST NOT be treated as automatically commit-capable in the initial baseline.
5. A5 MUST enter/retain `HUMAN_GATE` before the consequential state transition.
6. A6 MUST enter an execution gate and cannot be authorized by an ordinary agent message.
7. A task with unresolved required dependencies cannot enter `READY` or `ACTIVE`.
8. A task referencing live/market-sensitive evidence MUST use a non-null `expires_at` or a pinned ledger/version constraint sufficient to prevent stale execution.
9. An expired task MUST NOT start or continue side-effecting work.
10. Unknown or ambiguous authority MUST cause `BLOCKED` or `HUMAN_GATE`, never assumption-based continuation.

## 8.6 Legal task-state transitions

```text
BACKLOG -> READY | BLOCKED | SUPERSEDED
READY -> ACTIVE | BLOCKED | HUMAN_GATE | SUPERSEDED
ACTIVE -> AWAITING_EVIDENCE | AWAITING_REVIEW | BLOCKED | HUMAN_GATE | FAILED
AWAITING_EVIDENCE -> ACTIVE | AWAITING_REVIEW | BLOCKED | FAILED
AWAITING_REVIEW -> VERIFIED | ACTIVE | BLOCKED | HUMAN_GATE | FAILED
VERIFIED -> DONE | SUPERSEDED
BLOCKED -> READY | SUPERSEDED
HUMAN_GATE -> READY | ACTIVE | BLOCKED | SUPERSEDED
FAILED -> READY (NEW REVISION ONLY) | SUPERSEDED
DONE -> SUPERSEDED
SUPERSEDED -> <terminal>
```

Any other transition is `ILLEGAL_STATE_TRANSITION`.

### Failed-task retry rule

`FAILED` is terminal for that specific `task_version` and `attempt`. A failed task may return to `READY` only by creating a **new task revision** that:

1. preserves the same `task_id`;
2. preserves the existing `correlation_id` chain;
3. increments `task_version` by exactly 1;
4. increments `attempt` by exactly 1;
5. uses a new `message_id` and newly derived `idempotency_key`;
6. sets the new task revision state to `READY`; and
7. emits an authorized task-state/revision event whose reason identifies the failed-attempt revision.

The same failed `task_version`/`attempt` MUST NOT simply restart in `READY`.

## 8.7 Task failure behavior

- Schema/semantic invalid: reject; no task side effect.
- Unsupported autonomy/gate: `AUTHORITY_DENIED`; task remains/enters `HUMAN_GATE` or `BLOCKED` according to policy.
- Required dependency missing: `DEPENDENCY_UNRESOLVED`; task enters `BLOCKED`.
- Stale/expired: `STALE_MESSAGE`; no execution; a new task revision/message is required.
- Retry after `FAILED`: the same revision is not restartable; apply the §8.6 failed-task retry rule.
- Hash mismatch in source dependency: `HASH_MISMATCH`; dependent work enters `BLOCKED`.

## 8.8 Example

```json
{
  "protocol": "hyperfabric-control-fabric",
  "protocol_version": "1.0.0",
  "schema_id": "urn:hyperfabric:schema:task-envelope",
  "schema_version": "1.0.0",
  "message_kind": "TASK",
  "message_id": "msg_01994e57-7b46-7b63-a118-8e55f74d6d90",
  "created_at": "2026-09-02T07:36:00.000Z",
  "expires_at": null,
  "producer": {
    "principal_id": "hf.master",
    "principal_type": "WORKSTREAM",
    "instance_id": "inst_01994e57-7b46-7b63-a118-8e55f74d6d91",
    "workstream_id": "00"
  },
  "consumers": [
    {"workstream_id": "16", "required": true}
  ],
  "correlation_id": "corr_01994e57-7b46-7b63-a118-8e55f74d6d92",
  "causation_id": null,
  "idempotency_key": "idem:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
  "context": {
    "project_id": "hyperfabric-evolution",
    "workstream_id": "16",
    "task_id": "HF-16-001"
  },
  "artifacts": [],
  "source_dependencies": [],
  "task": {
    "task_id": "HF-16-001",
    "task_version": 1,
    "parent_task_id": null,
    "title": "Define AGENT_TO_AGENT_PROTOCOL_v1",
    "workstream_id": "16",
    "state": "READY",
    "autonomy_class": "A2",
    "task_type": "DRAFT",
    "priority": "HIGH",
    "objective": "Define deterministic Control Fabric communication envelopes.",
    "constraints": [
      "Do not design runtime queues or deployment topology.",
      "Fail closed on ambiguous state."
    ],
    "acceptance_criteria": [
      {
        "criterion_id": "AC-01",
        "description": "Define task, handoff, event, and approval v1 structures.",
        "verification_type": "SCHEMA_VALIDATION",
        "required": true
      }
    ],
    "allowed_operations": ["READ", "ANALYZE", "DRAFT"],
    "forbidden_operations": ["CANONICAL_COMMIT", "SIGN", "SUBMIT_TRANSACTION"],
    "expected_outputs": ["AGENT_TO_AGENT_PROTOCOL_v1"],
    "dependencies": [],
    "resume_state_after_gate": null,
    "attempt": 1
  },
  "content_sha256": "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
  "extensions": {}
}
```

---

# 9. B. `handoff-envelope-v1`

## 9.1 Purpose

Transfers validated workstream output, dependency information, review requests, escalations, and decision proposals between logical workstreams without requiring the receiving workstream to reconstruct a conversation.

`message_kind` MUST equal `HANDOFF`.

## 9.2 Required handoff object

```json
{
  "handoff": {
    "handoff_id": "hnd_<uuidv7>",
    "handoff_type": "WORK_RESULT",
    "from_workstream": "16",
    "to_workstreams": ["00"],
    "task_id": "HF-16-001",
    "result_state": "AWAITING_REVIEW",
    "summary": "Protocol v1 specified.",
    "facts_established": [],
    "decision_proposals": [],
    "artifacts_created": [],
    "dependencies_resolved": [],
    "dependencies_introduced": [],
    "open_questions": [],
    "human_gate": null,
    "recommended_next_tasks": []
  }
}
```

## 9.3 `handoff_type` enum

- `WORK_RESULT`
- `DEPENDENCY_REQUEST`
- `DEPENDENCY_RESOLUTION`
- `MASTER_DECISION_PROPOSAL`
- `REVIEW_REQUEST`
- `ESCALATION`

## 9.4 `result_state` enum

- `AWAITING_REVIEW`
- `VERIFIED`
- `BLOCKED`
- `FAILED`
- `DONE`

A handoff stating `DONE` does not itself make the task DONE; the Control Fabric must validate task acceptance criteria and the legal state transition.

`handoff.result_state` describes the state of the **referenced work result/task outcome** carried by the handoff. It is not the handoff envelope's own protocol lifecycle state. Handoff protocol lifecycle is defined separately in §12.3 and is represented by HANDOFF lifecycle project events.

## 9.5 Fact record

```json
{
  "fact_id": "fact-001",
  "classification": "DESIGN_SPECIFICATION",
  "statement": "Message IDs use UUIDv7-derived identifiers in v1.",
  "evidence_refs": ["art_..."],
  "confidence": "HIGH"
}
```

`classification` enum:

- `VERIFIED_FACT`
- `LEDGER_DERIVED_FACT`
- `CANONICAL_PROJECT_FACT`
- `MODEL_INFERENCE`
- `DESIGN_SPECIFICATION`
- `EXPERIMENTAL_HYPOTHESIS`
- `USER_SUPPLIED_DESIGN_INTENT`

`confidence` enum:

- `LOW`
- `MEDIUM`
- `HIGH`

## 9.6 Master decision proposal record

```json
{
  "proposal_id": "dpr_<uuidv7>",
  "decision_id_candidate": "HFE-ADR-029",
  "title": "Adopt Control Fabric A2A protocol v1",
  "scope": "MASTER",
  "materiality": "MATERIAL",
  "proposed_status": "PROPOSED",
  "requested_action": "REVIEW_FOR_ADOPTION",
  "rationale": "...",
  "affected_workstreams": ["00", "16", "17"],
  "supersedes": [],
  "evidence_refs": ["art_..."]
}
```

### Master decision field semantics

- `scope` enum for this record in v1: `MASTER`.
- `materiality` enum: `MATERIAL`, `NON_MATERIAL`.
- A specialist-produced Master proposal MUST use `proposed_status: PROPOSED`.
- `requested_action` enum for a v1 Master decision proposal: `REVIEW_FOR_ADOPTION`.

### Master decision rule

A specialist producer MUST use `proposed_status: PROPOSED`.

A specialist workstream MUST NOT emit a handoff that claims a Master-level decision is `ADOPTED`, `SUPERSEDED`, or otherwise finalized.

Any attempt to do so is rejected as `MASTER_ADOPTION_FORBIDDEN`.

Changes to an already adopted Master-level architecture are always `materiality: MATERIAL` and require Master review; if the Control Fabric policy classifies adoption as consequential, the transition is gated through A5.

## 9.7 Dependency-resolution semantics

A `DEPENDENCY_RESOLUTION` handoff MUST identify:

- the dependency ID;
- the exact required state;
- the evidence/artifact/event satisfying it;
- the referenced artifact hash when applicable;
- the producer responsible for the claim.

The receiving workstream or controller MUST re-validate the condition before changing the dependency to `RESOLVED`.

## 9.8 Handoff acknowledgment

The primary receiving workstream MUST eventually emit a `project-event-v1` of one of:

- `HANDOFF_ACCEPTED`
- `HANDOFF_REJECTED`
- `HANDOFF_SUPERSEDED`

Receipt/parse acknowledgment is distinct from semantic acceptance.

## 9.9 Example

```json
{
  "protocol": "hyperfabric-control-fabric",
  "protocol_version": "1.0.0",
  "schema_id": "urn:hyperfabric:schema:handoff-envelope",
  "schema_version": "1.0.0",
  "message_kind": "HANDOFF",
  "message_id": "msg_01994e57-7b46-7b63-a118-8e55f74d6da0",
  "created_at": "2026-09-02T08:15:00.000Z",
  "expires_at": null,
  "producer": {
    "principal_id": "hf.ws16.protocol-designer",
    "principal_type": "AGENT",
    "instance_id": "inst_01994e57-7b46-7b63-a118-8e55f74d6da1",
    "workstream_id": "16"
  },
  "consumers": [
    {"workstream_id": "00", "required": true}
  ],
  "correlation_id": "corr_01994e57-7b46-7b63-a118-8e55f74d6d92",
  "causation_id": "msg_01994e57-7b46-7b63-a118-8e55f74d6d90",
  "idempotency_key": "idem:CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC",
  "context": {
    "project_id": "hyperfabric-evolution",
    "workstream_id": "16",
    "task_id": "HF-16-001"
  },
  "artifacts": [],
  "source_dependencies": [],
  "handoff": {
    "handoff_id": "hnd_01994e57-7b46-7b63-a118-8e55f74d6da2",
    "handoff_type": "MASTER_DECISION_PROPOSAL",
    "from_workstream": "16",
    "to_workstreams": ["00"],
    "task_id": "HF-16-001",
    "result_state": "AWAITING_REVIEW",
    "summary": "AGENT_TO_AGENT_PROTOCOL_v1 is specified and ready for Master review.",
    "facts_established": [
      {
        "fact_id": "fact-001",
        "classification": "DESIGN_SPECIFICATION",
        "statement": "All Control Fabric messages use explicit schema and protocol versions.",
        "evidence_refs": [],
        "confidence": "HIGH"
      }
    ],
    "decision_proposals": [
      {
        "proposal_id": "dpr_01994e57-7b46-7b63-a118-8e55f74d6da3",
        "decision_id_candidate": "HFE-ADR-029",
        "title": "Adopt Agent-to-Agent Protocol v1",
        "scope": "MASTER",
        "materiality": "MATERIAL",
        "proposed_status": "PROPOSED",
        "requested_action": "REVIEW_FOR_ADOPTION",
        "rationale": "Establish a deterministic communication contract for the Control Fabric.",
        "affected_workstreams": ["00", "16", "17"],
        "supersedes": [],
        "evidence_refs": []
      }
    ],
    "artifacts_created": [],
    "dependencies_resolved": [],
    "dependencies_introduced": [],
    "open_questions": [],
    "human_gate": null,
    "recommended_next_tasks": ["HF-17-001"]
  },
  "content_sha256": "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD",
  "extensions": {}
}
```

---

# 10. C. `project-event-v1`

## 10.1 Purpose

Represents an immutable fact about a program-control state transition, validation result, dependency change, message acknowledgment, artifact state, decision state, or approval state.

`message_kind` MUST equal `PROJECT_EVENT`.

Events are append-only. A later event supersedes or corrects semantics; an accepted historical event is never silently edited.

## 10.2 Required event object

```json
{
  "event": {
    "event_id": "evt_<uuidv7>",
    "event_type": "TASK_STARTED",
    "occurred_at": "2026-09-02T08:20:00.000Z",
    "subject": {
      "subject_type": "TASK",
      "subject_id": "HF-16-001",
      "subject_version": 2
    },
    "previous_state": "READY",
    "new_state": "ACTIVE",
    "reason_code": "WORK_ACCEPTED",
    "data": {}
  }
}
```

## 10.2.1 `previous_state` / `new_state` semantics

Both `previous_state` and `new_state` are required keys in every canonical `project-event-v1.event` object and each value is either a string or `null`.

1. **Entity-state transition events** (Task, Handoff, Artifact, Decision, Dependency, and Approval event families) MUST use a non-null `new_state`.
2. If the subject already existed before the transition, `previous_state` MUST be non-null and MUST equal the validator's current accepted state.
3. Creation events MAY use `previous_state: null` and MUST provide the created `new_state`.
4. **Factual/audit events** in the Message Protocol and Validation families MUST use `previous_state: null` and `new_state: null` because they do not directly transition the referenced subject's lifecycle state.
5. A producer MUST NOT place a referenced task's work state into a HANDOFF lifecycle event. For example, `AWAITING_REVIEW` belongs to `handoff.result_state` or task state, not the handoff lifecycle.

## 10.3 Core v1 `event_type` enum

### Message protocol

- `MESSAGE_ACCEPTED`
- `MESSAGE_REJECTED`
- `MESSAGE_DUPLICATE_IGNORED`
- `PROTOCOL_VIOLATION`

### Task lifecycle

- `TASK_CREATED`
- `TASK_READY`
- `TASK_STARTED`
- `TASK_STATE_CHANGED`
- `TASK_BLOCKED`
- `TASK_COMPLETED`
- `TASK_FAILED`
- `TASK_SUPERSEDED`

### Handoffs

- `HANDOFF_CREATED`
- `HANDOFF_RECEIVED`
- `HANDOFF_VALIDATED`
- `HANDOFF_ACCEPTED`
- `HANDOFF_REJECTED`
- `HANDOFF_SUPERSEDED`

### Artifacts

- `ARTIFACT_CREATED`
- `ARTIFACT_SCHEMA_VALIDATED`
- `ARTIFACT_VERIFIED`
- `ARTIFACT_CANONICALIZED`
- `ARTIFACT_REJECTED`
- `ARTIFACT_SUPERSEDED`

### Decisions

- `DECISION_PROPOSED`
- `DECISION_UNDER_REVIEW`
- `DECISION_ADOPTED`
- `DECISION_REJECTED`
- `DECISION_DEFERRED`
- `DECISION_SUPERSEDED`

### Dependencies

- `DEPENDENCY_DECLARED`
- `DEPENDENCY_RESOLVED`
- `DEPENDENCY_BLOCKED`
- `DEPENDENCY_SUPERSEDED`

### Approvals

- `APPROVAL_REQUESTED`
- `APPROVAL_GRANTED`
- `APPROVAL_DENIED`
- `APPROVAL_EXPIRED`
- `APPROVAL_REVOKED`
- `APPROVAL_CONSUMED`

### Validation

- `VALIDATION_PASSED`
- `VALIDATION_FAILED`

Domain-specific future events MAY be introduced through versioned extension schemas or later minor versions; they MUST NOT overload existing core event semantics.

## 10.4 Subject type enum

- `MESSAGE`
- `TASK`
- `HANDOFF`
- `ARTIFACT`
- `DECISION`
- `DEPENDENCY`
- `APPROVAL`
- `WORKSTREAM`
- `PROJECT`

## 10.5 Event ordering

The protocol makes **no global ordering guarantee**.

Consumers MUST use:

- `causation_id` for immediate causal relationships;
- `correlation_id` for logical workflow grouping;
- `subject_version` for optimistic state consistency;
- `occurred_at` for temporal evidence, not as sole conflict resolution.

For a state-bearing subject:

- `subject_version` is the **resulting Control Fabric state-record version after the event is applied**;
- version 1 creates the subject;
- if current accepted subject version is `N`, the next accepted state transition MUST carry `subject_version: N+1`;
- an event that attempts to apply `subject_version: N+2` when current is `N` is a `VERSION_GAP` and MUST be blocked pending reconciliation;
- two different events proposing the same next `subject_version` with different semantic digests produce `CONCURRENT_STATE_CONFLICT` and MUST fail closed.

`subject_version` is independent of a nested domain revision field such as `task.task_version`.

## 10.6 Message acknowledgment data

For `MESSAGE_ACCEPTED`, `MESSAGE_REJECTED`, or `MESSAGE_DUPLICATE_IGNORED`:

```json
{
  "data": {
    "referenced_message_id": "msg_...",
    "ack_status": "ACCEPTED",
    "reason_code": "SCHEMA_AND_POLICY_VALID",
    "retry_class": "NEVER"
  }
}
```

### `ack_status` enum

- `ACCEPTED`
- `DUPLICATE`
- `REJECTED`
- `STALE`
- `INCOMPATIBLE`

### `retry_class` enum

- `NEVER`
- `SAFE_SAME_MESSAGE`
- `REQUIRES_NEW_MESSAGE`

### Terminal semantic-acknowledgment rule

A `PROJECT_EVENT` whose `event_type` is `MESSAGE_ACCEPTED`, `MESSAGE_REJECTED`, `MESSAGE_DUPLICATE_IGNORED`, or `PROTOCOL_VIOLATION` is terminal with respect to semantic message acknowledgment. **It MUST NOT cause another `MESSAGE_*` acknowledgment event solely to acknowledge its own receipt.**

This rule deterministically prevents ACK-of-ACK recursion. Transport-level delivery confirmation, socket acknowledgment, queue acknowledgment, or persistence acknowledgment is separate and belongs to Workstream 17.

Retry timing/backoff belongs to Workstream 17; this protocol only classifies whether retry is semantically valid.

## 10.7 Event validation rules

1. Events are immutable after acceptance.
2. `occurred_at` MUST be less than or equal to the same envelope's `created_at`. Clock synchronization between hosts is not used to relax this producer-local ordering rule.
3. State-transition events MUST describe a legal transition.
4. An event producer must be authorized to assert the event type for the referenced subject.
5. A specialist workstream is not authorized to produce `DECISION_ADOPTED` for a Master-level decision.
6. `ARTIFACT_VERIFIED` requires a valid artifact SHA-256 and passing verification evidence.
7. `APPROVAL_GRANTED` must correspond to a valid approval decision envelope and exact subject digest.
8. Events whose referenced subject version has already advanced are historical/stale; they MUST NOT roll state backward.

## 10.8 Example

```json
{
  "protocol": "hyperfabric-control-fabric",
  "protocol_version": "1.0.0",
  "schema_id": "urn:hyperfabric:schema:project-event",
  "schema_version": "1.0.0",
  "message_kind": "PROJECT_EVENT",
  "message_id": "msg_01994e57-7b46-7b63-a118-8e55f74d6db0",
  "created_at": "2026-09-02T08:20:00.000Z",
  "expires_at": null,
  "producer": {
    "principal_id": "hf.validator.control",
    "principal_type": "VALIDATOR",
    "instance_id": "inst_01994e57-7b46-7b63-a118-8e55f74d6db1",
    "workstream_id": "16"
  },
  "consumers": [
    {"workstream_id": "00", "required": true},
    {"workstream_id": "16", "required": false}
  ],
  "correlation_id": "corr_01994e57-7b46-7b63-a118-8e55f74d6d92",
  "causation_id": "msg_01994e57-7b46-7b63-a118-8e55f74d6da0",
  "idempotency_key": "idem:EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE",
  "context": {
    "project_id": "hyperfabric-evolution",
    "workstream_id": "16",
    "task_id": "HF-16-001"
  },
  "artifacts": [],
  "source_dependencies": [],
  "event": {
    "event_id": "evt_01994e57-7b46-7b63-a118-8e55f74d6db2",
    "event_type": "HANDOFF_ACCEPTED",
    "occurred_at": "2026-09-02T08:19:59.500Z",
    "subject": {
      "subject_type": "HANDOFF",
      "subject_id": "hnd_01994e57-7b46-7b63-a118-8e55f74d6da2",
      "subject_version": 4
    },
    "previous_state": "VALIDATED",
    "new_state": "ACCEPTED",
    "reason_code": "MASTER_REVIEW_ACCEPTED",
    "data": {}
  },
  "content_sha256": "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF",
  "extensions": {}
}
```

---

# 11. D. `approval-envelope-v1`

## 11.1 Purpose

Represents an explicit request for human/controlled approval and the immutable decision on that request. It prevents a general conversational statement from being interpreted as broad authorization.

`message_kind` MUST equal `APPROVAL`.

## 11.2 Approval phases

`phase` enum:

- `REQUEST`
- `DECISION`
- `REVOCATION`

## 11.3 Approval classes

- `A4_MANUAL_COMMIT` — one-off manual authorization for an A4 commit while autonomous A4 is disabled.
- `A5_HUMAN_GATE` — architectural/canonical/security/policy decision requiring human authority.
- `A6_EXECUTION_GATE` — signing, submission, capital movement, destructive/security-sensitive execution authorization.

Approval class does not downgrade the target task's autonomy class.

### Approval envelope expiry rule

- A `REQUEST` approval envelope MUST have a non-null common `expires_at`, and it MUST exactly equal `approval.expires_at`.
- `DECISION` and `REVOCATION` approval envelopes are immutable historical records and MUST use common `expires_at: null`.
- The authority granted by an approved decision remains bounded by the original REQUEST expiration and single-use rules; a historical DECISION envelope does not extend that authority window.

## 11.4 Required approval object — REQUEST

```json
{
  "approval": {
    "approval_id": "apr_<uuidv7>",
    "phase": "REQUEST",
    "approval_class": "A5_HUMAN_GATE",
    "subject_type": "MASTER_DECISION_ADOPTION",
    "subject_id": "dpr_<uuidv7>",
    "subject_version": 1,
    "subject_sha256": "<sha256-of-exact-subject>",
    "requested_action": "ADOPT_MASTER_DECISION",
    "reason": "Material Master-level architecture decision.",
    "requested_by": {},
    "required_approver": {
      "principal_id": "hf.human.owner"
    },
    "requested_at": "2026-09-02T08:30:00.000Z",
    "expires_at": "2026-09-03T08:30:00.000Z",
    "use_policy": "SINGLE_USE"
  }
}
```

## 11.5 Required approval object — DECISION

```json
{
  "approval": {
    "approval_id": "apr_<same-id>",
    "phase": "DECISION",
    "approval_class": "A5_HUMAN_GATE",
    "request_message_id": "msg_<request-message>",
    "subject_type": "MASTER_DECISION_ADOPTION",
    "subject_id": "dpr_<uuidv7>",
    "subject_version": 1,
    "subject_sha256": "<same-exact-subject-sha256>",
    "decision": "APPROVED",
    "decided_by": {
      "principal_id": "hf.human.owner",
      "principal_type": "HUMAN",
      "instance_id": "inst_<uuidv7>",
      "workstream_id": "00"
    },
    "decided_at": "2026-09-02T08:40:00.000Z",
    "conditions": []
  }
}
```

## 11.6 Required approval object — REVOCATION

```json
{
  "approval": {
    "approval_id": "apr_<same-id>",
    "phase": "REVOCATION",
    "approval_class": "A5_HUMAN_GATE",
    "request_message_id": "msg_<request-message>",
    "decision_message_id": "msg_<approved-decision-message>",
    "subject_type": "MASTER_DECISION_ADOPTION",
    "subject_id": "dpr_<uuidv7>",
    "subject_version": 1,
    "subject_sha256": "<same-exact-subject-sha256>",
    "revoked_by": {
      "principal_id": "hf.human.owner",
      "principal_type": "HUMAN",
      "instance_id": "inst_<uuidv7>",
      "workstream_id": "00"
    },
    "revoked_at": "2026-09-02T08:45:00.000Z",
    "reason": "Approval withdrawn before consumption."
  }
}
```

A REVOCATION MUST bind to the same `approval_id`, exact subject ID/version/SHA-256, and approved decision it revokes. Revocation is valid only while the approval is unconsumed. A change to the revocation semantic object requires a new revocation message and new idempotency key; it does not rewrite the original decision.

## 11.7 `subject_type` enum

- `TASK_STATE_TRANSITION`
- `MASTER_DECISION_ADOPTION`
- `CANONICAL_PROMOTION`
- `SECURITY_POLICY_CHANGE`
- `CAPITAL_POLICY_CHANGE`
- `A4_PROJECT_COMMIT`
- `EXECUTION_INTENT`
- `SIGNING_ACTION`
- `TRANSACTION_SUBMISSION`
- `CAPITAL_MOVEMENT`
- `DESTRUCTIVE_OPERATION`
- `AUTHORITY_EXPANSION`

## 11.8 `decision` enum

- `APPROVED`
- `DENIED`

Expiration is represented by events; revocation is represented by an immutable `REVOCATION` phase message plus the corresponding approval event. Neither operation rewrites the original decision.

## 11.9 Approval binding

Approval is bound to **one exact subject version and SHA-256**.

If any material field of the subject changes after approval:

- the prior approval is invalid for the changed subject;
- a new approval request is required;
- the old approval MUST NOT be generalized or replayed.

All v1 approvals use `SINGLE_USE` semantics.

## 11.10 Human-gate rules

1. Only a registered principal with `principal_type: HUMAN` and appropriate authority may issue an A5/A6 `DECISION` of `APPROVED`.
2. Agents/services/controllers may create approval REQUESTs but may not self-approve them.
3. A5 approval authorizes the exact architecture/canonical/policy action described; it does not imply A6 execution authority.
4. A6 approval authorizes the exact execution subject but still does not bypass deterministic security-plane validation.
5. Expired requests cannot be approved or consumed.
6. A6 approvals MUST have finite expiration.
7. An approval can be consumed once; `APPROVAL_CONSUMED` records successful use.
8. Revocation before consumption invalidates further use.
9. Revocation after consumption cannot undo the completed side effect; it only closes any remaining authority.
10. An A5 or A6 REVOCATION MUST be issued by an authorized registered `HUMAN` principal; agents/services/controllers may not revoke human approval on their own.
11. `requested_at`, `decided_at`, and `revoked_at`, where present, MUST be less than or equal to the containing envelope's `created_at`.

## 11.11 Example — A5 Master decision request

```json
{
  "protocol": "hyperfabric-control-fabric",
  "protocol_version": "1.0.0",
  "schema_id": "urn:hyperfabric:schema:approval-envelope",
  "schema_version": "1.0.0",
  "message_kind": "APPROVAL",
  "message_id": "msg_01994e57-7b46-7b63-a118-8e55f74d6dc0",
  "created_at": "2026-09-02T08:30:00.000Z",
  "expires_at": "2026-09-03T08:30:00.000Z",
  "producer": {
    "principal_id": "hf.master",
    "principal_type": "WORKSTREAM",
    "instance_id": "inst_01994e57-7b46-7b63-a118-8e55f74d6dc1",
    "workstream_id": "00"
  },
  "consumers": [
    {"principal_id": "hf.human.owner", "required": true}
  ],
  "correlation_id": "corr_01994e57-7b46-7b63-a118-8e55f74d6d92",
  "causation_id": "msg_01994e57-7b46-7b63-a118-8e55f74d6da0",
  "idempotency_key": "idem:1111111111111111111111111111111111111111111111111111111111111111",
  "context": {
    "project_id": "hyperfabric-evolution",
    "workstream_id": "00",
    "task_id": "HF-16-001"
  },
  "artifacts": [],
  "source_dependencies": [],
  "approval": {
    "approval_id": "apr_01994e57-7b46-7b63-a118-8e55f74d6dc2",
    "phase": "REQUEST",
    "approval_class": "A5_HUMAN_GATE",
    "subject_type": "MASTER_DECISION_ADOPTION",
    "subject_id": "dpr_01994e57-7b46-7b63-a118-8e55f74d6da3",
    "subject_version": 1,
    "subject_sha256": "2222222222222222222222222222222222222222222222222222222222222222",
    "requested_action": "ADOPT_MASTER_DECISION",
    "reason": "Adopt AGENT_TO_AGENT_PROTOCOL_v1 as the Control Fabric communication baseline.",
    "requested_by": {
      "principal_id": "hf.master",
      "principal_type": "WORKSTREAM",
      "instance_id": "inst_01994e57-7b46-7b63-a118-8e55f74d6dc1",
      "workstream_id": "00"
    },
    "required_approver": {
      "principal_id": "hf.human.owner"
    },
    "requested_at": "2026-09-02T08:30:00.000Z",
    "expires_at": "2026-09-03T08:30:00.000Z",
    "use_policy": "SINGLE_USE"
  },
  "content_sha256": "3333333333333333333333333333333333333333333333333333333333333333",
  "extensions": {}
}
```

---

# 12. Lifecycle semantics across envelopes

## 12.1 Task lifecycle

Task lifecycle is defined in §8.6 and is the authoritative work-state machine.

## 12.2 Message lifecycle

Every inbound envelope follows semantic processing states:

```text
RECEIVED
  -> PARSED
  -> SCHEMA_VALID
  -> SEMANTICALLY_VALID
  -> AUTHORIZED
  -> ACCEPTED
```

Alternate terminal states:

```text
MALFORMED
SCHEMA_REJECTED
SEMANTIC_REJECTED
UNAUTHORIZED
STALE
DUPLICATE
CONFLICT
INCOMPATIBLE
```

No side effect may occur before `ACCEPTED`.

## 12.3 Handoff lifecycle

```text
CREATED -> RECEIVED -> VALIDATED -> ACCEPTED | REJECTED | SUPERSEDED
```

A receiving workstream may accept the handoff while still leaving the referenced task `AWAITING_REVIEW`.

## 12.4 Approval lifecycle

```text
REQUESTED -> APPROVED -> CONSUMED
          -> DENIED
          -> EXPIRED
APPROVED -> REVOKED   (only effective before consumption)
```

---

# 13. Idempotency and duplicate handling

## 13.1 Exact duplicate by `message_id`

If a previously accepted `message_id` is received again:

- same `content_sha256`: classify as `DUPLICATE`; do not reapply side effects; emit `MESSAGE_DUPLICATE_IGNORED` when appropriate;
- different `content_sha256`: classify as `MESSAGE_ID_COLLISION`; fail closed and emit `PROTOCOL_VIOLATION`.

## 13.2 Semantic duplicate by `idempotency_key`

If a new `message_id` arrives with an already-consumed `idempotency_key`:

- same semantic digest: `DUPLICATE`; no repeated side effect;
- different semantic digest: `IDEMPOTENCY_CONFLICT`; fail closed.

## 13.3 Effectively-once semantics

The protocol does not require literal exactly-once transport.

It requires **effectively-once program/economic side effects** through stable idempotency keys and immutable accepted records. This applies to TASK, HANDOFF, PROJECT_EVENT, and all APPROVAL phases.

---

# 14. Stale and expired messages

## 14.1 General rules

- `created_at` records message creation time.
- `expires_at` determines whether the message is still valid for action.
- If `expires_at` is non-null and current validated time is later, the message is `STALE` and cannot create a side effect.

## 14.2 Envelope-specific rules

### Task

Expired tasks cannot start or continue consequential work. A fresh task revision is required.

### Handoff

Handoffs are primarily evidence records and normally use `expires_at: null`. If the handoff represents time-sensitive state, it MUST set an expiry or pin the exact ledger/artifact version.

### Project event

Events are historical facts and normally use `expires_at: null`. Their **state effect** may be stale if `subject_version` is behind current state.

### Approval

Approval requests MUST have finite expiration for A6 and SHOULD have finite expiration for A4/A5. An expired approval cannot be consumed.

---

# 15. Ordering and concurrency assumptions

1. There is no protocol-level global message order.
2. Delivery may be delayed, duplicated, or out of order.
3. `correlation_id` groups logical work.
4. `causation_id` identifies direct causality.
5. `subject_version` protects state-bearing entities.
6. Timestamps do not override version conflicts.
7. A version gap or concurrent conflicting next-version event causes fail-closed reconciliation.
8. Storage-specific sequence numbers, queue offsets, and checkpoint algorithms belong to Workstream 17.

---

# 16. Acknowledgment semantics

## 16.1 Control Fabric semantic acknowledgment

For every non-terminal-ack envelope that is parsed far enough to establish a trustworthy `message_id` and correlation context, semantic processing MUST result in exactly one acknowledgment outcome represented by `project-event-v1`:

- `MESSAGE_ACCEPTED` / `ACCEPTED`
- `MESSAGE_DUPLICATE_IGNORED` / `DUPLICATE`
- `MESSAGE_REJECTED` / `REJECTED`, `STALE`, or `INCOMPATIBLE` as applicable

If input is malformed before a trustworthy `message_id` can be established, no protocol-level semantic acknowledgment is required because a valid acknowledgment subject cannot be formed.

The terminal semantic-acknowledgment rule in §10.6 applies: message acknowledgment events do not themselves receive semantic acknowledgment events.

Whether the runtime additionally confirms transport delivery or persistence is a Workstream 17 concern and MUST NOT change these semantic outcomes.

## 16.2 Acceptance is not completion

- Accepting a task does not mean it is complete.
- Accepting a handoff does not mean its decision proposal is adopted.
- Accepting an approval request does not mean approval was granted.
- Accepting an event does not mean every downstream workstream acted on it.

---

# 17. Retry semantics

The protocol defines semantic retry classes, not timing/backoff.

## `NEVER`

Examples:

- malformed JSON;
- schema invalid;
- unauthorized producer;
- hash mismatch;
- message ID collision;
- idempotency conflict;
- unsupported schema major;
- illegal state transition;
- specialist attempted Master adoption.

## `SAFE_SAME_MESSAGE`

Used only for temporary processing failure where the original message remains valid and side effects have not been committed.

## `REQUIRES_NEW_MESSAGE`

Examples:

- expired/stale task;
- changed artifact/dependency version;
- approval subject changed;
- prior task attempt failed; retry requires a new task revision with `task_version + 1` and `attempt + 1` under §8.6.

Retry timing, maximum attempts, queues, dead-letter storage, and backoff are Workstream 17 concerns.

---

# 18. Malformed-message and validation behavior

Validation occurs in this order:

1. UTF-8 / JSON parse validation.
2. Duplicate-key rejection.
3. Base protocol/schema identity validation.
4. JSON-schema structural validation.
5. Enum and ID-format validation.
6. Principal existence and identity resolution.
7. Correlation/causation referential validation where available.
8. Context/task/workstream consistency validation.
9. Artifact hash/provenance validation where required.
10. XRPL asset-identity validation where applicable.
11. Dependency-state validation.
12. Staleness/expiry validation.
13. Entity-version/concurrency validation.
14. Autonomy/authority policy validation.
15. Envelope-specific semantic validation.
16. Idempotency check.
17. Accept or fail closed.

### Reason-code semantics

`reason_code` is an uppercase snake-case registered code matching `^[A-Z][A-Z0-9_]*$`. Event type, subject, versions, and states carry the authoritative transition semantics; consumers MUST NOT infer additional authority from an unknown `reason_code`. Unknown non-security reason codes MAY be retained as audit metadata, but validators MUST use the following core failure reason codes for the corresponding protocol failures.

### Required core failure reason codes

- `MALFORMED_JSON`
- `DUPLICATE_JSON_KEY`
- `SCHEMA_ID_UNKNOWN`
- `SCHEMA_MAJOR_UNSUPPORTED`
- `SCHEMA_VALIDATION_FAILED`
- `UNKNOWN_PRODUCER`
- `UNAUTHORIZED_PRODUCER`
- `CONTEXT_MISMATCH`
- `AMBIGUOUS_ASSET_IDENTITY`
- `HASH_MISMATCH`
- `DEPENDENCY_UNRESOLVED`
- `STALE_MESSAGE`
- `VERSION_GAP`
- `CONCURRENT_STATE_CONFLICT`
- `ILLEGAL_STATE_TRANSITION`
- `AUTHORITY_DENIED`
- `MASTER_ADOPTION_FORBIDDEN`
- `MESSAGE_ID_COLLISION`
- `IDEMPOTENCY_CONFLICT`
- `APPROVAL_EXPIRED`
- `APPROVAL_SUBJECT_MISMATCH`
- `UNKNOWN_REQUIRED_EXTENSION`

No validator may silently repair a message and then execute it. A corrected message must be emitted explicitly with a new `message_id` and, when semantics change, a new idempotency identity.

---

# 19. Dependency-resolution messages

Dependency state is represented in task/handoff structures and changed through project events.

Canonical flow:

```text
DEPENDENCY_DECLARED
  -> DEPENDENCY_BLOCKED (optional)
  -> dependency evidence produced
  -> DEPENDENCY_RESOLUTION handoff
  -> validator re-checks evidence
  -> DEPENDENCY_RESOLVED event
  -> dependent task may become READY
```

A dependency is not considered resolved solely because an agent states that it is.

---

# 20. Human gates and approvals

## 20.1 A4

Because automatic A4 commits are not initially enabled, an A4 commit can only proceed through an explicit manual approval/promotion path defined by policy.

## 20.2 A5

A5 covers human architectural/canonical/security/policy decisions. The task enters `HUMAN_GATE`, an approval REQUEST is created, and only an authorized HUMAN principal may produce the APPROVED decision.

## 20.3 A6

A6 covers signing, submission, capital movement, destructive/security-sensitive execution, and similar consequential action.

An A6 approval:

- is exact-subject and single-use;
- has finite expiration;
- cannot be produced by an ordinary agent;
- does not itself perform the execution;
- does not bypass the deterministic security/execution plane.

---

# 21. Proposing a Master-level decision

A specialist workstream uses `handoff-envelope-v1` with:

```json
{
  "handoff_type": "MASTER_DECISION_PROPOSAL",
  "to_workstreams": ["00"],
  "decision_proposals": [
    {
      "scope": "MASTER",
      "materiality": "MATERIAL",
      "proposed_status": "PROPOSED",
      "requested_action": "REVIEW_FOR_ADOPTION"
    }
  ]
}
```

Rules:

1. The specialist owns the rationale and evidence.
2. The specialist does not own adoption.
3. The proposal cannot mutate `decision_register.yaml` to `ADOPTED` by itself.
4. Master review may reject, defer, request changes, or accept the proposal.
5. Material adoption may require A5 according to the Master autonomy policy.
6. Adoption is recorded through an authorized `DECISION_ADOPTED` project event and a valid decision-register state transition.

---

# 22. Extensions

Optional extension object:

```json
{
  "extensions": {
    "hyperfabric.ws02.route-analysis": {
      "required": false,
      "schema_version": "1.0.0",
      "payload": {}
    }
  }
}
```

Rules:

- Base envelope semantics may not be redefined by an extension.
- Unknown optional extensions may be ignored.
- Unknown required extensions cause `UNKNOWN_REQUIRED_EXTENSION`.
- Security or approval semantics may not be weakened through extensions.

---

# 23. Protocol validation conformance

A deterministic v1 validator is conformant only if it can prove all of the following before acceptance:

1. Schema identity/version supported.
2. Message structurally valid.
3. Producer identity resolves.
4. Consumer/context/task/workstream references are coherent.
5. Required hashes match.
6. Material artifact references include SHA-256.
7. XRPL asset identities are unambiguous.
8. Dependencies satisfy required states.
9. Message is not expired for the requested action.
10. State transition/version is legal.
11. Producer is authorized for the asserted semantic action.
12. Required human gate is present and exact-subject approval is valid.
13. `idempotency_key` is present and recomputes exactly from the envelope-family semantic material in §4.3.
14. Message/idempotency identity does not conflict with prior accepted state.
15. Unknown required extensions are absent.
16. Acceptance cannot produce an unauthorized A4/A5/A6 side effect.

Any failed required check results in no state-changing side effect.

---

# 24. Proposed schema artifacts

Workstream 16 proposes the following deterministic artifacts for implementation after Master adoption:

```text
control/schemas/task-envelope-v1.schema.json
control/schemas/handoff-envelope-v1.schema.json
control/schemas/project-event-v1.schema.json
control/schemas/approval-envelope-v1.schema.json
control/schemas/common/principal-ref-v1.schema.json
control/schemas/common/artifact-ref-v1.schema.json
control/schemas/common/dependency-ref-v1.schema.json
control/schemas/common/xrpl-asset-v1.schema.json
control/schemas/common/ledger-snapshot-ref-v1.schema.json
control/schemas/common/decision-proposal-v1.schema.json
```

This document defines their semantics. JSON Schema source files should be generated and tested only after Master adoption of the protocol decisions.

---

# 25. Architectural decisions proposed by Workstream 16

The following are **PROPOSED**, not self-adopted Master decisions:

1. Use `hyperfabric-control-fabric` / protocol version `1.0.0` as the semantic protocol namespace.
2. Use UUIDv7-derived IDs for new messages, correlations, handoffs, events, approvals, artifacts, instances, proposals, and dependencies.
3. Use strict top-level schemas with a controlled namespaced `extensions` mechanism.
4. Use RFC 8785 JCS canonical JSON + SHA-256 for envelope integrity and deterministic idempotency material hashing.
5. Require stable logical principals separate from runtime instances and separate from XRPL/signing identities.
6. Require effectively-once side effects through `message_id` + semantic `idempotency_key` handling.
7. Make state-bearing entities versioned and reject version gaps/concurrent conflicts.
8. Use project events as the semantic acknowledgment/audit mechanism instead of introducing a fifth core ACK envelope in v1.
9. Bind human approvals to an exact subject ID, version, and SHA-256; all v1 approvals are single-use.
10. Represent dependency resolution as evidence-bearing handoffs followed by validator-issued project events.
11. Prohibit specialist workstreams from emitting Master `ADOPTED` state; they can only submit `PROPOSED` decision candidates to 00.
12. Standardize new protocol SHA-256 wire values as uppercase 64-hex strings to align with current project provenance practice.

---

# 26. Unresolved questions intentionally left outside or pending Master decision

1. Exact principal/authority registry schema and where it is stored.
2. Exact cryptographic producer-authentication mechanism (transport identity, message signatures, mTLS, or combination).
3. Default A5 approval expiry for non-execution architectural decisions.
4. Whether non-material Master clarifications always require A5 or may follow a lighter Master review path.
5. Whether artifact logical IDs remain UUIDv7-based or become content-addressed IDs in a later version.
6. Exact limits for message size, array cardinality, and extension payload size.

These do not block semantic v1 design, but implementation profiles will need them resolved.

---

# 27. Exact inputs required by Workstream 17

Workstream 17 can design runtime/operations only after receiving the following protocol inputs:

1. The four canonical envelope schemas and validation order.
2. The task-state transition table.
3. Message/idempotency duplicate rules.
4. Project-event append-only semantics.
5. Subject-version conflict rules.
6. Semantic retry classes (`NEVER`, `SAFE_SAME_MESSAGE`, `REQUIRES_NEW_MESSAGE`).
7. Stale/expiry behavior for each envelope.
8. Acknowledgment event types, terminal ACK-of-ACK prevention, and acceptance-vs-completion distinction.
9. Approval exact-subject/single-use semantics.
10. Dependency-resolution claim + validator re-check requirement.
11. Principal vs instance identity separation.
12. Artifact SHA-256/provenance requirements.
13. Fail-closed reason-code taxonomy.
14. Explicit constraint that transport/storage sequencing cannot weaken protocol validation or approval semantics.

Workstream 17 remains responsible for queues, dispatch runtime, persistence, checkpointing, retry timing/backoff, dead-letter handling, health monitoring, deployment topology, and incident recovery.

---

# 28. PRE-ADOPTION REVISION 2 — PATCH SUMMARY

This Revision 2 is a narrow determinism correction. The target protocol remains **1.0.0** and no runtime/deployment design is introduced.

1. **Idempotency requirement unified:** `idempotency_key` is now mandatory on TASK, HANDOFF, PROJECT_EVENT, and all APPROVAL phases.
2. **Deterministic key derivation added:** §4.3 now defines exact RFC 8785 JCS + SHA-256 construction and exact semantic material—including correlation, causation, expiry, context, body, artifacts, and source dependencies—for TASK, HANDOFF, PROJECT_EVENT, APPROVAL REQUEST, APPROVAL DECISION, and APPROVAL REVOCATION.
3. **Canonical JSON made normative:** all canonical hashing uses RFC 8785 JCS; "equivalent" algorithms are prohibited.
4. **Timestamp wire form tightened:** v1 protocol timestamps use exactly `YYYY-MM-DDTHH:mm:ss.sssZ`.
5. **Approval subject mismatch corrected:** all Master decision approval examples and semantics use `MASTER_DECISION_ADOPTION`.
6. **Approval revocation completed:** a normative REVOCATION object is now defined so revocation idempotency and subject binding are deterministic.
7. **ACK recursion prevented:** message-protocol acknowledgment events are terminal and do not generate semantic ACKs of their own.
8. **ACK outcome requirement clarified:** non-terminal-ack envelopes with trustworthy message identity produce exactly one semantic ACK outcome; transport acknowledgments remain Workstream 17.
9. **Handoff state separation clarified:** `handoff.result_state` is explicitly distinct from the handoff envelope lifecycle.
10. **Handoff lifecycle event coverage completed:** `HANDOFF_RECEIVED` and `HANDOFF_VALIDATED` were added so `CREATED -> RECEIVED -> VALIDATED -> ACCEPTED|REJECTED|SUPERSEDED` can be represented without state invention.
11. **HANDOFF_ACCEPTED example corrected:** it now uses `previous_state: VALIDATED`, `new_state: ACCEPTED` and the corresponding resulting `subject_version`.
12. **Project-event state fields made deterministic:** `previous_state` and `new_state` are always present, with exact nullability rules for creation, transition, and factual/audit events.
13. **Event subject-version semantics corrected:** `subject_version` now unambiguously denotes the resulting Control Fabric state version; it is separate from domain revision fields such as `task_version`.
14. **FAILED retry made revision-only:** a failed task revision cannot restart; retry requires `task_version + 1`, `attempt + 1`, new message/idempotency identity, and a revision/state event.
15. **Enum/example completeness improved:** `confidence` and Master decision proposal field enums were made explicit.
16. **Reason-code semantics clarified:** success/domain reason codes may remain audit metadata while a required core failure-code set remains normative for protocol failures.
17. **SemVer patch rule tightened:** a patch cannot change the conformant message set or normative semantics.
18. **Protocol conformance strengthened:** validators must recompute and verify the §4.3 idempotency key before acceptance.
19. **Producer-local event time ordering tightened:** `occurred_at <= created_at` is now exact; no configurable skew may reverse that relationship.
20. **Approval revocation authority tightened:** A5/A6 revocation requires an authorized HUMAN principal.
21. **Approval expiry duplication resolved:** REQUEST common `expires_at` must equal `approval.expires_at`; DECISION/REVOCATION are historical and use common `expires_at: null`.

---

# 29. PRE-ADOPTION REVISION 2 — CONFORMANCE CHECK

| Check | TASK | HANDOFF | PROJECT_EVENT | APPROVAL |
|---|---|---|---|---|
| Common schema/protocol version required | PASS | PASS | PASS | PASS |
| `message_id` required | PASS | PASS | PASS | PASS |
| `correlation_id` required | PASS | PASS | PASS | PASS |
| `causation_id` nullable only for roots | PASS | PASS | PASS | PASS |
| `idempotency_key` required | PASS | PASS | PASS | PASS |
| Exact RFC 8785 JCS key material defined | PASS | PASS | PASS | PASS — REQUEST/DECISION/REVOCATION |
| `content_sha256` RFC 8785 JCS-defined | PASS | PASS | PASS | PASS |
| Producer/consumer identity present | PASS | PASS | PASS | PASS |
| Workstream/task context rules defined | PASS | PASS | PASS | PASS |
| Artifact/source provenance available | PASS | PASS | PASS | PASS |
| Stale/expiry semantics defined | PASS | PASS | PASS | PASS — REQUEST common/nested expiry equality defined |
| Duplicate behavior defined | PASS | PASS | PASS | PASS |
| Failure is fail-closed | PASS | PASS | PASS | PASS |
| Lifecycle semantics separated from referenced work state | N/A | PASS | PASS | PASS |
| Human-gate semantics | via autonomy class | may request/escalate | records facts | PASS |
| Master decision self-adoption prohibited | via authority policy | PASS | PASS | PASS |

Additional deterministic checks completed:

- All Master-decision approval subject values use the canonical `MASTER_DECISION_ADOPTION` token; the legacy mismatched value is absent.
- PROJECT_EVENT no longer has an idempotency exception.
- Semantic ACK events terminate acknowledgment recursion.
- Handoff `result_state` and handoff protocol lifecycle are separate.
- Failed task retry cannot reuse the same revision/attempt.
- `previous_state` / `new_state` nullability is explicit.
- RFC 8785 JCS is the single v1 canonicalization standard.

**Conformance result:** PRE-ADOPTION REVISION 2 is internally consistent across the four canonical envelope families subject to Master decisions still explicitly listed as unresolved.

---

# 30. MASTER HANDOFF

## ROUTE BACK TO

`00 — Hyperfabric Evolution Master Architecture`

## Facts/specifications established

- A complete semantic v1 Control Fabric protocol has been specified for tasks, handoffs, events, and approvals.
- The protocol separates principal identity, runtime instance identity, workstream ownership, XRPL account identity, and signing authority.
- Task lifecycle, message validation lifecycle, handoff lifecycle, approval lifecycle, deterministic per-family idempotency material, staleness, concurrency, acknowledgment, retry classification, dependency resolution, artifact provenance, and human-gate semantics are defined.
- Full XRPL `(currency, issuer)` identity is mandatory wherever asset identity appears.
- Project events are immutable audit facts; no global message ordering is assumed.
- All four envelope families now require deterministic RFC 8785 JCS-derived idempotency keys.
- Semantic acknowledgment events terminate ACK recursion and transport acknowledgments remain out of scope.
- Handoff lifecycle state is separate from `handoff.result_state`.
- Failed task retries require a new task revision and attempt.
- Project-event `previous_state`/`new_state` and `subject_version` semantics are explicit.
- Specialist decision proposals route to 00 and cannot self-adopt Master architecture.

## Architectural decisions proposed

- Adopt the 12 decisions listed in §25 as Master-level Control Fabric protocol decisions.
- Treat material Master decision adoption as an A5-gated transition unless 00 defines a narrower non-material exception.
- Use project-event acknowledgments rather than a fifth ACK envelope for v1.

## Schema artifacts proposed

- `task-envelope-v1.schema.json`
- `handoff-envelope-v1.schema.json`
- `project-event-v1.schema.json`
- `approval-envelope-v1.schema.json`
- common schemas for principal, artifact, dependency, XRPL asset, ledger snapshot, and decision proposal.

## Dependencies introduced

- Workstream 17 needs the adopted protocol to design controller runtime/queues/persistence/recovery.
- Workstream 00 must resolve or designate the trusted principal/authority registry.
- Workstream 06/07 must later constrain A6 authorization semantics without altering the base envelope contract.
- Workstream 08/data producers must emit complete XRPL asset identity and pinned ledger references where relevant.

## Unresolved questions

- Principal registry storage/schema.
- Cryptographic authentication profile.
- Default A5 expiry.
- A5 treatment of non-material Master clarifications.
- Artifact logical-ID strategy long term.
- Protocol payload-size/cardinality limits.

## Items requiring human/Master decision

1. Adopt/reject the protocol namespace/version and ID conventions.
2. Adopt/reject RFC 8785 JCS + SHA-256 message integrity and idempotency convention.
3. Adopt/reject project-event ACK design.
4. Adopt/reject exact-subject single-use approval semantics.
5. Decide whether all Master adoption is A5 or only material adoption.
6. Assign ownership for the principal/authority registry.

## Exact recommendations for 00

1. Record `AGENT_TO_AGENT_PROTOCOL_v1 — PRE-ADOPTION REVISION 2` as `SPECIFIED / PROPOSED FOR ADOPTION`, target protocol version `1.0.0`, not yet implemented.
2. Add a Master ADR adopting the four v1 envelope families and common validation semantics.
3. Add an ADR that specialist workstreams may emit only `PROPOSED` Master decisions.
4. Add an ADR for exact-subject, single-use human approvals.
5. Add an ADR for effectively-once side effects via message IDs + idempotency keys.
6. Route implementation-profile work to 17 only after these semantics are adopted.
7. Do not enable A4 automatic commits, A5 bypass, or A6 execution while implementing the protocol.

## Exact inputs Workstream 17 now needs

Use §27 verbatim as the Workstream 17 protocol handoff. Workstream 17 should treat these as semantic invariants and choose runtime/storage/queue/recovery mechanisms that preserve them.

## Additional blocking inconsistency check

The Revision 2 quality review discovered additional internal determinism issues beyond the seven Master-listed corrections—specifically event `subject_version` example semantics, incomplete handoff lifecycle event coverage, missing normative APPROVAL REVOCATION structure, approval expiry duplication, and several enum/reason-code ambiguities. These have been corrected in this Revision 2.

**No additional blocking internal inconsistency remains identified in the protocol specification.** The open items in §26 remain explicit Master/implementation-profile decisions rather than contradictions inside the four envelope contracts.

---

**End of `AGENT_TO_AGENT_PROTOCOL_v1 — PRE-ADOPTION REVISION 2`**
