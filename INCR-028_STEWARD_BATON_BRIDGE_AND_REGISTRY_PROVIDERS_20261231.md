# INCR-028 — Steward ↔ coordination baton bridge and registry-backed hive cycle providers (2026-12-31)

Reconciles the L5 steward with the S3/S4/S6 coordination layer (the open item from
INCR-027) and wires a real provider behind `hive_cycle.run_cycle`.

## 1. `Core/recomposition/steward_batons.py` — one baton per steward repair need

- **Worker identity**: stable worker `steward:fu` (subject `SUBJ:FU_STEWARD`, domain
  `fu-estate`), presence registered/refreshed in the FU worker-presence ledger with a 6 h
  TTL (`PRESENCE_TTL_S = 6 * 3600`).
- **`claim(repo, action, evidence)`** — called by `steward.step()` before the action runs:
  reuses an ACTIVE baton held by `steward:fu` for that action, else activates an existing
  OPEN/FORK_CANDIDATE baton whose objective matches the evidence digest, else opens a new
  baton `work_id = STEWARD_ACTION:<action>` (objective carries the evidence digest and
  episode number so each repair episode is its own deterministic baton; collision scope
  `steward:<action>`, capability `IMPLEMENT`, context ref `CTX:STEWARD:<action>`,
  completion criterion `need <action> cleared`) and activates it.
- **`settle(repo, action, rc, evidence, seq)`** — after the action: `rc == 0` records a
  typed return via `worker_returns.record_worker_return` (result_ref
  `steward_action:<seq>:rc:0`, evidence `steward:evidence_sha:<sha16>`) which completes the
  baton; `rc != 0` writes a checkpoint with the failure evidence and leaves the baton
  ACTIVE for the next attempt.
- **`reconcile(repo, needs)`** — cancels OPEN/FORK_CANDIDATE/ACTIVE `STEWARD_ACTION:*`
  batons whose action is no longer a reported need (`need_not_reported`), and marks an
  expired `steward:fu` presence STALE (`observed_main_ref="steward:reconcile"`).

## 2. Steward wiring (`Core/recomposition/steward.py`)

- `step()`: claim before `executor(a, argv, repo)`, settle after; the `steward_action`
  log row gains a compact `baton` block (`claim` + `settle` summaries). All failures in the
  bridge are swallowed (`baton_error:<Type>`) — the pid gate / spiral guards stay
  authoritative.
- `run()`: `reconcile()` before the loop and after it; `baton_changes` count added to the
  `steward_run` log row and returned result.
- `Tests/test_steward.py` (17) unchanged and green; `Tests/test_steward_batons.py`
  (3 passed): claim/activate/reuse, rc 0 → typed return + COMPLETE with
  `result_ref steward_action:7:rc:0`, need recurrence → new episode baton, rc != 0 →
  checkpoint & still ACTIVE, reconcile cancels cleared needs and marks expired presence
  STALE, and a real `steward.step()` row carries `baton.claim.ok` +
  `baton.settle.return = RETURN_RECORDED` with a COMPLETE `STEWARD_ACTION:<action>` baton.

## 3. Registry-backed provider for `hive_cycle.run_cycle`

- **`hive_cycle.provider_from_registry(registry_path, provider_id=None, command_resolver=None,
  secret_resolver=None, policy=None)`** — builds a `JsonStdioProvider` from the ported
  provider connection registry (`provider_connection_manager.load_registry`,
  `configured_hive_provider._select_provider_entry` / `_build_stdio_provider`); default
  `command_resolver` shlex-splits the entry's `endpoint_ref` (the adapter command line);
  secrets are resolved only inside the adapter boundary.
- CLI `hive --action run-cycle --provider registry --registry <path> [--provider-id ID]`
  (echo remains the default; fail-closed exits 1 on unreadable registry / no enabled
  provider).
- `Tests/test_hive_cycle.py` **4 passed** (was 3): the new
  `test_registry_provider_runs_cycle_end_to_end` writes a real stdio adapter script, upserts
  a `STDIO_ADAPTER` provider connection, builds the provider from the registry and runs a
  full cycle → 2 capsules executed by the **real subprocess provider**, 2 typed returns
  recorded, both batons COMPLETE.

## Verification

- Focused set (steward_batons, steward, hive_cycle, hive, estate_catalog, lease_reconcile,
  workers, batons, baton_decomposition, worker_returns, scope_intents, scope_leases,
  coordination_leases, trace_gap, estate_operating_hud, hud_presence) → **115 passed**.
- Live state check: no steward actions have run since the bridge landed; the active
  self-drive watcher (pid 2920, `self_drive_status.json` updated moments earlier) invokes
  the steward CLI as a fresh subprocess per cycle, so the next steward step will claim a
  `STEWARD_ACTION:<first need>` baton and settle it (visible in `steward.jsonl.baton`,
  `baton_state.json`, `worker_state.json`, `baton.returns`).

## Still open

- Live evidence of a steward cycle through the baton bridge (first need is `suite`, a
  ~10 min run; will show in the steward log as `baton.claim.ok` / `baton.settle.return`).
- Making `hive_cycle` a steward action (e.g. an `hive_cycle` need / scheduled cycle that
  runs `run_cycle` over open batons with a registry provider) so repair work and hive
  dispatch share one queue.
- HUD/godmode for hive cycle outcomes; store-backed `worker_return.py` flow alongside the
  baton-ledger `worker_returns.py`.
