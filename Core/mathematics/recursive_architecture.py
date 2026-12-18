"""Recursive architecture: seed within a seed, tree within a tree.

Implements the fractal recursive structure where each component contains
a complete instance of the whole system, enabling infinite self-similarity
and compositional depth.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar, Callable, Optional
from enum import Enum
from collections.abc import Sequence, Iterator
import itertools

from Core.mathematics.category_theory import (
    Category, Functor, Morphism, Monad,
    FacultyCategory, faculty_category,
    SemanticState, FacultyMorphism,
)
from Core.mathematics.type_theory import (
    Type, Term, ProofTerm, InductiveType, HigherInductiveType,
    BaseType, FunctionType, SigmaType, PiType,
)


T = TypeVar('T')
U = TypeVar('U')


# =============================================================================
# Recursive Structure Types
# =============================================================================

class RecursionKind(Enum):
    """Kinds of recursion in the architecture."""
    STRUCTURAL = "structural"      # Structural recursion on data
    GENERATIVE = "generative"      # Generative recursion (may not terminate)
    CORECURSIVE = "corecursive"    # Corecursion on codata
    MUTUAL = "mutual"              # Mutual recursion between types
    NESTED = "nested"              # Nested recursion (tree within tree)


@dataclass(frozen=True, slots=True)
class RecursiveType(Generic[T]):
    """A recursive type definition: μX.F(X) or νX.F(X)."""
    name: str
    body: Type  # F(X) where X is the recursive variable
    kind: RecursionKind
    is_inductive: bool = True  # True = μ (inductive/least fixed point), False = ν (coinductive/greatest fixed point)
    
    def __str__(self) -> str:
        fix = "μ" if self.is_inductive else "ν"
        return f"{fix}{self.name}. {self.body}"
    
    def unfold(self) -> Type:
        """Unfold one level of recursion."""
        # Substitute self for the recursive variable
        # Simplified: return body with name reference
        return self.body
    
    def fold(self, value: Any) -> 'RecursiveValue[T]':
        """Fold a value into the recursive type."""
        return RecursiveValue(type=self, value=value, depth=0)


@dataclass(frozen=True, slots=True)
class RecursiveValue(Generic[T]):
    """A value of a recursive type."""
    type: RecursiveType[T]
    value: T
    depth: int  # Current unfolding depth
    
    def unfold(self) -> 'RecursiveValue[T]':
        """Unfold one level."""
        return RecursiveValue(type=self.type, value=self.value, depth=self.depth + 1)
    
    def map(self, f: Callable[[T], U]) -> 'RecursiveValue[U]':
        """Map a function over the recursive value."""
        return RecursiveValue(type=self.type, value=f(self.value), depth=self.depth)


# =============================================================================
# Seed Within Seed: The Fractal Architecture
# =============================================================================

@dataclass(frozen=True, slots=True)
class Seed(Generic[T]):
    """A seed: a complete system that contains itself recursively."""
    essence: T  # The core value
    children: tuple['Seed[T]', ...] = field(default_factory=tuple)  # Sub-seeds
    metadata: dict[str, Any] = field(default_factory=dict)
    generation: int = 0
    
    @property
    def is_leaf(self) -> bool:
        return len(self.children) == 0
    
    def size(self) -> int:
        return 1 + sum(c.size() for c in self.children)
    
    def depth(self) -> int:
        if self.is_leaf:
            return 0
        return 1 + max(c.depth() for c in self.children)
    
    def map(self, f: Callable[[T], U]) -> 'Seed[U]':
        """Map a function over the seed and all children."""
        return Seed(
            essence=f(self.essence),
            children=tuple(c.map(f) for c in self.children),
            metadata=dict(self.metadata),
            generation=self.generation,
        )
    
    def fold(self, f: Callable[[T, list[Any]], Any], acc: Any = None) -> Any:
        """Fold over the seed structure."""
        child_results = [c.fold(f) for c in self.children]
        return f(self.essence, child_results)
    
    def traverse(self) -> Iterator['Seed[T]']:
        """Traverse all seeds in pre-order."""
        yield self
        for child in self.children:
            yield from child.traverse()
    
    def find(self, predicate: Callable[[T], bool]) -> Optional['Seed[T]']:
        """Find first seed matching predicate."""
        if predicate(self.essence):
            return self
        for child in self.children:
            result = child.find(predicate)
            if result:
                return result
        return None
    
    def graft(self, parent_path: tuple[int, ...], new_seed: 'Seed[T]') -> 'Seed[T]':
        """Graft a new seed at a specific path."""
        if not parent_path:
            # Replace root
            return new_seed
        
        idx, *rest = parent_path
        if idx >= len(self.children):
            raise IndexError("Graft path out of bounds")
        
        new_children = list(self.children)
        if rest:
            new_children[idx] = self.children[idx].graft(tuple(rest), new_seed)
        else:
            new_children[idx] = new_seed
        
        return Seed(
            essence=self.essence,
            children=tuple(new_children),
            metadata=dict(self.metadata),
            generation=self.generation,
        )
    
    def prune(self, predicate: Callable[[T], bool]) -> 'Seed[T]':
        """Prune seeds matching predicate."""
        new_children = tuple(c.prune(predicate) for c in self.children if not predicate(c.essence))
        if predicate(self.essence):
            # If root matches, promote first child or return empty
            if new_children:
                promoted = new_children[0]
                return Seed(
                    essence=promoted.essence,
                    children=promoted.children + new_children[1:],
                    metadata=dict(self.metadata),
                    generation=self.generation + 1,
                )
            else:
                # Return a minimal seed
                return Seed(essence=None, children=(), metadata={}, generation=self.generation + 1)
        
        return Seed(
            essence=self.essence,
            children=new_children,
            metadata=dict(self.metadata),
            generation=self.generation,
        )
    
    def germinate(self) -> 'Seed[T]':
        """Create a new generation of this seed."""
        return Seed(
            essence=self.essence,
            children=(),
            metadata=dict(self.metadata),
            generation=self.generation + 1,
        )


# =============================================================================
# Tree Within Tree: Hierarchical Composition
# =============================================================================

@dataclass
class Node(Generic[T]):
    """A node in a tree structure."""
    data: T
    children: list['Node[T]'] = field(default_factory=list)
    parent: Optional['Node[T]'] = field(default=None, repr=False)
    
    @property
    def is_leaf(self) -> bool:
        return len(self.children) == 0
    
    def add_child(self, child: 'Node[T]') -> None:
        child.parent = self
        self.children.append(child)
    
    def map(self, f: Callable[[T], U]) -> 'Node[U]':
        new_node = Node(data=f(self.data), children=[], parent=None)
        for child in self.children:
            new_node.add_child(child.map(f))
        return new_node
    
    def flatten(self) -> list[T]:
        result = [self.data]
        for child in self.children:
            result.extend(child.flatten())
        return result
    
    def graft(self, path: tuple[int, ...], new_node: 'Node[T]') -> 'Node[T]':
        if not path:
            new_node.parent = self.parent
            return new_node
        idx, *rest = path
        new_children = list(self.children)
        if rest:
            new_children[idx] = self.children[idx].graft(tuple(rest), new_node)
        else:
            new_children[idx] = new_node
            new_node.parent = self
        new_node_obj = Node(data=self.data, children=new_children, parent=self.parent)
        return new_node_obj


@dataclass
class Tree(Generic[T]):
    """A tree with a root node."""
    root: Node[T]
    
    def map(self, f: Callable[[T], U]) -> 'Tree[U]':
        return Tree(root=self.root.map(f))
    
    def flatten(self) -> list[T]:
        return self.root.flatten()
    
    def find_path(self, predicate: Callable[[T], bool]) -> Optional[tuple[int, ...]]:
        """Find path to first node matching predicate."""
        def search(node: Node[T], path: tuple[int, ...]) -> Optional[tuple[int, ...]]:
            if predicate(node.data):
                return path
            for i, child in enumerate(node.children):
                result = search(child, path + (i,))
                if result:
                    return result
            return None
        return search(self.root, ())
    
    def subtree_at(self, path: tuple[int, ...]) -> 'Tree[T]':
        """Extract subtree at path."""
        node = self.root
        for idx in path:
            node = node.children[idx]
        return Tree(root=node)
    
    def replace_subtree(self, path: tuple[int, ...], new_tree: 'Tree[T]') -> 'Tree[T]':
        """Replace subtree at path."""
        new_root = self.root.graft(path, new_tree.root)
        return Tree(root=new_root)


# =============================================================================
# Fractal Faculty System
# =============================================================================

@dataclass
class FractalFaculty(Generic[T]):
    """A faculty that contains a complete faculty system within it."""
    name: str
    capability: str
    core: T  # Core functionality
    sub_faculties: list['FractalFaculty[T]'] = field(default_factory=list)
    transfer_morphisms: list[Any] = field(default_factory=list)  # CapabilityMorphism
    generation: int = 0
    
    @property
    def is_atomic(self) -> bool:
        return len(self.sub_faculties) == 0
    
    def total_faculties(self) -> int:
        return 1 + sum(f.total_faculties() for f in self.sub_faculties)
    
    def max_depth(self) -> int:
        if self.is_atomic:
            return 0
        return 1 + max(f.max_depth() for f in self.sub_faculties)
    
    def find_faculty(self, name: str) -> Optional['FractalFaculty[T]']:
        if self.name == name:
            return self
        for sub in self.sub_faculties:
            result = sub.find_faculty(name)
            if result:
                return result
        return None
    
    def execute(self, input_data: T) -> T:
        """Execute this faculty and all sub-faculties recursively."""
        # Apply core transformation
        result = self._apply_core(input_data)
        
        # Apply sub-faculties in sequence
        for sub in self.sub_faculties:
            result = sub.execute(result)
        
        return result
    
    def _apply_core(self, data: T) -> T:
        """Apply core transformation."""
        # Default: identity
        return data
    
    def with_sub_faculty(self, sub: 'FractalFaculty[T]') -> 'FractalFaculty[T]':
        """Add a sub-faculty."""
        new_faculty = FractalFaculty(
            name=self.name,
            capability=self.capability,
            core=self.core,
            sub_faculties=self.sub_faculties + [sub],
            transfer_morphisms=self.transfer_morphisms,
            generation=self.generation,
        )
        sub.parent = new_faculty  # type: ignore
        return new_faculty
    
    def spawn_generation(self) -> 'FractalFaculty[T]':
        """Spawn a new generation with incremented generation counter."""
        return FractalFaculty(
            name=self.name,
            capability=self.capability,
            core=self.core,
            sub_faculties=[f.spawn_generation() for f in self.sub_faculties],
            transfer_morphisms=self.transfer_morphisms,
            generation=self.generation + 1,
        )


# =============================================================================
# Recursive Monad for Fractal Computation
# =============================================================================

@dataclass(frozen=True, slots=True)
class FractalMonad(Monad[T]):
    """Monad for fractal recursive computation."""
    value: T
    context: dict[str, Any] = field(default_factory=dict)
    recursion_depth: int = 0
    max_depth: Optional[int] = None
    
    def unit(self, a: T) -> 'FractalMonad[T]':
        return FractalMonad(value=a, context={}, recursion_depth=0, max_depth=self.max_depth)
    
    def bind(self, f: Callable[[T], 'Monad[U]']) -> 'Monad[U]':
        if self.max_depth is not None and self.recursion_depth >= self.max_depth:
            raise RecursionError(f"Max recursion depth {self.max_depth} exceeded")
        
        next_monad = f(self.value)
        merged_context = {**self.context, **next_monad.context}
        return FractalMonad(
            value=next_monad.value,
            context=merged_context,
            recursion_depth=self.recursion_depth + 1,
            max_depth=self.max_depth,
        )
    
    def recurse(self, f: Callable[[T], 'FractalMonad[T]'], base_case: Callable[[T], bool], *,
                continue_activity: Optional[Callable[['FractalMonad[T]'], bool]] = None) -> 'FractalMonad[T]':
        """Apply the recurrence until its declared base case, not a fixed stack depth.

        A caller may supply a live continuation predicate based on real resources
        or cancellation. Suspension carries the actual current state and is not
        reported as mathematical completion. An arbitrary recurrence cannot be
        presumed terminating merely because its state changes.
        """
        current = self
        while not base_case(current.value):
            if continue_activity is not None and not continue_activity(current):
                raise InterruptedError("Fractal recurrence suspended by activity condition", current)
            current = current.bind(f)
        return current
    
    def corecursive(self, f: Callable[[T], tuple[T, 'FractalMonad[U]']]) -> 'FractalMonad[U]':
        """Corecursive unfold."""
        value, next_monad = f(self.value)
        return next_monad


# =============================================================================
# Self-Similarity and Scaling
# =============================================================================

@dataclass(frozen=True, slots=True)
class ScaleFactor:
    """A scaling factor for self-similar structures."""
    factor: float
    dimension: float  # Fractal dimension
    
    def apply(self, size: int) -> int:
        return int(size * self.factor)


@dataclass(frozen=True, slots=True)
class SelfSimilarity(Generic[T]):
    """A self-similarity relation between structures at different scales."""
    pattern: T
    scaled_pattern: T
    scale: ScaleFactor
    isomorphism: Callable[[T], T]  # Map between scales
    
    def verify(self) -> bool:
        """Verify the self-similarity holds."""
        mapped = self.isomorphism(self.pattern)
        return mapped == self.scaled_pattern


# =============================================================================
# The Grand Recursive System: Fabrica Ultima as a Seed
# =============================================================================

@dataclass(frozen=True, slots=True)
class FabricaUltimaSeed(Seed['FabricaUltimaSeed']):
    """The ultimate seed: Fabrica Ultima contains itself."""
    # Core components
    faculty_system: Any = None
    event_log: Any = None
    content_store: Any = None
    semantic_engine: Any = None
    mathematics: Any = None
    
    # Meta-components (the seed within the seed)
    meta_faculty_system: Any = None
    meta_event_log: Any = None
    meta_content_store: Any = None
    meta_semantic_engine: Any = None
    meta_mathematics: Any = None
    
    # Excelsior: the asymptotic limit
    excelsior_state: Any = None
    
    def __post_init__(self):
        # Initialize children with meta-components as sub-seeds
        if not self.children and self.meta_faculty_system:
            object.__setattr__(self, 'children', (
                Seed(essence=self.meta_faculty_system, generation=self.generation + 1),
                Seed(essence=self.meta_event_log, generation=self.generation + 1),
                Seed(essence=self.meta_content_store, generation=self.generation + 1),
                Seed(essence=self.meta_semantic_engine, generation=self.generation + 1),
                Seed(essence=self.meta_mathematics, generation=self.generation + 1),
            ))
    
    def ascend(self) -> 'FabricaUltimaSeed':
        """Ascend to the next meta-level (Excelsior)."""
        return FabricaUltimaSeed(
            essence=self.essence,
            children=self.children,
            metadata={**self.metadata, 'ascended': True},
            generation=self.generation + 1,
            faculty_system=self.meta_faculty_system,
            event_log=self.meta_event_log,
            content_store=self.meta_content_store,
            semantic_engine=self.meta_semantic_engine,
            mathematics=self.meta_mathematics,
            meta_faculty_system=self.meta_faculty_system,  # Fixed point
            meta_event_log=self.meta_event_log,
            meta_content_store=self.meta_content_store,
            meta_semantic_engine=self.meta_semantic_engine,
            meta_mathematics=self.meta_mathematics,
            excelsior_state=self.excelsior_state,
        )
    
    def descend(self) -> 'FabricaUltimaSeed':
        """Descend to a concrete instance."""
        if self.children:
            return self.children[0].essence if hasattr(self.children[0], 'essence') else self
        return self
    
    def realize(self) -> Any:
        """Realize the seed into an executing system."""
        # This would instantiate the actual Fabrica Ultima system
        return {
            'faculty_system': self.faculty_system,
            'event_log': self.event_log,
            'content_store': self.content_store,
            'semantic_engine': self.semantic_engine,
            'mathematics': self.mathematics,
            'generation': self.generation,
            'depth': self.depth,
            'size': self.size,
        }


# =============================================================================
# Recursive Type Definitions for the System
# =============================================================================

# The Faculty System as a recursive type
FacultySystemType = RecursiveType(
    name="FacultySystem",
    body=SigmaType(
        "faculties",
        BaseType("List[Faculty]"),
        SigmaType(
            "transfers",
            BaseType("List[CapabilityMorphism]"),
            BaseType("FacultySystem"),  # Recursive reference
            "Sigma"
        ),
        "Sigma"
    ),
    kind=RecursionKind.NESTED,
    is_inductive=True,
)

# The Event Log as a recursive type
EventLogType = RecursiveType(
    name="EventLog",
    body=SigmaType(
        "events",
        BaseType("List[Event]"),
        SigmaType(
            "indexes",
            BaseType("Dict[str, List[int]]"),
            BaseType("EventLog"),
            "Sigma"
        ),
        "Sigma"
    ),
    kind=RecursionKind.STRUCTURAL,
    is_inductive=True,
)

# The Content Store as a recursive type
ContentStoreType = RecursiveType(
    name="ContentStore",
    body=SigmaType(
        "content",
        BaseType("Dict[Fingerprint, Content]"),
        SigmaType(
            "refs",
            BaseType("Dict[Fingerprint, List[Fingerprint]]"),
            BaseType("ContentStore"),
            "Sigma"
        ),
        "Sigma"
    ),
    kind=RecursionKind.STRUCTURAL,
    is_inductive=True,
)

# The Semantic Engine as a recursive type
SemanticEngineType = RecursiveType(
    name="SemanticEngine",
    body=SigmaType(
        "comparisons",
        BaseType("List[Comparison]"),
        SigmaType(
            "states",
            BaseType("Dict[Fingerprint, SemanticState]"),
            BaseType("SemanticEngine"),
            "Sigma"
        ),
        "Sigma"
    ),
    kind=RecursionKind.GENERATIVE,
    is_inductive=False,  # Coinductive: infinite stream of comparisons
)

# The Mathematics as a recursive type
MathematicsType = RecursiveType(
    name="Mathematics",
    body=SigmaType(
        "category_theory",
        BaseType("CategoryTheory"),
        SigmaType(
            "type_theory",
            BaseType("TypeTheory"),
            SigmaType(
                "transfer_learning",
                BaseType("TransferLearning"),
                SigmaType(
                    "recursive_architecture",
                    BaseType("RecursiveArchitecture"),
                    BaseType("Mathematics"),
                    "Sigma"
                ),
                "Sigma"
            ),
            "Sigma"
        ),
        "Sigma"
    ),
    kind=RecursionKind.NESTED,
    is_inductive=True,
)


# =============================================================================
# Fixed Point Combinators
# =============================================================================

def Y_combinator(f: Callable[[Callable[[T], U]], Callable[[T], U]]) -> Callable[[T], U]:
    """The Y combinator for recursion in lambda calculus."""
    return (lambda x: f(lambda y: x(x)(y)))(lambda x: f(lambda y: x(x)(y)))


def Z_combinator(f: Callable[[Callable[[T], U]], Callable[[T], U]]) -> Callable[[T], U]:
    """The Z combinator (call-by-value Y combinator)."""
    return (lambda x: f(lambda y: x(x)(y)))(lambda x: f(lambda y: x(x)(y)))


# =============================================================================
# Recursive Architecture Patterns
# =============================================================================

class RecursivePattern(ABC):
    """Abstract base for recursive architectural patterns."""
    
    @abstractmethod
    def expand(self, seed: Seed) -> Seed:
        """Expand a seed according to the pattern."""
        pass
    
    @abstractmethod
    def contract(self, seed: Seed) -> Seed:
        """Contract a seed according to the pattern."""
        pass


class FractalExpansion(RecursivePattern):
    """Expand each node into a self-similar structure."""
    
    def __init__(self, depth: int = 3, branching_factor: int = 2):
        self.depth = depth
        self.branching_factor = branching_factor
        self.max_depth = depth  # Alias for compatibility
    
    def expand(self, seed: Seed) -> Seed:
        if seed.generation >= self.max_depth:
            return seed
        
        # Create self-similar children
        children = tuple(
            Seed(
                essence=seed.essence,
                children=(),
                metadata={**seed.metadata, 'parent': seed.generation},
                generation=seed.generation + 1,
            )
            for _ in range(self.branching_factor)
        )
        
        return Seed(
            essence=seed.essence,
            children=children,
            metadata=seed.metadata,
            generation=seed.generation,
        )
    
    def contract(self, seed: Seed) -> Seed:
        # Collapse to essence only
        return Seed(
            essence=seed.essence,
            children=(),
            metadata=seed.metadata,
            generation=seed.generation,
        )


class TreeFolding(RecursivePattern):
    """Fold a tree into a summary value."""
    
    def __init__(self, fold_fn: Callable[[Any, list[Any]], Any]):
        self.fold_fn = fold_fn
    
    def expand(self, seed: Seed) -> Seed:
        # Expansion not applicable for folding
        return seed
    
    def contract(self, seed: Seed) -> Seed:
        result = seed.fold(self.fold_fn)
        return Seed(essence=result, children=(), metadata=seed.metadata, generation=seed.generation)


class MutualRecursion(RecursivePattern):
    """Mutual recursion between two seed types."""
    
    def __init__(self, transform_ab: Callable[[Any], Any], transform_ba: Callable[[Any], Any]):
        self.transform_ab = transform_ab
        self.transform_ba = transform_ba
    
    def expand(self, seed: Seed) -> Seed:
        # Transform essence and create mutual child
        new_essence = self.transform_ab(seed.essence)
        mutual_child = Seed(
            essence=self.transform_ba(new_essence),
            children=(),
            metadata={'mutual': True},
            generation=seed.generation + 1,
        )
        return Seed(
            essence=new_essence,
            children=(mutual_child,),
            metadata=seed.metadata,
            generation=seed.generation,
        )
    
    def contract(self, seed: Seed) -> Seed:
        if seed.children and seed.children[0].metadata.get('mutual'):
            # Extract the mutual essence
            return Seed(
                essence=self.transform_ba(seed.essence),
                children=(),
                metadata=seed.metadata,
                generation=seed.generation,
            )
        return seed


# =============================================================================
# Excelsior: The Asymptotic Limit
# =============================================================================

class Excelsior(Generic[T]):
    """The asymptotic limit of infinite recursion: Excelsior."""
    
    def __init__(self, limit: T, convergence_proof: ProofTerm | None = None):
        self.limit = limit
        self.convergence_proof = convergence_proof
        self.approximations: list[T] = []
        self.state: str = 'dormant'
    
    def approximate(self, sequence: Iterator[T], tolerance: float = 1e-10) -> T:
        """Approximate the limit from a sequence."""
        self.state = 'approximating'
        prev = None
        for current in sequence:
            self.approximations.append(current)
            if prev is not None:
                # Check convergence (simplified)
                if self._distance(prev, current) < tolerance:
                    self.limit = current
                    self.state = 'converged'
                    return current
            prev = current
        self.state = 'diverged'
        return self.limit
    
    def _distance(self, a: T, b: T) -> float:
        """Distance between approximations."""
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b)
        return 0.0 if a == b else 1.0
        if isinstance(a, str) and isinstance(b, str):
            return 0.0 if a == b else 1.0
        return 0.0 if a == b else 1.0
    
    @property
    def is_converged(self) -> bool:
        return len(self.approximations) >= 2 and                self._distance(self.approximations[-1], self.approximations[-2]) < 1e-10
    
    def __str__(self) -> str:
        return f"Excelsior(limit={self.limit}, converged={self.is_converged})"


# =============================================================================
# Global Recursive Architecture Instance
# =============================================================================

# The seed pattern for Fabrica Ultima
fabrica_seed_pattern = FractalExpansion(depth=7, branching_factor=5)

# The excelsior limit
excelsior = Excelsior(limit="Fabrica Ultima Realized", convergence_proof=None)

# Recursive architecture registry
recursive_architecture = {
    'seed_pattern': fabrica_seed_pattern,
    'excelsior': excelsior,
    'types': {
        'FacultySystem': FacultySystemType,
        'EventLog': EventLogType,
        'ContentStore': ContentStoreType,
        'SemanticEngine': SemanticEngineType,
        'Mathematics': MathematicsType,
    },
    'patterns': {
        'fractal_expansion': FractalExpansion(depth=3, branching_factor=2),
        'tree_folding': TreeFolding(lambda x, xs: x),
        'mutual_recursion': MutualRecursion(lambda x: x, lambda x: x),
    },
    'combinators': {
        'Y': Y_combinator,
        'Z': Z_combinator,
    },
}


def create_fabrica_seed() -> FabricaUltimaSeed:
    """Create the initial Fabrica Ultima seed."""
    return FabricaUltimaSeed(
        essence="Fabrica Ultima",
        children=(),
        metadata={'origin': 'Excelsior'},
        generation=0,
    )


def realize_fabrica(seed: FabricaUltimaSeed) -> dict:
    """Realize a Fabrica Ultima seed into an executing system."""
    return seed.realize()


def ascend_to_excelsior(seed: FabricaUltimaSeed) -> FabricaUltimaSeed:
    """Ascend a seed toward Excelsior."""
    return seed.ascend()

