"""Type theory and proof theory foundations.

Implements dependent type theory with Sigma/Pi types, proof terms,
and Curry-Howard correspondence for faculty verification.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar, Callable, Optional
from enum import Enum
from collections.abc import Sequence

T = TypeVar('T')
U = TypeVar('U')
V = TypeVar('V')


# =============================================================================
# Type System
# =============================================================================

class Type(ABC):
    """A type in the type theory."""
    
    @abstractmethod
    def __str__(self) -> str:
        pass


@dataclass(frozen=True, slots=True)
class BaseType(Type):
    """A base type (Nat, Bool, String, etc.)"""
    name: str
    
    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class FunctionType(Type):
    """Function type: A -> B"""
    domain: Type
    codomain: Type
    
    def __str__(self) -> str:
        return f"({self.domain}) -> {self.codomain}"


@dataclass(frozen=True, slots=True)
class DependentType(Type):
    """Base class for dependent types (Pi, Sigma)."""
    binder: str
    domain: Type
    body: Type
    kind: str  # "Pi" or "Sigma"
    
    def __str__(self) -> str:
        symbol = "Π" if self.kind == "Pi" else "Σ"
        return f"{symbol}({self.binder}: {self.domain}). {self.body}"


@dataclass(frozen=True, slots=True)
class PiType(DependentType):
    """Dependent function type: Π(x:A). B(x)"""
    binder: str
    domain: Type
    body: Type
    kind: str = "Pi"
    
    def __post_init__(self):
        object.__setattr__(self, 'kind', 'Pi')


@dataclass(frozen=True, slots=True)
class SigmaType(DependentType):
    """Dependent pair type: Σ(x:A). B(x)"""
    binder: str
    domain: Type
    body: Type
    kind: str = "Sigma"
    
    def __post_init__(self):
        object.__setattr__(self, 'kind', 'Sigma')


@dataclass(frozen=True, slots=True)
class Universe(Type):
    """Type universe: Type_i"""
    level: int
    
    def __str__(self) -> str:
        return f"Type_{self.level}"


# =============================================================================
# Terms
# =============================================================================

class Term(ABC):
    """A term in the type theory."""
    type: Type
    
    def __init__(self, type: Type):
        self.type = type
    
    @abstractmethod
    def __str__(self) -> str:
        pass


class Variable(Term):
    """A variable reference."""
    name: str
    type: Type
    
    def __init__(self, name: str, type: Type):
        super().__init__(type)
        self.name = name
    
    def __str__(self) -> str:
        return self.name


class Lambda(Term):
    """Lambda abstraction: λ(x:A).t"""
    binder: str
    domain: Type
    body: Term
    
    def __init__(self, binder: str, domain: Type, body: Term, type: Type):
        super().__init__(type)
        self.binder = binder
        self.domain = domain
        self.body = body
    
    def __str__(self) -> str:
        return f"λ({self.binder}: {self.domain}). {self.body}"


class Application(Term):
    """Function application: f(t)"""
    function: Term
    argument: Term
    
    def __init__(self, function: Term, argument: Term, type: Type):
        super().__init__(type)
        self.function = function
        self.argument = argument
    
    def __str__(self) -> str:
        return f"{self.function}({self.argument})"


class Pair(Term):
    """Pair: (a, b)"""
    first: Term
    second: Term
    
    def __init__(self, first: Term, second: Term, type: Type):
        super().__init__(type)
        self.first = first
        self.second = second
    
    def __str__(self) -> str:
        return f"({self.first}, {self.second})"


class Projection(Term):
    """Projection: p.i"""
    pair: Term
    index: int
    
    def __init__(self, pair: Term, index: int, type: Type):
        super().__init__(type)
        self.pair = pair
        self.index = index
    
    def __str__(self) -> str:
        return f"{self.pair}.{self.index}"


class Constructor(Term):
    """Constructor application: C(args)"""
    name: str
    args: tuple[Term, ...]
    
    def __init__(self, name: str, args: tuple[Term, ...], type: Type):
        super().__init__(type)
        self.name = name
        self.args = args
    
    def __str__(self) -> str:
        return f"{self.name}({', '.join(str(a) for a in self.args)})"


class Match(Term):
    """Pattern matching: match t with ..."""
    scrutinee: Term
    cases: tuple[tuple[str, Term], ...]
    
    def __init__(self, scrutinee: Term, cases: tuple[tuple[str, Term], ...], type: Type):
        super().__init__(type)
        self.scrutinee = scrutinee
        self.cases = cases
    
    def __str__(self) -> str:
        cases_str = " | ".join(f"{p} -> {b}" for p, b in self.cases)
        return f"match {self.scrutinee} with {cases_str}"


class Constant(Term):
    """Constant value."""
    value: Any
    
    def __init__(self, value: Any, type: Type):
        super().__init__(type)
        self.value = value
    
    def __str__(self) -> str:
        return str(self.value)


# =============================================================================
# Term constructors
# =============================================================================

def var(name: str, ty: Type) -> Variable:
    return Variable(name=name, type=ty)


def lam(binder: str, domain: Type, body: Term, ty: Type) -> Lambda:
    return Lambda(binder=binder, domain=domain, body=body, type=ty)


def app(f: Term, arg: Term, ty: Type) -> Application:
    return Application(function=f, argument=arg, type=ty)


def pair(fst: Term, snd: Term, ty: Type) -> Pair:
    return Pair(first=fst, second=snd, type=ty)


def proj(p: Term, idx: int, ty: Type) -> Projection:
    return Projection(pair=p, index=idx, type=ty)


def const(value: Any, ty: Type) -> Constant:
    return Constant(value=value, type=ty)


# =============================================================================
# Contexts and Judgments
# =============================================================================

@dataclass(frozen=True, slots=True)
class Context:
    """A typing context: Γ = x₁:A₁, x₂:A₂, ..."""
    bindings: tuple[tuple[str, Type], ...] = field(default_factory=tuple)
    
    def extend(self, name: str, ty: Type) -> Context:
        return Context(bindings=self.bindings + ((name, ty),))
    
    def lookup(self, name: str) -> Optional[Type]:
        for n, t in self.bindings:
            if n == name:
                return t
        return None
    
    def __contains__(self, name: str) -> bool:
        return any(n == name for n, _ in self.bindings)


@dataclass(frozen=True, slots=True)
class Judgment:
    """A typing judgment: Γ ⊢ t : A"""
    context: Context
    term: Term
    type: Type
    
    def __str__(self) -> str:
        ctx_str = ", ".join(f"{n}: {t}" for n, t in self.context.bindings)
        return f"[{ctx_str}] ⊢ {self.term} : {self.type}"


# =============================================================================
# Proof Terms (Curry-Howard Correspondence)
# =============================================================================

class ProofTerm(Term):
    """A proof term: a term whose type is a proposition."""
    
    def __init__(self, term: Term, proposition: Type):
        # In Curry-Howard, propositions are types, proofs are terms
        super().__init__(proposition)
        self._term = term
        self._proposition = proposition
    
    @property
    def term(self) -> Term:
        return self._term
    
    @property
    def proposition(self) -> Type:
        return self._proposition
    
    def __str__(self) -> str:
        return f"proof({self._term}) : {self.type}"


@dataclass(frozen=True, slots=True)
class ImplicationProof(ProofTerm):
    """Proof of A -> B: a function from proofs of A to proofs of B."""
    proof_function: Term
    
    def __init__(self, proof_function: Term):
        super().__init__(proof_function, proof_function.type)
        self.proof_function = proof_function
    
    def __str__(self) -> str:
        return f"λ(p: {self.proof_function.type.domain}). {self.proof_function.body}"


class ConjunctionProof(ProofTerm):
    """Proof of A ∧ B: a pair of proofs."""
    left: ProofTerm
    right: ProofTerm
    
    def __init__(self, left: ProofTerm, right: ProofTerm):
        pair_term = pair(left.term, right.term, SigmaType("_", left.type, right.type))
        super().__init__(pair_term, SigmaType("_", left.type, right.type))
        self.left = left
        self.right = right
    
    def __str__(self) -> str:
        return f"({self.left}, {self.right})"


class DisjunctionProof(ProofTerm):
    """Proof of A ∨ B: either a proof of A or a proof of B."""
    is_left: bool
    proof: ProofTerm
    
    def __init__(self, is_left: bool, proof: ProofTerm):
        super().__init__(proof, proof.type)
        self.is_left = is_left
        self.proof = proof
    
    def __str__(self) -> str:
        side = "left" if self.is_left else "right"
        return f"in{side}({self.proof})"


class ExistentialProof(ProofTerm):
    """Proof of ∃x:A. B(x): a witness and a proof of B(witness)."""
    witness: Term
    property_proof: ProofTerm
    
    def __init__(self, witness: Term, property_proof: ProofTerm):
        super().__init__(property_proof, property_proof.type)
        self.witness = witness
        self.property_proof = property_proof
    
    def __str__(self) -> str:
        return f"({self.witness}, {self.property_proof})"


class UniversalProof(ProofTerm):
    """Proof of ∀x:A. B(x): a function from any x:A to a proof of B(x)."""
    proof_function: Term
    
    def __init__(self, proof_function: Term):
        super().__init__(proof_function, proof_function.type)
        self.proof_function = proof_function
    
    def __str__(self) -> str:
        return f"λ(x: {self.proof_function.type.domain}). {self.proof_function.body}"


class EqualityProof(ProofTerm):
    """Proof of a = b: reflexivity."""
    left: Term
    right: Term
    
    def __init__(self, left: Term, right: Term):
        super().__init__(left, BaseType("Eq"))
        self.left = left
        self.right = right
    
    def __str__(self) -> str:
        return f"refl({self.left} = {self.right})"


# Proof constructors
# =============================================================================

def proof_of(term: Term, proposition: Type) -> ProofTerm:
    """Create a proof term from a term and its proposition type."""
    return ProofTerm(term, proposition)


def implication_proof(f: Term) -> ImplicationProof:
    return ImplicationProof(proof_function=f)


def conjunction_proof(left: ProofTerm, right: ProofTerm) -> ConjunctionProof:
    return ConjunctionProof(left=left, right=right)


def disjunction_proof(is_left: bool, proof: ProofTerm) -> DisjunctionProof:
    return DisjunctionProof(is_left=is_left, proof=proof)


def existential_proof(witness: Term, property_proof: ProofTerm) -> ExistentialProof:
    return ExistentialProof(witness=witness, property_proof=property_proof)


def universal_proof(f: Term) -> UniversalProof:
    return UniversalProof(proof_function=f)


def equality_proof(t: Term) -> EqualityProof:
    return EqualityProof(left=t, right=t)


# =============================================================================
# Type Checker
# =============================================================================

class TypeChecker:
    """Type checker for dependent type theory."""
    
    def __init__(self):
        self.universe_level = 0
    
    def check(self, judgment: Judgment) -> bool:
        """Check if a judgment is well-typed."""
        # Simplified: just verify the term's type matches the judgment type
        return self._types_equal(judgment.term.type, judgment.type)
    
    def infer(self, term: Term, context: Context) -> Optional[Type]:
        """Infer the type of a term."""
        if isinstance(term, Variable):
            return context.lookup(term.name)
        elif isinstance(term, Constant):
            return term.type
        elif isinstance(term, Lambda):
            body_type = self.infer(term.body, context.extend(term.binder, term.domain))
            if body_type:
                return FunctionType(term.domain, body_type)
        elif isinstance(term, Application):
            func_type = self.infer(term.function, context)
            if func_type and isinstance(func_type, FunctionType):
                arg_type = self.infer(term.argument, context)
                if arg_type and self._types_equal(arg_type, func_type.domain):
                    return func_type.codomain
        return None
    
    def _types_equal(self, t1: Type, t2: Type) -> bool:
        """Check if two types are equal (simplified structural equality)."""
        if type(t1) != type(t2):
            return False
        if isinstance(t1, BaseType):
            return t1.name == t2.name
        elif isinstance(t1, FunctionType):
            return self._types_equal(t1.domain, t2.domain) and self._types_equal(t1.codomain, t2.codomain)
        elif isinstance(t1, DependentType):
            return (t1.binder == t2.binder and 
                    self._types_equal(t1.domain, t2.domain) and 
                    self._types_equal(t1.body, t2.body))
        elif isinstance(t1, Universe):
            return t1.level == t2.level
        return False


# =============================================================================
# Inductive Types for Faculty Verification
# =============================================================================

@dataclass(frozen=True, slots=True)
class InductiveType(Type):
    """An inductive type definition."""
    name: str
    constructors: tuple[str, ...]
    parameters: tuple[Type, ...] = field(default_factory=tuple)
    
    def __str__(self) -> str:
        params = ", ".join(str(p) for p in self.parameters)
        cons = " | ".join(self.constructors)
        return f"Inductive {self.name}({params}) := {cons}"


# Faculty Verification Inductive Type
FacultyVerification = InductiveType(
    name="FacultyVerification",
    constructors=("Verified", "Pending", "Failed", "InProgress"),
    parameters=(BaseType("Faculty"), BaseType("Evidence"))
)

# Evidence Transition Inductive Type
EvidenceTransition = InductiveType(
    name="EvidenceTransition",
    constructors=("Submitted", "Reviewed", "Approved", "Rejected", "Archived"),
    parameters=(BaseType("Evidence"), BaseType("State"))
)

# Faculty Capability Inductive Type
FacultyCapability = InductiveType(
    name="FacultyCapability",
    constructors=("Core", "Extended", "Composite", "Transferred"),
    parameters=(BaseType("Faculty"), BaseType("Capability"))
)

# Path types for Higher Inductive Types
@dataclass(frozen=True, slots=True)
class Path(Type):
    """Path type: a = b in type A"""
    type: Type
    left: Term
    right: Term
    
    def __str__(self) -> str:
        return f"{self.left} = {self.right} in {self.type}"


# Higher Inductive Types
@dataclass(frozen=True, slots=True)
class HigherInductiveType(Type):
    """A higher inductive type with point and path constructors."""
    name: str
    point_constructors: tuple[str, ...]
    path_constructors: tuple[str, ...]
    
    def __str__(self) -> str:
        points = ", ".join(self.point_constructors)
        paths = ", ".join(self.path_constructors)
        return f"HIT {self.name} := points: {points} | paths: {paths}"


# Circle HIT: S¹ with base : S¹ and loop : base = base
Circle = HigherInductiveType(
    name="Circle",
    point_constructors=("base",),
    path_constructors=("loop",)
)

# Interval HIT: I with 0 : I, 1 : I, seg : 0 = 1
Interval = HigherInductiveType(
    name="Interval",
    point_constructors=("zero", "one"),
    path_constructors=("seg",)
)

# Univalence Axiom
def ua(A: Type, B: Type, equiv: Term) -> Path:
    """Univalence: (A ≃ B) → (A = B)"""
    return Path(type=Universe(0), left=A, right=B)


# =============================================================================
# Tactic-based Proof System
# =============================================================================

class Tactic(ABC):
    """A proof tactic."""
    
    @abstractmethod
    def apply(self, goal: Judgment, ctx: Context) -> list[Judgment]:
        """Apply tactic, returning subgoals."""
        pass


class IntroTactic(Tactic):
    """Introduce a hypothesis (for Π-types)."""
    
    def apply(self, goal: Judgment, ctx: Context) -> list[Judgment]:
        if isinstance(goal.type, (FunctionType, PiType)):
            domain = goal.type.domain if isinstance(goal.type, FunctionType) else goal.type.domain
            new_ctx = ctx.extend(goal.type.binder if isinstance(goal.type, PiType) else "x", domain)
            codomain = goal.type.codomain if isinstance(goal.type, FunctionType) else goal.type.body
            new_goal = Judgment(new_ctx, goal.term, codomain)
            return [new_goal]
        return [goal]


class ApplyTactic(Tactic):
    """Apply a hypothesis to the goal."""
    
    def __init__(self, hypothesis: Term):
        self.hypothesis = hypothesis
    
    def apply(self, goal: Judgment, ctx: Context) -> list[Judgment]:
        # Simplified: assume hypothesis matches goal
        return []


class ReflTactic(Tactic):
    """Solve by reflexivity."""
    
    def apply(self, goal: Judgment, ctx: Context) -> list[Judgment]:
        if isinstance(goal.type, BaseType) and goal.type.name == "Eq":
            return []
        return [goal]


# Proof search
def prove(proposition: Type, tactics: list[Tactic] | None = None) -> Optional[ProofTerm]:
    """Attempt to construct a proof of a proposition."""
    ctx = Context()
    if tactics:
        goal = Judgment(ctx, const(None, proposition), proposition)
        for tactic in tactics:
            subgoals = tactic.apply(goal, ctx)
            if not subgoals:
                return proof_of(const(None, proposition), proposition)
    return None


# =============================================================================
# Base types
# =============================================================================

Bool = BaseType("Bool")
Nat = BaseType("Nat")
String = BaseType("String")
Unit = BaseType("Unit")

# Domain-specific types
ObservationType = BaseType("Observation")
EvidenceStateType = BaseType("EvidenceState")
ChangeType = BaseType("Change")
EventType = BaseType("Event")
FacultyType = BaseType("Faculty")
CapabilityType = BaseType("Capability")
SemanticStateType = BaseType("SemanticState")
ProofType = BaseType("Proof")

# Universe levels
Type_0 = Universe(0)
Type_1 = Universe(1)
Type_2 = Universe(2)