# M6 answer-gate binding hardening — 2026-12-25T091300Z

Owner-local evidence for R266. Authority: NONE.

## Contents

- `bundle.json`, `bundle_accept.json` — copies of the R264 pinned fact bundles used for the replay check (same SHA-256 pins: `bc91ec6c…` and `73a0b96d…`).
- `verify_accept_hardened.json` / `.err` — live resident 1B `local-bridge verify` run after binding hardening. Outcome ACCEPT, exact two required lines.
- `REPLAY_HARDENING.json` — replay of the three R264 check records under the hardened code: accept replays ACCEPT; two historical reject exchanges refuse with `exchange_prompt_mismatch` and write no record.
- `targeted_after_hardening.txt` — 21 targeted tests, OK.
- `suite_after_hardening.txt` — full suite 597 tests, `ok: true`, returncode 0, `ts 2026-12-25T09:12:33Z`.

## Method

Installed nothing, changed no device, firmware, TPM, NV or boot setting. Live request went through a temporary laptop→Pi SSH local-forward on `127.0.0.1:18080`, stopped and reaped afterward. The resident service remained active with 0 restarts.
