"""Comprehensive tests for the mathematical foundations of Fabrica Ultima."""

import sys
import unittest
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.mathematics import (
    Morphism, Category, faculty_category, FacultyMorphism, SemanticState,
    FacultyMonad, Limit, Colimit,
    Type, BaseType, FunctionType, PiType, SigmaType,
    Term, Variable, Lambda, Application, Pair, Projection, Constant,
    Context, Judgment, TypeChecker, ProofTerm,
    Bool, Nat, String, Unit,
    var, lam, app, pair, proj, const,
    proof_of, equality_proof,
    FacultyVerification, EvidenceTransition, FacultyCapability,
    TransferDirection, CapabilityMorphism, CapabilityTransfer,
    TransferEngine, transfer_engine,
    CrossFacultyTransfer, CrossFacultyTransferEngine, cross_transfer_engine,
    register_transfer_morphism, discover_all_transfers, execute_transfer,
    Seed, Node, Tree, FractalFaculty, FractalMonad,
    FabricaUltimaSeed, create_fabrica_seed, realize_fabrica, ascend_to_excelsior,
    Excelsior, FractalExpansion, Y_combinator,
    recursive_architecture, fabrica_seed_pattern,
)


def test_category_theory():
    """Test category theory foundations."""
    print("Testing Category Theory...")
    
    # Morphism composition
    m1 = Morphism(source='A', target='B', name='f')
    m2 = Morphism(source='B', target='C', name='g')
    m3 = m1 >> m2
    assert m3.name == 'f ∘ g', f"Expected 'f ∘ g', got {m3.name}"
    print("  ✓ Morphism right composition (>>)")
    
    m4 = m1 @ m2
    assert m4.name == 'f ∘ g', f"Expected 'f ∘ g', got {m4.name}"
    print("  ✓ Morphism matrix composition (@)")
    
    m5 = m1.compose(m2)
    assert m5.name == 'f ∘ g', f"Expected 'f ∘ g', got {m5.name}"
    print("  ✓ Morphism compose() method")
    
    # Composition failure
    try:
        Morphism(source='A', target='B', name='f').compose(Morphism(source='C', target='D', name='g'))
        assert False, "Should have raised ValueError"
    except ValueError:
        print("  ✓ Composition fails on mismatch")
    
    # Monad laws
    class IdentityMonad:
        def __init__(self, value):
            self._value = value
        def unit(self, a):
            return IdentityMonad(a)
        def bind(self, f):
            return f(self._value)
    
    m = IdentityMonad(5)
    
    # Left identity
    result = m.unit(3).bind(lambda x: IdentityMonad(x * 2))
    assert result._value == 6, f"Left identity failed: {result._value}"
    print("  ✓ Monad left identity")
    
    # Right identity
    result = m.bind(lambda x: m.unit(x))
    assert result._value == 5, f"Right identity failed: {result._value}"
    print("  ✓ Monad right identity")
    
    # Associativity
    f = lambda x: IdentityMonad(x + 1)
    g = lambda x: IdentityMonad(x * 2)
    left = m.bind(f).bind(g)
    right = m.bind(lambda x: f(x).bind(g))
    assert left._value == right._value, f"Associativity failed: {left._value} != {right._value}"
    print("  ✓ Monad associativity")
    
    # FacultyCategory
    assert faculty_category is not None
    print("  ✓ Faculty category exists")
    
    print("Category Theory: ALL TESTS PASSED\n")


def test_type_theory():
    """Test type theory and proof theory."""
    print("Testing Type Theory...")
    
    # Base types
    bool_type = BaseType('Bool')
    nat_type = BaseType('Nat')
    assert str(bool_type) == 'Bool'
    assert str(nat_type) == 'Nat'
    print("  ✓ Base types")
    
    # Function type
    func_type = FunctionType(Nat, Bool)
    assert str(func_type) == '(Nat) -> Bool'
    print("  ✓ Function type")
    
    # Pi type (dependent function)
    pi_type = PiType(binder='x', domain=Nat, body=Bool, kind='Pi')
    assert str(pi_type) == 'Π(x: Nat). Bool'
    print("  ✓ Pi type")
    
    # Sigma type (dependent pair)
    sigma_type = SigmaType(binder='x', domain=Nat, body=Bool, kind='Sigma')
    assert str(sigma_type) == 'Σ(x: Nat). Bool'
    print("  ✓ Sigma type")
    
    # Terms
    v = var('x', Nat)
    assert v.name == 'x'
    assert v.type == Nat
    print("  ✓ Variable")
    
    c = const(42, Nat)
    assert c.value == 42
    assert c.type == Nat
    print("  ✓ Constant")
    
    # Lambda
    lam_term = lam('x', Nat, const(1, Nat), FunctionType(Nat, Nat))
    assert lam_term.binder == 'x'
    assert lam_term.domain == Nat
    print("  ✓ Lambda abstraction")
    
    # Application
    app_term = app(
        lam('x', Nat, const(1, Nat), FunctionType(Nat, Nat)),
        const(5, Nat),
        Nat
    )
    assert isinstance(app_term, Application)
    print("  ✓ Application")
    
    # Pair
    p = pair(const(1, Nat), const(True, Bool), SigmaType('_', Nat, Bool, 'Sigma'))
    assert isinstance(p, Pair)
    print("  ✓ Pair")
    
    # Projection
    proj1 = proj(p, 0, Nat)
    proj2 = proj(p, 1, Bool)
    assert isinstance(proj1, Projection)
    assert isinstance(proj2, Projection)
    print("  ✓ Projection")
    
    # Context
    ctx = Context()
    ctx2 = ctx.extend('x', Nat)
    assert 'x' in ctx2
    assert ctx2.lookup('x') == Nat
    print("  ✓ Context")
    
    # Type checker
    checker = TypeChecker()
    judgment = Judgment(ctx2, c, Nat)
    assert checker.check(judgment)
    print("  ✓ Type checking")
    
    # Proof terms
    eq_proof = equality_proof(const(5, Nat))
    assert isinstance(eq_proof, ProofTerm)
    print("  ✓ Equality proof")
    
    # Inductive types
    fv = FacultyVerification
    assert fv.name == 'FacultyVerification'
    assert 'Verified' in fv.constructors
    assert 'Pending' in fv.constructors
    assert 'Failed' in fv.constructors
    assert 'InProgress' in fv.constructors
    print("  ✓ FacultyVerification inductive type")
    
    et = EvidenceTransition
    assert et.name == 'EvidenceTransition'
    print("  ✓ EvidenceTransition inductive type")
    
    fc = FacultyCapability
    assert fc.name == 'FacultyCapability'
    print("  ✓ FacultyCapability inductive type")
    
    print("Type Theory: ALL TESTS PASSED\n")


def test_transfer_learning():
    """Test cross-faculty capability transfer."""
    print("Testing Transfer Learning...")
    
    from Core.events import Capability
    
    cap_a = Capability(name='A', faculty='test', description='', input_contract='int', output_contract='str', version='1.0', requires=(), provides=())
    cap_b = Capability(name='B', faculty='test', description='', input_contract='int', output_contract='str', version='1.0', requires=(), provides=())
    cap_c = Capability(name='C', faculty='test', description='', input_contract='str', output_contract='bool', version='1.0', requires=(), provides=())
    
    # CapabilityMorphism
    morphism = CapabilityMorphism(
        source_capability=cap_a,
        target_capability=cap_b,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: str(x),
        fidelity=0.9,
    )
    assert morphism.fidelity == 0.9
    print("  ✓ CapabilityMorphism creation")
    
    # Composition
    morphism2 = CapabilityMorphism(
        source_capability=cap_b,
        target_capability=cap_c,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: len(x) > 3,
        fidelity=0.8,
    )
    
    composed = morphism.compose(morphism2)
    assert abs(composed.fidelity - 0.72) < 1e-10, f"Expected 0.72, got {composed.fidelity}"
    assert composed.source_capability == cap_a
    assert composed.target_capability == cap_c
    print("  ✓ CapabilityMorphism composition")
    
    # TransferEngine
    engine = TransferEngine()
    engine.register_morphism(morphism)
    engine.register_morphism(morphism2)
    
    transfer = engine.execute_transfer('A', 'B', 42)
    assert transfer.success
    assert transfer.target_output == '42'
    assert transfer.fidelity_achieved == 0.9
    print("  ✓ TransferEngine execution")
    
    # Failed transfer
    failed = engine.execute_transfer('A', 'NonExistent', 42)
    assert not failed.success
    assert failed.fidelity_achieved == 0.0
    print("  ✓ TransferEngine handles missing morphism")
    
    # CrossFacultyTransferEngine
    cross_engine = CrossFacultyTransferEngine()
    result = cross_engine.execute_cross_transfer('test_a', 'test_b', 'input')
    assert not result.success  # No registered transfer
    print("  ✓ CrossFacultyTransferEngine handles missing transfer")
    
    # Transfer registry
    from Core.mathematics.transfer_learning import transfer_registry
    morph = CapabilityMorphism(
        source_capability=cap_a,
        target_capability=cap_b,
        direction=TransferDirection.BACKWARD,
        transfer_function=lambda x: int(x),
        fidelity=0.85,
    )
    transfer_registry.register(morph)
    retrieved = transfer_registry.get('A', 'B')
    assert retrieved is not None
    assert retrieved.direction == TransferDirection.BACKWARD
    print("  ✓ TransferRegistry")
    
    print("Transfer Learning: ALL TESTS PASSED\n")


def test_recursive_architecture():
    """Test recursive architecture: seed within seed, tree within tree."""
    print("Testing Recursive Architecture...")
    
    # Seed
    seed = Seed(essence='test', generation=0)
    assert seed.essence == 'test'
    assert seed.generation == 0
    assert seed.metadata == {}
    print("  ✓ Seed")
    
    # Seed germination
    child = seed.germinate()
    assert child.generation == 1
    assert child.essence == 'test'
    print("  ✓ Seed germination")
    
    # Node
    node = Node(data='value')
    child_node = Node(data='child')
    node.add_child(child_node)
    assert len(node.children) == 1
    assert node.children[0].data == 'child'
    assert node.parent is None
    assert child_node.parent == node
    print("  ✓ Node tree structure")
    
    # Tree
    tree = Tree(root=Node(data='root'))
    tree.root.add_child(Node(data='child1'))
    tree.root.add_child(Node(data='child2'))
    assert len(tree.root.children) == 2
    print("  ✓ Tree")
    
    # FractalFaculty (atomic)
    faculty = FractalFaculty(name='Math', capability='calculate', core='arithmetic')
    assert faculty.is_atomic
    assert faculty.name == 'Math'
    assert faculty.capability == 'calculate'
    assert faculty.core == 'arithmetic'
    print("  ✓ FractalFaculty (atomic)")
    
    # FractalFaculty (composite)
    composite_faculty = FractalFaculty(
        name='Physics',
        capability='simulate',
        core='mechanics',
        sub_faculties=[faculty],
    )
    assert not composite_faculty.is_atomic
    assert len(composite_faculty.sub_faculties) == 1
    print("  ✓ FractalFaculty (composite)")
    
    # FractalMonad
    fm = FractalMonad(value=5, context={'key': 'value'})
    fm2 = fm.bind(lambda x: FractalMonad(value=x * 2, context={'double': True}))
    assert fm2.value == 10
    assert fm2.context == {'key': 'value', 'double': True}
    assert fm2.recursion_depth == 1
    print("  ✓ FractalMonad bind")
    
    # Unit
    fm3 = fm.unit(7)
    assert fm3.value == 7
    assert fm3.recursion_depth == 0
    print("  ✓ FractalMonad unit")
    
    # Recursion with base case
    def double_until_100(x):
        if x >= 100:
            return FractalMonad(value=x)
        return FractalMonad(value=x * 2)
    
    result = FractalMonad(value=5).recurse(double_until_100, lambda x: x >= 100)
    assert result.value >= 100
    print("  ✓ FractalMonad recurse")
    
    # Y Combinator
    factorial = Y_combinator(lambda f: lambda n: 1 if n == 0 else n * f(n - 1))
    assert factorial(5) == 120
    assert factorial(0) == 1
    print("  ✓ Y combinator")
    
    # Fibonacci via Y combinator
    fib = Y_combinator(lambda f: lambda n: n if n < 2 else f(n-1) + f(n-2))
    assert fib(10) == 55
    print("  ✓ Y combinator (fibonacci)")
    
    # FabricaUltimaSeed
    fabrica = create_fabrica_seed()
    assert fabrica.essence == 'Fabrica Ultima'
    assert fabrica.generation == 0
    print("  ✓ create_fabrica_seed")
    
    # Excelsior
    excelsior = Excelsior(limit=42)
    assert excelsior.limit == 42
    assert excelsior.state == 'dormant'
    print("  ✓ Excelsior")
    
    # FractalExpansion
    expansion = FractalExpansion(depth=3, branching_factor=2)
    assert expansion.depth == 3
    assert expansion.branching_factor == 2
    print("  ✓ FractalExpansion")
    
    print("Recursive Architecture: ALL TESTS PASSED\n")


def test_integration():
    """Test integration of all mathematical components."""
    print("Testing Integration...")
    
    # Create a Fabrica seed with fractal faculty structure
    fabrica = create_fabrica_seed()
    
    # Build a composite faculty using transfer learning
    from Core.events import Capability
    
    math_cap = Capability(name='mathematics', faculty='math', description='', input_contract='problem', output_contract='proof', version='1.0', requires=(), provides=())
    physics_cap = Capability(name='physics', faculty='physics', description='', input_contract='phenomenon', output_contract='model', version='1.0', requires=(), provides=())
    
    # Register transfer from math to physics
    math_to_physics = CapabilityMorphism(
        source_capability=math_cap,
        target_capability=physics_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda proof: f"model_from({proof})",
        fidelity=0.85,
    )
    
    engine = TransferEngine()
    engine.register_morphism(math_to_physics)
    
    transfer = engine.execute_transfer('mathematics', 'physics', 'theorem')
    assert transfer.success
    assert transfer.target_output == 'model_from(theorem)'
    print("  ✓ Math -> Physics transfer")
    
    # Build fractal faculty hierarchy
    math_faculty = FractalFaculty(name='Mathematics', capability='mathematics', core='logic')
    physics_faculty = FractalFaculty(name='Physics', capability='physics', core='mechanics', sub_faculties=[math_faculty])
    
    assert not physics_faculty.is_atomic
    assert len(physics_faculty.sub_faculties) == 1
    print("  ✓ Fractal faculty with transfer")
    
    # Use Y combinator for recursive faculty expansion
    def expand_faculty(faculty, depth):
        if depth == 0:
            return faculty
        return FractalFaculty(
            name=f"{faculty.name}_level{depth}",
            capability=faculty.capability,
            core=faculty.core,
            sub_faculties=[expand_faculty(faculty, depth - 1)],
        )
    
    expanded = expand_faculty(math_faculty, 3)
    assert not expanded.is_atomic
    assert len(expanded.sub_faculties) == 1
    print("  ✓ Recursive faculty expansion")
    
    # Excelsior ascent
    excelsior = Excelsior(limit=1000)
    excelsior.state = 'awakened'
    assert excelsior.state == 'awakened'
    print("  ✓ Excelsior awakening")
    
    
print("Integration: ALL TESTS PASSED\n")


def test_deep_cross_transfer():
    """Test the deep cross-transfer capabilities: Seed within Seed, Tree within Tree."""
    print("Testing Deep Cross-Transfer...")
    
    from Core.mathematics.deep_cross_transfer import (
        TransferSeed, CapabilityTree, MetaTransferLearner,
        FabricaUltimaSynthesizer, ExcelsiorTransferConvergence,
        create_fabrica_transfer_seed, create_excelsior_transfer_system,
        RecursiveTransferPattern, create_recursive_transfer_discovery,
        CrossFacultyMetaTransferEngine, TransferRegistry,
        Capability, TransferDirection, CapabilityMorphism, TransferEngine,
        FractalFaculty, Node
    )
    
    # Create capabilities
    math_cap = Capability(name='mathematics', faculty='math', description='',
        input_contract='problem', output_contract='proof',
        version='1.0', requires=(), provides=())
    physics_cap = Capability(name='physics', faculty='physics', description='',
        input_contract='phenomenon', output_contract='model',
        version='1.0', requires=(), provides=())
    logic_cap = Capability(name='logic', faculty='logic', description='',
        input_contract='premise', output_contract='conclusion',
        version='1.0', requires=(), provides=())
    
    # Test 1: TransferSeed creation and germination
    fabrica_seed = create_fabrica_transfer_seed([math_cap, physics_cap, logic_cap])
    assert fabrica_seed.essence == "FabricaUltima"
    assert len(fabrica_seed.transfer_morphisms) == 6
    assert fabrica_seed.generation == 0
    print("  ✓ TransferSeed creation")
    
    gen1 = fabrica_seed.germinate_transfer()
    gen2 = gen1.germinate_transfer()
    assert gen1.generation == 1
    assert gen2.generation == 2
    assert gen2.max_fidelity() > gen1.max_fidelity() > fabrica_seed.max_fidelity()
    print("  ✓ Seed germination (Seed within Seed)")
    
    # Test 2: Seed grafting
    grafted = fabrica_seed.graft_transfer(gen2)
    assert grafted.total_morphisms() > fabrica_seed.total_morphisms()
    assert len(grafted.sub_seeds) > 0
    print("  ✓ Seed grafting (Tree within Tree)")
    
    # Test 3: CapabilityTree
    root_node = Node(data=math_cap, children=[], parent=None)
    cap_tree = CapabilityTree(root=root_node)
    
    physics_node = cap_tree.add_capability((), physics_cap)
    logic_node = cap_tree.add_capability((), logic_cap)
    
    math_to_physics = CapabilityMorphism(
        source_capability=math_cap, target_capability=physics_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"physics_model({x})",
        fidelity=0.85
    )
    cap_tree.add_transfer_edge((), (0,), math_to_physics)
    
    physics_to_logic = CapabilityMorphism(
        source_capability=physics_cap, target_capability=logic_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"logic_proof({x})",
        fidelity=0.8
    )
    cap_tree.add_transfer_edge((0,), (1,), physics_to_logic)
    
    result = cap_tree.execute_tree_transfer('mathematics', 'logic', 'theorem')
    assert result == 'logic_proof(physics_model(theorem))'
    print("  ✓ CapabilityTree transfer")
    
    # Test 4: MetaTransferLearner
    engine = TransferEngine()
    learner = MetaTransferLearner(transfer_engine=engine)
    
    test_morphism = CapabilityMorphism(
        source_capability=math_cap, target_capability=physics_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"physics({x})",
        fidelity=0.8
    )
    learner.learn_from_experience(test_morphism, "theorem", "physics(theorem)", 0.9)
    assert len(learner.experience_buffer) == 1
    print("  ✓ MetaTransferLearner experience recording")
    
    # Test 5: ExcelsiorTransferConvergence
    seed, convergence = create_excelsior_transfer_system([math_cap, physics_cap, logic_cap])
    assert convergence.excelsior.state == 'dormant'
    
    def simple_generator():
        current = seed
        for _ in range(10):
            yield current
            current = current.germinate_transfer()
    
    limit_seed = convergence.converge_transfer(simple_generator)
    # Option A dynamics: f * (1 + 0.1 f) grows without an artificial ceiling,
    # so finite iteration must report divergence rather than fake convergence.
    assert convergence.excelsior.state == 'diverged'
    assert limit_seed.generation >= 9
    print("  ✓ ExcelsiorTransferConvergence")
    
    # Test 6: RecursiveTransferPattern
    base_morphism = CapabilityMorphism(
        source_capability=math_cap, target_capability=physics_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"base({x})",
        fidelity=0.8
    )
    pattern = RecursiveTransferPattern(base_morphism, depth=2)
    expanded = pattern.expand(fabrica_seed)
    assert len(expanded.sub_seeds) == 2
    contracted = pattern.contract(expanded)
    assert len(contracted.transfer_morphisms) == 1
    print("  ✓ RecursiveTransferPattern expand/contract")
    
    # Test 7: Recursive transfer discovery with Y combinator
    engine.register_morphism(CapabilityMorphism(
        source_capability=math_cap, target_capability=physics_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"physics({x})",
        fidelity=0.8
    ))
    engine.register_morphism(CapabilityMorphism(
        source_capability=physics_cap, target_capability=logic_cap,
        direction=TransferDirection.FORWARD,
        transfer_function=lambda x: f"logic({x})",
        fidelity=0.8
    ))
    
    discover = create_recursive_transfer_discovery(engine, max_depth=3)
    discovered = discover('mathematics', 'logic')
    assert discovered is not None
    print("  ✓ Recursive transfer discovery (Y combinator)")
    
    print("Deep Cross-Transfer: ALL TESTS PASSED\n")




def main():
    """Run all tests."""
    print("=" * 60)
    print("FABRICA ULTIMA MATHEMATICAL FOUNDATIONS - TEST SUITE")
    print("=" * 60)
    print()
    
    test_category_theory()
    test_type_theory()
    test_transfer_learning()
    test_recursive_architecture()
    test_integration()
    
    print("=" * 60)
    print("ALL TESTS PASSED - FABRICA ULTIMA MATHEMATICAL FOUNDATIONS VERIFIED")
    print("=" * 60)
    print()
    print("Seed within a seed, tree within a tree.")
    print("Cross-transfer of capabilities, meta-learning across faculties.")
    print("Fabrica Ultima, Excelsior.")


class MathematicsTests(unittest.TestCase):
    """Discovered wrappers; assertions inside each function remain authoritative."""

    def test_category_theory(self):
        test_category_theory()

    def test_type_theory(self):
        test_type_theory()

    def test_transfer_learning(self):
        test_transfer_learning()

    def test_recursive_architecture(self):
        test_recursive_architecture()

    def test_integration(self):
        test_integration()

    def test_deep_cross_transfer(self):
        test_deep_cross_transfer()


if __name__ == '__main__':
    unittest.main()
