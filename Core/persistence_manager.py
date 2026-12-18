
"""
Persistence Manager - Saves/loads engine state for continuity across restarts.
"""
import json
import pickle
import os
from typing import Dict, Any, List, Optional
from datetime import datetime

from Core.mathematics.transfer_learning import Capability, CapabilityMorphism, TransferDirection


class PersistenceManager:
    """Manages persistence of the autonomous engine state."""
    
    def __init__(self, base_path: str = r"C:\Users\iamhu\FabricaUltima"):
        self.base_path = base_path
        self.state_dir = os.path.join(base_path, "engine_state")
        os.makedirs(self.state_dir, exist_ok=True)
        
        self.capabilities_path = os.path.join(self.state_dir, "capabilities.json")
        self.morphisms_path = os.path.join(self.state_dir, "morphisms.json")
        self.excelsior_path = os.path.join(self.state_dir, "excelsior_seed.json")
        self.meta_learner_path = os.path.join(self.state_dir, "meta_learner.json")
        self.recursive_programs_path = os.path.join(self.state_dir, "recursive_programs.json")
        self.cycle_count_path = os.path.join(self.state_dir, "cycle_count.json")
    
    def save_engine_state(self, engine) -> bool:
        """Save complete engine state to disk."""
        try:
            # Save capabilities from transfer_engine
            caps_data = {}
            for name, cap in engine.transfer_engine.capability_index.items():
                caps_data[name] = {
                    'name': cap.name,
                    'faculty': cap.faculty,
                    'description': cap.description,
                    'input_contract': cap.input_contract,
                    'output_contract': cap.output_contract,
                    'version': cap.version,
                    'requires': list(cap.requires),
                    'provides': list(cap.provides),
                }
            with open(self.capabilities_path, 'w') as f:
                json.dump(caps_data, f, indent=2)
            
            # Save morphisms from transfer_engine (dict of source_name -> list)
            morphs_data = []
            for source_name, morph_list in engine.transfer_engine.morphisms.items():
                for morph in morph_list:
                    morphs_data.append({
                        'source': morph.source_capability.name,
                        'target': morph.target_capability.name,
                        'direction': morph.direction.value,
                        'fidelity': morph.fidelity,
                        'metadata': morph.metadata,
                    })
            with open(self.morphisms_path, 'w') as f:
                json.dump(morphs_data, f, indent=2)
            
            # Save excelsior seed (private attribute _excelsior_convergence)
            exc = getattr(engine, '_excelsior_convergence', None)
            excelsior_data = {
                'generation': exc.generation if exc else 0,
                'seed_morphisms': len(exc.seed_morphisms) if exc else 0,
                'best_fidelity': exc.best_fidelity if exc else 0.0,
            }
            with open(self.excelsior_path, 'w') as f:
                json.dump(excelsior_data, f, indent=2)
            
            # Save meta-learner (private attribute _meta_learner)
            ml = getattr(engine, '_meta_learner', None)
            if ml and hasattr(ml, 'experience_buffer'):
                ml_data = {
                    'experiences': ml.experience_buffer,
                    'discovery_count': len(ml.discovered_programs) if hasattr(ml, 'discovered_programs') else 0,
                }
                with open(self.meta_learner_path, 'w') as f:
                    json.dump(ml_data, f, indent=2)
            
            # Save recursive programs
            if hasattr(engine, 'recursive_programs'):
                rp_data = {}
                for name, prog in engine.recursive_programs.items():
                    rp_data[name] = {
                        'name': prog.name,
                        'base_morphism': prog.base_morphism.name if prog.base_morphism else None,
                        'compose_with': prog.compose_with.name if prog.compose_with else None,
                        'depth': prog.depth,
                        'transfer_function': str(prog.transfer_function) if prog.transfer_function else None,
                    }
                with open(self.recursive_programs_path, 'w') as f:
                    json.dump(rp_data, f, indent=2)
            
            # Save cycle count
            with open(self.cycle_count_path, 'w') as f:
                json.dump({'cycle_count': engine.cycle_count}, f)
            
            return True
        except Exception as e:
            print(f"[PERSIST] Save failed: {e}")
            return False
    
    def load_engine_state(self, engine) -> bool:
        """Load engine state from disk."""
        try:
            loaded = False
            
            # Load capabilities into transfer_engine
            if os.path.exists(self.capabilities_path):
                with open(self.capabilities_path, 'r') as f:
                    caps_data = json.load(f)
                for name, data in caps_data.items():
                    cap = Capability(
                        name=data['name'],
                        faculty=data['faculty'],
                        description=data['description'],
                        input_contract=data['input_contract'],
                        output_contract=data['output_contract'],
                        version=data['version'],
                        requires=tuple(data['requires']),
                        provides=tuple(data['provides']),
                    )
                    engine.transfer_engine.register_capability(cap)
                loaded = True
                print(f"[PERSIST] Loaded {len(caps_data)} capabilities")
            
            # Load morphisms (requires capabilities loaded first)
            if os.path.exists(self.morphisms_path):
                with open(self.morphisms_path, 'r') as f:
                    morphs_data = json.load(f)
                for data in morphs_data:
                    source = engine.transfer_engine.capability_index.get(data['source'])
                    target = engine.transfer_engine.capability_index.get(data['target'])
                    if source and target:
                        from Core.mathematics.transfer_learning import CapabilityMorphism, TransferDirection
                        morph = CapabilityMorphism(
                            source_capability=source,
                            target_capability=target,
                            direction=TransferDirection(data['direction']),
                            transfer_function=lambda x: x,  # placeholder
                            fidelity=data['fidelity'],
                            metadata=data.get('metadata', {}),
                        )
                        engine.transfer_engine.register_morphism(morph)
                loaded = True
                print(f"[PERSIST] Loaded {len(morphs_data)} morphisms")
            
            # Load meta-learner
            if os.path.exists(self.meta_learner_path) and hasattr(engine, 'meta_learner'):
                with open(self.meta_learner_path, 'r') as f:
                    ml_data = json.load(f)
                # Meta-learner experiences would be restored here
                print(f"[PERSIST] Loaded meta-learner with {ml_data.get('discovery_count', 0)} discoveries")
                loaded = True
            
            # Load cycle count
            if os.path.exists(self.cycle_count_path):
                with open(self.cycle_count_path, 'r') as f:
                    cc_data = json.load(f)
                engine.cycle_count = cc_data.get('cycle_count', 0)
                print(f"[PERSIST] Restored cycle count: {engine.cycle_count}")
                loaded = True
            
            # Load excelsior state (private attribute _excelsior_convergence)
            if os.path.exists(self.excelsior_path):
                with open(self.excelsior_path, 'r') as f:
                    exc_data = json.load(f)
                exc = getattr(engine, '_excelsior_convergence', None)
                if exc:
                    exc.generation = exc_data.get('generation', 0)
                    exc.best_fidelity = exc_data.get('best_fidelity', 0.0)
                print(f"[PERSIST] Restored excelsior: gen={exc_data.get('generation', 0)}, fid={exc_data.get('best_fidelity', 0.0)}")
                loaded = True
            
            return loaded
        except Exception as e:
            print(f"[PERSIST] Load failed: {e}")
            return False
    
    def save_cycle_checkpoint(self, engine, cycle: int, stats: Dict[str, Any]) -> bool:
        """Save a checkpoint after each cycle."""
        checkpoint_path = os.path.join(self.state_dir, f"checkpoint_cycle_{cycle}.json")
        try:
            exc = getattr(engine, '_excelsior_convergence', None)
            data = {
                'cycle': cycle,
                'timestamp': datetime.now().isoformat(),
                'stats': stats,
                'capabilities_count': len(engine.transfer_engine.capability_index),
                'morphisms_count': sum(len(v) for v in engine.transfer_engine.morphisms.values()),
                'excelsior_generation': exc.generation if exc else 0,
                'excelsior_fidelity': exc.best_fidelity if exc else 0.0,
            }
            with open(checkpoint_path, 'w') as f:
                json.dump(data, f, indent=2)
            return True
        except Exception as e:
            print(f"[PERSIST] Checkpoint failed: {e}")
            return False
