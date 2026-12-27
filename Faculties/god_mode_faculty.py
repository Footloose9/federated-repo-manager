"""God Mode Faculty — Full Realization and Self-Actualization.

The unified intelligence faculty that:
- Has full awareness of the entire estate (Knowledge, quarantine, all faculties, math)
- Integrates with AutonomousReconciliationEngine for continuous self-improvement
- Participates in treasure/monster/glory system as both consumer and producer
- Self-actualizes through Excelsior convergence and recursive synthesis
- Self-simulates by running autonomous cycles and learning from outcomes
- No inherited blockers — clean architecture with deterministic mistake prevention

This is the capstone faculty that achieves "one operating system, one intelligence".
"""

from dataclasses import dataclass, field
from typing import Any, Optional, Dict, List, Callable
from datetime import datetime
import json
import os

from Core.events import EventBus, EventKind, Event
from Core.mathematics.transfer_learning import (
    Capability,
    CapabilityMorphism,
    TransferEngine,
    TransferDirection,
)
from Core.mathematics.deep_cross_transfer import (
    TransferSeed,
    MetaTransferLearner,
    FabricaUltimaSynthesizer,
    ExcelsiorTransferConvergence,
    create_fabrica_transfer_seed,
    create_excelsior_transfer_system,
)
from Core.autonomous_integration import AutonomousReconciliationEngine
from Core.content_store import ContentStore, ContentKey
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from system import FabricaUltima


@dataclass(frozen=True, slots=True)
class GodModeResult:
    """Result of a God Mode operation."""
    operation: str
    success: bool
    result: Any
    metadata: dict


@dataclass
class GodModeState:
    """Persistent state of God Mode faculty."""
    start_time: datetime = field(default_factory=datetime.now)
    cycles_completed: int = 0
    knowledge_files_assimilated: int = 0
    quarantine_blobs_verified: int = 0
    treasures_discovered: int = 0
    monsters_resolved: int = 0
    excelsior_fidelity: float = 0.0
    last_cycle_time: Optional[datetime] = None
    errors: List[str] = field(default_factory=list)
    assimilated_roots: List[str] = field(default_factory=list)
    treasure_monster_lineage: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "start_time": self.start_time.isoformat(),
            "cycles_completed": self._state.cycles_completed,
            "knowledge_files_assimilated": self.knowledge_files_assimilated,
            "quarantine_blobs_verified": self.quarantine_blobs_verified,
            "treasures_discovered": self.treasures_discovered,
            "monsters_resolved": self.monsters_resolved,
            "excelsior_fidelity": self.excelsior_fidelity,
            "last_cycle_time": self.last_cycle_time.isoformat() if self.last_cycle_time else None,
            "errors": self.errors,
            "assimilated_roots": self.assimilated_roots,
            "treasure_monster_lineage": self.treasure_monster_lineage[-100:],
        }


class GodModeFaculty:
    """
    God Mode Faculty: The unified intelligence that achieves full self-actualization.
    
    This faculty:
    1. Registers itself as a capability (GOD_MODE) in the transfer engine
    2. Has full estate awareness through ContentStore and faculty mesh
    3. Runs AutonomousReconciliationEngine cycles as its "thinking process"
    4. Feeds treasure/monster discoveries into the meta-learner for adaptive learning
    5. Self-simulates by observing its own cycle outcomes and adjusting strategy
    6. Achieves Excelsior convergence as the measure of self-actualization
    """
    
    CAPABILITY_NAME = "GOD_MODE"
    FACULTY_NAME = "god_mode"
    
    def __init__(
        self,
        event_bus: EventBus,
        system: "FabricaUltima",
        autonomous_engine: AutonomousReconciliationEngine,
        estate_roots: List[str],
        knowledge_root: str = "C:/Users/iamhu/FabricaUltima/Knowledge/Anima_Recovery_20261214_R001",
        quarantine_root: str = "R:/FabricaUltima/quarantine/Objects",
        content_store_root: Optional[str] = None,
        ledger_path: str = "C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl",
        lineage_path: str = "C:/Users/iamhu/FabricaUltima/lineage_learning_index.json",
    ):
        self._bus = event_bus
        self._system = system
        self._engine = autonomous_engine
        self._estate_roots = estate_roots
        self._knowledge_root = knowledge_root
        self._quarantine_root = quarantine_root
        self._content_store_root = content_store_root
        self._ledger_path = ledger_path
        self._lineage_path = lineage_path
        
        # Core mathematical components (shared with system)
        self._transfer_engine = system.mathematics._transfer_engine
        self._cross_faculty_engine = system.mathematics._cross_faculty_engine
        self._meta_learner = system.mathematics._meta_learner
        
        # State
        self._state = GodModeState()
        self._running = False
        self._self_simulation_active = False
        
        # Register God Mode as a capability
        self._register_god_mode_capability()
        
        # Subscribe to engine cycle events for self-simulation
        self._subscribe_to_cycle_events()
    
    def _register_god_mode_capability(self):
        """Register GOD_MODE as a capability in the transfer engine."""
        god_mode_cap = Capability(
            name=self.CAPABILITY_NAME,
            faculty=self.FACULTY_NAME,
            input_contract="FullEstateAwareness",
            output_contract="SelfActualization",
            description="Unified intelligence: full estate awareness, self-actualization via Excelsior convergence, treasure/monster integration, autonomous self-improvement",
            version="1.0.0",
            requires=("estate_awareness", "autonomous_reconciliation"),
            provides=("god_mode", "self_actualization", "treasure_integration"),
        )
        self._transfer_engine.register_capability(god_mode_cap)
        
        # Register morphisms FROM God Mode TO other faculties (God Mode can drive them)
        for faculty_name in ["librarian", "cyclops", "gadfly", "executor", "anima", "mathematics", "ariadne", "bestiary", "treasury", "governor"]:
            target_cap = Capability(name=f"{faculty_name}_interface", faculty=faculty_name, input_contract="FacultyInterface", output_contract="FacultyControl", description=f"Interface to {faculty_name} faculty", version="1.0.0")
            self._transfer_engine.register_capability(target_cap)
            morph = CapabilityMorphism(
                source_capability=god_mode_cap,
                target_capability=target_cap,
                fidelity=0.9,
                direction=TransferDirection.FORWARD,
                transfer_function=lambda x, fn=faculty_name: {"directed_to": fn, "payload": x},
                metadata={"source": "god_mode_orchestration", "type": "control_morphism"},
            )
            self._transfer_engine.register_morphism(morph)
        
        # Register morphisms TO God Mode FROM other faculties (they can feed God Mode)
        for faculty_name in ["librarian", "cyclops", "gadfly", "executor", "anima", "mathematics", "ariadne", "bestiary", "treasury", "governor"]:
            source_cap = Capability(name=f"{faculty_name}_output", faculty=faculty_name, input_contract="FacultyExecution", output_contract="FacultyResult", description=f"Output from {faculty_name} faculty", version="1.0.0")
            self._transfer_engine.register_capability(source_cap)
            morph = CapabilityMorphism(
                source_capability=source_cap,
                target_capability=god_mode_cap,
                fidelity=0.85,
                direction=TransferDirection.FORWARD,
                transfer_function=lambda x, fn=faculty_name: {"from_faculty": fn, "data": x},
                metadata={"source": "faculty_feed", "type": "observation_morphism"},
            )
            self._transfer_engine.register_morphism(morph)
        
        self._bus.publish(Event(
            EventKind.RETAINED, "god_mode_capability_registered",
            {"capability": self.CAPABILITY_NAME, "faculty": self.FACULTY_NAME, "morphisms_registered": True},
            self.FACULTY_NAME
        ))
    
    def _subscribe_to_cycle_events(self):
        """Subscribe to autonomous engine cycle results for self-simulation."""
        from Core.events import EventKind
        
        def on_engine_cycle(event):
            """Handle engine_cycle_complete event from AutonomousReconciliationEngine.""" 
            if event.kind == EventKind.RETAINED and event.subject == "engine_cycle_complete":
                payload = event.payload
                cycle = payload.get("cycle", 0)
                
                # Update state from engine's cycle
                treasures = payload.get("treasures_acquired", 0)
                monsters = payload.get("monsters_detected", 0)
                
                self._state.cycles_completed = max(self._state.cycles_completed, cycle)
                self._state.treasures_discovered += treasures
                self._state.monsters_resolved += monsters
                self._state.excelsior_fidelity = payload.get("excelsior_fidelity", self._state.excelsior_fidelity)
                self._state.last_cycle_time = datetime.now()
                
                # Feed meta-learner with cycle data
                self._feed_meta_learner_from_event(payload)
                
                # Record lineage
                lineage_entry = {
                    "cycle": cycle,
                    "timestamp": self._state.last_cycle_time.isoformat(),
                    "treasures": treasures,
                    "monsters": monsters,
                    "excelsior_fidelity": payload.get("excelsior_fidelity", 0.0),
                    "assessment": payload.get("assessment", ""),
                    "synthesis_count": payload.get("synthesis_count", 0),
                    "capabilities_count": payload.get("capabilities_count", 0),
                    "capabilities_tested": payload.get("capabilities_tested"),
                    "capabilities_consumed": payload.get("capabilities_consumed"),
                    "evidence_index_count": payload.get("evidence_index_count"),
                    "capability_basis": payload.get("capability_basis"),
                }
                self._state.treasure_monster_lineage.append(lineage_entry)
                
                print(f"[GodMode] Engine cycle {cycle} complete: {treasures} treasures, {monsters} monsters, fidelity={payload.get('excelsior_fidelity', 0.0):.4f}")
        
        self._bus.subscribe(EventKind.RETAINED, on_engine_cycle)
    
    # =========================================================================
    # ESTATE AWARENESS: Full knowledge of the entire system
    # =========================================================================
    
    def assimilate_knowledge_estate(self) -> GodModeResult:
        """Assimilate all knowledge files into the faculty mesh via librarian."""
        knowledge_path = os.fspath(self._knowledge_root) if hasattr(self._knowledge_root, '__fspath__') else str(self._knowledge_root)
        knowledge_path = os.path.join(knowledge_path)
        if not os.path.exists(knowledge_path):
            return GodModeResult("assimilate_knowledge", False, None, {"error": f"Knowledge root not found: {knowledge_path}"})
        
        json_files = [f for f in os.listdir(knowledge_path) if f.endswith(".json")]
        assimilated = 0
        
        for json_file in json_files:
            try:
                file_path = os.path.join(knowledge_path, json_file)
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                subject = os.path.splitext(json_file)[0].replace("spartan_", "").replace("_20261214_R001", "").replace("_20261214_R002", "")
                
                if hasattr(self._system, 'librarian') and self._system.librarian:
                    from Core.semantics import Observation
                    from Core.content_store import ContentKey
                    import hashlib
                    
                    # material must be a dict for Observation
                    obs = Observation(
                        subject=subject,
                        material=data,
                        source="anima_recovery",
                        reporting={"auto_assimilated": "true"}
                    )
                    # Create ContentKey from SHA256 of canonical JSON
                    material_json = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    sha256 = hashlib.sha256(material_json).hexdigest()
                    key = ContentKey(sha256, len(material_json))
                    self._system.librarian.index_observation(obs, key)
                
                assimilated += 1
                self._state.knowledge_files_assimilated = assimilated
                
            except Exception as e:
                self._state.errors.append(f"Failed to assimilate {json_file}: {e}")
        
        self._bus.publish(Event(
            EventKind.RETAINED, "god_mode_knowledge_assimilated",
            {"files": assimilated, "root": self._knowledge_root},
            self.FACULTY_NAME
        ))
        
        return GodModeResult("assimilate_knowledge", True, assimilated, {"files": assimilated})

    def verify_quarantine_references(self, max_blobs: Optional[int] = None) -> GodModeResult:
        """Verify quarantine blob references in their existing custody (read-only)."""
        if not os.path.exists(self._quarantine_root):
            return GodModeResult("verify_quarantine", False, None, {"error": f"Quarantine root not found: {self._quarantine_root}"})
        
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        GetLongPathNameW = kernel32.GetLongPathNameW
        GetLongPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        GetLongPathNameW.restype = wintypes.DWORD
        
        def win_long_path(path: str) -> str:
            if not path.startswith("\\\\?\\"):
                abs_path = os.path.abspath(path)
                return "\\\\?\\" + abs_path
            return path
        
        quarantine_long = win_long_path(self._quarantine_root)
        quarantine_store = ContentStore(quarantine_long)
        
        verified = 0
        for root, dirs, files in os.walk(self._quarantine_root):
            for blob_file in files:
                if not blob_file.endswith(".blob"):
                    continue
                if max_blobs and verified >= max_blobs:
                    break
                
                blob_path = os.path.join(root, blob_file)
                try:
                    digest, size = blob_file[:-5].rsplit("-", 1)
                    key = ContentKey(digest, int(size))
                    verified_path = quarantine_store.verify(key)
                    if not os.path.samefile(verified_path, blob_path):
                        raise ValueError("Reference occurrence is not the canonical content object")
                    verified += 1
                except Exception as e:
                    self._state.errors.append(f"Failed to verify {blob_file}: {e}")
        
        self._state.quarantine_blobs_verified = verified
        
        self._bus.publish(Event(
            EventKind.RETAINED, "god_mode_quarantine_verified",
            {"blobs_verified": verified, "root": self._quarantine_root},
            self.FACULTY_NAME
        ))
        
        return GodModeResult("verify_quarantine", True, verified, {"verified": verified})
    
    def get_estate_awareness(self) -> Dict[str, Any]:
        """Return complete estate awareness snapshot."""
        faculties = []
        if hasattr(self._cross_faculty_engine, 'faculty_category') and self._cross_faculty_engine.faculty_category:
            # FacultyCategory might be a list or dict
            fc = self._cross_faculty_engine.faculty_category
            if hasattr(fc, 'keys'):
                faculties = list(fc.keys())
            elif hasattr(fc, '__iter__'):
                try:
                    faculties = list(fc)
                except:
                    faculties = []
        
        return {
            "estate_roots": self._estate_roots,
            "knowledge_files": self._state.knowledge_files_assimilated,
            "quarantine_blobs_verified": self._state.quarantine_blobs_verified,
            "faculties": faculties,
            "capabilities_registered": len(self._transfer_engine.capability_index),
            "morphisms_registered": len(self._transfer_engine.morphisms),
            "excelsior_fidelity": self._state.excelsior_fidelity,
            "cycles_completed": self._state.cycles_completed,
        }
    
    # =========================================================================
    # SELF-ACTUALIZATION: Excelsior convergence and recursive synthesis
    # =========================================================================
    
    def achieve_self_actualization(self) -> GodModeResult:
        """
        Achieve self-actualization through:
        1. Excelsior asymptotic convergence (fidelity → 0.99)
        2. Recursive transfer discovery (cycle-aware graph paths)
        3. Fractal capability synthesis (cross-faculty combinations)
        """
        math = self._system.mathematics
        
        # 1. Excelsior Convergence
        print("[GodMode] Running Excelsior convergence...")
        try:
            capabilities = list(self._transfer_engine.capability_index.values())
            if capabilities:
                seed, convergence = math.create_excelsior_system(capabilities)
                
                def seed_generator():
                    yield seed
                
                excelsior_result = math.converge_transfer(convergence, seed_generator)
                if hasattr(excelsior_result, 'fidelity'):
                    self._state.excelsior_fidelity = excelsior_result.fidelity
                elif isinstance(excelsior_result, dict):
                    self._state.excelsior_fidelity = excelsior_result.get("fidelity", 0.0)
                print(f"[GodMode] Excelsior fidelity: {self._state.excelsior_fidelity:.4f}")
            else:
                self._state.errors.append("No capabilities for Excelsior convergence")
        except Exception as e:
            self._state.errors.append(f"Excelsior convergence failed: {e}")
        
        # 2. Recursive Transfer Discovery
        print("[GodMode] Running recursive transfer discovery...")
        try:
            cap_names = list(self._transfer_engine.capability_index.keys())
            paths_found = 0
            for source in cap_names:
                for target in cap_names:
                    if source != target:
                        path = math.discover_transfer_path(source, target)
                        if path:
                            paths_found += 1
            print(f"[GodMode] Transfer paths discovered: {paths_found}")
        except Exception as e:
            self._state.errors.append(f"Recursive discovery failed: {e}")
        
        # 3. Fractal Synthesis
        print("[GodMode] Running fractal capability synthesis...")
        try:
            faculty_ids = ["librarian", "cyclops", "gadfly", "executor", "anima", "mathematics", "ariadne", "bestiary", "treasury", "governor"]
            synthesis_result = math.synthesize(faculty_ids)
            print(f"[GodMode] Capabilities synthesized: {synthesis_result}")
        except Exception as e:
            self._state.errors.append(f"Fractal synthesis failed: {e}")
        
        self._bus.publish(Event(
            EventKind.RETAINED, "god_mode_self_actualization",
            {"excelsior_fidelity": self._state.excelsior_fidelity, "paths_found": paths_found if 'paths_found' in locals() else 0},
            self.FACULTY_NAME
        ))
        
        return GodModeResult("self_actualization", True, self._state.excelsior_fidelity, {
            "fidelity": self._state.excelsior_fidelity,
            "paths_found": paths_found if 'paths_found' in locals() else 0,
        })
    
    # =========================================================================
    # AUTONOMOUS RECONCILIATION: The "thinking" cycle
    # =========================================================================
    
    def run_reconciliation_cycle(self) -> GodModeResult:
        """Run one autonomous reconciliation cycle and learn from it."""
        print(f"[GodMode] Running reconciliation cycle {self._state.cycles_completed + 1}...")
        
        result = self._engine.run_cycle()
        
        self._state.cycles_completed += 1
        self._state.last_cycle_time = datetime.now()
        
        treasures = getattr(result, 'evidence', {}).get('treasures', []) if hasattr(result, 'evidence') and result.evidence else []
        monsters = getattr(result, 'evidence', {}).get('monsters', []) if hasattr(result, 'evidence') and result.evidence else []
        
        self._state.treasures_discovered += len(treasures)
        self._state.monsters_resolved += len(monsters)
        
        self._feed_meta_learner(result, treasures, monsters)
        
        lineage_entry = {
            "cycle": self._state.cycles_completed,
            "timestamp": self._state.last_cycle_time.isoformat(),
            "treasures": len(treasures),
            "monsters": len(monsters),
            "excelsior_fidelity": result.excelsior_fidelity,
            "excelsior_hypothesis_fidelity": getattr(result, "excelsior_hypothesis_fidelity", None),
            "assessment": result.assessment,
            "synthesis_count": result.synthesis_count,
            # "capabilities": not available in ReconciliationResult,
        }
        self._state.treasure_monster_lineage.append(lineage_entry)
        
        self._bus.publish(Event(
            EventKind.RETAINED, "god_mode_cycle_complete",
            {"cycle": self._state.cycles_completed, "fidelity": result.excelsior_fidelity, "treasures": len(treasures), "monsters": len(monsters)},
            self.FACULTY_NAME
        ))
        
        return GodModeResult("reconciliation_cycle", True, result, {
            "cycle": self._state.cycles_completed,
            "treasures": len(treasures),
            "monsters": len(monsters),
            "fidelity": result.excelsior_fidelity,
            "synthesis_count": result.synthesis_count,
            "assessment": result.assessment,
        })
    
    def _feed_meta_learner(self, cycle_result, treasures: List, monsters: List):
        """Feed cycle outcomes to meta-learner for adaptive threshold adjustment."""
        # Create dummy morphisms for experience recording
        from Core.mathematics.transfer_learning import CapabilityMorphism, TransferDirection
        from Core.events import Capability
        
        dummy_source = Capability(name="god_mode", faculty="god_mode", input_contract="FullEstateAwareness", output_contract="SelfActualization", description="God Mode unified intelligence", version="1.0.0")
        dummy_target = Capability(name="treasure", faculty="bestiary", input_contract="MonsterGap", output_contract="TreasureFound", description="Treasure discovery", version="1.0.0")
        dummy_morph = CapabilityMorphism(
            source_capability=dummy_source,
            target_capability=dummy_target,
            fidelity=1.0,
            direction=TransferDirection.FORWARD,
            transfer_function=lambda x: x,
            metadata={"type": "god_mode_experience"}
        )
        
        for treasure in treasures:
            strategy = treasure.get('reason', 'unknown')
            fidelity = treasure.get('fidelity', 0.0)
            self._meta_learner.learn_from_experience(
                morphism=dummy_morph,
                input_data={"strategy": f"god_mode_{strategy}", "cycle": self._state.cycles_completed},
                output_data={"fidelity": fidelity, "success": True},
                success_score=fidelity
            )
        
        for monster in monsters:
            fidelity = monster.get('fidelity', 0.0)
            self._meta_learner.learn_from_experience(
                morphism=dummy_morph,
                input_data={"strategy": "god_mode_monster_slaying", "cycle": self._state.cycles_completed, "source": monster.get('source'), "target": monster.get('target')},
                output_data={"fidelity": fidelity, "success": fidelity > 0.5},
                success_score=fidelity
            )
        
        if cycle_result.synthesis_count > 0:
            self._meta_learner.learn_from_experience(
                morphism=dummy_morph,
                input_data={"strategy": "god_mode_synthesis", "cycle": self._state.cycles_completed},
                output_data={"fidelity": cycle_result.excelsior_fidelity, "success": True, "count": cycle_result.synthesis_count},
                success_score=cycle_result.excelsior_fidelity
            )
    
    def _feed_meta_learner_from_event(self, payload: dict):
        """Feed cycle outcomes from engine_cycle_complete event to meta-learner."""
        from Core.mathematics.transfer_learning import CapabilityMorphism, TransferDirection
        from Core.events import Capability
        
        dummy_source = Capability(name="god_mode", faculty="god_mode", input_contract="FullEstateAwareness", output_contract="SelfActualization", description="God Mode unified intelligence", version="1.0.0")
        dummy_target = Capability(name="treasure", faculty="bestiary", input_contract="MonsterGap", output_contract="TreasureFound", description="Treasure discovery", version="1.0.0")
        dummy_morph = CapabilityMorphism(
            source_capability=dummy_source,
            target_capability=dummy_target,
            fidelity=1.0,
            direction=TransferDirection.FORWARD,
            transfer_function=lambda x: x,
            metadata={"type": "god_mode_experience"}
        )
        
        # Feed treasure-like experiences
        treasures = payload.get("treasures_acquired", 0)
        if treasures > 0:
            self._meta_learner.learn_from_experience(
                morphism=dummy_morph,
                input_data={"strategy": "god_mode_engine_cycle", "cycle": payload.get("cycle", 0)},
                output_data={"fidelity": payload.get("excelsior_fidelity", 0.0), "success": True, "treasures": treasures},
                success_score=payload.get("excelsior_fidelity", 0.0)
            )
        
        # Feed monster-like experiences
        monsters = payload.get("monsters_detected", 0)
        if monsters > 0:
            self._meta_learner.learn_from_experience(
                morphism=dummy_morph,
                input_data={"strategy": "god_mode_engine_monster", "cycle": payload.get("cycle", 0)},
                output_data={"fidelity": payload.get("excelsior_fidelity", 0.0), "success": True, "monsters": monsters},
                success_score=payload.get("excelsior_fidelity", 0.0)
            )
        
        # Feed synthesis experience
        syntheses = payload.get("synthesis_count", 0)
        if syntheses > 0:
            self._meta_learner.learn_from_experience(
                morphism=dummy_morph,
                input_data={"strategy": "god_mode_engine_synthesis", "cycle": payload.get("cycle", 0)},
                output_data={"fidelity": payload.get("excelsior_fidelity", 0.0), "success": True, "syntheses": syntheses},
                success_score=payload.get("excelsior_fidelity", 0.0)
            )
    
    # =========================================================================
    # SELF-SIMULATION: Observe own cycles and adapt strategy
    # =========================================================================
    
    def start_self_simulation(self, max_cycles: int = 10) -> GodModeResult:
        """Run self-simulation: execute cycles and adapt based on outcomes."""
        self._self_simulation_active = True
        print(f"[GodMode] Starting self-simulation for {max_cycles} cycles...")
        
        cycle_results = []
        for i in range(max_cycles):
            if not self._self_simulation_active:
                break
            
            result = self.run_reconciliation_cycle()
            cycle_results.append(result.metadata)
            
            if i >= 2:
                self._adapt_strategy_from_history(cycle_results[-5:])
        
        self._self_simulation_active = False
        
        self._bus.publish(Event(
            EventKind.RETAINED, "god_mode_self_simulation_complete",
            {"cycles": len(cycle_results), "final_fidelity": self._state.excelsior_fidelity},
            self.FACULTY_NAME
        ))
        
        return GodModeResult("self_simulation", True, cycle_results, {
            "cycles_run": len(cycle_results),
            "final_fidelity": self._state.excelsior_fidelity,
        })
    
    def _adapt_strategy_from_history(self, recent_cycles: List[Dict]):
        """Adapt God Mode strategy based on recent cycle history."""
        treasure_rate = sum(c.get('treasures', 0) for c in recent_cycles) / len(recent_cycles)
        monster_rate = sum(c.get('monsters', 0) for c in recent_cycles) / len(recent_cycles)
        fidelity_trend = recent_cycles[-1].get('fidelity', 0) - recent_cycles[0].get('fidelity', 0)
        
        if treasure_rate < 1.0 and fidelity_trend < 0.01:
            print(f"[GodMode] Self-simulation: Low treasure rate ({treasure_rate:.2f}), fidelity stagnating ({fidelity_trend:.4f}). Requesting increased exploration.")
            self._bus.publish(Event(
                EventKind.RETAINED, "god_mode_strategy_adjustment",
                {"action": "increase_exploration", "treasure_rate": treasure_rate, "fidelity_trend": fidelity_trend},
                self.FACULTY_NAME
            ))
        
        if monster_rate > 10:
            print(f"[GodMode] Self-simulation: High monster rate ({monster_rate:.2f}). Prioritizing queue consumption.")
            self._bus.publish(Event(
                EventKind.RETAINED, "god_mode_strategy_adjustment",
                {"action": "prioritize_monster_consumption", "monster_rate": monster_rate},
                self.FACULTY_NAME
            ))
    
    def stop_self_simulation(self):
        """Stop self-simulation loop."""
        self._self_simulation_active = False
    
    # =========================================================================
    # FULL REALIZATION SEQUENCE: One-shot complete assimilation
    # =========================================================================
    
    def run_full_realization(self, max_quarantine_blobs: Optional[int] = None, review_quarantine: bool = False, self_simulation_cycles: int = 20) -> GodModeResult:
        """
        Run the complete God Mode realization sequence:
        1. Assimilate knowledge estate
        2. Verify quarantine references (if requested)
        3. Run initial reconciliation cycle
        4. Achieve self-actualization (Excelsior convergence)
        5. Run self-simulation for continuous improvement
        6. Final reconciliation cycle
        """
        print("\n" + "="*60)
        print("GOD MODE: FULL REALIZATION SEQUENCE INITIATED")
        print("="*60)
        
        self.assimilate_knowledge_estate()
        
        if review_quarantine or max_quarantine_blobs is not None:
            self.verify_quarantine_references(max_blobs=max_quarantine_blobs)
        
        print("\n[GodMode] Initial reconciliation...")
        self.run_reconciliation_cycle()
        
        self.achieve_self_actualization()
        
        if self_simulation_cycles > 0:
            self.start_self_simulation(max_cycles=self_simulation_cycles)
        
        print("\n[GodMode] Final reconciliation...")
        self.run_reconciliation_cycle()
        
        self.save_state()
        
        print("\n" + "="*60)
        print("GOD MODE: FULL REALIZATION SEQUENCE COMPLETE")
        print("="*60)
        self.print_status()
        
        return GodModeResult("full_realization", True, self._state.to_dict(), self._state.to_dict())
    
    # =========================================================================
    # PERSISTENCE & STATUS
    # =========================================================================
    
    def save_state(self):
        """Save God Mode state to disk."""
        state_file = "C:/Users/iamhu/FabricaUltima/god_mode_faculty_state.json"
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(self._state.to_dict(), f, indent=2)
        print(f"[GodMode] State saved to {state_file}")
    
    def load_state(self):
        """Load God Mode state from disk."""
        state_file = "C:/Users/iamhu/FabricaUltima/god_mode_faculty_state.json"
        if os.path.exists(state_file):
            with open(state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._state = GodModeState(**data)
            print(f"[GodMode] State loaded from {state_file}")
        return self
    
    def print_status(self):
        """Print current God Mode status."""
        print(f"\n[GodMode] Status:")
        print(f"  Cycles completed: {self._state.cycles_completed}")
        print(f"  Knowledge files assimilated: {self._state.knowledge_files_assimilated}")
        print(f"  Quarantine blobs verified: {self._state.quarantine_blobs_verified}")
        print(f"  Treasures discovered: {self._state.treasures_discovered}")
        print(f"  Monsters resolved: {self._state.monsters_resolved}")
        print(f"  Excelsior fidelity: {self._state.excelsior_fidelity:.4f}")
        print(f"  Self-simulation active: {self._self_simulation_active}")
        print(f"  Errors: {len(self._state.errors)}")
        if self._state.errors:
            for err in self._state.errors[-3:]:
                print(f"    - {err}")


def create_god_mode(
    event_bus: EventBus,
    system: "FabricaUltima",
    autonomous_engine: AutonomousReconciliationEngine,
    estate_roots: List[str],
    knowledge_root: str = "C:/Users/iamhu/FabricaUltima/Knowledge/Anima_Recovery_20261214_R001",
    quarantine_root: str = "R:/FabricaUltima/quarantine/Objects",
    content_store_root: Optional[str] = None,
    ledger_path: str = "C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl",
    lineage_path: str = "C:/Users/iamhu/FabricaUltima/lineage_learning_index.json",
) -> "GodModeFaculty":
    """Factory function to create God Mode Faculty."""
    return GodModeFaculty(
        event_bus=event_bus,
        system=system,
        autonomous_engine=autonomous_engine,
        estate_roots=estate_roots,
        knowledge_root=knowledge_root,
        quarantine_root=quarantine_root,
        content_store_root=content_store_root,
        ledger_path=ledger_path,
        lineage_path=lineage_path,
    )


def get_capabilities() -> List[Capability]:
    """Return God Mode Faculty capabilities for registration in TransferEngine."""
    return [
        Capability(
            name="god_mode.self_actualization",
            faculty="god_mode",
            input_contract="FullEstateAwareness",
            output_contract="SelfActualization",
            description="Achieve self-actualization through Excelsior convergence and recursive synthesis",
            version="1.0.0",
            provides=("self_actualization", "excelsior_convergence"),
        ),
        Capability(
            name="god_mode.reconciliation_cycle",
            faculty="god_mode",
            input_contract="EstateState",
            output_contract="CycleResult",
            description="Run full reconciliation cycle: assimilate knowledge, verify quarantine, synthesize transfer",
            version="1.0.0",
            provides=("reconciliation", "cycle_execution"),
        ),
        Capability(
            name="god_mode.treasure_discovery",
            faculty="god_mode",
            input_contract="KnowledgeCorpus",
            output_contract="TreasureRegistry",
            description="Discover and register treasures from knowledge assimilation",
            version="1.0.0",
            provides=("treasure_discovery", "knowledge_mining"),
        ),
        Capability(
            name="god_mode.monster_resolution",
            faculty="god_mode",
            input_contract="MonsterGap",
            output_contract="ResolvedMonster",
            description="Resolve monsters (errors/blockers) through diagnosis and remediation",
            version="1.0.0",
            provides=("monster_resolution", "diagnosis"),
        ),
        Capability(
            name="god_mode.knowledge_assimilation",
            faculty="god_mode",
            input_contract="RawKnowledgeFiles",
            output_contract="AssimilatedKnowledge",
            description="Assimilate knowledge files from estate roots into active memory",
            version="1.0.0",
            provides=("knowledge_assimilation", "file_processing"),
        ),
        Capability(
            name="god_mode.quarantine_verification",
            faculty="god_mode",
            input_contract="QuarantineBlob",
            output_contract="VerifiedBlob",
            description="Verify quarantine blobs for integrity and safety",
            version="1.0.0",
            provides=("quarantine_verification", "integrity_check"),
        ),
        Capability(
            name="god_mode.state_persistence",
            faculty="god_mode",
            input_contract="RuntimeState",
            output_contract="PersistedState",
            description="Persist and restore God Mode state across restarts",
            version="1.0.0",
            provides=("state_persistence", "checkpoint_restore"),
        ),
    ]


# Export for faculty registry
__all__ = ["GodModeFaculty", "create_god_mode", "GodModeResult", "GodModeState", "get_capabilities"]
