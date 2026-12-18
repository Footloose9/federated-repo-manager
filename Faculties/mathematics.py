"""Mathematical Faculty — Deep Cross-Transfer Capabilities.

Exposes the Fabrica Ultima mathematical framework as a faculty capability:
- Seed Within Seed (recursive transfer germination)
- Tree Within Tree (capability grafting and subtree transfer)
- Cross-Faculty Capability Transfer (morphisms, synthesis)
- Meta-Learning Transfer (gradient-free optimization)
- Excelsior Asymptotic Convergence (limit iteration for fidelity ≥ 0.99)
- Recursive Transfer Discovery (cycle-aware graph path finding)

No new authority — only provides mathematical capabilities to other faculties.
"""

from dataclasses import dataclass
from typing import Any, Optional, Callable
from Core.events import EventBus, EventKind, Event
from Core.mathematics.deep_cross_transfer import (
    TransferSeed,
    CapabilityTree,
    MetaTransferLearner,
    FabricaUltimaSynthesizer,
    ExcelsiorTransferConvergence,
    RecursiveTransferPattern,
    Capability,
    CapabilityMorphism,
    TransferDirection,
    TransferEngine,
    CrossFacultyTransferEngine,
    create_fabrica_transfer_seed,
    create_excelsior_transfer_system,
    create_recursive_transfer_discovery,
)
from Core.mathematics.transfer_learning import TransferEngine as BaseTransferEngine


@dataclass(frozen=True, slots=True)
class MathematicalResult:
    """Result of a mathematical operation."""
    operation: str
    success: bool
    result: Any
    metadata: dict


class MathematicalFaculty:
    """Faculty exposing deep cross-transfer mathematical capabilities."""

    @property
    def capability_registry(self):
        """Return the transfer engine as the capability registry."""
        return self._transfer_engine

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus
        self._transfer_engine = BaseTransferEngine()
        self._cross_faculty_engine = CrossFacultyTransferEngine()
        self._cross_faculty_engine.transfer_engine = self._transfer_engine
        self._meta_learner = MetaTransferLearner(transfer_engine=self._transfer_engine)
        self._discovery = create_recursive_transfer_discovery(self._transfer_engine)
        
        # Cross-faculty engine uses global transfer_engine and faculty_category
        # Faculties are registered via faculty morphisms when transfers are created

    # =========================================================================
    # Seed Within Seed Operations
    # =========================================================================


    def exact_integer_combination(self, terms):
        """Deterministic integer linear combination, not a model estimate.

        Coefficients and values must be exact integers, including their types.
        The caller remains responsible for compatible dimensions and scope.
        """
        if type(terms) is not list or not terms:
            raise ValueError("Nonempty integer terms required")
        if not all(type(x) is dict and set(x)=={"coefficient","value"} and
                   type(x["coefficient"]) is int and type(x["value"]) is int
                   for x in terms):
            raise ValueError("Exact integer coefficients and values required")
        return MathematicalResult("exact_integer_combination",True,
            sum(x["coefficient"]*x["value"] for x in terms),
            {"term_count":len(terms),"arithmetic":"Python exact integers",
             "scope":"Arithmetic derivation only, not premise or unit validation"})

    def create_transfer_seed(self, capabilities: list[Capability]) -> TransferSeed:
        """Create a Fabrica Ultima transfer seed from capabilities."""
        seed = create_fabrica_transfer_seed(capabilities)
        self._bus.publish(Event(
            EventKind.RETAINED, "mathematical_seed_created",
            {"essence": seed.essence, "morphisms": seed.total_morphisms(), "generation": seed.generation},
            "mathematics"
        ))
        return seed

    def germinate_seed(self, seed: TransferSeed) -> TransferSeed:
        """Germinate a seed to the next generation (Seed Within Seed)."""
        germinated = seed.germinate_transfer()
        self._bus.publish(Event(
            EventKind.RETAINED, "mathematical_seed_germinated",
            {"generation": germinated.generation, "max_fidelity": germinated.max_fidelity()},
            "mathematics"
        ))
        return germinated

    def graft_seeds(self, base: TransferSeed, graft: TransferSeed) -> TransferSeed:
        """Graft one seed into another (Tree Within Tree)."""
        grafted = base.graft_transfer(graft)
        self._bus.publish(Event(
            EventKind.RETAINED, "mathematical_seeds_grafted",
            {"total_morphisms": grafted.total_morphisms(), "sub_seeds": len(grafted.sub_seeds)},
            "mathematics"
        ))
        return grafted

    # =========================================================================
    # Tree Within Tree Operations
    # =========================================================================

    def create_capability_tree(self, root_capability: Capability) -> CapabilityTree:
        """Create a capability tree with a root capability."""
        from Core.mathematics.recursive_architecture import Node
        root = Node(data=root_capability, children=[], parent=None)
        return CapabilityTree(root=root)

    def add_capability_to_tree(self, tree: CapabilityTree, path: tuple, capability: Capability):
        """Add a capability at a path in the tree."""
        return tree.add_capability(path, capability)

    def add_transfer_edge(self, tree: CapabilityTree, source_path: tuple, target_path: tuple, morphism: CapabilityMorphism):
        """Add a transfer edge between nodes in the tree."""
        tree.add_transfer_edge(source_path, target_path, morphism)

    def execute_tree_transfer(self, tree: CapabilityTree, source: str, target: str, input_data: Any) -> Any:
        """Execute a transfer through the capability tree."""
        return tree.execute_tree_transfer(source, target, input_data)

    # =========================================================================
    # Cross-Faculty Transfer
    # =========================================================================

    def register_capability(self, capability: Capability) -> None:
        """Register a capability in the transfer engine."""
        self._transfer_engine.register_capability(capability)

    def register_cross_faculty_transfer(self, source_faculty: str, target_faculty: str,
                                         morphism: CapabilityMorphism) -> None:
        """Register a cross-faculty transfer morphism."""
        # Register directly in the transfer engine
        self._transfer_engine.register_morphism(morphism)
        # Also register the capabilities
        self._transfer_engine.register_capability(morphism.source_capability)
        self._transfer_engine.register_capability(morphism.target_capability)

    def transfer(self, source_faculty: str, target_faculty: str,
                 input_data: Any, strategy: str = "weighted") -> Any:
        """Execute cross-faculty transfer."""
        result = self._cross_faculty_engine.execute_cross_transfer(source_faculty, target_faculty, input_data)
        return result.output if hasattr(result, 'output') else result

    def synthesize(self, faculty_ids: list[str], strategy: str = "weighted") -> Any:
        """Synthesize capabilities from multiple faculties."""
        # Chain transfers through faculties
        result = None
        for i in range(len(faculty_ids) - 1):
            if result is None:
                result = f"initial:{faculty_ids[i]}"
            result = self.transfer(faculty_ids[i], faculty_ids[i+1], result)
        return result

    # =========================================================================
    # Meta-Learning Transfer
    # =========================================================================

    def learn_from_transfer(self, morphism: CapabilityMorphism, input_data: Any, 
                            output: Any, fidelity: float) -> None:
        """Record a transfer experience for meta-learning."""
        self._meta_learner.learn_from_experience(morphism, input_data, output, fidelity)

    def optimize_transfer(self, source: str, target: str, 
                          training_data: list[tuple[Any, Any]]) -> Optional[CapabilityMorphism]:
        """Optimize a transfer morphism using meta-learning."""
        return self._meta_learner.optimize(source, target, training_data)

    # =========================================================================
    # Excelsior Asymptotic Convergence
    # =========================================================================

    def create_excelsior_system(self, capabilities: list[Capability]) -> tuple[TransferSeed, ExcelsiorTransferConvergence]:
        """Create an Excelsior asymptotic convergence system."""
        return create_excelsior_transfer_system(capabilities)

    def converge_transfer(self, convergence: ExcelsiorTransferConvergence, 
                          seed_generator: Callable) -> TransferSeed:
        """Run Excelsior convergence on a seed generator."""
        return convergence.converge_transfer(seed_generator)

    # =========================================================================
    # Recursive Transfer Discovery (Y-Combinator)
    # =========================================================================

    def discover_transfer_path(self, source: str, target: str) -> Optional[CapabilityMorphism]:
        """Discover a transfer path in the registered capability graph."""
        return self._discovery(source, target)

    def create_recursive_pattern(self, base_morphism: CapabilityMorphism, depth: int) -> RecursiveTransferPattern:
        """Create a recursive transfer pattern."""
        return RecursiveTransferPattern(base_morphism, depth)

    # =========================================================================
    # Fabrica Ultima Synthesizer
    # =========================================================================

    def create_synthesizer(self) -> FabricaUltimaSynthesizer:
        """Create a Fabrica Ultima synthesizer for multi-faculty orchestration."""
        return FabricaUltimaSynthesizer(
            transfer_engine=self._transfer_engine,
            cross_faculty_engine=self._cross_faculty_engine,
            meta_learner=self._meta_learner
        )


def create_mathematics(event_bus: EventBus) -> MathematicalFaculty:
    """Factory for creating a MathematicalFaculty instance."""
    return MathematicalFaculty(event_bus)


__all__ = [
    "MathematicalFaculty",
    "MathematicalResult",
    "create_mathematics",
]