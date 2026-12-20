# Arbitrary timeouts, ceilings and fences — monster class reconciliation (G6.4/G6.5, 2026-12-19/20)

Governing doctrine: every timeout, ceiling, fence, retry cap, budget and sleep is a restriction and must have a
demonstrable causal justification (Sovereign Human Principle). Anything arbitrary, redundant or unnecessary in a
self-repairing autonomous system is a defect of this monster class. Disposition: **SLAY** (remove), **RECONCILE**
(replace arbitrary constant with deterministic mechanism), or **RETAIN** (causal justification recorded here).

## SLAYED / RECONCILED in this increment (all with regression tests in Tests/test_arbitrary_bounds_reconciliation.py)

| Site | Bound before | Disposition | After |
|---|---|---|---|
| system.py `_init_windows_tools` probe | `subprocess.run(..., timeout=3)` | SLAY | local native probes exit on their own; no timeout |
| Core/self_drive.py `_other_live_drivers` | PowerShell scan `timeout=20` | SLAY | no timeout; exception still fails closed (hung scan blocks, never races) |
| Core/autonomous_integration.py `CloudGloryRunner.stop` | `thread.join(timeout=30)` + `time.sleep(interval)` | RECONCILE | `threading.Event` stop: `_stop_event.set()` + `join()` to actual completion; loop waits on the event |
| god_mode_continuous.py `stop_continuous_cycle` | `join(timeout=10)` over `time.sleep(cycle_interval)` | RECONCILE | `_cycle_stop` Event wait + unbounded `join()` (stops immediately) |
| god_mode.py `shutdown` | `join(timeout=5.0)` | SLAY | `join()` to actual completion |
| Core/autonomous_integration.py exercise step | `MAX_EXERCISE = max(100, min(2000, backlog//20))` | SLAY | whole unproven backlog exercised each cycle (live proof: 42,720 morphs proven in 0.308s; the ceiling had been protecting nothing) |
| Core/mathematics/deep_cross_transfer.py `create_recursive_transfer_discovery` | `max_nodes = 500` hard cap, breadth slices `[:30]`, `[:20]`, `[:20]` | SLAY | finite-graph exhaustion with `seen` (each node expanded once); no node cap, no breadth ceiling |
| god_mode_continuous.py `DeepEstateScanner` / `_create_component` | `st_size > 100_000_000` skip (two sites) | SLAY | census covers the estate; hashing is chunked |
| god_mode_continuous.py `_create_component` | `st_size > 100_000_000` | SLAY | removed |
| spartan_full_adapter.py `run_route` | default `timeout=300` | RECONCILE | `timeout=None` default; explicit override still honoured |
| Scripts/Register-SelfDriveTask.ps1 + exported XML | `ExecutionTimeLimit PT45M` | RETAIN (restored) | `PT45M` (45-minute liveness guard; restored by owner decision 2026-12-20 after G6.5 briefly set `PT0S`). With the internal PowerShell scan timeout removed, the task-level limit is the sole external bound that lets `RestartOnFailure` recover a wedged run; observed cycles are ~2 min. Pinned by `Tests/test_arbitrary_bounds_reconciliation.py`. |

## G6.4 — assimilation pacing (same monster family: arbitrary pacing constants)
- `configure_assimilation(roots)`/`configure_concept_model()` had hard-coded defaults `interval=10, file_budget=500`
  that silently overwrote the engine's tuned pacing at every production caller (god_mode_continuous, system, self_drive).
  Now `None` keeps the engine's own settings; explicit values still override (Tests/test_assimilation_pacing.py).
- Engine pacing reconciled to cycle capacity: `ASSIMILATION_INTERVAL=1`, `ASSIMILATION_FILE_BUDGET=5000`
  (5000 files ≈ 50-80s; estate 228,696 files → ~46 cycles instead of ~4,600/48 days).
- Live proof cycle 225: +14 knowledge caps, cursor 1000→6000, 104.5s; cycle 227: scanned 5000 in 50.2s, cursor 11000→16000.

## RETAINED with causal justification (audited, not removed)
- **External transport waits** (Core/cloud_glory_augmenter.py `timeout=30` on the web-search subprocess; Faculties/registry.py `transport_timeout` explicit param; main.py `--timeout`): bounded wait on a network service outside the system; user-controlled.
- **Resource rings / rotation** (deep_cross_transfer `MAX_EXPERIENCES=25000` experience ring; persistence_manager `ARCHIVE_MAX_BYTES` 100MB archive rotation; streaming_assimilation `MEM_LIMIT_BYTES` 3GB checkpoint-restart): bounded memory/disk so the process survives; not progress gates.
- **Distillation windows** (Core/assimilation.py `MAX_CHARS_PER_DOC=4000`, `MAX_FILE_BYTES=2_000_000` head-window distillation; `max_files=500` default only when caller passes none): declared content window of the distiller, not a work ceiling — production passes the explicit pacing budget.
- **Transient OS-lock retry loops** (god_mode_continuous `_read_file_safely`/`_compute_sha256`/`_create_component` max_retries 3-5 with exponential backoff): bounded retry around OS file-locking races; returning None/error on permanent denial is the correct fail-visible outcome.
- **Work-shaping budgets on the live cycle** (NATIVE_PATH_PAIR_BUDGET=1e6, CONCEPT_RECORD_BUDGET=2000, MAX_MONSTERS_PER_CYCLE=100, MAX_QUEUE=1000, MAX_EDGES_PER_NODE=50, max_discoveries=200, RECOVERY_MORPH_TARGET=37004, caps[1:15] faculty-tree slice): **OPEN/PENDING** — not arbitrary-by-accident: they bound state-space enumeration (billions of candidate pairs) and exist to keep a cycle inside the 15-min cadence; each still needs either derivation from measured capacity/cadence or removal where redundant. Deferred to the next increment (G6.6) so this increment's proof stays clean.
- Scheduled task `WaitTimeout PT1H` (XML, applies to trigger wait only) — OS task-scheduler field; unrelated to cycle execution.
