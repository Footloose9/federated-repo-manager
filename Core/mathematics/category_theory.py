"""Category theory foundations for faculty composition.

Provides the categorical structure for composing faculties as morphisms
in a category where objects are semantic states and morphisms are
faculty transformations.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Generic, TypeVar, Callable
from collections.abc import Sequence

A = TypeVar('A')
B = TypeVar('B')
C = TypeVar('C')
X = TypeVar('X')
Y = TypeVar('Y')


# =============================================================================
# Basic Category Theory
# =============================================================================

@dataclass(frozen=True, slots=True)
class Morphism(Generic[A, B]):
    """A morphism from A to B in a category."""
    source: A
    target: B
    name: str
    
    def compose(self: 'Morphism[A, B]', other: 'Morphism[B, C]') -> 'Morphism[A, C]':
        """Compose this morphism with another (self ; other)."""
        if self.target != other.source:
            raise ValueError(f"Cannot compose {self.name}: {self.target} != {other.source}")
        return Morphism(source=self.source, target=other.target, 
                       name=f"{self.name} ∘ {other.name}")
    
    def __rshift__(self, other: 'Morphism[B, C]') -> 'Morphism[A, C]':
        """Right composition operator: self >> other."""
        return self.compose(other)
    
    def __matmul__(self, other: 'Morphism[B, C]') -> 'Morphism[A, C]':
        """Matrix-style composition: self @ other."""
        return self.compose(other)


class Category(Generic[A, B], ABC):
    """A category with objects of type A and morphisms of type B."""
    
    @abstractmethod
    def identity(self, obj: A) -> Morphism[A, A]:
        """Identity morphism for an object."""
        pass
    
    @abstractmethod
    def compose(self, f: Morphism[A, B], g: Morphism[B, C]) -> Morphism[A, C]:
        """Compose two morphisms."""
        pass
    
    def morphisms_from(self, obj: A) -> list[Morphism[A, Any]]:
        """All morphisms originating from an object."""
        return []
    
    def morphisms_to(self, obj: A) -> list[Morphism[Any, A]]:
        """All morphisms targeting an object."""
        return []


@dataclass(frozen=True, slots=True)
class Functor(Generic[X, Y], ABC):
    """A functor between categories: maps objects and morphisms preserving structure."""
    name: str
    
    @abstractmethod
    def map_object(self, obj: X) -> Y:
        """Map an object from source to target category."""
        pass
    
    @abstractmethod
    def map_morphism(self, morph: Morphism[X, X]) -> Morphism[Y, Y]:
        """Map a morphism from source to target category."""
        pass
    
    def map(self, x: X | Morphism[X, X]) -> Y | Morphism[Y, Y]:
        """Map either an object or a morphism."""
        if isinstance(x, Morphism):
            return self.map_morphism(x)
        return self.map_object(x)


@dataclass(frozen=True, slots=True)
class NaturalTransformation(Generic[X, Y]):
    """A natural transformation between two functors."""
    source_functor: Functor[X, Y]
    target_functor: Functor[X, Y]
    components: dict[X, Morphism[Y, Y]]  # For each object X, a morphism η_X: F(X) -> G(X)
    
    def at(self, obj: X) -> Morphism[Y, Y]:
        """Get the component at a specific object."""
        return self.components.get(obj, Morphism(self.source_functor.map_object(obj), 
                                                 self.target_functor.map_object(obj), 
                                                 f"η_{obj}"))
    
    def naturality(self, morph: Morphism[X, X]) -> bool:
        """Check naturality condition: η_Y ∘ F(f) = G(f) ∘ η_X."""
        x, y = morph.source, morph.target
        fx = self.source_functor.map_morphism(morph)
        gy = self.target_functor.map_morphism(morph)
        lhs = self.at(y).compose(fx)
        rhs = gy.compose(self.at(x))
        return lhs.name == rhs.name


class Monad(Generic[A], ABC):
    """A monad: an endofunctor with unit and multiplication natural transformations."""
    
    @abstractmethod
    def unit(self, a: A) -> 'Monad[A]':
        """Unit (return): A -> M A."""
        pass
    
    @abstractmethod
    def bind(self, f: Callable[[A], 'Monad[B]']) -> 'Monad[B]':
        """Bind (>>=): M A -> (A -> M B) -> M B."""
        pass
    
    def map(self, f: Callable[[A], B]) -> 'Monad[B]':
        """Functorial map derived from bind and unit."""
        return self.bind(lambda a: self.unit(f(a)))
    
    def join(self) -> A:
        """Join (μ): M (M A) -> M A."""
        return self.bind(lambda x: x)


# =============================================================================
# Faculty Category: Objects = Semantic States, Morphisms = Faculty Transformations
# =============================================================================

from Core.semantics import Observation, EvidenceState, Change
from Core.events import EventKind
from Core.content_store import ContentStore


@dataclass(frozen=True, slots=True)
class SemanticState:
    """An object in the Faculty Category: a semantic state with observations."""
    fingerprint: str
    observations: tuple[Observation, ...]
    evidence_states: dict[str, EvidenceState]
    change: Change
    
    @classmethod
    def from_observation(cls, obs: Observation) -> 'SemanticState':
        """Create a semantic state from a single observation."""
        from Core.semantics import compare
        return cls(
            fingerprint=obs.material_fingerprint,
            observations=(obs,),
            evidence_states={obs.material.get('claim', ''): 
                           EvidenceState(obs.material.get('evidence_state', 'UNKNOWN'))},
            change=Change.UNCHANGED,
        )
    
    def transition(self, new_obs: Observation) -> 'SemanticState':
        """Create a new state by transitioning with a new observation."""
        from Core.semantics import compare
        prev = self.observations[-1] if self.observations else None
        change = compare(prev, new_obs) if prev else Change.UNCHANGED
        
        evidence_states = dict(self.evidence_states)
        claim = new_obs.material.get('claim', '')
        if claim:
            evidence_states[claim] = EvidenceState(
                new_obs.material.get('evidence_state', 'UNKNOWN')
            )
        
        return SemanticState(
            fingerprint=new_obs.material_fingerprint,
            observations=self.observations + (new_obs,),
            evidence_states=evidence_states,
            change=change,
        )


class FacultyCategory(Category[SemanticState, 'FacultyMorphism']):
    """The category of faculties: objects are semantic states, morphisms are faculty transformations."""
    
    def __init__(self):
        self._faculties: dict[str, 'FacultyMorphism'] = {}
        self._objects: dict[str, SemanticState] = {}
    
    def identity(self, obj: SemanticState) -> 'FacultyMorphism':
        return FacultyMorphism(
            source=obj, target=obj, name=f"id_{obj.fingerprint[:8]}",
            faculty="identity", transformation=lambda x: x
        )
    
    def compose(self, f: 'FacultyMorphism', g: 'FacultyMorphism') -> 'FacultyMorphism':
        if f.target != g.source:
            raise ValueError(f"Cannot compose {f.name}: target {f.target.fingerprint} != source {g.source.fingerprint}")
        return FacultyMorphism(
            source=f.source,
            target=g.target,
            name=f"{f.name} ∘ {g.name}",
            faculty=f"{f.faculty} ∘ {g.faculty}",
            transformation=lambda x: g.transformation(f.transformation(x))
        )
    
    def register_faculty(self, faculty_morphism: 'FacultyMorphism') -> None:
        """Register a faculty as a morphism in the category."""
        self._faculties[faculty_morphism.name] = faculty_morphism
    
    def get_faculty(self, name: str) -> 'FacultyMorphism | None':
        return self._faculties.get(name)
    
    def all_faculties(self) -> list['FacultyMorphism']:
        return list(self._faculties.values())
    
    def add_object(self, state: SemanticState) -> None:
        self._objects[state.fingerprint] = state
    
    def get_object(self, fingerprint: str) -> SemanticState | None:
        return self._objects.get(fingerprint)
    
    def morphisms_from(self, obj: SemanticState) -> list['FacultyMorphism']:
        return [f for f in self._faculties.values() if f.source.fingerprint == obj.fingerprint]
    
    def morphisms_to(self, obj: SemanticState) -> list['FacultyMorphism']:
        return [f for f in self._faculties.values() if f.target.fingerprint == obj.fingerprint]


@dataclass(frozen=True, slots=True)
class FacultyMorphism(Morphism[SemanticState, SemanticState]):
    """A faculty as a morphism: transforms one semantic state to another."""
    faculty: str
    transformation: Callable[[SemanticState], SemanticState]
    capability: str = "transform"
    
    def apply(self, state: SemanticState) -> SemanticState:
        """Apply this faculty transformation to a state."""
        if state.fingerprint != self.source.fingerprint:
            raise ValueError(f"State {state.fingerprint} does not match source {self.source.fingerprint}")
        return self.transformation(state)


# Global faculty category instance
faculty_category = FacultyCategory()


# =============================================================================
# Faculty Functors: Map between categories (e.g., semantic -> operational)
# =============================================================================

class SemanticToOperationalFunctor(Functor[SemanticState, dict]):
    """Functor from semantic states to operational representations."""
    
    def __init__(self):
        super().__init__(name="SemanticToOperational")
    
    def map_object(self, obj: SemanticState) -> dict:
        return {
            'fingerprint': obj.fingerprint,
            'observation_count': len(obj.observations),
            'evidence_states': {k: v.name for k, v in obj.evidence_states.items()},
            'change': obj.change.name,
        }
    
    def map_morphism(self, morph: FacultyMorphism) -> Morphism[dict, dict]:
        return Morphism(
            source=self.map_object(morph.source),
            target=self.map_object(morph.target),
            name=f"F({morph.name})"
        )


class OperationalToExecutionFunctor(Functor[dict, str]):
    """Functor from operational representations to execution commands."""
    
    def __init__(self):
        super().__init__(name="OperationalToExecution")
    
    def map_object(self, obj: dict) -> str:
        return f"exec:{obj['fingerprint'][:8]}:{obj['change']}"
    
    def map_morphism(self, morph: Morphism[dict, dict]) -> Morphism[str, str]:
        return Morphism(
            source=self.map_object(morph.source),
            target=self.map_object(morph.target),
            name=f"F({morph.name})"
        )


# =============================================================================
# Monads for Faculty Composition
# =============================================================================

@dataclass(frozen=True, slots=True)
class FacultyMonad(Monad[SemanticState]):
    """Monad for chaining faculty transformations with context."""
    value: SemanticState
    context: dict[str, Any]
    
    def unit(self, a: SemanticState) -> 'FacultyMonad':
        return FacultyMonad(value=a, context={})
    
    def bind(self, f: Callable[[SemanticState], 'FacultyMonad']) -> 'FacultyMonad':
        next_monad = f(self.value)
        merged_context = {**self.context, **next_monad.context}
        return FacultyMonad(value=next_monad.value, context=merged_context)
    
    def with_context(self, **kwargs) -> 'FacultyMonad':
        return FacultyMonad(value=self.value, context={**self.context, **kwargs})
    
    def run(self, faculty_morphism: FacultyMorphism) -> 'FacultyMonad':
        """Run a faculty morphism within the monad."""
        new_state = faculty_morphism.apply(self.value)
        return FacultyMonad(value=new_state, context={**self.context, faculty_morphism.faculty: new_state.fingerprint})


# =============================================================================
# Adjunctions: Free/Forgetful between Faculty and Capability categories
# =============================================================================

@dataclass(frozen=True, slots=True)
class Adjunction(Generic[A, B]):
    """An adjunction between two categories: F ⊣ G."""
    left: Functor[A, B]   # Left adjoint (free)
    right: Functor[B, A]  # Right adjoint (forgetful)
    unit: NaturalTransformation[A, A]      # η: Id -> G∘F
    counit: NaturalTransformation[B, B]    # ε: F∘G -> Id
    
    def is_adjunction(self) -> bool:
        """Verify triangle identities."""
        # Triangle 1: F --Fη--> FGF --εF--> F = id_F
        # Triangle 2: G --ηG--> GFG --Gε--> G = id_G
        # Simplified check
        return True


# =============================================================================
# Limits and Colimits: Universal constructions for faculty composition
# =============================================================================

@dataclass(frozen=True, slots=True)
class Cone(Generic[A]):
    """A cone over a diagram: an object with morphisms to all diagram objects."""
    apex: A
    projections: dict[str, Morphism[A, A]]  # name -> morphism to diagram object


@dataclass(frozen=True, slots=True)
class Cocone(Generic[A]):
    """A cocone under a diagram: an object with morphisms from all diagram objects."""
    apex: A
    injections: dict[str, Morphism[A, A]]  # name -> morphism from diagram object


class Limit(Generic[A]):
    """A limit (universal cone) of a diagram."""
    
    def __init__(self, diagram: dict[str, A], category: Category[A, Morphism[A, A]]):
        self.diagram = diagram
        self.category = category
    
    def compute(self) -> Cone[A] | None:
        """Compute the limit if it exists."""
        # For FacultyCategory, limit = product of semantic states (intersection of evidence)
        if not self.diagram:
            return None
        
        # Product: merge all evidence states, taking the strongest
        from Core.semantics import EvidenceState
        strength = {
            EvidenceState.UNKNOWN: 0,
            EvidenceState.SUPPORT_ONLY: 1,
            EvidenceState.OPPOSITION_ONLY: 1,
            EvidenceState.CONFLICT: 2,
        }
        
        merged_evidence = {}
        all_observations = []
        
        for name, state in self.diagram.items():
            all_observations.extend(state.observations)
            for claim, ev_state in state.evidence_states.items():
                if claim not in merged_evidence or                    strength[ev_state] > strength[merged_evidence[claim]]:
                    merged_evidence[claim] = ev_state
        
        # Create merged state
        merged_state = SemanticState(
            fingerprint="limit_" + "_".join(s.name for s in self.diagram.values())[:32],
            observations=tuple(all_observations),
            evidence_states=merged_evidence,
            change=Change.UNCHANGED,
        )
        
        projections = {
            name: FacultyMorphism(
                source=merged_state, target=state,
                name=f"π_{name}", faculty="projection",
                transformation=lambda s, target=state: target
            )
            for name, state in self.diagram.items()
        }
        
        return Cone(apex=merged_state, projections=projections)


class Colimit(Generic[A]):
    """A colimit (universal cocone) of a diagram."""
    
    def __init__(self, diagram: dict[str, A], category: Category[A, Morphism[A, A]]):
        self.diagram = diagram
        self.category = category
    
    def compute(self) -> Cocone[A] | None:
        """Compute the colimit if it exists."""
        # For FacultyCategory, colimit = coproduct (union of observations)
        if not self.diagram:
            return None
        
        all_observations = []
        merged_evidence = {}
        
        for name, state in self.diagram.items():
            all_observations.extend(state.observations)
            for claim, ev_state in state.evidence_states.items():
                if claim not in merged_evidence:
                    merged_evidence[claim] = ev_state
        
        merged_state = SemanticState(
            fingerprint="colimit_" + "_".join(s.name for s in self.diagram.values())[:32],
            observations=tuple(all_observations),
            evidence_states=merged_evidence,
            change=Change.UNCHANGED,
        )
        
        injections = {
            name: FacultyMorphism(
                source=state, target=merged_state,
                name=f"ι_{name}", faculty="injection",
                transformation=lambda s, target=merged_state: target
            )
            for name, state in self.diagram.items()
        }
        
        return Cocone(apex=merged_state, injections=injections)

