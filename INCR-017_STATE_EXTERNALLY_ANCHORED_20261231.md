# INCR-017 — state_externally_anchored: the anchor becomes a steward repair need (2026-12-31)

## Diagnosis

`state_externally_anchored` (godmode) is `_anchor_verdict(witness.anchor_status(repo))`: PASS iff
`chain_ok` and `anchored == "CURRENT"` and `records >= 1` and `signed_records >= 1` and the
last signer is trusted by the owner keystore.

`anchor_status` classifies the checkout against the last signed anchor in
`~/AppData/Local/FabricaUltima/witness/anchors.jsonl`:
- `CURRENT` — no regression; only live ledger counters advanced (`LIVE_COUNTER_PATHS`);
- `DRIFTED` — any pinned change (`pinned_changed`): a hash change in `SCOPE_FILES`
  (`Core/recomposition/{authority,anchors,godmode,lexicon,witness,cli}.py`),
  `Core/mutual_witness/*.py`, receipts, `Knowledge/NOW.md`, or the lexicon.
- `REGRESSED` — a monotone count shrank.

The 11:32Z FAIL was honest and transient: `cli.py` was edited after the last anchor
(seq 112 at 10:26Z), so the checkout was **DRIFTED** (`pinned_changed:
scope.Core/recomposition/cli.py`). Only `cycle_check` had an anchor-LAST step (it runs a
pulse tick; ticks skip while a steward/suite runs → the anchor lagged up to ~68 min). The
steward's own repair chain had no anchor need, so a convergence could end with the anchor
still DRIFTED and the criterion FAIL.

Current anchor: seq 115 at 11:34Z+, `CURRENT`, signer trusted → criterion PASS.

## Change (core outward, reusing existing signer path)

- `Core/recomposition/steward.py`
  - `ACTIONS` gains the last action `("anchor", ["witness", "--action", "anchor"], 120)`
    (anchor LAST: it pins ledger/scope/NOW, so it follows every write).
  - `_action_argv("anchor")` appends `--key WITNESS_KEY` (imported lazily from
    `cycle_check`, the same owner signer its anchor-LAST step uses) and
    `--note "steward repair anchor"`.
  - `_probe("anchor")` returns need True unless anchored is `CURRENT` with an intact
    chain, a trusted signed-record signer and no invalid receipts — the same bar as
    `godmode._anchor_verdict`.
- `Core/recomposition/cli.py` — `witness --action anchor` now catches a refusal
  (REGRESSION, UNSIGNED_AFTER_SIGNED, missing key) → prints
  `{"kind": "witness_anchor_error", …}` and returns **1** (previously the exception was
  uncaught and the success path always returned 0).
- `Tests/test_steward.py` — +2 tests (`test_anchor_need_follows_anchor_status`,
  `test_witness_anchor_cli_refusal_is_nonzero`) → **17 passed**.

## Live verification

- Before: after the `cli.py` edit, `anchor_status` → `anchored: DRIFTED`,
  `pinned_changed: ['scope.Core/recomposition/cli.py']`, `last_seq 114`;
  `steward._probe('anchor')` → `need True`.
- Ran the steward's exact argv (`witness --action anchor --key …/laptop_signer.pem --note
  "steward repair anchor"`): rc 0, `recorded: true`, `seq: 115`, `signed: true`,
  `receipts_verified: 8`, `key_id 4d500f74…` → `anchored: CURRENT`, signer trusted,
  `_anchor_verdict` → **PASS**, `steward._probe('anchor')` → `need False`.
- Full suite after the change is re-run by the steward cycle (test file changed).

## Residual / notes

- Any edit in `SCOPE_FILES` / `Core/mutual_witness` / `NOW.md` / lexicon will legitimately
  DRIFT the anchor; the next converged steward run re-signs it (by design — the criterion
  exists to make scope rewrites visible).
- If the owner key is unavailable the anchor action fails rc 1 and the steward logs
  `action_failed`/backoff instead of looping silently.
- `cycle_check` keeps its own anchor-LAST step; both paths agree (it skips when CURRENT).
