"""Cross-faculty capability transfer and meta-learning.

Implements capability morphisms, transfer engines, and cross-faculty
learning based on category theory and type theory foundations.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar, Generic, TypeVar, Callable, Optional
from enum import Enum
from collections.abc import Sequence
import json

from Core.events import Capability, CapabilityRegistry, capability_registry
from Core.mathematics.transfer_spec import chain_specs
from Core.mathematics.category_theory import (
    Category, Functor, Morphism, FacultyCategory, faculty_category,
    SemanticState, FacultyMorphism,
)
from Core.mathematics.type_theory import (
    Type, Term, ProofTerm, FacultyCapability, InductiveType,
    TypeChecker, Context, Judgment,
)

T = TypeVar('T')
U = TypeVar('U')


# =============================================================================
# Capability Morphisms
# =============================================================================

class TransferDirection(Enum):
    """Direction of capability transfer."""
    FORWARD = "forward"      # Source -> Target
    BACKWARD = "backward"    # Target -> Source (reverse transfer)
    BIDIRECTIONAL = "bidirectional"  # Both directions
    LATERAL = "lateral"      # Peer-to-peer transfer


@dataclass(frozen=True, slots=True)
class CapabilityMorphism:
    """A morphism between capabilities in the capability category.
    
    Represents a verified transformation from one capability to another,
    with fidelity tracking and compositional properties.
    """
    source_capability: Capability
    target_capability: Capability
    direction: TransferDirection
    transfer_function: Callable[[Any], Any]
    fidelity: float = 1.0  # 0.0 to 1.0, measures transfer quality
    metadata: dict[str, Any] = field(default_factory=dict)

    # Neutral prior for born-but-unexercised morphisms. Not evidence.
    UNPROVEN_PRIOR: ClassVar[float] = 0.5

    @property
    def proven(self) -> bool:
        """Whether fidelity was measured by exercise, not invented at birth.

        New stubs are born unproven (fidelity is a prior, hash, or discounted
        analogy - none of those are measurements). The exercise step in
        AutonomousReconciliationEngine.run_cycle probes unproven morphisms and
        sets metadata['proven']=True with a measured fidelity. Legacy persisted
        morphisms lack the marker and are treated as unproven: their fidelity
        is inherited invention, replaced by measurement when exercised.
        """
        return bool(self.metadata.get('proven', False))
    
    def compose(self, other: 'CapabilityMorphism') -> 'CapabilityMorphism':
        """Compose two capability morphisms.
        
        If self: A -> B and other: B -> C, returns A -> C.
        Fidelity multiplies (information loss compounds).
        """
        # Capability identity in this kernel is the NAME: morphisms are keyed and
        # matched by name everywhere (find_morphisms, register, persistence). Same
        # name with a re-registered or reconstructed Capability object (different
        # description/version) is the same junction and MUST compose; a genuinely
        # different name must still refuse.
        if self.target_capability.name != other.source_capability.name:
            raise ValueError("Capability morphisms do not compose: target != source")
        
        def composed_transfer(x: Any) -> Any:
            intermediate = self.transfer_function(x)
            return other.transfer_function(intermediate)
        
        # A composite inherits the parents' descriptors, but NOT their
        # acceptance verdict, task evidence, provenance, or executable spec:
        # those describe the parent functions, not this new composed one.
        # The composite must earn acceptance and a spec of its own.
        inherited = {**self.metadata, **other.metadata}
        for key in ("acceptance_scheme", "acceptance_reason", "acceptance_cycle",
                    "accepted", "accepted_probe_count", "distinct_outputs",
                    "accepted_task_evidence", "task_evidence_count",
                    "task_evidence_digest", "acceptance_state",
                    "transfer_spec", "provenance", "synthetic",
                    "synthetic_fidelity", "exercise_provenance",
                    "exercised_cycle", "rehydration_status",
                    "rehydrated_acceptance"):
            inherited.pop(key, None)
        # R276: when both parents are declaratively described the composite is
        # too — the ordered chain of their specs (first parent runs first), so
        # a proven composite can be rehydrated instead of demoted.
        composed_spec = chain_specs(self.metadata.get("transfer_spec"),
                                    other.metadata.get("transfer_spec"))
        if composed_spec is not None:
            inherited["transfer_spec"] = composed_spec
        return CapabilityMorphism(
            source_capability=self.source_capability,
            target_capability=other.target_capability,
            direction=self.direction,
            transfer_function=composed_transfer,
            fidelity=self.fidelity * other.fidelity,
            metadata={
                **inherited,
                'composed_from': [self.source_capability.name, other.target_capability.name],
                # Composition inherits parent fidelity mathematically but the
                # composite itself has never been exercised: born unproven.
                'proven': False,
            }
        )
    
    def __str__(self) -> str:
        return f"{self.source_capability.name} -> {self.target_capability.name} (fidelity={self.fidelity:.2f})"


@dataclass(frozen=True, slots=True)
class CapabilityTransfer:
    """A transfer instance with execution tracking."""
    morphism: CapabilityMorphism
    source_input: Any
    target_output: Any
    fidelity_achieved: float
    success: bool
    execution_time_ms: float
    metadata: dict[str, Any] = field(default_factory=dict)


# =============================================================================
# Transfer Engine
# =============================================================================

class TransferEngine:
    """Engine for managing and executing capability transfers.
    
    Maintains a category of capabilities with morphisms between them,
    enabling discovery, composition, and execution of transfers.
    """
    
    def __init__(self):
        self.morphisms: dict[str, list[CapabilityMorphism]] = {}  # source_name -> [morphisms]
        self.capability_index: dict[str, Capability] = {}  # name -> capability
        self.transfer_history: list[CapabilityTransfer] = []
        # Reverse index: target_name -> [morphisms]. Built lazily on the first
        # inbound lookup and kept current by register_morphism. Callers that
        # mutate ``morphisms`` directly (pruning, reloads) must call
        # invalidate_target_index(). Proven status is read at lookup time
        # because metadata['proven'] is set in place by the exercise step.
        self._target_index: Optional[dict[str, list[CapabilityMorphism]]] = None
        self._target_index_source = None
    
    def register_capability(self, capability: Capability) -> None:
        """Register a capability in the engine."""
        self.capability_index[capability.name] = capability
    
    def register_morphism(self, morphism: CapabilityMorphism) -> None:
        """Register a capability morphism."""
        source_name = morphism.source_capability.name
        if source_name not in self.morphisms:
            self.morphisms[source_name] = []
        self.morphisms[source_name].append(morphism)
        if self._target_index is not None:
            self._target_index.setdefault(morphism.target_capability.name, []).append(morphism)
        # Also register capabilities
        self.register_capability(morphism.source_capability)
        self.register_capability(morphism.target_capability)

    def invalidate_target_index(self) -> None:
        """Drop the lazy reverse index after direct mutation of ``morphisms``."""
        self._target_index = None
        self._target_index_source = None

    def _get_target_index(self) -> dict[str, list[CapabilityMorphism]]:
        if self._target_index is None or self._target_index_source is not self.morphisms:
            index: dict[str, list[CapabilityMorphism]] = {}
            for morph_list in self.morphisms.values():
                for morphism in morph_list:
                    index.setdefault(morphism.target_capability.name, []).append(morphism)
            self._target_index = index
            self._target_index_source = self.morphisms
        return self._target_index

    def find_morphisms_to(self, target_name: str, proven_only: bool = False) -> list[CapabilityMorphism]:
        """Inbound morphisms into ``target_name``, in registration order.

        O(in-degree) through the reverse index instead of flattening the whole
        morphism store (was O(|morphisms|) per lookup in cross-faculty synthesis).
        """
        hits = self._get_target_index().get(target_name, [])
        if proven_only:
            return [m for m in hits if m.proven]
        return list(hits)
    
    def find_morphisms(self, source_name: str, target_name: str) -> list[CapabilityMorphism]:
        """Find all morphisms from source to target capability."""
        if source_name not in self.morphisms:
            return []
        
        results = []
        for morphism in self.morphisms[source_name]:
            if morphism.target_capability.name == target_name:
                results.append(morphism)
        return results
    
    def find_best_morphism(self, source_name: str, target_name: str) -> Optional[CapabilityMorphism]:
        """Find the best morphism, measured evidence outranking hypotheses.

        A relaxation-derived or composed fidelity is a hypothesis. It may be
        returned when no measured morph exists, but it never outranks one.
        """
        morphisms = self.find_morphisms(source_name, target_name)
        if not morphisms:
            return None
        return max(morphisms, key=lambda m: (1 if m.proven else 0, m.fidelity))
    
    def execute_transfer(self, source_name: str, target_name: str, input_data: Any) -> CapabilityTransfer:
        """Execute a capability transfer."""
        import time
        start = time.perf_counter()
        
        morphism = self.find_best_morphism(source_name, target_name)
        if morphism is None:
            return CapabilityTransfer(
                morphism=CapabilityMorphism(
                    source_capability=self.capability_index.get(source_name, Capability(name=source_name, faculty='', description='', input_contract='', output_contract='', requires=(), provides=(), version='1.0.0')),
                    target_capability=self.capability_index.get(target_name, Capability(name=target_name, faculty='', description='', input_contract='', output_contract='', requires=(), provides=(), version='1.0.0')),
                    direction=TransferDirection.FORWARD,
                    transfer_function=lambda x: x,
                    fidelity=0.0,
                ),
                source_input=input_data,
                target_output=None,
                fidelity_achieved=0.0,
                success=False,
                execution_time_ms=(time.perf_counter() - start) * 1000,
                metadata={'error': 'No morphism found'},
            )
        
        try:
            output = morphism.transfer_function(input_data)
            elapsed = (time.perf_counter() - start) * 1000
            
            transfer = CapabilityTransfer(
                morphism=morphism,
                source_input=input_data,
                target_output=output,
                fidelity_achieved=morphism.fidelity,
                success=True,
                execution_time_ms=elapsed,
            )
            self.transfer_history.append(transfer)
            return transfer
        
        except Exception as e:
            elapsed = (time.perf_counter() - start) * 1000
            transfer = CapabilityTransfer(
                morphism=morphism,
                source_input=input_data,
                target_output=None,
                fidelity_achieved=0.0,
                success=False,
                execution_time_ms=elapsed,
                metadata={'error': str(e)},
            )
            self.transfer_history.append(transfer)
            return transfer
    
    def discover_morphisms(self, min_fidelity: float = 0.5) -> list[CapabilityMorphism]:
        """Auto-discover potential morphisms based on capability similarity."""
        # Simplified: in practice, this would use embeddings/semantic analysis
        discovered = []
        capabilities = list(self.capability_index.values())
        
        for i, cap_a in enumerate(capabilities):
            for cap_b in capabilities[i+1:]:
                # Simple heuristic: same input/output contract types suggest compatibility
                if cap_a.input_contract == cap_b.input_contract and cap_a.output_contract == cap_b.output_contract:
                    # Create bidirectional morphisms
                    for direction in [TransferDirection.FORWARD, TransferDirection.BACKWARD]:
                        fidelity = 0.7  # Base fidelity for auto-discovered
                        morphism = CapabilityMorphism(
                            source_capability=cap_a if direction == TransferDirection.FORWARD else cap_b,
                            target_capability=cap_b if direction == TransferDirection.FORWARD else cap_a,
                            direction=direction,
                            transfer_function=lambda x: x,  # Identity as placeholder
                            fidelity=fidelity,
                            metadata={'auto_discovered': True, 'heuristic': 'contract_match'},
                        )
                        discovered.append(morphism)
        
        # Register discovered morphisms
        for m in discovered:
            self.register_morphism(m)
        
        return discovered
    
    def get_transfer_stats(self) -> dict[str, Any]:
        """Get statistics about transfers."""
        if not self.transfer_history:
            return {'total': 0, 'success_rate': 0.0, 'avg_fidelity': 0.0, 'avg_time_ms': 0.0}
        
        successful = [t for t in self.transfer_history if t.success]
        return {
            'total': len(self.transfer_history),
            'successful': len(successful),
            'success_rate': len(successful) / len(self.transfer_history),
            'avg_fidelity': sum(t.fidelity_achieved for t in successful) / len(successful) if successful else 0.0,
            'avg_time_ms': sum(t.execution_time_ms for t in self.transfer_history) / len(self.transfer_history),
        }


# Global transfer engine instance
transfer_engine = TransferEngine()


# =============================================================================
# Cross-Faculty Transfer
# =============================================================================

@dataclass(frozen=True, slots=True)
class CrossFacultyTransfer:
    """A transfer between faculties via capability morphisms."""
    source_faculty: str
    target_faculty: str
    capability_morphism: CapabilityMorphism
    faculty_morphism: FacultyMorphism
    transfer_proof: ProofTerm  # Proof that transfer is valid
    metadata: dict[str, Any] = field(default_factory=dict)


class CrossFacultyTransferEngine:
    """Engine for cross-faculty capability transfer using categorical semantics.
    
    Uses the faculty category and capability morphisms to enable
    principled transfer between faculty domains.
    """
    
    def __init__(self):
        self.faculty_category = faculty_category
        self.transfer_engine = transfer_engine
        self.cross_transfers: dict[str, list[CrossFacultyTransfer]] = {}  # (source, target) -> transfers
    
    def register_faculty_morphism(self, faculty_morphism: FacultyMorphism) -> None:
        """Register a faculty morphism in the category."""
        self.faculty_category.register_faculty(faculty_morphism)
    
    def create_cross_transfer(
        self,
        source_faculty: str,
        target_faculty: str,
        capability_morphism: CapabilityMorphism,
        transfer_proof: ProofTerm,
    ) -> CrossFacultyTransfer:
        """Create a cross-faculty transfer."""
        # Find or create faculty morphism
        faculty_morph = self.faculty_category.get_faculty(f"{source_faculty}_to_{target_faculty}")
        if faculty_morph is None:
            # Create a default faculty morphism
            faculty_morph = FacultyMorphism(
                source=capability_morphism.source_capability,
                target=capability_morphism.target_capability,
                name=f"{source_faculty}_to_{target_faculty}",
                faculty=f"{source_faculty}->{target_faculty}",
                transformation=lambda s: s,
                capability=capability_morphism.source_capability.name,
            )
            self.register_faculty_morphism(faculty_morph)
        
        cross_transfer = CrossFacultyTransfer(
            source_faculty=source_faculty,
            target_faculty=target_faculty,
            capability_morphism=capability_morphism,
            faculty_morphism=faculty_morph,
            transfer_proof=transfer_proof,
        )
        
        key = f"{source_faculty}->{target_faculty}"
        if key not in self.cross_transfers:
            self.cross_transfers[key] = []
        self.cross_transfers[key].append(cross_transfer)
        
        return cross_transfer
    
    def find_cross_transfers(self, source: str, target: str) -> list[CrossFacultyTransfer]:
        """Find all cross-faculty transfers from source to target."""
        key = f"{source}->{target}"
        return self.cross_transfers.get(key, [])
    
    def execute_cross_transfer(self, source: str, target: str, input_data: Any) -> CapabilityTransfer:
        """Execute a cross-faculty transfer."""
        transfers = self.find_cross_transfers(source, target)
        if not transfers:
            # Fall back to capability-level transfer
            candidates = [
                m for edges in self.transfer_engine.morphisms.values() for m in edges
                if (source.casefold() == m.source_capability.faculty.casefold()
                    or source.casefold() in m.source_capability.name.casefold())
                and (target.casefold() == m.target_capability.faculty.casefold()
                    or target.casefold() in m.target_capability.name.casefold())
            ]
            if candidates:
                best = max(candidates, key=lambda m: m.fidelity)
                return self.transfer_engine.execute_transfer(
                    best.source_capability.name, best.target_capability.name, input_data)
            
            return CapabilityTransfer(
                morphism=CapabilityMorphism(
                    source_capability=Capability(name=source, faculty='', description='', input_contract='', output_contract='', requires=(), provides=(), version='1.0.0'),
                    target_capability=Capability(name=target, faculty='', description='', input_contract='', output_contract='', requires=(), provides=(), version='1.0.0'),
                    direction=TransferDirection.FORWARD,
                    transfer_function=lambda x: x,
                    fidelity=0.0,
                ),
                source_input=input_data,
                target_output=None,
                fidelity_achieved=0.0,
                success=False,
                execution_time_ms=0.0,
                metadata={'error': 'No cross-faculty transfer registered'},
            )
        
        # Use the highest-fidelity transfer
        best = max(transfers, key=lambda t: t.capability_morphism.fidelity)
        return self.transfer_engine.execute_transfer(
            best.capability_morphism.source_capability.name,
            best.capability_morphism.target_capability.name,
            input_data,
        )


# Global cross-faculty transfer engine
cross_transfer_engine = CrossFacultyTransferEngine()


# =============================================================================
# Transfer Learning Examples
# =============================================================================

@dataclass(frozen=True, slots=True)
class TransferLearningExample:
    """An example for transfer learning."""
    source_domain: str
    target_domain: str
    source_capability: str
    target_capability: str
    input_data: Any
    expected_output: Any
    metadata: dict[str, Any] = field(default_factory=dict)


class TransferLearner:
    """Meta-learner for capability transfer.
    
    Learns transfer functions from examples and optimizes fidelity.
    """
    
    def __init__(self):
        self.examples: list[TransferLearningExample] = []
        self.learned_transfers: dict[str, CapabilityMorphism] = {}
    
    def add_example(self, example: TransferLearningExample) -> None:
        """Add a training example."""
        self.examples.append(example)
    
    def learn_transfer(self, source_cap: str, target_cap: str) -> Optional[CapabilityMorphism]:
        """Learn a transfer function from examples."""
        relevant = [e for e in self.examples 
                   if e.source_capability == source_cap and e.target_capability == target_cap]
        
        if not relevant:
            return None
        
        # Simplified: create a transfer that maps based on learned examples
        # In practice, this would train a model
        def learned_transfer(x: Any) -> Any:
            # Find closest example and use its output pattern
            for ex in relevant:
                if ex.input_data == x:
                    return ex.expected_output
            # Default: identity
            return x
        
        morphism = CapabilityMorphism(
            source_capability=Capability(name=source_cap, faculty='', description='', input_contract='', output_contract='', requires=(), provides=(), version='1.0.0'),
            target_capability=Capability(name=target_cap, faculty='', description='', input_contract='', output_contract='', requires=(), provides=(), version='1.0.0'),
            direction=TransferDirection.FORWARD,
            transfer_function=learned_transfer,
            fidelity=0.8,
            metadata={'learned': True, 'examples': len(relevant)},
        )
        
        self.learned_transfers[f"{source_cap}->{target_cap}"] = morphism
        return morphism
    
    def get_all_learned(self) -> dict[str, CapabilityMorphism]:
        return self.learned_transfers.copy()


# Global transfer learner
transfer_learner = TransferLearner()


# =============================================================================
# Transfer Registry
# =============================================================================

class TransferRegistry:
    """Registry of all capability morphisms and transfers."""
    
    def __init__(self, engine=None):
        self.transfer_engine = transfer_engine if engine is None else engine
        self.morphisms: dict[str, CapabilityMorphism] = {}
        self.cross_transfers: dict[str, CrossFacultyTransfer] = {}
    
    def register(self, morphism: CapabilityMorphism) -> None:
        key = f"{morphism.source_capability.name}->{morphism.target_capability.name}"
        self.morphisms[key] = morphism
        self.transfer_engine.register_morphism(morphism)
    
    def get(self, source: str, target: str) -> Optional[CapabilityMorphism]:
        key = f"{source}->{target}"
        return self.morphisms.get(key)
    
    def all_morphisms(self) -> list[CapabilityMorphism]:
        return list(self.morphisms.values())


transfer_registry = TransferRegistry()


# =============================================================================
# Convenience Functions
# =============================================================================

def register_transfer_morphism(
    source_name: str,
    target_name: str,
    transfer_fn: Callable[[Any], Any],
    fidelity: float = 1.0,
    direction: TransferDirection = TransferDirection.FORWARD,
) -> CapabilityMorphism:
    """Register a capability morphism between named capabilities."""
    source_cap = capability_registry.capabilities.get(source_name)
    target_cap = capability_registry.capabilities.get(target_name)
    
    if not source_cap or not target_cap:
        raise ValueError(f"Capabilities not found: {source_name}, {target_name}")
    
    morphism = CapabilityMorphism(
        source_capability=source_cap,
        target_capability=target_cap,
        direction=direction,
        transfer_function=transfer_fn,
        fidelity=fidelity,
    )
    
    transfer_registry.register(morphism)
    return morphism


def discover_all_transfers(min_fidelity: float = 0.5) -> list[CapabilityMorphism]:
    """Discover all possible transfers."""
    return transfer_engine.discover_morphisms(min_fidelity=min_fidelity)


def execute_transfer(source_name: str, target_name: str, input_data: Any) -> CapabilityTransfer:
    """Execute a transfer between named capabilities."""
    return transfer_engine.execute_transfer(source_name, target_name, input_data)