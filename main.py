#!/usr/bin/env python3
"""
Fabrica Ultima -- Clean Operating System Entry Point.

One intelligence (Spartan) taking all faculties and fully automating
inference and deterministic capabilities. Windows Native OS target.
"""

import argparse
import sys
import json
import tempfile
import os
import signal
import time
from pathlib import Path
from typing import Optional, Dict, Any

from Core.events import EventBus, EventKind
from Core.content_store import ContentStore, ContentKey, fingerprint
from Core.semantics import Observation, EvidenceState
from Core.autonomous_integration import AutonomousReconciliationEngine
from Core.event_daemon import create_event_daemon
from system import FabricaUltima, create_system


# Default estate roots for the clean Fabrica Ultima OS
DEFAULT_ESTATE_ROOTS = [
    'C:/Users/iamhu/FabricaUltima/Core',
    'C:/Users/iamhu/FabricaUltima/Core/mathematics',
    'C:/Users/iamhu/FabricaUltima/Faculties',
]

# Extended roots including Root Brain work (for full reconciliation)
# Targeted to avoid massive artifact directories (ROOT_* with 100k+ files each)
# EXCLUDES top-level 'work' dir (1.4M files) - only specific research scripts/subdirs
EXTENDED_ESTATE_ROOTS = DEFAULT_ESTATE_ROOTS + [
    # Root Brain: checkpoints, docs, custody, test roots, manifests
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/OwnerCheckpoints',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/docs',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/custody',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/R037_Target_Worktree',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/R038_TestRoot',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/R039_TestRoot',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/R040_TestRoot',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/manifests',
    # Key work subdirectories with actual research code (not artifact repos)
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/A12',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/A13',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/A14',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/ACTIVATION_BIND_M4K8',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/ACTREV_QA_R001',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/ADMIT_BUNDLE_RECOVERY_R001',
    # Top-level research scripts in work/
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/advance_root_sovereign_convergence_critical_path_r002.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/BLUEPRINT_GENESIS_NATIVE_READY_WORK_CATALOG_R027_20261105_POST_TASK.xml',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/BRAIN_COMMANDER_L1_WINDOWS_NATIVE.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/build_convergence_inventory.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/build_r010_trust_convergence.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/build_r011_trust_chain_feasibility.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/build_r012_trusted_time_rollback.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/build_r013_acceptance_contract.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/build_r014_issuer_compatibility.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/build_root_convergence_b1_r003.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/verify_root_convergence_b1_r003.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/verify_root_sovereign_convergence_critical_path_r001.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/verify_root_sovereign_convergence_critical_path_r002.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/windows_os_expansive_evaluation.py',
    'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work/WINDOWS_HERMES_FABRICA_ULTIMA_EXPANSIVE_SYNTHESIS_R001.md',
]

DEFAULT_CONFIG = {
    "content_store_root": None,
    "estate_roots": "default",
    "bootstrap_on_start": True,
    "daemon_mode": False,
    "log_level": "INFO",
    "cycle_interval_seconds": 300,
}


class SpartanIntelligence:
    """
    Spartan -- The unified intelligence layer for Fabrica Ultima.
    
    Coordinates all faculties through the shared event bus,
    runs autonomous reconciliation cycles, and provides the
    single cognitive entry point for the operating system.
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.content_store_root = config.get("content_store_root")
        self.system = create_system(self.content_store_root)
        
        # Bootstrap by default
        if config.get("bootstrap_on_start", True):
            self.system.bootstrap()
        
        # Estate roots
        roots = EXTENDED_ESTATE_ROOTS if config.get("estate_roots") == "extended" else DEFAULT_ESTATE_ROOTS
        self.engine = AutonomousReconciliationEngine(
            estate_roots=roots,
            event_bus=self.system.bus,
            ledger_path="C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl",
            native=self.system
        )
        
        # Wire God Mode with the autonomous engine
        # Core-outward ingestion: owner knowledge roots + the Obsidian vault.
        # Vault Markdown enters the same bounded cycle as estate knowledge;
        # `.obsidian` configuration is excluded by Core.assimilation's skip list.
        from Core.assimilation import obsidian_vault_root
        _assim_roots = [r for r in [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "Knowledge"),
            r"C:/Users/iamhu/Documents/ChatGPT/Root Brain",
            obsidian_vault_root(),
        ] if r and os.path.exists(r)]
        if _assim_roots:
            self.engine.configure_assimilation(_assim_roots)
            self.engine.configure_concept_model()
        self.system.initialize_god_mode(self.engine)
        
        self.cycles_run = 0
        self.history = []
        self.running = False
    
    def run_cycle(self):
        """Run one autonomous reconciliation cycle."""
        result = self.engine.run_cycle()
        self.cycles_run += 1
        self.history.append(result)
        return result
    
    def run_cycles(self, n: int):
        """Run multiple reconciliation cycles."""
        results = []
        for i in range(n):
            result = self.run_cycle()
            results.append(result)
            fidelity = f"{result.excelsior_fidelity:.4f}" if result.excelsior_fidelity is not None else "N/A"
            print(f"Cycle {i+1}: Fidelity={fidelity}, Components={result.components_scanned}, Morphisms={result.morphisms_created}")
        return results
    

    def stop_daemon(self):
        self.running = False
    
    def full_verification_cycle(self, observation: Observation, claim_data: dict):
        """Execute a full verification-to-execution cycle."""
        return self.system.full_cycle(observation, claim_data)
    
    def reason(self, prompt: str, **kwargs):
        """Unified cognitive entry point."""
        return self.system.reason_local(prompt, **kwargs)
    
    def select_inference_routes(self, **kwargs):
        """Select compatible local inference routes."""
        return self.system.select_local_inference_routes(**kwargs)
    
    def choose_inference_route(self, route, **kwargs):
        """Choose route with task continuity."""
        return self.system.choose_local_inference_route(route, **kwargs)
    
    def get_status(self):
        """Get system status."""
        last = self.history[-1] if self.history else None
        last_fidelity = last.excelsior_fidelity if last else None
        ev = (last.evidence if last else {}) or {}
        cycles = self.cycles_run
        if not cycles:
            try:
                cycles = self.engine._god_mode._state.cycles_completed
            except Exception:
                cycles = 0
        if last_fidelity is None:
            try:
                last_fidelity = self.engine._god_mode._state.excelsior_fidelity
            except Exception:
                last_fidelity = None
        caps = ev.get("total_capabilities")
        if caps is None:
            try:
                caps = len(self.engine.transfer_engine.capability_index)
            except Exception:
                caps = None
        morphs = ev.get("total_morphisms")
        if morphs is None:
            try:
                morphs = len(self.engine._get_all_morphisms())
            except Exception:
                morphs = None
        return {
            "cycles_run": cycles,
            "last_fidelity": f"{last_fidelity:.4f}" if last_fidelity is not None else "N/A",
            "components_scanned": ev.get("components_scanned"),
            "capabilities_extracted": caps,
            "morphisms_created": morphs,
            "meta_learner_buffer": len(getattr(self.engine.meta_learner, "experience_buffer", []) or []),
            "ledger_entries": self._count_ledger_entries(),
            "content_store": str(self.system.content_store.root),
            "estate_roots": self.config.get("estate_roots", "default"),
        }
    
    def _count_ledger_entries(self):
        try:
            with open("C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl") as f:
                return len(f.readlines())
        except FileNotFoundError:
            return 0
    
    def save_session(self, session_id: str, metadata: dict = None):
        """Save continuity checkpoint."""
        return self.system.save_session(session_id, metadata)
    
    def resume_session(self, checkpoint: ContentKey):
        """Resume from continuity checkpoint."""
        return self.system.resume_session(checkpoint)
    
    def get_event_history(self, kind: str = None):
        """Get event history."""
        event_kind = EventKind[kind] if kind else None
        return self.system.get_event_history(kind=event_kind)


def load_config(config_path: str = None) -> Dict[str, Any]:
    """Load configuration from file or return defaults."""
    config = DEFAULT_CONFIG.copy()
    if config_path and os.path.exists(config_path):
        with open(config_path, 'r') as f:
            file_config = json.load(f)
        config.update(file_config)
    return config


def cmd_init(args):
    """Initialize a new Fabrica Ultima system."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    print("Fabrica Ultima initialized")
    print(f"   Content store: {spartan.system.content_store.root}")
    print(f"   Event bus: {spartan.system.bus}")
    print(f"   Faculties: {len(spartan.system.__dict__)} loaded")
    print(f"   Estate roots: {config['estate_roots']}")
    print(f"   Bootstrapped: {config.get('bootstrap_on_start', True)}")
    return 0


def cmd_cycle(args):
    """Run reconciliation cycles."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    
    if args.count == 1:
        result = spartan.run_cycle()
        fidelity = f"{result.excelsior_fidelity:.4f}" if result.excelsior_fidelity is not None else "N/A (discovery mode)"
        print(f"Cycle complete: Fidelity={fidelity}")
        print(f"   Assessment: {result.assessment}")
        print(f"   Capabilities: {result.evidence.get('total_capabilities')}")
        print(f"   Morphisms: {result.evidence.get('total_morphisms')}")
        if result.treasures_acquired:
            print(f"   Treasures: {result.treasures_acquired}")
        if result.monsters_detected:
            print(f"   Monsters: {result.monsters_detected}")
    else:
        results = spartan.run_cycles(args.count)
        print(f"\n{len(results)} cycles complete")
        final_fid = results[-1].excelsior_fidelity
        print(f"   Final fidelity: {final_fid:.4f}" if final_fid is not None else "   Final fidelity: N/A")
    return 0


def cmd_status(args):
    """Show system status."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    status = spartan.get_status()
    print("Fabrica Ultima Status")
    print(f"   Cycles run: {status['cycles_run']}")
    print(f"   Last fidelity: {status['last_fidelity']}")
    _comp = status["components_scanned"]
    print(f"   Components scanned: {_comp if _comp is not None else 'N/A (per-cycle metric)'}")
    print(f"   Capabilities extracted: {status['capabilities_extracted']}")
    print(f"   Morphisms created: {status['morphisms_created']}")
    print(f"   Meta-learner buffer: {status['meta_learner_buffer']}")
    print(f"   Ledger entries: {status['ledger_entries']}")
    print(f"   Content store: {status['content_store']}")
    print(f"   Estate roots: {status['estate_roots']}")
    return 0


def cmd_verify(args):
    """Run a full verification cycle."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    
    obs = Observation(
        subject=args.subject,
        material={
            "claim": args.claim,
            "scope": json.loads(args.scope) if args.scope else {},
            "claim_subject": args.claim_subject,
            "evidence_state": args.evidence_state,
            "supporting": json.loads(args.supporting) if args.supporting else [],
            "opposing": json.loads(args.opposing) if args.opposing else [],
        }
    )
    
    claim_data = {
        "claim": args.claim,
        "scope": json.loads(args.scope) if args.scope else {},
        "claim_subject": args.claim_subject,
        "evidence_state": args.evidence_state,
        "supporting": json.loads(args.supporting) if args.supporting else [],
        "opposing": json.loads(args.opposing) if args.opposing else [],
    }
    
    result = spartan.full_verification_cycle(obs, claim_data)
    print(f"Verification result: {json.dumps(result, indent=2)}")
    return 0 if result.get("success") else 1


def cmd_reason(args):
    """Invoke unified cognitive reasoning."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    result = spartan.reason(
        args.prompt,
        requested_context=args.context,
        model=args.model,
        faculty=args.faculty,
        required_capabilities=tuple(args.capabilities) if args.capabilities else ("completion",),
        think=args.think,
        transport_timeout=args.timeout,
        continuity_task=args.continuity,
    )
    print(f"Reasoning result: {json.dumps(result, indent=2, default=str)}")
    return 0


def cmd_routes(args):
    """Show compatible inference routes without executing."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    result = spartan.select_inference_routes(
        requested_context=args.context,
        required_capabilities=tuple(args.capabilities) if args.capabilities else ("completion",),
        transport_timeout=args.timeout,
    )
    print(f"Routes: {json.dumps(result, indent=2, default=str)}")
    return 0


def cmd_events(args):
    """Show event history."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    events = spartan.get_event_history(args.kind)
    print(f"Events ({len(events)}):")
    for e in events[-args.limit:]:
        print(f"  [{e.event_id[:8]}] {e.subject} from {e.source_faculty} @ {e.timestamp}")
    return 0


def cmd_session(args):
    """Session continuity operations."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    
    spartan = SpartanIntelligence(config)
    
    if args.action == "save":
        key = spartan.save_session(args.session_id, {"tags": args.tags} if args.tags else None)
        print(f"Session saved: {key}")
    elif args.action == "resume":
        print("Resume requires ContentKey reference")
    return 0

def cmd_event_daemon(args):
    """Run event-driven daemon (file system triggered, no time intervals)."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"

    # Handle custom roots
    if args.roots:
        roots = args.roots
    else:
        roots = EXTENDED_ESTATE_ROOTS if config.get("estate_roots") == "extended" else DEFAULT_ESTATE_ROOTS
    
    daemon = create_event_daemon(
        roots=roots,
        ledger_path="C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl",
        debounce_seconds=args.debounce,
        startup_scan=not args.no_startup_scan,
    )
    
    print("[EventDaemon] Starting event-driven daemon (no time intervals)...")
    print("[EventDaemon] Press Ctrl+C to stop.")
    daemon.run_forever()
    return 0



def cmd_test(args):
    """Run all tests."""
    import subprocess
    result = subprocess.run(
        ["C:/Python312/python.exe", "-m", "pytest", "Tests/", "-v"],
        cwd="C:/Users/iamhu/FabricaUltima",
        capture_output=False
    )
    return result.returncode


def cmd_config(args):
    """Show or create default configuration."""
    config = load_config(args.config)
    if args.create:
        default_path = "C:/Users/iamhu/FabricaUltima/fabrica_config.json"
        with open(default_path, 'w') as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        print(f"Default config created at {default_path}")
    else:
        print(json.dumps(config, indent=2))
    return 0




def cmd_god_mode_assimilate(args):
    """Assimilate knowledge estate into faculty mesh."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    result = spartan.system.god_mode.assimilate_knowledge_estate()
    print(f"Result: {result.success} - {result.metadata}")
    return 0 if result.success else 1


def cmd_god_mode_verify_quarantine(args):
    """Verify quarantine blob references."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    result = spartan.system.god_mode.verify_quarantine_references(max_blobs=args.max_blobs)
    print(f"Result: {result.success} - {result.metadata}")
    return 0 if result.success else 1


def cmd_god_mode_self_actualize(args):
    """Achieve self-actualization (Excelsior convergence, recursive discovery, fractal synthesis)."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    result = spartan.system.god_mode.achieve_self_actualization()
    print(f"Result: {result.success} - Fidelity: {result.metadata.get('fidelity', 'N/A')}, Paths: {result.metadata.get('paths_found', 'N/A')}")
    return 0 if result.success else 1


def cmd_god_mode_reconcile(args):
    """Run God Mode reconciliation cycles."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    results = []
    for i in range(args.count):
        result = spartan.system.god_mode.run_reconciliation_cycle()
        results.append(result)
        print(f"Cycle {i+1}: Fidelity={result.metadata.get('fidelity', 'N/A')}, Treasures={result.metadata.get('treasures', 0)}, Monsters={result.metadata.get('monsters', 0)}")
    return 0


def cmd_god_mode_self_simulate(args):
    """Run God Mode self-simulation with adaptive strategy."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    result = spartan.system.god_mode.start_self_simulation(max_cycles=args.cycles)
    print(f"Result: {result.success} - Cycles: {result.metadata.get('cycles', 0)}")
    return 0 if result.success else 1


def cmd_god_mode_status(args):
    """Show God Mode estate awareness."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    awareness = spartan.system.god_mode.get_estate_awareness()
    print(f"God Mode Estate Awareness:")
    for k, v in awareness.items():
        print(f"  {k}: {v}")
    return 0


def cmd_god_mode_full(args):
    """Run full God Mode pipeline: assimilate -> verify -> self-actualize -> self-simulate."""
    config = load_config(args.config)
    if args.content_store:
        config["content_store_root"] = args.content_store
    if args.extended:
        config["estate_roots"] = "extended"
    
    spartan = SpartanIntelligence(config)
    gm = spartan.system.god_mode
    
    print("=" * 60)
    print("[1/4] Assimilating knowledge estate...")
    result = gm.assimilate_knowledge_estate()
    print(f"      Result: {result.success} - Files: {result.metadata.get('files', 0)}")
    
    print("[2/4] Verifying quarantine...")
    result = gm.verify_quarantine_references(max_blobs=args.max_blobs)
    print(f"      Result: {result.success} - Blobs: {result.metadata.get('verified', 0)}")
    
    print("[3/4] Achieving self-actualization...")
    result = gm.achieve_self_actualization()
    print(f"      Result: {result.success} - Fidelity: {result.metadata.get('fidelity', 'N/A')}")
    
    print("[4/4] Starting self-simulation...")
    result = gm.start_self_simulation(max_cycles=args.cycles)
    print(f"      Result: {result.success} - Cycles: {result.metadata.get('cycles', 0)}")
    
    print("=" * 60)
    awareness = gm.get_estate_awareness()
    print(f"Final Estate Awareness:")
    for k, v in awareness.items():
        print(f"  {k}: {v}")
    
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Fabrica Ultima -- Clean Operating System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples:\n"
        "  fabrica init                          # Initialize new system (default roots)\n"
        "  fabrica init --extended               # Initialize with Root Brain work\n"
        "  fabrica cycle                         # Run one reconciliation cycle\n"
        "  fabrica cycle -n 10                   # Run 10 cycles\n"
        "  fabrica event-daemon --extended       # Include Root Brain work\n"
        "  fabrica event-daemon --roots /path    # Custom roots to watch\n"
        "  fabrica status                        # Show system status\n"
        "  fabrica verify -s test -c claim --claim-subject subject\n"
        "  fabrica reason \"What is 2+2?\"       # Cognitive reasoning\n"
        "  fabrica reason \"code this\" --model nemotron-3-nano:4b\n"
        "  fabrica routes --context 65536        # Show compatible routes\n"
        "  fabrica events --kind RETAINED        # Show event history\n"
        "  fabrica session save my_session       # Save continuity checkpoint\n"
        "  fabrica config                        # Show current config\n"
        "  fabrica config --create               # Create default config file\n"
        "  fabrica test                          # Run all tests\n"
        "  fabrica event-daemon                  # Run event-driven daemon (no time intervals)\n"
        "  fabrica event-daemon                 # Activity-driven delivery\n"
        "  fabrica god-assimilate                # Assimilate knowledge estate\n"
        "  fabrica god-verify                    # Verify quarantine blobs\n"
        "  fabrica god-actualize                 # Self-actualization (Excelsior)\n"
        "  fabrica god-reconcile -n 10           # Run reconciliation cycles\n"
        "  fabrica god-simulate -n 20            # Self-simulation with adaptation\n"
        "  fabrica god-status                    # Show estate awareness\n"
        "  fabrica god-full                      # Full pipeline: assimilate->verify->actualize->simulate"
    )
    parser.add_argument(
        "--config",
        help="Configuration file path"
    )
    parser.add_argument(
        "--content-store",
        help="Content store root directory (default: temp)"
    )
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Include Root Brain work directory"
    )
    
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    init_parser = subparsers.add_parser("init", help="Initialize new system")
    init_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    init_parser.add_argument("--config", help="Configuration file path")
    
    cycle_parser = subparsers.add_parser("cycle", help="Run reconciliation cycles")
    cycle_parser.add_argument("-n", "--count", type=int, default=1, help="Number of cycles")
    cycle_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    cycle_parser.add_argument("--config", help="Configuration file path")
    
    status_parser = subparsers.add_parser("status", help="Show system status")
    status_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    status_parser.add_argument("--config", help="Configuration file path")
    
    verify_parser = subparsers.add_parser("verify", help="Run full verification cycle")
    verify_parser.add_argument("-s", "--subject", required=True, help="Subject")
    verify_parser.add_argument("-c", "--claim", required=True, help="Claim")
    verify_parser.add_argument("--claim-subject", required=True, help="Claim subject")
    verify_parser.add_argument("--evidence-state", default="support_only", help="Evidence state")
    verify_parser.add_argument("--scope", default="{}", help="Scope JSON")
    verify_parser.add_argument("--supporting", default="[]", help="Supporting refs JSON")
    verify_parser.add_argument("--opposing", default="[]", help="Opposing refs JSON")
    verify_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    verify_parser.add_argument("--config", help="Configuration file path")
    
    reason_parser = subparsers.add_parser("reason", help="Unified cognitive reasoning")
    reason_parser.add_argument("prompt", help="Prompt to reason about")
    reason_parser.add_argument("--context", type=int, default=65536, help="Context window")
    reason_parser.add_argument("--model", help="Specific model to use")
    reason_parser.add_argument("--faculty", help="Requesting faculty")
    reason_parser.add_argument("--capabilities", nargs="+", default=["completion"], help="Required capabilities")
    reason_parser.add_argument("--think", action="store_true", help="Enable thinking")
    reason_parser.add_argument("--timeout", type=int, help="Transport timeout")
    reason_parser.add_argument("--continuity", help="Continuity task identity")
    reason_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    reason_parser.add_argument("--config", help="Configuration file path")
    
    routes_parser = subparsers.add_parser("routes", help="Show compatible inference routes")
    routes_parser.add_argument("--context", type=int, default=65536, help="Context window")
    routes_parser.add_argument("--capabilities", nargs="+", default=["completion"], help="Required capabilities")
    routes_parser.add_argument("--timeout", type=int, help="Transport timeout")
    routes_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    routes_parser.add_argument("--config", help="Configuration file path")
    
    events_parser = subparsers.add_parser("events", help="Show event history")
    events_parser.add_argument("--kind", choices=["RETAINED", "EPHEMERAL"], help="Event kind filter")
    events_parser.add_argument("--limit", type=int, default=20, help="Max events to show")
    events_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    events_parser.add_argument("--config", help="Configuration file path")
    
    session_parser = subparsers.add_parser("session", help="Session continuity")
    session_parser.add_argument("action", choices=["save", "resume"], help="Action")
    session_parser.add_argument("session_id", help="Session identifier")
    session_parser.add_argument("--tags", nargs="+", help="Session tags")
    session_parser.add_argument("--config", help="Configuration file path")
    
    config_parser = subparsers.add_parser("config", help="Show or create configuration")
    config_parser.add_argument("--create", action="store_true", help="Create default config file")
    config_parser.add_argument("--config", help="Configuration file path")
    
    event_daemon_parser = subparsers.add_parser("event-daemon", help="Run event-driven daemon (file system triggered)")
    event_daemon_parser.add_argument("--debounce", type=float, default=0.0, help="Deprecated compatibility option; delivery is activity-driven")
    event_daemon_parser.add_argument("--no-startup-scan", action="store_true", help="Skip initial estate scan")
    event_daemon_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")
    event_daemon_parser.add_argument("--roots", nargs="+", help="Custom estate roots to watch")
    event_daemon_parser.add_argument("--config", help="Configuration file path")
    event_daemon_parser.add_argument("--content-store", help="Content store root directory")


    god_assimilate_parser = subparsers.add_parser("god-assimilate", help="Assimilate knowledge estate")
    god_assimilate_parser.add_argument("--config", help="Configuration file path")
    god_assimilate_parser.add_argument("--content-store", help="Content store root")
    god_assimilate_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")

    god_verify_parser = subparsers.add_parser("god-verify", help="Verify quarantine references")
    god_verify_parser.add_argument("--max-blobs", type=int, help="Max blobs to verify")
    god_verify_parser.add_argument("--config", help="Configuration file path")
    god_verify_parser.add_argument("--content-store", help="Content store root")
    god_verify_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")

    god_actualize_parser = subparsers.add_parser("god-actualize", help="Achieve self-actualization")
    god_actualize_parser.add_argument("--config", help="Configuration file path")
    god_actualize_parser.add_argument("--content-store", help="Content store root")
    god_actualize_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")

    god_reconcile_parser = subparsers.add_parser("god-reconcile", help="Run God Mode reconciliation cycles")
    god_reconcile_parser.add_argument("-n", "--count", type=int, default=1, help="Number of cycles")
    god_reconcile_parser.add_argument("--config", help="Configuration file path")
    god_reconcile_parser.add_argument("--content-store", help="Content store root")
    god_reconcile_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")

    god_simulate_parser = subparsers.add_parser("god-simulate", help="Run God Mode self-simulation")
    god_simulate_parser.add_argument("-n", "--cycles", type=int, default=10, help="Number of cycles")
    god_simulate_parser.add_argument("--config", help="Configuration file path")
    god_simulate_parser.add_argument("--content-store", help="Content store root")
    god_simulate_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")

    god_status_parser = subparsers.add_parser("god-status", help="Show God Mode estate awareness")
    god_status_parser.add_argument("--config", help="Configuration file path")
    god_status_parser.add_argument("--content-store", help="Content store root")
    god_status_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")

    god_full_parser = subparsers.add_parser("god-full", help="Run full God Mode pipeline")
    god_full_parser.add_argument("--max-blobs", type=int, default=100, help="Max blobs to verify")
    god_full_parser.add_argument("-n", "--cycles", type=int, default=10, help="Self-simulation cycles")
    god_full_parser.add_argument("--config", help="Configuration file path")
    god_full_parser.add_argument("--content-store", help="Content store root")
    god_full_parser.add_argument("--extended", action="store_true", help="Include Root Brain work")

    subparsers.add_parser("test", help="Run all tests")
    
    args = parser.parse_args()
    
    handlers = {
        "god-assimilate": cmd_god_mode_assimilate,
        "god-verify": cmd_god_mode_verify_quarantine,
        "god-actualize": cmd_god_mode_self_actualize,
        "god-reconcile": cmd_god_mode_reconcile,
        "god-simulate": cmd_god_mode_self_simulate,
        "god-status": cmd_god_mode_status,
        "god-full": cmd_god_mode_full,
        "init": cmd_init,
        "cycle": cmd_cycle,
        "status": cmd_status,
        "verify": cmd_verify,
        "reason": cmd_reason,
        "routes": cmd_routes,
        "events": cmd_events,
        "session": cmd_session,
        "config": cmd_config,
        "test": cmd_test,
        "event-daemon": cmd_event_daemon,
    }
    
    handler = handlers.get(args.command)
    if handler:
        return handler(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
