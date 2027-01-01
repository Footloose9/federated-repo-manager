"""R224 autonomous self-drive chain.

Runs a scheduled chain of real AutonomousReconciliationEngine cycles without
external prompting and records a durable proven-fidelity trend.  The trend is
scored ONLY from executed (proven) morphisms.  The Excelsior relaxation
hypothesis is stored beside the measurement for transparency and is barred
from scoring by construction: summarize_trend never reads it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

TREND_SCHEMA = "proven_fidelity_trend_v1"
RUN_SCHEMA = "self_drive_run_v1"
STATUS_SCHEMA = "self_drive_status_v1"

DEFAULT_LOG_MAX_BYTES = 32 * 1024 * 1024
DEFAULT_LOG_BACKUPS = 2


class RotatingLogFile:
    """Append-only text sink that rolls over by size.

    self_drive --watch redirects stdout/stderr into one file and runs for
    days; the plain append handle had no bound and grew to 385 MB of
    watchdog overflow warnings. The roll happens on the write that would
    cross the cap, keeping `backups` older files beside the active one.
    """

    def __init__(self, path, max_bytes: int = DEFAULT_LOG_MAX_BYTES,
                 backups: int = DEFAULT_LOG_BACKUPS):
        self.path = Path(path)
        self.max_bytes = int(max_bytes)
        self.backups = max(0, int(backups))
        self._handle = None
        self._written = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._written = self.path.stat().st_size if self.path.exists() else 0
        if self.max_bytes > 0 and self._written >= self.max_bytes:
            self._rollover()
        else:
            self._handle = self.path.open("a", encoding="utf-8")

    def _rollover(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None
        for i in range(self.backups, 0, -1):
            src = self.path if i == 1 else self.path.with_name(f"{self.path.name}.{i - 1}")
            dst = self.path.with_name(f"{self.path.name}.{i}")
            if src.exists():
                if dst.exists():
                    dst.unlink()
                src.replace(dst)
        self._written = 0
        self._handle = self.path.open("a", encoding="utf-8")

    def write(self, text: str) -> int:
        size = len(text.encode("utf-8"))
        if self.max_bytes > 0 and self._written and self._written + size > self.max_bytes:
            self._rollover()
        written = self._handle.write(text)
        self._written += size
        return written

    def flush(self) -> None:
        self._handle.flush()

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def isatty(self) -> bool:
        return False


class SelfDriveChain:
    """Drive an engine for a fixed number of scheduled cycles."""

    def __init__(
        self,
        engine,
        trend_path,
        *,
        interval: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        interval = float(interval)
        if interval < 0:
            raise ValueError("interval must be non-negative")
        self.engine = engine
        self.trend_path = Path(trend_path)
        self.interval = interval
        self._sleep = sleep

    def _observe(self, result) -> dict:
        proven = [m for m in self.engine._get_all_morphisms() if m.proven]
        record = {
            "schema": TREND_SCHEMA,
            "cycle": result.cycle,
            "timestamp": time.time(),
            "measured_fidelity": result.excelsior_fidelity,
            "hypothesis_fidelity": result.excelsior_hypothesis_fidelity,
            "proven_morphisms": len(proven),
            "total_morphisms": len(self.engine._get_all_morphisms()),
            "total_capabilities": len(self.engine.transfer_engine.capability_index),
            "synthesized_this_cycle": result.synthesis_count,
            "assessment": result.assessment,
        }
        self.trend_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trend_path.open("a", encoding="utf-8", newline="") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def run(self, cycles: int):
        if isinstance(cycles, bool) or not isinstance(cycles, int) or cycles < 1:
            raise ValueError("cycles must be a positive integer")
        records = []
        for index in range(cycles):
            result = self.engine.run_cycle()
            records.append(self._observe(result))
            if index < cycles - 1 and self.interval:
                self._sleep(self.interval)
        summary = summarize_trend(self.trend_path)
        summary["cycles_run"] = len(records)
        summary["run_cycles"] = [r["cycle"] for r in records]
        summary["observations"] = summary.get("observations", 0)
        return summary


def _read_trend(trend_path) -> list:
    path = Path(trend_path)
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def summarize_trend(trend_path) -> dict:
    """Summarize measured proven fidelity; hypothesis values are never scored."""
    records = _read_trend(trend_path)
    measured = []
    for record in records:
        if record.get("schema") not in (None, TREND_SCHEMA):
            raise ValueError("unexpected trend schema")
        value = record.get("measured_fidelity")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("trend record missing measured_fidelity")
        measured.append(float(value))
    if not records:
        return {
            "schema": TREND_SCHEMA,
            "hypothesis_barred_from_scoring": True,
            "observations": 0,
            "first_measured_fidelity": None,
            "latest_measured_fidelity": None,
            "measured_fidelity_delta": None,
            "best_measured_fidelity": None,
            "latest_proven_morphisms": None,
        }
    return {
        "schema": TREND_SCHEMA,
        "hypothesis_barred_from_scoring": True,
        "observations": len(records),
        "first_measured_fidelity": measured[0],
        "latest_measured_fidelity": measured[-1],
        "measured_fidelity_delta": measured[-1] - measured[0],
        "best_measured_fidelity": max(measured),
        "latest_proven_morphisms": records[-1].get("proven_morphisms"),
    }


def _watch_cycle_publisher(engine, trend_path, status_path, started_at: float, cycle_before):
    """Publish a trend observation and a status heartbeat for every watched cycle.

    Watch mode runs until stopped, so a status written only at exit would always look stale;
    it observes the same trend schema as the bounded chain.
    """
    chain = SelfDriveChain(engine, trend_path)
    seen = {"cycles": 0}

    def publish(result) -> None:
        record = chain._observe(result)
        seen["cycles"] += 1
        _write_status(
            status_path,
            outcome="watching",
            started_at=started_at,
            cycles_requested=0,
            cycles_run=seen["cycles"],
            active_drivers=[],
            cycle_before=cycle_before,
            cycle_after=getattr(engine, "cycle_count", getattr(result, "cycle", None)),
            measured_fidelity=record.get("measured_fidelity"),
            proven_morphisms=record.get("proven_morphisms"),
            error=None,
        )

    return publish


def _other_live_drivers(own_pid: Optional[int] = None) -> list:
    """Return other Python processes already driving a live Fabrica Ultima engine.

    Scheduled self-drive must not race a foreground driver (for example the
    G6.1 invivo driver or another self_drive invocation) against the same
    canonical engine_state.  Fail closed if the process scan is unavailable.
    """
    own_pid = os.getpid() if own_pid is None else int(own_pid)
    script = (
        "Get-CimInstance Win32_Process | Where-Object { "
        "($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') -and "
        f"$_.ProcessId -ne {own_pid} -and $_.CommandLine -and ("
        "$_.CommandLine -match 'g6_invivo_driver\\.py' -or "
        "$_.CommandLine -match 'Core\\.self_drive' -or "
        "$_.CommandLine -match 'breathe\\.py' -or "
        "$_.CommandLine -match 'run_estate_batch' -or "
        "$_.CommandLine -match 'organism\\.py') } | "
        "ForEach-Object { \"$($_.ProcessId)|$($_.Name)|$($_.CommandLine)\" }"
    )
    creationflags = 0x08000000 if os.name == "nt" else 0
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            # G6.5: no arbitrary scan timeout - a hung scan blocks the driver (no write);
            # the except below still fails closed.
            creationflags=creationflags,
        )
    except Exception as exc:  # fail closed: do not risk a concurrent live write
        return [f"driver-scan-unavailable: {exc}"]
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()
        return [f"driver-scan-failed({completed.returncode}): {detail[-1] if detail else 'unknown'}"]
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


def _stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _read_status(status_path) -> dict:
    """Previous status heartbeat, or {} when absent or unreadable."""
    try:
        return json.loads(Path(status_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_status(
    status_path,
    *,
    outcome: str,
    started_at: float,
    cycles_requested: int,
    cycles_run: int,
    active_drivers: list,
    cycle_before,
    cycle_after,
    measured_fidelity,
    proven_morphisms,
    error,
    measured_at: Optional[float] = None,
) -> dict:
    """Replace the status heartbeat atomically; measured_at dates the measurement it carries."""
    finished_at = time.time()
    if measured_at is None and measured_fidelity is not None:
        measured_at = finished_at
    status = {
        "schema": STATUS_SCHEMA,
        "updated_at": finished_at,
        "last_outcome": outcome,
        "pid": os.getpid(),
        "duration_seconds": round(max(0.0, finished_at - started_at), 6),
        "cycles_requested": cycles_requested,
        "cycles_run": cycles_run,
        "active_drivers": list(active_drivers or []),
        "cycle_before": cycle_before,
        "cycle_after": cycle_after,
        "measured_fidelity": measured_fidelity,
        "proven_morphisms": proven_morphisms,
        "measured_at": measured_at,
        "last_error": error,
    }
    status_path = Path(status_path)
    status_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = status_path.with_name(status_path.name + ".tmp")
    tmp.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, status_path)
    return status


def _record_run(
    runs_path,
    status_path,
    *,
    outcome: str,
    started_at: float,
    cycles_requested: int,
    cycles_run: int,
    active_drivers: list,
    cycle_before,
    cycle_after,
    measured_fidelity,
    proven_morphisms,
    error,
    log_file,
    trend_path,
    measured_at: Optional[float] = None,
    publish_status: bool = True,
) -> None:
    """Append one structured invocation record and, unless ``publish_status`` is False,
    replace the status heartbeat.

    A skipped invocation (another live driver holds the estate) measured nothing and does
    not own the heartbeat: it appends its run record only, leaving self_drive_status.json to
    the live watcher, so the HUD never reads a skip as the current watch-cycle measurement.
    """
    finished_at = time.time()
    duration = max(0.0, finished_at - started_at)
    drivers = list(active_drivers or [])
    record = {
        "schema": RUN_SCHEMA,
        "outcome": outcome,
        "pid": os.getpid(),
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_seconds": round(duration, 6),
        "cycles_requested": cycles_requested,
        "cycles_run": cycles_run,
        "active_drivers": drivers,
        "cycle_before": cycle_before,
        "cycle_after": cycle_after,
        "measured_fidelity": measured_fidelity,
        "proven_morphisms": proven_morphisms,
        "error": error,
        "log_file": str(log_file) if log_file else None,
        "trend": str(trend_path),
    }
    runs_path = Path(runs_path)
    status_path = Path(status_path)
    runs_path.parent.mkdir(parents=True, exist_ok=True)
    status_path.parent.mkdir(parents=True, exist_ok=True)
    with runs_path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    if not publish_status:
        return
    _write_status(
        status_path,
        outcome=outcome,
        started_at=started_at,
        cycles_requested=cycles_requested,
        cycles_run=cycles_run,
        active_drivers=drivers,
        cycle_before=cycle_before,
        cycle_after=cycle_after,
        measured_fidelity=measured_fidelity,
        proven_morphisms=proven_morphisms,
        error=error,
        measured_at=measured_at,
    )


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Run a scheduled Fabrica Ultima self-drive cycle chain.")
    parser.add_argument("--estate-root", action="append", required=True)
    parser.add_argument("--assimilation-root", action="append", default=[])
    parser.add_argument("--concept-model", action="store_true")
    parser.add_argument("--skip-if-other-driver", action="store_true")
    parser.add_argument("--log-file", default=None)
    parser.add_argument("--log-max-bytes", type=int, default=DEFAULT_LOG_MAX_BYTES,
                        help="Roll --log-file over once it exceeds this size (0 disables).")
    parser.add_argument("--log-backups", type=int, default=DEFAULT_LOG_BACKUPS,
                        help="Rotated log files kept beside --log-file.")
    parser.add_argument("--cycles", type=int, default=1)
    parser.add_argument("--interval", type=float, default=0.0)
    parser.add_argument("--watch", action="store_true",
                        help="R242: event-driven mode. Watch the estate and advance "
                             "only when the actual state changes; --cycles/--interval unused.")
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--trend", required=True)
    parser.add_argument("--runs", default=None)
    parser.add_argument("--status", default=None)
    parser.add_argument("--state-base", default=None)
    parser.add_argument("--vault-root", default=None,
                        help="Obsidian vault root for post-cycle projection; defaults to "
                             "FABRICA_OBSIDIAN_VAULT / C:\\Users\\iamhu\\Obsidian when not "
                             "using --state-base; pass '' to disable.")
    parser.add_argument("--no-weave-projection", action="store_true",
                        help="do not refresh the estate weave projection (Blender scene) after cycles")
    parser.add_argument("--no-knowledge-sync", action="store_true",
                        help="do not refresh the vault rows/chunks of the librarian and RAG indexes after cycles")
    parser.add_argument("--projection-every", type=int, default=1,
                        help="Project every Nth completed cycle (default 1).")
    args = parser.parse_args(argv)
    if args.cycles < 1 and not args.watch:
        parser.error("--cycles must be >= 1")
    if args.interval < 0:
        parser.error("--interval must be >= 0")
    runs_path = Path(args.runs) if args.runs else Path(args.trend).parent / "self_drive_runs.jsonl"
    status_path = Path(args.status) if args.status else Path(args.trend).parent / "self_drive_status.json"

    started_at = time.time()
    outcome = "failed"
    cycles_run = 0
    active_drivers = []
    cycle_before = None
    cycle_after = None
    measured_fidelity = None
    proven_morphisms = None
    error = None
    recorded = False

    log_handle = None
    if args.log_file:
        log_handle = RotatingLogFile(args.log_file, max_bytes=args.log_max_bytes,
                                     backups=args.log_backups)
    try:
        with contextlib.ExitStack() as stack:
            if log_handle is not None:
                stack.enter_context(contextlib.redirect_stdout(log_handle))
                stack.enter_context(contextlib.redirect_stderr(log_handle))
            if log_handle is not None:
                print(f"[{_stamp()}] self_drive start pid={os.getpid()}", flush=True)
            if args.skip_if_other_driver:
                active = _other_live_drivers()
                if active:
                    print(f"[{_stamp()}] skipped: active live driver(s): {active}", flush=True)
                    outcome = "skipped"
                    active_drivers = list(active)
                    # The live driver owns self_drive_status.json. A skip measured nothing:
                    # overwriting the watcher's "watching" heartbeat with a "skipped" record
                    # made the persisted metric read as not current (HUD finding
                    # SELF-DRIVE-STALE-METRIC). Keep the prior values in the audit record and
                    # leave the heartbeat untouched.
                    prior = _read_status(status_path)
                    kept_fidelity = prior.get("measured_fidelity")
                    kept_at = prior.get("measured_at")
                    if kept_at is None and kept_fidelity is not None:
                        kept_at = prior.get("updated_at")
                    _record_run(
                        runs_path, status_path,
                        outcome=outcome, started_at=started_at,
                        cycles_requested=args.cycles, cycles_run=0,
                        active_drivers=active_drivers, cycle_before=None, cycle_after=None,
                        measured_fidelity=kept_fidelity,
                        proven_morphisms=prior.get("proven_morphisms"), error=None,
                        log_file=args.log_file, trend_path=args.trend,
                        measured_at=kept_at, publish_status=False,
                    )
                    recorded = True
                    return 0

            import Core.autonomous_integration as ai
            from Core.persistence_manager import PersistenceManager as RealPersistenceManager

            original = ai.PersistenceManager
            if args.state_base:
                base = Path(args.state_base)
                base.mkdir(parents=True, exist_ok=True)
                ai.PersistenceManager = lambda *a, **kw: RealPersistenceManager(str(base))
            try:
                engine = ai.AutonomousReconciliationEngine(
                    estate_roots=args.estate_root, ledger_path=args.ledger
                )
                cycle_before = getattr(engine, "cycle_count", None)
                if args.assimilation_root:
                    engine.configure_assimilation(args.assimilation_root)
                    if args.concept_model:
                        engine.configure_concept_model()
                elif args.concept_model:
                    engine.configure_concept_model()
                # Core -> vault: projection is on by default for the real
                # estate; tests using --state-base stay isolated unless they
                # pass --vault-root explicitly.
                if args.vault_root:
                    engine.configure_vault_projection(
                        args.vault_root, every=args.projection_every)
                elif args.vault_root is None and not args.state_base:
                    from Core.vault_projection import default_vault_root
                    default_vault = default_vault_root()
                    if default_vault:
                        engine.configure_vault_projection(
                            default_vault, every=args.projection_every)
                # Core -> weave: the Blender estate weave follows estate state
                # after each cycle for the real estate (no-op when the canonical
                # source digest is unchanged); --state-base stays isolated.
                if not args.state_base and not args.no_weave_projection:
                    engine.configure_weave_projection(True, scene=True)
                # Core -> knowledge layer: vault coverage of the librarian/RAG indexes
                # follows the notes on disk (vault rows/chunks only, no-op when unchanged).
                if not args.state_base and not args.no_knowledge_sync:
                    engine.configure_knowledge_sync(True, every=args.projection_every)
                # R242: event-driven mode. One startup scan, then only estate
                # state changes are causal. No cycle counter, no sleep interval.
                if args.watch:
                    from Core.event_daemon import EventDrivenDaemon
                    watch_roots = []
                    for r in list(args.estate_root) + list(args.assimilation_root):
                        ar = os.path.abspath(r)
                        if ar not in watch_roots and os.path.isdir(ar):
                            watch_roots.append(ar)
                    print(f"[{_stamp()}] self_drive watch pid={os.getpid()} roots={watch_roots}",
                          flush=True)
                    daemon = EventDrivenDaemon(
                        engine=engine, roots=watch_roots, startup_scan=True,
                        on_cycle=_watch_cycle_publisher(
                            engine, args.trend, status_path, started_at, cycle_before))
                    daemon.run_forever()
                    summary = {
                        "mode": "watch",
                        "cycles_run": (getattr(engine, "cycle_count", 0) -
                                       (cycle_before or 0)),
                    }
                else:
                    chain = SelfDriveChain(engine, args.trend, interval=args.interval)
                    summary = chain.run(args.cycles)
                # R236: one-shot driver must flush the full store/capabilities to disk;
                # heavy save otherwise waits for the periodic interval and is lost at exit.
                pers = getattr(engine, "_persistence", None)
                if pers is not None:
                    pers.save_engine_state(engine, force=True)
                cycle_after = getattr(engine, "cycle_count", None)
            finally:
                ai.PersistenceManager = original
            cycles_run = summary.get("cycles_run", 0)
            measured_fidelity = summary.get("latest_measured_fidelity")
            proven_morphisms = summary.get("latest_proven_morphisms")
            outcome = "ran"
            _record_run(
                runs_path, status_path,
                outcome=outcome, started_at=started_at,
                cycles_requested=args.cycles, cycles_run=cycles_run,
                active_drivers=[], cycle_before=cycle_before, cycle_after=cycle_after,
                measured_fidelity=measured_fidelity, proven_morphisms=proven_morphisms,
                error=None, log_file=args.log_file, trend_path=args.trend,
            )
            recorded = True
            print(json.dumps(summary, indent=2, sort_keys=True))
            if log_handle is not None:
                print(f"[{_stamp()}] self_drive done cycles_run={summary.get('cycles_run')}", flush=True)
            return 0
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        if not recorded:
            try:
                _record_run(
                    runs_path, status_path,
                    outcome="failed", started_at=started_at,
                    cycles_requested=args.cycles, cycles_run=cycles_run,
                    active_drivers=active_drivers, cycle_before=cycle_before, cycle_after=cycle_after,
                    measured_fidelity=measured_fidelity, proven_morphisms=proven_morphisms,
                    error=error, log_file=args.log_file, trend_path=args.trend,
                )
            except Exception:
                pass
        raise
    finally:
        if log_handle is not None:
            log_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
