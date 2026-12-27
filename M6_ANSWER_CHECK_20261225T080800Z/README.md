# M6 answer-check evidence — 2026-12-25T08:08:00Z

This directory holds the live and fail-closed evidence for `R264_DETERMINISTIC_ANSWER_CHECK_20261225.md`.

- `bundle.json`, `bundle_accept.json`: pinned fact bundles (SHA-256 pins recorded in the check/verify JSON and in R264).
- `verify_live.json`: first live verify; model reworded `Authority remains NONE.` to `Authority: NONE.` → REJECT.
- `verify_accept_live.json`: earlier live run before duplicate rejection was tightened; model repeated lines → later treated as REJECT under the final rule.
- `verify_accept_live2.json`: final live verify with the tightened prompt → exact two-line ACCEPT.
- `check_reword.json`, `check_duplicate.json`, `check_accept.json`: re-checks of the three recorded exchanges under the final rules; outcomes REJECT (unsupported/missing), REJECT (duplicate), ACCEPT.
- `fail_closed_cli.txt`: missing inputs and wrong bundle pin refusals (exit 2).
- `suite_after_answer_check.txt`: first full-suite run (595 tests, one transient `test_godmode` read-only assertion failure).
- `suite_after_answer_check_rerun.txt`: clean full-suite rerun, 595/595 green.
- `*.err`: captured stderr (all empty).
- `continuation.json`, `anchor.json`, `witness_status.json`: NOW.md regeneration, anchor seq 32, chain OK with 32 records.
- `steward_run.json`, `steward_status.json`: steward converged (`actions_ok: 220`, `actions_failed: 110`, `fresh: true`, `ok: true`).
- `godmode.json`: 28/28 PASS, `achieved: true`.

Bridge traffic went over a temporary SSH loopback tunnel from laptop port 18080 to the Pi resident service; the tunnel process was stopped after testing. No model, service, cgroup or key files were changed. Authority: NONE.
