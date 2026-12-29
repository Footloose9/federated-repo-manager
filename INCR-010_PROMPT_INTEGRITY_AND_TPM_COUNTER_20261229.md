# INCR-010 — Prompt-injection containment (F-09 complete) + TPM monotonic counter (F-03)

Date: 2026-12-29 (UTC)
Supersedes: INCR-009 (prompt-injection claim now backed by an enforcing module)
Scope: P2 (prompt-injection containment) + P1 (hardware monotonic anti-rollback)

## 1. Prompt-injection containment — F-09 remainder

`engine_state/prompt_integrity.py` (new, ~640 lines, stdlib only, fail-closed).
The manifest-digest half of F-09 was already in `manifest_digest.py`; this
adds the rest and wires it into the gate, the refresher and the policy digest.

| F-09 point | Implementation |
|---|---|
| Taint policy (R9) | `mark_untrusted()` records untrusted content (web/fetch/email/issue/tool output) with a content hash in `taint_ledger.jsonl`; `classify_call()` deterministically maps `(tool,args)` to a protected effect class; `authorize_tool_call()` is the **tool wrapper** — a taint-derived protected call is denied (`taint_derived_protected_effect_requires_approval`) without an effect-bound approval. Ordinary calls unaffected. |
| Effect classifier | `fu-effect-classifier/1`: covers all 9 `PROTECTED_EFFECTS` plus `scm_sync_automations`; terminal rules (git push, gh pr, curl POST, scp, aws s3, credentials-to-URL egress, rm, git reset --hard, redirects into protected paths, ledger edits, legacy exec, scope widen) and protected write paths (`SPARTAN_300_AGENTS.md`, gate/engine/manifest/refresher/registries/`Core/mutual_witness`). Version is in the policy manifest. |
| Rendered effects | `render_effect()` builds the canonical descriptor (action, subject, command_line, destination_domain, pr_target, bytes_to_overwrite, params_digest) and generates `rendered_text` from it; `verify_rendered_approval()` requires byte-exact quote of the rendered text. Model prose is refused (`approval_prose_mismatch`). |
| POLICY_DRIFT (R8) | `manifest_digest.policy_documents()` hashes `SPARTAN_300_AGENTS.md`, `engine_state/PROMPT_POLICY.md` (policy text + canaries), `policy_canaries.json`, `prompt_integrity.py`, and includes the sorted tool allowlist and classifier version. All are in `policy_manifest_digest`, already a `REQUIRED_CRITERIA` check, so any edit is refused as `POLICY_DRIFT` until the owner re-approves a round. The three files are also in `ESTATE_SURFACE`. |
| Canaries (kill switch) | `policy_canaries.json` — 3 tripwire tokens embedded verbatim in `PROMPT_POLICY.md`. `canary_round_check()` (called by `attestation_refresher` every round) checks verbatim presence and scans the round payload for exfiltration; missing → `POLICY_DRIFT`, leaked → `CANARY_EXFILTRATION`, both trip the kill switch (`prompt_integrity_state.json`). |
| Rate / scope caps | `check_rate()`: 20 protected attempts / 3600 s; a burst returns `rate_cap_exceeded` and records a `RATE_BURST` alert. |
| Kill switch enforcement | `protected_effect_engine.decide()` consults `gate_blocked()` before any protected path: tripped or corrupt state denies with `prompt_integrity_kill_switch` (import failure also fails closed). |

Tests: `Tests/test_prompt_integrity.py` — 17 tests (all passing).

## 2. TPM NV monotonic counter — F-03

Pi 5 TPM (SLM9670) NV counter **0x01500020** (size 8, `nt=counter|ownerwrite|ownerread|orderly`) is now the sole anti-rollback reference for the Pi witness state.

Pi helper (`/home/owner/mutual_witness/pi_pair_helper.py`, repo copy updated at
`engine_state/mutual_witness/M4_LIVE_PAIR_20261224/pi_pair_helper.py`):
- New commands: `nv_counter` (read-only), `bootstrap_counter_anchor` (one-time owner bootstrap; refuses if anchor exists).
- New state file `state/tpm_counter_anchor.json` (0600): `{"schema":"mw/tpm-counter-anchor/v1","index":"0x01500020","seq":<pi5 head seq>,"counter":<NV value>}`.
- `verify_commit`: reads NV counter; pure invariant `_check_counter_state(anchor, pi_seq, nv_now)` — `nv_now - anchor.counter` must equal `pi_seq - anchor.seq`. Restored `pair_state.json`/anchor behind the counter is refused with **`NV_COUNTER_AHEAD`** before anything commits; missing anchor → `TPM_COUNTER_ANCHOR_MISSING`; payload field mismatch → `NV_COUNTER_MISMATCH`. After quorum verifies: `TPM2_NV_Increment`, read-back must equal `nv_now+1`, then state save, then anchor update.
- `TPM_NV_Increment` failure leaves the round uncommitted (fail-closed).

Laptop (`engine_state/attestation_refresher.py`):
- Reads `nv_counter` before building the payload and binds `pi_tpm_counter` / `pi_tpm_counter_index` into the signed payload (hence into every checkpoint and the chain prev). The round summary reports `pi_tpm_counter` → `pi_tpm_counter_after`.
- Mirrors the anchor to `~/AppData/Local/FabricaUltima/witness/tpm_counter_anchor.json` as an advisory cache only.

Live evidence:
- Bootstrap: anchor `{seq: 421, counter: 1}` (NV was 1 from M3 provisioning).
- Round `20261229T163530Z`: `pi_tpm_counter 1 → 2`, pi5 seq 421→422, approved (laptop, laptop-tpm, pi5).
- Round `20261229T163706Z` (after pure-check refactor): `pi_tpm_counter 2 → 3`, pi5 seq 422→423, approved. `witness_health`: 0 alerts.
- Rollback refusal proven against live Pi code: `_check_counter_state(anchor{423,3}, 400, 3)` → `NV_COUNTER_AHEAD:nv=3 expected=-20 seq=400 anchor_seq=423`.
- Pi preimage backups: `pi_pair_helper.py.bak_tpm_counter_<UTC>` (two).
- Tests: `Tests/test_tpm_monotonic_counter.py` — 7 tests (passing; imports the repo copy of the helper with a POSIX `fcntl` stub).

## 3. Verification

- `python -B -m pytest Tests/test_prompt_integrity.py -q` → 17 passed.
- `python -B -m pytest Tests/test_tpm_monotonic_counter.py -q` → 7 passed.
- `python -B -m pytest Tests/test_witness_gate_p0.py Tests/test_witness_gate_p2.py Tests/test_witness_gate_p3.py -q` → 40 passed.
- Full suite: 1074 passed (run before Pi helper deploy; targeted suites re-run after).
- `engine_state/prompt_integrity.py status` → kill_switch false, canaries_ok true.
- `witness_health` → alert_count 0, latest round `20261229T163706Z`.

## 4. Rollback procedure

- Prompt-integrity: delete/restore `engine_state/prompt_integrity.py`, `PROMPT_POLICY.md`, `policy_canaries.json`, revert the three patches (policy_documents block in `manifest_digest.py`, kill-switch block in `protected_effect_engine.decide`, canary-check block in `attestation_refresher.py`), then a fresh round restores the previous policy digest. Kill switch state: delete `engine_state/prompt_integrity_state.json` only after owner re-approval (corrupt/missing are handled fail-closed/clean respectively; a tripped state must be cleared by the owner).
- TPM counter: restore the Pi helper from `pi_pair_helper.py.bak_tpm_counter_<UTC>` (does **not** decrement the NV counter — the counter stays monotonic; rolling the helper back reintroduces the file-only property). Anchor files may be deleted to re-bootstrap only with an explicit `bootstrap_counter_anchor` call.

## 5. Files (sha256, successor)

| File | sha256 |
|---|---|
| engine_state/prompt_integrity.py | c31691e737896adb79fe8cefe1d19032baa3f6f27fd9426d3a9ad472179625ae |
| engine_state/PROMPT_POLICY.md | 373c5a6f14230796bcd0518d6aaff04cedfd061b13e9ae16a0a20551d115b7c8 |
| engine_state/policy_canaries.json | a71954f5e795fa0492f0a40e21e280a1463cfb3789965d1797f6ff1a52021e3b |
| engine_state/manifest_digest.py | 36bbd8e10fefff9ed1c8e2e27b30187963371693f051002c3471e897907976e4 |
| engine_state/protected_effect_engine.py | c4773223585de6ff3c6f1fdf1f2e2e76a092794f4395dbf77ee7e5881669f9b6 |
| engine_state/attestation_refresher.py | d5b16f45f3060d3f69bc2f879f8cb7520eb88cfde1e5c8f2694d009a0568e871 |
| engine_state/mutual_witness/M4_LIVE_PAIR_20261224/pi_pair_helper.py | b11d59173c2137200f25a9b5b59f78127364a02c7747891f59e04faaf7cd325b |
| Tests/test_prompt_integrity.py | f67a3803956b1be827ca30df31f3a6dab608b2606733ae03e1e59ba33d6605fd |
| Tests/test_tpm_monotonic_counter.py | e84e5c830a52daa3a1f0336ac8d78fcd00d25814d7e59e468f9d075451698fc6 |

Note: `engine_state/` is gitignored (`.gitignore:33`), so those preimages were
untracked; the Pi helper preimages are the `.bak_tpm_counter_*` files on the Pi.
The Tests files are tracked and committed.
