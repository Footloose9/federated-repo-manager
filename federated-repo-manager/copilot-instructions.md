# Copilot Instructions — Federated Repo Manager

This file describes the federation schema, event types, receipt formats, and evaluation heuristics so GitHub Copilot can assist with drafting workflows, manifests, and receipts that stay on-contract.

## Federation Overview

The Federated Repo Manager coordinates a network of repositories (the "federation") through:
- **Admission tokens** (HS256, 15 min TTL) issued by the owner for each dispatch
- **Correlation IDs** (UUIDv4) that chain work orders, evidence, and reconciliation
- **Signed receipts** (HS256) for discovery, evidence, admission, and reconciliation
- **Candidate Pool** (`engine_state/federation_candidates.json`) tracking repo status
- **Three tiers**: `pool` → `evaluating` → `admitted`/`rejected`; `watched` for starred repos

## Event Types & Payloads

### `repository_dispatch` event types

| Type | Purpose | Required `client_payload` fields |
|------|---------|----------------------------------|
| `work_order` | Dispatch downstream work | `admission_token`, `intent`, `correlation_id`, `target_repo` |
| `discover` | Intake a repo URL | `repo_url`, `intent` (`discover` or `star_discovery`), `starred_at` (optional) |
| `evaluate` | Run evaluation gates | `owner`, `repo`, `intent` (`evaluate` or `star_reevaluation`) |
| `admit` | Onboard admitted candidate | `owner`, `repo`, `action` (`fork` \| `clone` \| `merge`) |
| `star_search` | Search GitHub for candidates | `query` (GitHub search syntax) |

### Admission Token (JWT, HS256)

```json
{
  "iss": "federated-repo-manager",
  "aud": "target-repo-full-name",
  "sub": "owner-identity",
  "repo": "target-repo-full-name",
  "intent": "work_order|discover|evaluate|admit",
  "correlation_id": "uuidv4",
  "exp": "unix_timestamp_15_min_from_now"
}
```

Signed with `FEDERATION_ADMISSION_SECRET` (owner-held). The App verifies; never generates.

### Evidence Receipt (signed, HS256)

```json
{
  "schema": "fu_federated_evidence_receipt_v1",
  "correlation_id": "uuidv4",
  "workflow_run": { "id": 123, "conclusion": "success", "head_sha": "abc...", "head_branch": "main" },
  "repository": "owner/repo",
  "logs": "path/to/logs.zip",
  "artifacts_dir": "path/to/artifacts/",
  "collected_at": "2026-12-31T12:00:00Z",
  "signature": "base64url_hmac_sha256"
}
```

Signed with `FEDERATION_EVIDENCE_SECRET` (owner-held). Stored in `federated-evidence/<correlation_id>/` branch.

### Discovery Receipt (hash-chained)

```json
{
  "schema": "fu_federated_discovery_receipt_v1",
  "intent": "discover|star_discovery",
  "discovered_at": "2026-12-31T12:00:00Z",
  "discovered_by": "Footloose9",
  "repo_url": "https://github.com/owner/repo",
  "metadata": { /* GitHub repo API response */ },
  "clone_verified": true,
  "status": "pool",
  "previous_receipt_sha256": "abc...",
  "receipt_sha256": "def..."
}
```

### Admission Receipt (signed, HS256)

```json
{
  "schema": "fu_federated_admission_receipt_v1",
  "admitted_at": "2026-12-31T12:00:00Z",
  "owner": "owner",
  "repo": "repo",
  "evaluation_results": { "license": {"passed": true}, ... },
  "admitted_by": "Footloose9",
  "signature": "base64url_hmac_sha256"
}
```

### Reconciliation Report

```json
{
  "schema": "fu_federated_reconciliation_report_v1",
  "generated_at": "2026-12-31T12:00:00Z",
  "total": 5, "resolved": 3, "open": 1, "unresolved": 1,
  "results": [
    {
      "ref": "federated-evidence/.../receipt.json",
      "correlation_id": "uuidv4",
      "repository": "owner/repo",
      "expected_sha": "abc...", "actual_sha": "abc...",
      "expected_conclusion": "success", "actual_conclusion": "success",
      "status": "RESOLVED|OPEN|UNRESOLVED",
      "notes": ["Signature ok", "Conclusion matches"]
    }
  ]
}
```

## Evaluation Heuristics (for `evaluate.py`)

| Check | Pass criteria | Copilot: when drafting, suggest |
|-------|---------------|--------------------------------|
| **License** | SPDX in {MIT, Apache-2.0, BSD-3, BSD-2, ISC, Unlicense} | Auto-flag GPL/AGPL as `review` |
| **Secret scan** | gitleaks/trufflehog finds 0 secrets | Suggest adding to CI |
| **Path denylist** | No `.env`, `engine_state/`, `ChatGPT/`, `Root Brain/`, `OpenClaw/`, `*.pem`, `*.key`, `id_rsa` | Suggest patterns from this list |
| **Local tests** | Repo builds & tests pass in isolation | Suggest `make test` / `pytest` / `cargo test` |
| **Morphism fit** | Repo provides capability matching `capabilities.json` unmet targets | Suggest querying `capabilities.json` |
| **Activity** | Last push < 90 days, releases in last 180 days | Flag stale repos |

## Star-Driven Discovery

| Star action | Pipeline |
|-------------|----------|
| `star` (created) | `star-event.yml` → `discover.yml` (intent: `star_discovery`) |
| Evaluation fast-path | License + activity + size < 500MB → auto-clone |
| Dispositions | `WATCH` (partial mirror, hourly fetch) • `CONSUME` (full mirror, App install, weave admission) • `RELEASE` (bookmark only) |
| `star` (deleted) | `star-event.yml` → pool status `released`; if `WATCHED`, prune mirror; if `ADMITTED`, require owner confirmation |
| Weekly re-eval | `star-reevaluate.yml` checks releases, CVEs, breaking changes; escalates `WATCHED` → `evaluating` on capability match |
| Telescope search | `star-search.yml` takes GitHub query → top 20 → you star → auto-discovers |

## Copilot Prompts You Can Use

- "Draft a Discovery Receipt for owner/repo with these metadata fields"
- "Write an Evaluation Manifest for this repo — it provides X capability"
- "Generate a star_search query for 'topic:rust formal-verification stars:>100'"
- "Create a work_order dispatch payload with correlation_id and admission_token"
- "Write a reconciliation report entry for this UNRESOLVED drift"
- "Draft the copilot-instructions.md section for a new evaluation check"

## Secrets (never in repo, never in logs)

| Secret | Used by | Rotation |
|--------|---------|----------|
| `FEDERATION_ADMISSION_SECRET` | App token verification, owner token issuance | Owner-controlled |
| `FEDERATION_EVIDENCE_SECRET` | Evidence receipt signing/verification | Owner-controlled |
| `WEBHOOK_SECRET` | GitHub App webhook validation | Owner-controlled |
| `GH_TOKEN` | `GITHUB_TOKEN` (auto-provided, repo-scoped) | Auto |

## Safety Invariants (Copilot must respect)

1. **No credential in any file** — secrets only in GitHub Actions secrets
2. **No private path in public diff** — denylist enforced by evaluation gate
3. **No auto-merge** — all PRs require explicit owner approval
4. **No external mutation without approval** — recorded in `engine_state/approvals.jsonl`
5. **All receipts hash-chained** — each references previous `receipt_sha256`
6. **App never generates keys** — only verifies owner-issued tokens
7. **Branch protection respected** — no bypass, no force-push to protected branches

## File Locations (all gitignored)

```
engine_state/
  federation_candidates.json
  discovered_repos/*.json
  star_discoveries/*.json
  admission_receipts/*.json
  star_searches/*.json
  federated_evidence/
  approvals.jsonl
federated-repo-manager/
  app.yaml
  .github/workflows/*.yml
  .github/scripts/*.py
  .github/scripts/*.sh
  copilot-instructions.md
```

## Example: Adding a New Evaluation Check

1. Add function to `.github/scripts/evaluate.py`:
   ```python
   def check_new_thing(metadata):
       return {"passed": bool, "note": "..."}
   ```
2. Call it in `main()` and add to `results` dict
3. Update this `copilot-instructions.md` with the new heuristic
4. Run locally: `python3 .github/scripts/evaluate.py` with env vars
5. Test via `repository_dispatch` with `intent: evaluate`

The federation grows by owner-gated evaluation, not by static list. Every repo — fork, upstream, or discovery — passes through the same leakage-free gate before any content reaches the local weave.