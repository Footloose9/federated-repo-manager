"""Event-driven daemon for Fabrica Ultima.

Replaces time-driven polling with file system event triggers.
Uses watchdog to monitor estate roots and triggers reconciliation
cycles on relevant file system changes.
"""
import logging
import os
import threading
import time
import warnings
from pathlib import Path
from typing import Callable, Optional, Set

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler, FileSystemEvent
    WATCHDOG_AVAILABLE = True
except ImportError:
    WATCHDOG_AVAILABLE = False
    Observer = None
    FileSystemEventHandler = object
    FileSystemEvent = object

from Core.events import EventBus, EventKind, Event
from Core.autonomous_integration import AutonomousReconciliationEngine


# Sentinel queued by EstateEventHandler.on_events_lost: the synthetic "path"
# makes the delivery thread run one reconciliation cycle per lost batch.
RESCAN_SENTINEL = "<events-lost:rescan>"

# watchdog logs a lost-event batch on these loggers; the Windows backend is the
# one this host uses, the inotify names keep the filter meaningful on Linux.
WATCHDOG_OVERFLOW_LOGGERS = (
    "watchdog.observers.read_directory_changes",
    "watchdog.observers.inotify",
    "watchdog.observers.inotify_c",
)


class EventsLostCoalescer(logging.Filter):
    """Admit one watchdog overflow warning per cooldown window.

    A recursive watch over a large tree (Root Brain) overflows the backend
    buffer over and over, and every overflow wrote its own warning line: the
    scheduler log reached 385 MB with no bound from ~2000 such lines repeated.
    The loss itself is no longer dropped silently (on_events_lost schedules a
    rescan), so the warning only has to say that losses happened and how many
    followed inside the window.
    """

    def __init__(self, cooldown_seconds: float = 60.0, clock=time.monotonic):
        super().__init__()
        self.cooldown_seconds = float(cooldown_seconds)
        self._clock = clock
        self._last_admitted = None
        self._suppressed = 0
        self.total = 0

    def filter(self, record: logging.LogRecord) -> bool:
        self.total += 1
        now = self._clock()
        if self._last_admitted is not None and now - self._last_admitted < self.cooldown_seconds:
            self._suppressed += 1
            return False
        if self._suppressed:
            record.msg = (
                f"{record.getMessage()} "
                f"({self._suppressed} more watchdog overflow warning(s) suppressed "
                f"in the previous {self.cooldown_seconds:g}s)"
            )
            record.args = ()
        self._suppressed = 0
        self._last_admitted = now
        return True


class EstateDeliveryError(RuntimeError):
    """Delivery ended with unresolved paths; no automatic replay."""

    def __init__(self, failed_paths, pending_paths):
        self.failed_paths = frozenset(failed_paths)
        self.pending_paths = frozenset(pending_paths)
        super().__init__(f"Estate reconciliation unresolved: {len(self.failed_paths)} failed, "
                         f"{len(self.pending_paths)} pending paths")


class EstateEventHandler(FileSystemEventHandler):
    """Handles file system events and translates them to daemon triggers."""

    def __init__(
        self,
        trigger_callback: Callable[[Set[str]], None],
        roots: list[str],
        debounce_seconds: float = 0.0,
        ignored_patterns: Optional[Set[str]] = None,
        on_failure: Optional[Callable[[Exception, Set[str], Set[str]], None]] = None,
    ):
        super().__init__()
        self.trigger_callback = trigger_callback
        self.roots = [Path(os.path.abspath(r)) for r in roots]
        if debounce_seconds:
            warnings.warn("debounce_seconds is obsolete; delivery is activity-driven", UserWarning)
        self.on_failure = on_failure
        self.ignored_patterns = ignored_patterns or {
            '.git', '__pycache__', '.pytest_cache', '.mypy_cache',
            '*.pyc', '*.pyo', '*.pyd', '*.so', '*.dll', '*.exe',
            '*.log', '*.tmp', '*.temp', '*.swp', '*.swo', '*~',
            '.DS_Store', 'Thumbs.db', '*.lock', '*.sqlite-wal', '*.sqlite-shm',
            # R242: the engine's own outputs must never feed back as triggers.
            'engine_state', 'treasure_monster_ledger', 'node_modules',
            '.codex-remote-attachments', '.fabrica',
            # Core -> vault projection notes are engine outputs, not triggers.
            'EXCELSIOR\\PROGRESS_TRACKER.md', 'EXCELSIOR/PROGRESS_TRACKER.md',
            'EXCELSIOR\\OPERATING_HUD.md', 'EXCELSIOR/OPERATING_HUD.md',
            'EXCELSIOR\\CORE_INTEGRATION.md', 'EXCELSIOR/CORE_INTEGRATION.md',
        }
        self._pending_paths: Set[str] = set()
        self._condition = threading.Condition()
        self._accepting = True
        self._worker: Optional[threading.Thread] = None
        self._failure: Optional[Exception] = None
        self._failed_paths: Set[str] = set()

    def start(self):
        """Start one serialized consumer; events admitted before start are retained."""
        with self._condition:
            if not self._accepting:
                raise RuntimeError("Estate delivery is closed")
            if self._worker is not None:
                return
            self._worker = threading.Thread(target=self._drain, name="fabrica-estate-delivery")
            self._worker.start()

    def _drain(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._pending_paths or not self._accepting)
                if not self._pending_paths:
                    return
                paths = set(self._pending_paths)
                self._pending_paths.clear()
            try:
                self.trigger_callback(paths)
            except Exception as exc:
                with self._condition:
                    self._failure = exc
                    self._failed_paths = paths
                    self._accepting = False
                    remaining = set(self._pending_paths)
                    self._condition.notify_all()
                if self.on_failure is not None:
                    self.on_failure(exc, set(paths), remaining)
                return

    def close(self):
        """End admission and drain admitted work, or report unresolved delivery."""
        with self._condition:
            self._accepting = False
            self._condition.notify_all()
            worker = self._worker
        if worker is not None:
            if worker is threading.current_thread():
                raise RuntimeError("Estate delivery cannot join its own consumer")
            worker.join()
        with self._condition:
            if self._failure is not None or self._pending_paths:
                raise EstateDeliveryError(self._failed_paths, self._pending_paths) from self._failure

    def _is_ignored(self, path: Path) -> bool:
        """Check if path matches ignored patterns."""
        path_str = str(path)
        name = path.name
        for pattern in self.ignored_patterns:
            if pattern.startswith('*') and name.endswith(pattern[1:]):
                return True
            if pattern in path_str:
                return True
        return False

    def _is_under_root(self, path: Path) -> bool:
        """Check if path is under any monitored root."""
        try:
            abs_path = path.resolve()
            for root in self.roots:
                try:
                    abs_path.relative_to(root.resolve())
                    return True
                except ValueError:
                    continue
        except (OSError, ValueError):
            pass
        return False

    def on_any_event(self, event: FileSystemEvent):
        """Handle any file system event."""
        if event.is_directory:
            return

        src_path = Path(event.src_path)
        # R242: only state-addressed knowledge formats are causal triggers.
        if src_path.suffix.lower() not in {'.md', '.json', '.jsonl', '.txt', '.py'}:
            return
        if not self._is_under_root(src_path):
            return
        if self._is_ignored(src_path):
            return

        with self._condition:
            if not self._accepting:
                return
            self._pending_paths.add(str(src_path))
            self._condition.notify()

    def on_events_lost(self, event) -> None:
        """watchdog routes a lost-event batch here, never through on_any_event.

        An overflow drops events for the whole watch, so the only honest
        response is a rescan; queue the sentinel and let the delivery thread
        run one reconciliation cycle.
        """
        print(f"[EventDaemon] file events lost under {getattr(event, 'src_path', '?')}; "
              "scheduling a rescan", flush=True)
        with self._condition:
            if not self._accepting:
                return
            self._pending_paths.add(RESCAN_SENTINEL)
            self._condition.notify()


class EventDrivenDaemon:
    """Event-driven daemon that triggers reconciliation on file system changes."""

    def __init__(
        self,
        engine: AutonomousReconciliationEngine,
        roots: list[str],
        debounce_seconds: float = 0.0,
        startup_scan: bool = True,
        on_cycle: Optional[Callable] = None,
    ):
        if not WATCHDOG_AVAILABLE:
            raise RuntimeError(
                "watchdog package required for event-driven daemon. "
                "Install with: pip install watchdog"
            )

        self.engine = engine
        self.roots = roots
        self.debounce_seconds = debounce_seconds
        self.startup_scan = startup_scan
        self.on_cycle = on_cycle

        self._observer: Optional[Observer] = None
        self._handler: Optional[EstateEventHandler] = None
        self._running = False
        self._shutdown_event = threading.Event()
        self._lifecycle_lock = threading.RLock()
        self._overflow_coalescer: Optional[EventsLostCoalescer] = None
        self._overflow_loggers: list = []

        # Ensure engine is bound to event bus
        if not self.engine.activity_enabled:
            bind_activity = getattr(self.engine, "bind_activity", None)
            if callable(bind_activity):
                bind_activity()

    def _publish_cycle(self, result) -> None:
        """Hand a completed cycle to the optional observer; an observer error must not stop watching."""
        if self.on_cycle is None:
            return
        try:
            self.on_cycle(result)
        except Exception as exc:
            print(f"[EventDaemon] on_cycle observer failed: {type(exc).__name__}: {exc}")

    def _on_file_changes(self, changed_paths: Set[str]):
        """Callback triggered when file changes are detected."""
        print(f"[EventDaemon] File changes detected: {len(changed_paths)} paths")
        for path in sorted(changed_paths):
            print(f"  - {path}")

        # Trigger reconciliation cycle with a trigger event
        trigger_event = Event(
            kind=EventKind.OBSERVED,
            subject='estate_file_change',
            payload={
                'changed_paths': list(changed_paths),
                'roots': self.roots,
                'trigger': 'filesystem_watcher',
            },
            source_faculty='event_daemon',
        )
        self.engine.event_bus.publish(trigger_event)

        # Run the cycle with the trigger event
        print("[EventDaemon] Running reconciliation cycle...")
        result = self.engine.run_cycle(trigger_event=trigger_event)
        print(f"[EventDaemon] Cycle {result.cycle} complete: {result.assessment}")
        print(f"  Synthesis count: {getattr(result, 'synthesis_count', None)}, "
              f"Evidence keys: {list(result.evidence.keys()) if result.evidence else 'none'}")
        self._publish_cycle(result)

    def _on_delivery_failure(self, error, paths, remaining):
        try:
            self.engine.event_bus.publish(Event(
                kind=EventKind.OBSERVED, subject="estate_delivery_unresolved",
                payload={"failed_paths": sorted(paths), "pending_paths": sorted(remaining),
                         "error_type": type(error).__name__, "error": str(error)},
                source_faculty="event_daemon"))
        finally:
            self._shutdown_event.set()

    def start(self):
        with self._lifecycle_lock:
            self._start()

    def _install_overflow_coalescer(self):
        self._overflow_coalescer = EventsLostCoalescer()
        for name in WATCHDOG_OVERFLOW_LOGGERS:
            logger = logging.getLogger(name)
            logger.addFilter(self._overflow_coalescer)
            self._overflow_loggers.append(logger)

    def _remove_overflow_coalescer(self):
        coalescer = self._overflow_coalescer
        if coalescer is None:
            return
        for logger in self._overflow_loggers:
            logger.removeFilter(coalescer)
        self._overflow_loggers = []
        self._overflow_coalescer = None

    def _start(self):
        """Start observation before scanning, but serialize scan and delivery."""
        if self._running:
            return

        print(f"[EventDaemon] Starting event-driven daemon")
        print(f"[EventDaemon] Monitoring roots: {self.roots}")
        self._shutdown_event.clear()
        if self.debounce_seconds:
            warnings.warn("debounce_seconds is obsolete; delivery is activity-driven", UserWarning)
        print("[EventDaemon] Activity-driven delivery (no quiet-window timer)")

        self._handler = EstateEventHandler(
            trigger_callback=self._on_file_changes,
            roots=self.roots,
            on_failure=self._on_delivery_failure,
        )
        self._observer = Observer()
        self._install_overflow_coalescer()
        for root in self.roots:
            abs_root = os.path.abspath(root)
            if os.path.exists(abs_root):
                self._observer.schedule(self._handler, abs_root, recursive=True)
                print(f"[EventDaemon] Watching: {abs_root}")
            else:
                print(f"[EventDaemon] Warning: Root does not exist: {abs_root}")

        try:
            self._running = True
            self._observer.start()

            # Perform initial scan if requested
            if self.startup_scan:
                print("[EventDaemon] Performing initial estate scan...")
                trigger_event = Event(
                    kind=EventKind.OBSERVED,
                    subject='estate_startup_scan',
                    payload={'roots': self.roots, 'trigger': 'startup'},
                    source_faculty='event_daemon',
                )
                self.engine.event_bus.publish(trigger_event)
                print("[EventDaemon] Running initial reconciliation cycle...")
                result = self.engine.run_cycle(trigger_event=trigger_event)
                print(f"[EventDaemon] Cycle {result.cycle} complete: {result.assessment}")
                print(f"  Synthesis count: {getattr(result, 'synthesis_count', None)}, "
                      f"Evidence keys: {list(result.evidence.keys()) if result.evidence else 'none'}")
                self._publish_cycle(result)

            self._handler.start()
        except BaseException as error:
            # A real startup failure does not silently discard admitted paths.
            try:
                self._stop()
            except Exception as settlement:
                raise BaseExceptionGroup("Estate startup and settlement failed", [error, settlement])
            raise

        print("[EventDaemon] Event-driven daemon started. Waiting for file system events...")

    def stop(self):
        with self._lifecycle_lock:
            self._stop()

    def _stop(self):
        """Stop observation and settle the exact admitted work."""
        if not self._running:
            return
        print("[EventDaemon] Stopping event-driven daemon...")
        self._running = False
        try:
            if self._observer:
                self._observer.stop()
                if self._observer.ident is not None:
                    self._observer.join()
        finally:
            try:
                if self._handler:
                    self._handler.close()
            finally:
                self._remove_overflow_coalescer()
                self._shutdown_event.set()
        print("[EventDaemon] Event-driven daemon stopped.")

    def run_forever(self, *, on_started=None):
        """Wait for actual settlement; notify the owner after startup succeeds."""
        self.start()
        try:
            if on_started is not None:
                on_started()
            self._shutdown_event.wait()
        except KeyboardInterrupt:
            print("\n[EventDaemon] Interrupted.")
        finally:
            self.stop()


def create_event_daemon(
    roots: Optional[list[str]] = None,
    ledger_path: Optional[str] = None,
    debounce_seconds: float = 0.0,
    startup_scan: bool = True,
    **engine_kwargs,
) -> EventDrivenDaemon:
    """Create and configure an event-driven daemon."""
    from main import SpartanIntelligence, DEFAULT_ESTATE_ROOTS, EXTENDED_ESTATE_ROOTS

    if roots is None:
        roots = DEFAULT_ESTATE_ROOTS

    # Create config for SpartanIntelligence
    config = {
        "estate_roots": "extended" if roots == EXTENDED_ESTATE_ROOTS else "default",
        "content_store_root": None,
        "bootstrap_on_start": True,
    }
    
    spartan = SpartanIntelligence(config)
    engine = spartan.engine
    daemon = EventDrivenDaemon(
        engine=engine,
        roots=roots,
        debounce_seconds=debounce_seconds,
        startup_scan=startup_scan,
    )
    return daemon
