# INCR-011 — Windows Hello owner presence: daily ceremony + gate enforcement (2026-12-29)

Owner directive: "Windows Hello wired in would be ideal. Let's continue hardening… and look at all the other possible ways and combinations to maximize the usage of the system… one human-presence event per 24 hours; laptop fingerprint = hard override; phone fingerprint optional within 5 s; pi + laptop carry the bulk."

## 1. What was wrong before (adversarial review)

| # | Finding | Evidence |
|---|---------|----------|
| F1 | Presence was **attested but never enforced**. `attestation_refresher.py` cites `owner_presence.round_presence()` in the round payload, and `protected_gate.verify_attestation_document()` has 13 criteria — none of them is owner presence. `protected_effect_engine.decide()` never read a grant. | refresher l.235–244; `REQUIRED_CRITERIA` |
| F2 | There was **no way to obtain a fresh Hello-only grant** on a schedule. Grants came from manual `owner_presence.py grant` / triple rounds. 96 refresher rounds: phone present 6 / absent 90 (39 `PHONE_NOT_CONNECTED`, 29 `USER_PRESENCE_DENIED`, 21 `PHONE_APPROVAL_TIMEOUT`), so the phone cannot be the presence carrier. | last-96 `summary.json` tally |
| F3 | The 15-minute prompts came from the **phone leg**. The refresher already defaults to phone-free rounds (`MW_ROUND_PHONE` default `0`) and cites the up-to-72 h presence grant instead — routine rounds no longer trigger a phone `BiometricPrompt`. | `attestation_refresher.py` l.308–316 |
| F4 | The last full-suite stamp was stale relative to `Tests/` (trace-gap **G05** `source_newer_than_stamp`, prediction verified). | `trace_gap.json` before this increment |

## 2. What changed

1. **`engine_state/presence_ceremony.py`** (new) — the daily one-prompt ceremony.
   - `run(force, timeout, day_s, now)` reads `owner_presence.round_presence()`; if a valid grant is younger than `day_s` (default 24 h) it returns `SKIP_FRESH` **without calling Windows Hello**; otherwise it calls `owner_presence.issue_from_hello()` (one `UserConsentVerifier` prompt) and returns `ISSUED`, `NOT_VERIFIED` or `ERROR`.
   - Every attempt appends one JSON line to `engine_state/mutual_witness/presence/ceremony_log.jsonl`.
   - CLI: `--status` (never prompts), `--force`, `--day-s`, `--timeout`. Exit 0 fresh/issued, 2 declined, 3 error.
   - The optional phone leg is unchanged: `python owner_presence.py grant --from triple` still issues a stronger `triple_round_colocated` grant (laptop Hello + phone StrongBox attestation within the 5 s window) which also satisfies the day.
2. **Scheduled task `\FabricaUltima\MutualWitnessPresence`** — triggers: at logon (1 min delay) and daily 09:00, `InteractiveToken`, `LeastPrivilege`, `python.exe -B …\presence_ceremony.py`. Because the ceremony self-skips when the grant is fresh, the combined schedule yields **at most one prompt per 24 h**. XML stored at `engine_state/mutual_witness/MutualWitnessPresence.task.xml`.
3. **`engine_state/protected_effect_engine.py`**
   - New `presence_gate(now=None)` → `(ok, reason, record)`, imports `owner_presence`, fails closed (`owner_presence_unavailable:<Type>`) when the module or grant cannot be verified.
   - `decide()` now checks the presence gate after the prompt-integrity kill switch: a protected action with no valid grant is DENIED with reason `owner_presence_required` (audited); a valid grant sets facet `PRESENCE=grant:<strength>`.
   - `status_for()` reports `owner_presence {ok, reason, grant_id, strength, age_s, ttl_s}`.
   - The gate re-verifies the root-signed grant on **every decision**; a round payload claiming `owner_presence.present` is not a bypass.
4. **Tests**
   - `Tests/test_owner_presence_enforcement.py` (new, 8 tests): deny without grant; proceed-with-grant past the presence gate; fail-closed when the module is unavailable; grant reporting; ceremony skip-fresh with **zero** `issue_from_hello` calls; prompt when grant > 24 h; Hello denial → `NOT_VERIFIED`; `--force`.
   - `Tests/test_witness_gate_p0.py` env fixture stubs `engine.presence_gate` (fixtures hold no real Hello grant); those test modules are pytest-only and were not part of the unittest suite.
   - The enforcement path itself is covered by the new pytest module.

## 3. Verification (real runs, 2026-12-29)

- Ceremony live, fresh grant: `outcome: SKIP_FRESH`, `age_s 5585 < day_s 86400`, exit 0, **no prompt**.
- Task registered: state `Ready`, NextRunTime `2026-12-30 09:00`. Manual `schtasks /Run` → `LastTaskResult 0`, log line `SKIP_FRESH`, `detail age_s=5609`.
- Presence gate live: `now → True owner_presence_grant:triple_round_colocated grant PRESENCE_20261229T155533Z_5cb122 age 6135 ttl 259200`; `now+4d → False owner_presence_required:GRANT_EXPIRED age 351735 ttl 259200`.
- `protected_gate.attestation_available('tier_local')`: **verified true**, "pinned-root quorum attestation verified and fresh", after the refresher round issued post-change (estate manifest digest current).
- Suite: `Core.recomposition.suite.run()` → **933 tests, ok true**, stamp rewritten; `python -B -m Core.recomposition trace-gap --action run` → **ok true, open_gaps 0, predictions_unverified 0** (G05 cleared).
- Targeted pytest: 85 passed (`test_owner_presence`, `test_owner_presence_enforcement`, `test_witness_gate_p0/p2/tier_local`, `test_prompt_integrity`, `test_effect_guard`).

## 4. Maximization survey — combinations now usable

Grounded in `recursive_perspective_outcome.json` (roadmap score 1.0, `next_increment_id INCR-006`), `trace_gap.json` and the witness modules.

| Combination | Status | Notes |
|---|---|---|
| Daily Hello grant **alone** → protected effects (delete/overwrite/move/execute/ledger/scm_sync) | **Live** | `tier_local` gate (laptop-tpm + pi5-tpm) + presence grant; phone not involved |
| Hello + phone within 5 s (triple round) → stronger grant `triple_round_colocated` | Live, optional | `owner_presence.py grant --from triple` or `triple_round.py`; satisfies the day |
| 15-min phone-free refresher rounds (tier_local) | Live | `MW_ROUND_PHONE=0` default; cite presence grant; no prompt |
| Phone-included round (`MW_ROUND_PHONE=1`) | Available on demand | needed for tier2 actions (`publish.external`, `amend.owner_constitution`, …) |
| Presence expiry / fail-closed | Live | 72 h TTL; expired → `owner_presence_required` deny, no prompt storm |
| Trace-gap / suite freshness | **Clean (0 gaps)** | re-run after every `Tests/` or `Core/` change |
| Recursive-perspective `INCR-006` | Next | pending increment drift in `recursive_perspective_outcome.json` |

Still open (candidates, not done here):
1. **INCR-006** from the recursive-perspective roadmap (next designated increment).
2. Persistent laptop TCP listener on 8791 (currently transient inside `mw_pairwise_matrix.tcp_probe`) and a phone inbound listener — needed for laptop→phone salience over Wi-Fi.
3. Phone `PHONE_NOT_CONNECTED` (39/96 rounds): adb transport fragility — candidate for the phone-free default and for a reconnect task.
4. Presence visibility: `status_for()` now exposes `owner_presence`; the estate HUD / Obsidian note could render the grant age and TTL (read-only projection).

## 5. Files touched

- `engine_state/presence_ceremony.py` (new)
- `engine_state/mutual_witness/MutualWitnessPresence.task.xml` (new, UTF-16, registered)
- `engine_state/protected_effect_engine.py` (presence gate in `decide()` / `status_for()`)
- `Tests/test_owner_presence_enforcement.py` (new)
- `Tests/test_witness_gate_p0.py` (fixture stub)
- `engine_state/test_run.json`, `engine_state/trace_gap.json` (regenerated stamps)
