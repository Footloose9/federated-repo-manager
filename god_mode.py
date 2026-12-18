#!/usr/bin/env python3
"""
God Mode: Full realization and self-actualization of Fabrica Ultima.

One operating system. One intelligence.
Assimilates the entire estate: Knowledge, quarantine blobs, all faculties,
mathematical framework, and autonomous reconciliation into a unified whole.

Now uses GodModeFaculty as the capstone faculty for full integration.
"""

import sys
import os
import json
import time
import signal
import threading
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any, List, Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime

# Ensure FabricaUltima is on path
sys.path.insert(0, "C:/Users/iamhu/FabricaUltima")

from system import create_system, FabricaUltima
from Core.event_daemon import create_event_daemon, EventDrivenDaemon
from Core.autonomous_integration import AutonomousReconciliationEngine
from Core.content_store import ContentStore, ContentKey
from Core.events import EventBus, EventKind, Event
from Core.semantics import Observation
from Core.mathematics import TransferEngine
from Faculties import (
    create_librarian, create_cyclops, create_gadfly, create_ppd,
    create_bestiary, create_executor, create_ariadne, create_anima,
    create_treasury, create_governor, create_scheduler, create_mediator,
    create_registry,
)
from Faculties.mathematics import create_mathematics
from Faculties.god_mode_faculty import create_god_mode as create_god_mode_faculty

# Windows long-path support
import ctypes
from ctypes import wintypes

kernel32 = ctypes.windll.kernel32
GetLongPathNameW = kernel32.GetLongPathNameW
GetLongPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
GetLongPathNameW.restype = wintypes.DWORD

def win_long_path(path: str) -> str:
    """Convert to Windows long-path prefix format if needed."""
    if not path.startswith("\\\\?\\"):
        abs_path = os.path.abspath(path)
        return "\\\\?\\" + abs_path
    return path


@dataclass
class GodModeState:
    """Tracks the state of God mode assimilation."""
    start_time: datetime = field(default_factory=datetime.now)
    cycles_completed: int = 0
    knowledge_files_assimilated: int = 0
    quarantine_blobs_indexed: int = 0
    treasures_discovered: int = 0
    monsters_resolved: int = 0
    excelsior_fidelity: float = 0.0
    last_cycle_time: Optional[datetime] = None
    errors: List[str] = field(default_factory=list)
    assimilated_roots: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "start_time": self.start_time.isoformat(),
            "cycles_completed": self.cycles_completed,
            "knowledge_files_assimilated": self.knowledge_files_assimilated,
            "quarantine_blobs_indexed": self.quarantine_blobs_indexed,
            "treasures_discovered": self.treasures_discovered,
            "monsters_resolved": self.monsters_resolved,
            "excelsior_fidelity": self.excelsior_fidelity,
            "last_cycle_time": self.last_cycle_time.isoformat() if self.last_cycle_time else None,
            "errors": self.errors,
            "assimilated_roots": self.assimilated_roots,
        }


class GodMode:
    """
    God Mode: The unified entry point for full Fabrica Ultima realization.
    
    This orchestrates:
    - All faculties through the shared EventBus (including GodModeFaculty as capstone)
    - Content-addressable storage via ContentStore with SHA-256 keys
    - CapabilityRegistry for capability discovery and morphism-based transfer
    - EvidenceState semantics for observation validation
    - Mathematics stack: transfer learning, recursive architecture, deep cross-transfer
    - Event-driven architecture (watchdog) replacing time-driven polling
    - Full estate assimilation: Knowledge + quarantine + faculties
    - GodModeFaculty: Unified intelligence with self-actualization and self-simulation
    """
    
    def __init__(
        self,
        estate_roots: Optional[List[str]] = None,
        content_store_root: Optional[str] = None,
        quarantine_root: str = "R:/FabricaUltima/quarantine/Objects",
        knowledge_root: str = "C:/Users/iamhu/FabricaUltima/Knowledge/Anima_Recovery_20261214_R001",
        ledger_path: str = "C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl",
        lineage_path: str = "C:/Users/iamhu/FabricaUltima/lineage_learning_index.json",
        debounce_seconds: float = 0.0,
        startup_scan: bool = True,
    ):
        from main import DEFAULT_ESTATE_ROOTS
        self.estate_roots = DEFAULT_ESTATE_ROOTS if estate_roots is None else estate_roots
        self.content_store_root = content_store_root
        self.quarantine_root = quarantine_root
        self.knowledge_root = knowledge_root
        self.ledger_path = ledger_path
        self.lineage_path = lineage_path
        self.debounce_seconds = debounce_seconds
        self.startup_scan = startup_scan
        
        # Core components
        self.system: Optional[FabricaUltima] = None
        self.daemon: Optional[EventDrivenDaemon] = None
        self.engine: Optional[AutonomousReconciliationEngine] = None
        self.bus: Optional[EventBus] = None
        self.content_store: Optional[ContentStore] = None
        self.quarantine_store: Optional[ContentStore] = None
        
        # God Mode Faculty (the capstone)
        self.god_mode_faculty = None
        
        # State
        self.state = GodModeState()
        self._running = False
        self._shutdown_event = threading.Event()
        self._daemon_thread: Optional[threading.Thread] = None
        self._lifecycle_lock = threading.RLock()
        self._shutdown_lock = threading.RLock()
        self._start_finished = threading.Event()
        self._stop_requested = threading.Event()
        self._started_ok = False
        self._runner_failure = None
        
        # Signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        print(f"\n[GodMode] Received signal {signum}, initiating graceful shutdown...")
        self.shutdown()
    
    def _store_bytes(self, content: bytes) -> ContentKey:
        """Store bytes in content store via temp file."""
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp.write(content)
            tmp_path = tmp.name
        try:
            key = self.content_store.put(tmp_path)
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return key
    
    def bootstrap(self) -> "GodMode":
        """Bootstrap the unified system - one operating system initialization."""
        print("[GodMode] ========================================================")
        print("[GodMode] BOOTSTRAPPING FABRICA ULTIMA - GOD MODE")
        print("[GodMode] ========================================================")
        
        # Create unified system facade
        print("[GodMode] Creating unified system facade...")
        self.system = create_system(content_store_root=self.content_store_root).bootstrap()
        self.bus = self.system.bus
        self.content_store = self.system.content_store
        
        # Create autonomous reconciliation engine
        print("[GodMode] Creating autonomous reconciliation engine...")
        self.engine = AutonomousReconciliationEngine(
            estate_roots=self.estate_roots,
            event_bus=self.bus,
            ledger_path=self.ledger_path,
            native=self.system,
        )
        self.engine.bind_activity()
        
        # Initialize God Mode Faculty with the engine
        print("[GodMode] Initializing God Mode Faculty (capstone)...")
        self.god_mode_faculty = self.system.god_mode  # Already created in system.py
        self.god_mode_faculty = self.system.initialize_god_mode(self.engine)
        
        # Set ground truth reader for Cyclops (connects to system registry)
        if self.system.registry:
            self.system.cyclops.set_ground_truth_reader(
                lambda: self.system.registry.observe_local_inference()
            )
        
        # Create event-driven daemon
        print("[GodMode] Creating event-driven daemon...")
        self.daemon = create_event_daemon(
            system=self.system,
            engine=self.engine,
            debounce_seconds=self.debounce_seconds,
        )
        
        self._started_ok = True
        return self
    
    def assimilate_knowledge_estate(self) -> Dict[str, Any]:
        """Assimilate all knowledge files via God Mode Faculty."""
        if self.god_mode_faculty:
            result = self.god_mode_faculty.assimilate_knowledge_estate()
            self.state.knowledge_files_assimilated = self.god_mode_faculty._state.knowledge_files_assimilated
            return {"success": result.success, "files": result.result}
        return {"error": "God Mode Faculty not initialized"}
    
    def verify_quarantine_references(self, max_blobs: Optional[int] = None) -> Dict[str, Any]:
        """Verify quarantine blob references via God Mode Faculty."""
        if self.god_mode_faculty:
            result = self.god_mode_faculty.verify_quarantine_references(max_blobs)
            self.state.quarantine_blobs_indexed = self.god_mode_faculty._state.quarantine_blobs_verified
            return {"success": result.success, "verified": result.result}
        return {"error": "God Mode Faculty not initialized"}
    
    def run_reconciliation_cycle(self) -> Dict[str, Any]:
        """Run a single autonomous reconciliation cycle via God Mode Faculty."""
        if self.god_mode_faculty:
            result = self.god_mode_faculty.run_reconciliation_cycle()
            self.state.cycles_completed = self.god_mode_faculty._state.cycles_completed
            self.state.last_cycle_time = self.god_mode_faculty._state.last_cycle_time
            self.state.treasures_discovered = self.god_mode_faculty._state.treasures_discovered
            self.state.monsters_resolved = self.god_mode_faculty._state.monsters_resolved
            self.state.excelsior_fidelity = self.god_mode_faculty._state.excelsior_fidelity
            
            cycle_result = result.result
            return {
                "cycle": self.state.cycles_completed,
                "components_scanned": getattr(cycle_result, 'components_scanned', 0),
                "capabilities_extracted": getattr(cycle_result, 'capabilities_extracted', 0),
                "morphisms_created": getattr(cycle_result, 'morphisms_created', 0),
                "excelsior_fidelity": cycle_result.excelsior_fidelity,
                "assessment": cycle_result.assessment,
            }
        return {"error": "God Mode Faculty not initialized"}
    
    def achieve_self_actualization(self) -> "GodMode":
        """Achieve self-actualization through God Mode Faculty."""
        if self.god_mode_faculty:
            result = self.god_mode_faculty.achieve_self_actualization()
            self.state.excelsior_fidelity = self.god_mode_faculty._state.excelsior_fidelity
            print(f"[GodMode] Self-actualization complete: fidelity={self.state.excelsior_fidelity:.4f}")
        return self
    
    def start_self_simulation(self, max_cycles: int = 20) -> Dict[str, Any]:
        """Run self-simulation via God Mode Faculty."""
        if self.god_mode_faculty:
            result = self.god_mode_faculty.start_self_simulation(max_cycles)
            self.state.cycles_completed = self.god_mode_faculty._state.cycles_completed
            self.state.excelsior_fidelity = self.god_mode_faculty._state.excelsior_fidelity
            self.state.treasures_discovered = self.god_mode_faculty._state.treasures_discovered
            self.state.monsters_resolved = self.god_mode_faculty._state.monsters_resolved
            return {"success": result.success, "cycles_run": result.metadata.get("cycles_run", 0), "final_fidelity": result.metadata.get("final_fidelity", 0)}
        return {"error": "God Mode Faculty not initialized"}
    
    def run_full_realization(
        self,
        max_quarantine_blobs: Optional[int] = None,
        review_quarantine: bool = False,
        self_simulation_cycles: int = 20,
    ) -> Dict[str, Any]:
        """Run the complete God Mode realization sequence via the Faculty."""
        if self.god_mode_faculty:
            result = self.god_mode_faculty.run_full_realization(
                max_quarantine_blobs=max_quarantine_blobs,
                review_quarantine=review_quarantine,
                self_simulation_cycles=self_simulation_cycles,
            )
            
            # Sync state
            self.state.cycles_completed = self.god_mode_faculty._state.cycles_completed
            self.state.knowledge_files_assimilated = self.god_mode_faculty._state.knowledge_files_assimilated
            self.state.quarantine_blobs_indexed = self.god_mode_faculty._state.quarantine_blobs_verified
            self.state.treasures_discovered = self.god_mode_faculty._state.treasures_discovered
            self.state.monsters_resolved = self.god_mode_faculty._state.monsters_resolved
            self.state.excelsior_fidelity = self.god_mode_faculty._state.excelsior_fidelity
            
            return {"success": result.success, "state": result.metadata}
        return {"error": "God Mode Faculty not initialized"}
    
    def start_daemon(self):
        """Start the event-driven daemon."""
        if self.daemon:
            self.daemon.start()
            print("[GodMode] Event-driven daemon started")
    
    def shutdown(self):
        """Graceful shutdown."""
        with self._shutdown_lock:
            if self._stop_requested.is_set():
                return
            self._stop_requested.set()
            print("[GodMode] Shutting down...")
            
            if self.god_mode_faculty:
                self.god_mode_faculty.stop_self_simulation()
            
            if self.daemon:
                self.daemon.stop()
            
            self._shutdown_event.set()
            if self._daemon_thread and self._daemon_thread.is_alive():
                self._daemon_thread.join(timeout=5.0)
            
            print("[GodMode] Shutdown complete")
    
    def print_status(self):
        """Print current status."""
        print(f"\n[GodMode] Status:")
        print(f"  Cycles completed: {self.state.cycles_completed}")
        print(f"  Knowledge files assimilated: {self.state.knowledge_files_assimilated}")
        print(f"  Quarantine blobs indexed: {self.state.quarantine_blobs_indexed}")
        print(f"  Treasures discovered: {self.state.treasures_discovered}")
        print(f"  Monsters resolved: {self.state.monsters_resolved}")
        print(f"  Excelsior fidelity: {self.state.excelsior_fidelity:.4f}")
        print(f"  Errors: {len(self.state.errors)}")
        if self.god_mode_faculty:
            print(f"  Faculty estate awareness: {self.god_mode_faculty.get_estate_awareness()}")


def main():
    """Main entry point for God Mode."""
    import argparse
    parser = argparse.ArgumentParser(description="Fabrica Ultima - God Mode")
    parser.add_argument("--cycles", type=int, default=20, help="Self-simulation cycles")
    parser.add_argument("--quarantine-blobs", type=int, default=None, help="Max quarantine blobs to verify")
    parser.add_argument("--review-quarantine", action="store_true", help="Review quarantine references")
    parser.add_argument("--no-daemon", action="store_true", help="Don't start event daemon")
    args = parser.parse_args()
    
    god_mode = GodMode()
    try:
        god_mode.bootstrap()
        god_mode.run_full_realization(
            max_quarantine_blobs=args.quarantine_blobs,
            review_quarantine=args.review_quarantine,
            self_simulation_cycles=args.cycles,
        )
        if not args.no_daemon:
            if god_mode.daemon is None:
                raise RuntimeError("Requested estate daemon is unavailable")
            try:
                god_mode.daemon.run_forever(
                    on_started=lambda: print("[GodMode] Running. Press Ctrl+C to stop.")
                )
            except KeyboardInterrupt:
                pass
    except BaseException as original:
        try:
            god_mode.shutdown()
        except Exception as cleanup:
            original.add_note(f"GodMode shutdown also failed: {cleanup!r}")
        raise
    else:
        god_mode.shutdown()
    print("[GodMode] Complete.")


if __name__ == "__main__":
    main()
