"""
Deep Cross-Transfer Capabilities for Fabrica Ultima

Implements:
- Seed-within-seed recursive capability transfer
- Tree-within-tree hierarchical transfer grafting
- Meta-learning transfer (learning how to transfer)
- Fabrica Ultima cross-faculty capability synthesis
- Excelsior asymptotic transfer convergence
"""

from dataclasses import dataclass, field
from typing import Generic, TypeVar, Callable, Optional, Iterator
from collections import defaultdict, deque
import math

from Core.mathematics.recursive_architecture import (
    Seed, Node, Tree, FractalFaculty, FractalMonad, FractalExpansion,
    Excelsior, Y_combinator, Z_combinator, RecursivePattern
)
from Core.mathematics.transfer_learning import (
    CapabilityMorphism, CapabilityTransfer, TransferDirection,
    TransferEngine, Capability, CrossFacultyTransfer, CrossFacultyTransferEngine,
    TransferRegistry, faculty_category, transfer_engine
)
from Core.mathematics.type_theory import Type, ProofTerm, Context

T = TypeVar('T')
U = TypeVar('U')
V = TypeVar('V')


# =============================================================================
# Seed-Within-Seed: Recursive Capability Transfer
# =============================================================================

@dataclass(frozen=True, slots=True)
class TransferSeed(Generic[T]):
    """A seed that contains transfer capabilities within it - Seed Within Seed."""
    essence: T
    transfer_morphisms: tuple[CapabilityMorphism, ...] = field(default_factory=tuple)
    sub_seeds: tuple['TransferSeed[T]', ...] = field(default_factory=tuple)
    generation: int = 0
    fidelity_threshold: float = 0.0
    
    def germinate_transfer(self) -> 'TransferSeed[T]':
        """Create a new generation with evolved transfer morphisms.
        
        Fidelity evolves naturally without artificial ceiling or fixed growth rate.
        The system discovers its own convergence dynamics.
        """
        evolved_morphisms = tuple(
            CapabilityMorphism(
                source_capability=m.source_capability,
                target_capability=m.target_capability,
                direction=m.direction,
                transfer_function=m.transfer_function,
                fidelity=m.fidelity * (1.0 + m.fidelity * 0.1),
                metadata={**m.metadata, 'generation': self.generation + 1}
            )
            for m in self.transfer_morphisms
        )
        
        return TransferSeed(
            essence=self.essence,
            transfer_morphisms=evolved_morphisms,
            sub_seeds=(),
            generation=self.generation + 1,
            fidelity_threshold=self.fidelity_threshold,
        )
    
    def graft_transfer(self, other: 'TransferSeed[T]') -> 'TransferSeed[T]':
        """Graft another transfer seed into this one (Tree Within Tree)."""
        composed_morphisms = self._compose_morphism_sets(
            self.transfer_morphisms, other.transfer_morphisms
        )
        
        new_sub_seeds = self.sub_seeds + (other,) + other.sub_seeds
        
        return TransferSeed(
            essence=self.essence,
            transfer_morphisms=composed_morphisms,
            sub_seeds=new_sub_seeds,
            generation=max(self.generation, other.generation) + 1,
            fidelity_threshold=min(self.fidelity_threshold, other.fidelity_threshold),
        )
    
    def _compose_morphism_sets(
        self, 
        m1: tuple[CapabilityMorphism, ...], 
        m2: tuple[CapabilityMorphism, ...]
    ) -> tuple[CapabilityMorphism, ...]:
        """Compose two sets of morphisms where compatible."""
        composed = list(m1) + list(m2)
        
        for a in m1:
            for b in m2:
                if a.target_capability.name == b.source_capability.name:
                    try:
                        composed.append(b.compose(a))
                    except (ValueError, AttributeError):
                        pass
        
        return tuple(composed)
    
    def execute_recursive_transfer(
        self, 
        source_name: str, 
        target_name: str, 
        input_data: T
    ) -> Optional[T]:
        """Execute transfer recursively through the seed hierarchy."""
        for m in self.transfer_morphisms:
            if m.source_capability.name == source_name and m.target_capability.name == target_name:
                return m.transfer_function(input_data)
        
        for sub_seed in self.sub_seeds:
            result = sub_seed.execute_recursive_transfer(source_name, target_name, input_data)
            if result is not None:
                return result
        
        return None
    
    def total_morphisms(self) -> int:
        return len(self.transfer_morphisms) + sum(s.total_morphisms() for s in self.sub_seeds)
    
    def max_fidelity(self) -> float:
        max_fid = max((m.fidelity for m in self.transfer_morphisms), default=0.0)
        for sub in self.sub_seeds:
            max_fid = max(max_fid, sub.max_fidelity())
        return max_fid


# =============================================================================
# Tree-Within-Tree: Hierarchical Capability Grafting
# =============================================================================

@dataclass
class CapabilityTree(Generic[T]):
    """A tree where each node is a capability with transfer morphisms - Tree Within Tree."""
    root: Node[Capability]
    transfer_edges: dict[tuple[tuple[int, ...], tuple[int, ...]], CapabilityMorphism] = field(default_factory=dict)
    
    def add_capability(self, parent_path: tuple[int, ...], capability: Capability) -> Node[Capability]:
        parent = self.root
        for idx in parent_path:
            parent = parent.children[idx]
        
        new_node = Node(data=capability, children=[], parent=parent)
        parent.add_child(new_node)
        return new_node
    
    def add_transfer_edge(
        self, 
        source_path: tuple[int, ...], 
        target_path: tuple[int, ...],
        morphism: CapabilityMorphism
    ) -> None:
        self.transfer_edges[(source_path, target_path)] = morphism
    
    def find_transfer_path(
        self, 
        source_name: str, 
        target_name: str
    ) -> Optional[list[CapabilityMorphism]]:
        source_node = self._find_node_by_name(self.root, source_name)
        target_node = self._find_node_by_name(self.root, target_name)
        
        if not source_node or not target_node:
            return None
        
        source_path = self._get_path_to_node(source_node)
        target_path = self._get_path_to_node(target_node)
        
        queue = deque([(source_path, [])])
        visited = {source_path}
        
        while queue:
            current_path, morphisms = queue.popleft()
            
            if current_path == target_path:
                return morphisms
            
            for (src, tgt), morph in self.transfer_edges.items():
                if src == current_path and tgt not in visited:
                    visited.add(tgt)
                    queue.append((tgt, morphisms + [morph]))
        
        return None
    
    def _find_node_by_name(self, node: Node[Capability], name: str) -> Optional[Node[Capability]]:
        if node.data.name == name:
            return node
        for child in node.children:
            result = self._find_node_by_name(child, name)
            if result:
                return result
        return None
    
    def _get_path_to_node(self, target: Node[Capability]) -> tuple[int, ...]:
        path = []
        node = target
        while node.parent:
            path.append(node.parent.children.index(node))
            node = node.parent
        return tuple(reversed(path))
    
    def execute_tree_transfer(
        self, 
        source_name: str, 
        target_name: str, 
        input_data: T
    ) -> Optional[T]:
        path = self.find_transfer_path(source_name, target_name)
        if not path:
            return None
        
        result = input_data
        for morphism in path:
            result = morphism.transfer_function(result)
        return result


# =============================================================================
# Meta-Learning Transfer: Learning How to Transfer
# =============================================================================

@dataclass
class MetaTransferLearner(Generic[T]):
    """A learner that learns transfer morphisms from experience - Meta-Learning."""
    transfer_engine: TransferEngine
    experience_buffer: list[tuple[CapabilityMorphism, T, T, float]] = field(default_factory=list)
    
    def learn_from_experience(
        self, morphism: CapabilityMorphism, input_data: T, output_data: T,
        success_score: float
    ) -> None:
        """Retain each experience as it occurs, without artificial count gates."""
        self.experience_buffer.append((morphism, input_data, output_data, success_score))
    
    def _evolve_morphisms(self) -> list:
        """Project all observed scores by actual morphism instance.

        These scores are observations, not independent proof of a changed
        implementation. Never inflate fidelity or discard evidence here.
        """
        grouped = {}
        for morphism, inp, out, score in self.experience_buffer:
            entry = grouped.setdefault(id(morphism), [morphism, []])
            entry[1].append(score)
        return [
            {"morphism": morphism, "observations": len(scores),
             "observed_mean_score": sum(scores) / len(scores)}
            for morphism, scores in grouped.values()
        ]
    
    def discover_transfer_pattern(
        self, 
        source_caps: list[Capability], 
        target_caps: list[Capability],
        test_inputs: list[T]
    ) -> list[CapabilityMorphism]:
        discovered = []
        
        for source in source_caps:
            for target in target_caps:
                if source.name == target.name:
                    continue
                
                scores = []
                for inp in test_inputs:
                    try:
                        existing = self.transfer_engine.find_best_morphism(source.name, target.name)
                        if existing:
                            out = existing.transfer_function(inp)
                            score = 1.0 if out is not None else 0.0
                        else:
                            score = 0.0
                        scores.append(score)
                    except Exception:
                        scores.append(0.0)
                
                avg_score = sum(scores) / len(scores) if scores else 0.0
                
                if avg_score > 0.5:
                    new_morphism = CapabilityMorphism(
                        source_capability=source,
                        target_capability=target,
                        direction=TransferDirection.FORWARD,
                        transfer_function=lambda x, s=source, t=target: f"{t.name}({x})",
                        fidelity=avg_score,
                        metadata={'discovered': True, 'confidence': avg_score}
                    )
                    discovered.append(new_morphism)
        
        return discovered


# =============================================================================
# Fabrica Ultima Cross-Faculty Synthesis
# =============================================================================

@dataclass
class FabricaUltimaSynthesizer(Generic[T]):
    """Synthesizes capabilities across the entire Fabrica Ultima faculty system."""
    faculty_root: FractalFaculty[T]
    transfer_registry: TransferRegistry
    meta_learner: MetaTransferLearner[T]
    
    def synthesize_cross_faculty_capability(
        self, 
        capability_names: list[str],
        suffix: str = ""
    ) -> Optional[Capability]:
        capabilities = []
        for name in capability_names:
            fac = self._find_faculty_by_capability(name)
            if fac:
                cap = Capability(
                    name=name,
                    faculty=fac.name,
                    description=f"Synthesized from {fac.name}",
                    input_contract=fac.capability,
                    output_contract=fac.capability,
                    version="1.0",
                    requires=(),
                    provides=(name,)
                )
                capabilities.append(cap)
        
        if len(capabilities) < 2:
            return None
        
        base_name = "_".join(capability_names)
        synthesized_name = f"{base_name}_synthesis{suffix}"
        synthesized = Capability(
            name=synthesized_name,
            faculty="FabricaUltima",
            description=f"Cross-faculty synthesis of {', '.join(capability_names)}",
            input_contract="unified",
            output_contract="unified",
            version="1.0",
            requires=tuple(c.name for c in capabilities),
            provides=(synthesized_name,)
        )
        
        for cap in capabilities:
            morphism = CapabilityMorphism(
                source_capability=cap,
                target_capability=synthesized,
                direction=TransferDirection.FORWARD,
                transfer_function=lambda x, c=cap: f"{c.name}_contribution({x})",
                fidelity=0.5,
                metadata={'synthesis': True, 'sources': [c.name for c in capabilities], 'suffix': suffix}
            )
            self.transfer_registry.register(morphism)
        
        return synthesized
    
    def _find_faculty_by_capability(self, capability_name: str) -> Optional[FractalFaculty[T]]:
        # Search by capability attribute, not name
        def find_by_capability(fac: FractalFaculty[T]) -> Optional[FractalFaculty[T]]:
            if fac.capability == capability_name:
                return fac
            for sub in fac.sub_faculties:
                result = find_by_capability(sub)
                if result:
                    return result
            return None
        return find_by_capability(self.faculty_root)
    
    def execute_synthesis(
        self, 
        capability_names: list[str], 
        input_data: T
    ) -> Optional[T]:
        synthesized = self.synthesize_cross_faculty_capability(capability_names)
        if not synthesized:
            return None
        
        cross_engine = CrossFacultyTransferEngine()
        cross_engine.transfer_engine = self.meta_learner.transfer_engine
        
        for capability_name in capability_names:
            transfer = cross_engine.execute_cross_transfer(
                capability_name, 
                synthesized.name, 
                input_data
            )
            if transfer.success:
                return transfer.target_output
        
        return None


# =============================================================================
# Excelsior Asymptotic Transfer Convergence
# =============================================================================

@dataclass
class ExcelsiorTransferConvergence(Generic[T]):
    """The asymptotic limit of infinite recursive transfer - Excelsior."""
    excelsior: Excelsior[TransferSeed[T]]
    convergence_history: list[float] = field(default_factory=list)
    tolerance: float = 1e-2
    generation: int = 0
    seed_morphisms: list = field(default_factory=list)
    best_fidelity: float = 0.0
    
    def converge_transfer(
        self, 
        seed_generator: Callable[[], Iterator[TransferSeed[T]]]
    ) -> TransferSeed[T]:
        self.excelsior.state = 'approximating'
        
        sequence = seed_generator()
        prev_seed = None
        
        for current_seed in sequence:
            if prev_seed is not None:
                distance = self._seed_distance(prev_seed, current_seed)
                self.convergence_history.append(distance)
                
                if distance < self.tolerance:
                    self.excelsior.limit = current_seed
                    self.excelsior.state = 'converged'
                    return current_seed
            
            prev_seed = current_seed
        
        self.excelsior.state = 'diverged'
        # Return the last generated seed, not the default limit
        return prev_seed if prev_seed is not None else self.excelsior.limit
    
    def _seed_distance(self, a: TransferSeed[T], b: TransferSeed[T]) -> float:
        a_fids = sorted([m.fidelity for m in a.transfer_morphisms])
        b_fids = sorted([m.fidelity for m in b.transfer_morphisms])
        
        if len(a_fids) != len(b_fids):
            return 1.0
        
        return sum(abs(x - y) for x, y in zip(a_fids, b_fids)) / len(a_fids)
    
    def get_convergence_rate(self) -> float:
        if len(self.convergence_history) < 2:
            return 0.0
        
        ratios = [
            self.convergence_history[i+1] / self.convergence_history[i] 
            for i in range(len(self.convergence_history) - 1)
            if self.convergence_history[i] > 0
        ]
        
        if not ratios:
            return 0.0
        
        return sum(ratios) / len(ratios)


# =============================================================================
# Recursive Transfer Patterns
# =============================================================================

class RecursiveTransferPattern:
    """A recursive pattern for transfer morphisms."""
    
    def __init__(self, base_morphism: CapabilityMorphism, depth: int = 3):
        self.base_morphism = base_morphism
        self.depth = depth
        self.max_depth = depth
    
    def expand(self, seed: TransferSeed) -> TransferSeed:
        if seed.generation >= self.max_depth:
            return seed
        
        sub_seeds = []
        for i in range(self.depth):
            sub_morphism = CapabilityMorphism(
                source_capability=self.base_morphism.source_capability,
                target_capability=self.base_morphism.target_capability,
                direction=self.base_morphism.direction,
                transfer_function=lambda x, level=i: f"level_{level}({self.base_morphism.transfer_function(x)})",
                fidelity=self.base_morphism.fidelity * (0.9 ** i),
                metadata={**self.base_morphism.metadata, 'recursion_level': i}
            )
            
            sub_seed = TransferSeed(
                essence=seed.essence,
                transfer_morphisms=(sub_morphism,),
                sub_seeds=(),
                generation=seed.generation + 1,
            )
            sub_seeds.append(sub_seed)
        
        return TransferSeed(
            essence=seed.essence,
            transfer_morphisms=seed.transfer_morphisms,
            sub_seeds=tuple(sub_seeds),
            generation=seed.generation,
        )
    
    def contract(self, seed: TransferSeed) -> TransferSeed:
        return TransferSeed(
            essence=seed.essence,
            transfer_morphisms=(self.base_morphism,),
            sub_seeds=(),
            generation=seed.generation,
        )


# =============================================================================
# Y-Combinator for Recursive Transfer Discovery
# =============================================================================

def create_recursive_transfer_discovery(
    transfer_engine: TransferEngine,
    max_depth: Optional[int] = None
) -> Callable[[str, str], Optional[CapabilityMorphism]]:
    """Discover a composable path by finite graph exhaustion, without a default depth cap.

    Preserve the direct-morphism preference. Otherwise use the shortest compatible
    path in the observed graph, rather than claiming global fidelity optimality.
    An explicitly supplied max_depth is a requested maximum number of edges,
    not a system default. Full Capability equality guards composition across
    same-named but differently defined capabilities.
    """
    if max_depth is not None and (type(max_depth) is not int or max_depth < 0):
        raise ValueError("Explicit path scope must be a nonnegative integer or None")

    def discover(source: str, target: str) -> Optional[CapabilityMorphism]:
        if max_depth == 0:
            return None
        direct = transfer_engine.find_best_morphism(source, target)
        if direct is not None:
            return direct

        # Snapshot actual registered edges for this activity. Each compatible
        # endpoint is explored once; a cycle cannot inflate the frontier.
        adjacency = {name: tuple(edges) for name, edges in transfer_engine.morphisms.items()}
        pending = deque()
        seen = []
        for edge in adjacency.get(source, ()):
            endpoint = edge.target_capability
            if endpoint not in seen:
                seen.append(endpoint)
                pending.append((edge,))

        while pending:
            path = pending.popleft()
            endpoint = path[-1].target_capability
            if endpoint.name == target:
                result = path[0]
                for edge in path[1:]:
                    result = result.compose(edge)
                return result
            if max_depth is not None and len(path) >= max_depth:
                continue
            for edge in adjacency.get(endpoint.name, ()):
                if endpoint != edge.source_capability:
                    continue
                successor = edge.target_capability
                if successor in seen:
                    continue
                seen.append(successor)
                pending.append(path + (edge,))
        return None

    return discover


# =============================================================================
# Transfer Seed Factory for Fabrica Ultima
# =============================================================================

def create_fabrica_transfer_seed(
    capabilities: list[Capability],
    initial_fidelity: float = 0.5
) -> TransferSeed:
    """Create the foundational transfer seed for Fabrica Ultima."""
    
    morphisms = []
    for i, cap_a in enumerate(capabilities):
        for cap_b in capabilities[i+1:]:
            for direction in [TransferDirection.FORWARD, TransferDirection.BACKWARD]:
                morph = CapabilityMorphism(
                    source_capability=cap_a if direction == TransferDirection.FORWARD else cap_b,
                    target_capability=cap_b if direction == TransferDirection.FORWARD else cap_a,
                    direction=direction,
                    transfer_function=lambda x, src=cap_a.name, tgt=cap_b.name: f"{tgt}({src}({x}))",
                    fidelity=initial_fidelity,
                    metadata={'fabrica_ultima': True, 'pair': (cap_a.name, cap_b.name)}
                )
                morphisms.append(morph)
    
    return TransferSeed(
        essence="FabricaUltima",
        transfer_morphisms=tuple(morphisms),
        sub_seeds=(),
        generation=0,
        fidelity_threshold=initial_fidelity,
    )


def create_excelsior_transfer_system(
    initial_capabilities: list[Capability]
) -> tuple[TransferSeed, ExcelsiorTransferConvergence]:
    """Create the complete Excelsior transfer system from initial capabilities."""
    
    seed = create_fabrica_transfer_seed(initial_capabilities)
    
    def seed_generator() -> Iterator[TransferSeed]:
        current = seed
        while True:
            yield current
            current = current.germinate_transfer()
    
    excelsior = Excelsior(limit=seed, convergence_proof=None)
    convergence = ExcelsiorTransferConvergence(
        excelsior=excelsior,
        tolerance=1e-3
    )
    
    return seed, convergence


# =============================================================================
# Cross-Faculty Meta-Transfer Engine
# =============================================================================

@dataclass
class CrossFacultyMetaTransferEngine(Generic[T]):
    """The ultimate cross-faculty transfer engine."""
    faculty_root: FractalFaculty[T]
    transfer_registry: TransferRegistry
    meta_learner: MetaTransferLearner[T]
    synthesizer: FabricaUltimaSynthesizer[T]
    excelsior_convergence: ExcelsiorTransferConvergence[T]
    
    def execute_meta_transfer(
        self, 
        source_faculty: str, 
        target_faculty: str, 
        input_data: T,
        depth: Optional[int] = None, *, _visited=None
    ) -> Optional[T]:
        if _visited is None:
            _visited = set()
        pair = (source_faculty, target_faculty, depth)
        if pair in _visited:
            return None
        _visited.add(pair)
        cross_engine = CrossFacultyTransferEngine()
        cross_engine.transfer_engine = self.meta_learner.transfer_engine
        
        # Level 1: Direct cross-faculty transfer
        direct_result = cross_engine.execute_cross_transfer(source_faculty, target_faculty, input_data)
        if direct_result.success:
            self.meta_learner.learn_from_experience(
                direct_result.morphism, input_data, direct_result.target_output, 1.0
            )
            return direct_result.target_output
        
        # Level 2: Synthesized capability transfer
        synthesized = self.synthesizer.synthesize_cross_faculty_capability(
            [source_faculty, target_faculty]
        )
        if synthesized:
            synth_result = cross_engine.execute_cross_transfer(source_faculty, synthesized.name, input_data)
            if synth_result.success:
                return synth_result.target_output
        
        # Level 3: Recursive fractal faculty transfer
        source_fac = self.faculty_root.find_faculty(source_faculty)
        target_fac = self.faculty_root.find_faculty(target_faculty)
        
        if source_fac and target_fac and (depth is None or depth > 0):
            for sub_source in source_fac.sub_faculties:
                for sub_target in target_fac.sub_faculties:
                    result = self.execute_meta_transfer(
                        sub_source.name, sub_target.name, input_data,
                        None if depth is None else depth - 1, _visited=_visited
                    )
                    if result is not None:
                        return result
        
        # Level 4: Excelsior asymptotic transfer
        if self.excelsior_convergence.excelsior.state == 'converged':
            limit_seed = self.excelsior_convergence.excelsior.limit
            result = limit_seed.execute_recursive_transfer(source_faculty, target_faculty, input_data)
            if result is not None:
                return result
        
        return None
    
    def awaken_excelsior(self) -> None:
        self.excelsior_convergence.excelsior.state = 'awakened'
        print("Excelsior transfer system awakened.")
    
    def converge_to_excelsior(
        self, 
        seed_generator: Callable[[], Iterator[TransferSeed[T]]]
    ) -> TransferSeed[T]:
        return self.excelsior_convergence.converge_transfer(seed_generator)


# =============================================================================
# Demonstration: Seed Within Seed, Tree Within Tree
# =============================================================================

def demonstrate_deep_cross_transfer():
    """Demonstrate the complete deep cross-transfer system."""
    print("=" * 70)
    print("DEEP CROSS-TRANSFER: SEED WITHIN SEED, TREE WITHIN TREE")
    print("=" * 70)
    
    math_cap = Capability(
        name='mathematics', faculty='math', description='',
        input_contract='problem', output_contract='proof',
        version='1.0', requires=(), provides=()
    )
    physics_cap = Capability(
        name='physics', faculty='physics', description='',
        input_contract='phenomenon', output_contract='model',
        version='1.0', requires=(), provides=()
    )
    logic_cap = Capability(
        name='logic', faculty='logic', description='',
        input_contract='premise', output_contract='conclusion',
        version='1.0', requires=(), provides=()
    )
    
    print("\n1. Creating Fabrica Ultima Transfer Seed...")
    fabrica_seed = create_fabrica_transfer_seed([math_cap, physics_cap, logic_cap])
    print(f"   Seed essence: {fabrica_seed.essence}")
    print(f"   Morphisms: {len(fabrica_seed.transfer_morphisms)}")
    print(f"   Generation: {fabrica_seed.generation}")
    
    print("\n2. Germinating Seed (Seed Within Seed)...")
    gen1 = fabrica_seed.germinate_transfer()
    gen2 = gen1.germinate_transfer()
    print(f"   Gen 1 morphisms: {len(gen1.transfer_morphisms)}, fidelity: {gen1.max_fidelity():.3f}")
    print(f"   Gen 2 morphisms: {len(gen2.transfer_morphisms)}, fidelity: {gen2.max_fidelity():.3f}")
    
    print("\n3. Grafting Seeds (Tree Within Tree)...")
    grafted = fabrica_seed.graft_transfer(gen2)
    print(f"   Grafted total morphisms: {grafted.total_morphisms()}")
    print(f"   Grafted sub-seeds: {len(grafted.sub_seeds)}")
    print(f"   Grafted generation: {grafted.generation}")
    
    print("\n4. Building Capability Tree (Tree Within Tree)...")
    root_node = Node(data=math_cap, children=[], parent=None)
    cap_tree = CapabilityTree(root=root_node)
    
    physics_node = cap_tree.add_capability((), physics_cap)
    logic_node = cap_tree.add_capability((), logic_cap)
    
    math_to_physics = CapabilityMorphism(
        source_capability=math_cap, target_capability=physics_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"physics_model({x})",
        fidelity=0.5
    )
    cap_tree.add_transfer_edge((), (0,), math_to_physics)
    
    physics_to_logic = CapabilityMorphism(
        source_capability=physics_cap, target_capability=logic_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"logic_proof({x})",
        fidelity=0.5
    )
    cap_tree.add_transfer_edge((0,), (1,), physics_to_logic)
    
    result = cap_tree.execute_tree_transfer('mathematics', 'logic', 'theorem')
    print(f"   Tree transfer result: {result}")
    
    print("\n5. Initializing Excelsior Asymptotic Transfer...")
    seed, convergence = create_excelsior_transfer_system([math_cap, physics_cap, logic_cap])
    print(f"   Excelsior state: {convergence.excelsior.state}")
    
    def simple_generator():
        current = seed
        for _ in range(10):
            yield current
            current = current.germinate_transfer()
    
    limit_seed = convergence.converge_transfer(simple_generator)
    print(f"   Converged state: {convergence.excelsior.state}")
    print(f"   Convergence rate: {convergence.get_convergence_rate():.6f}")
    print(f"   Limit seed generation: {limit_seed.generation}")
    
    print("\n" + "=" * 70)
    print("DEEP CROSS-TRANSFER DEMONSTRATION COMPLETE")
    print("Seed within a seed, tree within a tree.")
    print("Cross-transfer of capabilities, meta-learning across faculties.")
    print("Fabrica Ultima, Excelsior.")
    print("=" * 70)


if __name__ == '__main__':
    demonstrate_deep_cross_transfer()