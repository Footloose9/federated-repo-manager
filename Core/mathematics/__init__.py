"""Mathematical foundations for Fabrica Ultima.

This module provides the rigorous mathematical underpinnings for the
Fabrica Ultima system, including:

- Category Theory: Faculty composition as morphisms in categories
- Type Theory: Dependent types, proof terms, Curry-Howard correspondence
- Transfer Learning: Cross-faculty capability morphisms and meta-learning
- Recursive Architecture: Seed within seed, tree within tree, Excelsior

Together, these form the mathematical backbone enabling:
1. Principled faculty composition and transformation
2. Verified cross-faculty capability transfer
3. Fractal recursive system structure
4. Asymptotic convergence to Excelsior

Usage:
    from Core.mathematics import (
        faculty_category, Category, Morphism, Functor, Monad,
        Type, Term, ProofTerm, TypeChecker,
        transfer_engine, CapabilityMorphism, CrossFacultyTransferEngine,
        Seed, FabricaUltimaSeed, Excelsior, recursive_architecture
    )
"""

# Category Theory
from Core.mathematics.category_theory import (
    Morphism,
    Category,
    Functor,
    NaturalTransformation,
    Monad,
    SemanticState,
    FacultyCategory,
    faculty_category,
    FacultyMorphism,
    SemanticToOperationalFunctor,
    OperationalToExecutionFunctor,
    FacultyMonad,
    Adjunction,
    Cone,
    Cocone,
    Limit,
    Colimit,
)

# Type Theory
from Core.mathematics.type_theory import (
    Type,
    BaseType,
    FunctionType,
    DependentType,
    PiType,
    SigmaType,
    Universe,
    Term,
    Variable,
    Lambda,
    Application,
    Pair,
    Projection,
    Constructor,
    Match,
    Constant,
    Context,
    Judgment,
    ProofTerm,
    ImplicationProof,
    ConjunctionProof,
    DisjunctionProof,
    ExistentialProof,
    UniversalProof,
    EqualityProof,
    TypeChecker,
    InductiveType,
    FacultyVerification,
    EvidenceTransition,
    FacultyCapability,
    Path,
    HigherInductiveType,
    Circle,
    Interval,
    ua,
    Tactic,
    IntroTactic,
    ApplyTactic,
    ReflTactic,
    prove,
    # Base types
    Bool, Nat, String, Unit,
    ObservationType, EvidenceStateType, ChangeType,
    EventType, FacultyType, CapabilityType,
    SemanticStateType, ProofType,
    Type_0, Type_1, Type_2,
    # Term constructors
    var, lam, app, pair, proj, const,
    proof_of, implication_proof, conjunction_proof, disjunction_proof,
    existential_proof, universal_proof, equality_proof,
)

# Transfer Learning
from Core.mathematics.transfer_learning import (
    TransferDirection,
    CapabilityMorphism,
    CapabilityTransfer,
    TransferEngine,
    transfer_engine,
    CrossFacultyTransfer,
    CrossFacultyTransferEngine,
    cross_transfer_engine,
    TransferLearningExample,
    TransferLearner,
    transfer_learner,
    transfer_registry,
    register_transfer_morphism,
    discover_all_transfers,
    execute_transfer,
)

# Recursive Architecture
from Core.mathematics.recursive_architecture import (
    RecursionKind,
    RecursiveType,
    RecursiveValue,
    Seed,
    Node,
    Tree,
    FractalFaculty,
    FractalMonad,
    ScaleFactor,
    SelfSimilarity,
    FabricaUltimaSeed,
    FacultySystemType,
    EventLogType,
    ContentStoreType,
    SemanticEngineType,
    MathematicsType,
    Y_combinator,
    Z_combinator,
    RecursivePattern,
    FractalExpansion,
    TreeFolding,
    MutualRecursion,
    Excelsior,
    recursive_architecture,
    fabrica_seed_pattern,
    excelsior,
    create_fabrica_seed,
    realize_fabrica,
    ascend_to_excelsior,
)

__all__ = [
    # Category Theory
    'Morphism', 'Category', 'Functor', 'NaturalTransformation', 'Monad',
    'SemanticState', 'FacultyCategory', 'faculty_category', 'FacultyMorphism',
    'SemanticToOperationalFunctor', 'OperationalToExecutionFunctor',
    'FacultyMonad', 'Adjunction', 'Cone', 'Cocone', 'Limit', 'Colimit',
    
    # Type Theory
    'Type', 'BaseType', 'FunctionType', 'DependentType', 'PiType', 'SigmaType', 'Universe',
    'Term', 'Variable', 'Lambda', 'Application', 'Pair', 'Projection',
    'Constructor', 'Match', 'Constant',
    'Context', 'Judgment',
    'ProofTerm', 'ImplicationProof', 'ConjunctionProof', 'DisjunctionProof',
    'ExistentialProof', 'UniversalProof', 'EqualityProof',
    'TypeChecker',
    'InductiveType', 'FacultyVerification', 'EvidenceTransition', 'FacultyCapability',
    'Path', 'HigherInductiveType', 'Circle', 'Interval', 'ua',
    'Tactic', 'IntroTactic', 'ApplyTactic', 'ReflTactic', 'prove',
    'Bool', 'Nat', 'String', 'Unit',
    'ObservationType', 'EvidenceStateType', 'ChangeType',
    'EventType', 'FacultyType', 'CapabilityType',
    'SemanticStateType', 'ProofType',
    'Type_0', 'Type_1', 'Type_2',
    'var', 'lam', 'app', 'pair', 'proj', 'const',
    'proof_of', 'implication_proof', 'conjunction_proof', 'equality_proof',
    
    # Transfer Learning
    'TransferDirection', 'CapabilityMorphism', 'CapabilityTransfer',
    'TransferEngine', 'transfer_engine',
    'CrossFacultyTransfer', 'CrossFacultyTransferEngine', 'cross_transfer_engine',
    'TransferLearningExample', 'TransferLearner', 'transfer_learner',
    'transfer_registry', 'register_transfer_morphism', 'discover_all_transfers', 'execute_transfer',
    
    # Recursive Architecture
    'RecursionKind', 'RecursiveType', 'RecursiveValue',
    'Seed', 'Node', 'Tree', 'FractalFaculty', 'FractalMonad',
    'ScaleFactor', 'SelfSimilarity', 'FabricaUltimaSeed',
    'FacultySystemType', 'EventLogType', 'ContentStoreType',
    'SemanticEngineType', 'MathematicsType',
    'Y_combinator', 'Z_combinator',
    'RecursivePattern', 'FractalExpansion', 'TreeFolding', 'MutualRecursion',
    'Excelsior',
    'recursive_architecture', 'fabrica_seed_pattern', 'excelsior',
    'create_fabrica_seed', 'realize_fabrica', 'ascend_to_excelsior',
]

# Version
__version__ = '1.0.0'
__author__ = 'Fabrica Ultima Mathematics Division'
__status__ = 'Excelsior'

