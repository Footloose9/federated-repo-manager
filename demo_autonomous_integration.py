#!/usr/bin/env python3
"""
Fabrica Ultima — Autonomous Integration Demo

Demonstrates the complete autonomous integration pipeline:
1. Estate scanning and capability extraction
2. Transfer morphism construction
3. Excelsior convergence
4. Recursive transfer discovery
5. Cross-faculty synthesis
6. Meta-learning accumulation

This is the "glory chasing, monster slaying, treasure acquiring" demo.
"""

import sys
from pathlib import Path
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent))

from Core.autonomous_integration import (
    create_autonomous_engine,
    AutonomousReconciliationEngine,
    EstateScanner,
    CapabilityExtractor,
    MorphismBuilder,
    ReconciliationResult
)
from Core.mathematics.deep_cross_transfer import (
    create_fabrica_transfer_seed,
    create_excelsior_transfer_system,
    create_recursive_transfer_discovery,
    FabricaUltimaSynthesizer,
    MetaTransferLearner,
    Capability,
    CapabilityMorphism
)
from Core.mathematics.transfer_learning import TransferEngine, TransferRegistry
from Core.mathematics.recursive_architecture import FractalFaculty
from Core.events import EventBus, EventKind, Event


def demo_estate_scanning():
    """Demo: Scan the estate and show discovered components."""
    print("\n" + "="*60)
    print("  DEMO 1: ESTATE SCANNING")
    print("="*60)
    
    scanner = EstateScanner([str(Path(__file__).resolve().parent / 'Core')])
    components = scanner.scan()
    
    print(f"\nDiscovered {len(components)} components:")
    by_type = {}
    for path, comp in components.items():
        by_type.setdefault(comp.type, []).append(comp)
    
    for ctype, comps in by_type.items():
        print(f"\n  {ctype.upper()} ({len(comps)}):")
        for c in comps:
            caps = ', '.join(c.capabilities[:5])
            print(f"    • {c.name:30s} [{caps}]")
    
    return components


def demo_capability_extraction(components):
    """Demo: Extract mathematical capabilities from components."""
    print("\n" + "="*60)
    print("  DEMO 2: CAPABILITY EXTRACTION")
    print("="*60)
    
    scanner = EstateScanner([str(Path(__file__).resolve().parent / 'Core')])
    scanner.components = components
    extractor = CapabilityExtractor(scanner)
    caps_map = extractor.extract_all()
    
    print(f"\nExtracted {len(caps_map)} capabilities:")
    for path, cap in caps_map.items():
        print(f"  • {cap.name:30s} | faculty={cap.faculty:15s} | requires={len(cap.requires)} provides={len(cap.provides)}")
    
    return caps_map


def demo_transfer_morphisms(caps_map):
    """Demo: Build transfer morphisms between capabilities."""
    print("\n" + "="*60)
    print("  DEMO 3: TRANSFER MORPHISM CONSTRUCTION")
    print("="*60)
    
    engine = TransferEngine()
    for cap in caps_map.values():
        engine.register_capability(cap)
    
    builder = MorphismBuilder(engine)
    capabilities = list(caps_map.values())
    
    dep_count = builder.build_from_dependencies(capabilities)
    sem_count = builder.build_semantic_morphisms(capabilities)
    
    print(f"\nDependency morphisms: {dep_count}")
    print(f"Semantic morphisms:   {sem_count}")
    print(f"Total morphisms:      {dep_count + sem_count}")
    
    print("\nSample morphisms:")
    for cap in capabilities[:5]:
        morphisms = engine.find_morphisms(cap.name, "")
        for m in morphisms[:3]:
            print(f"  {m.source_capability.name} → {m.target_capability.name} "
                  f"({m.direction.name}, fidelity={m.fidelity:.2f})")
    
    return engine


def demo_excelsior_convergence():
    """Demo: Run Excelsior convergence on core capabilities."""
    print("\n" + "="*60)
    print("  DEMO 4: EXCELSIOR CONVERGENCE")
    print("="*60)
    
    core_caps = [
        Capability(name="mathematics", faculty="math", input_contract="", output_contract="", description="", version="1.0", requires=(), provides=()),
        Capability(name="physics", faculty="physics", input_contract="", output_contract="", description="", version="1.0", requires=(), provides=()),
        Capability(name="logic", faculty="logic", input_contract="", output_contract="", description="", version="1.0", requires=(), provides=()),
        Capability(name="computation", faculty="computation", input_contract="", output_contract="", description="", version="1.0", requires=(), provides=()),
        Capability(name="transfer_learning", faculty="transfer", input_contract="", output_contract="", description="", version="1.0", requires=(), provides=()),
    ]
    
    seed, convergence = create_excelsior_transfer_system(core_caps)
    
    def seed_gen():
        current = seed
        for i in range(15):
            yield current
            current = current.germinate_transfer()
    
    limit_seed = convergence.converge_transfer(seed_gen)
    
    print(f"\nInitial declared fidelity: {seed.max_fidelity():.4f}")
    print(f"Declared seed fidelity: {limit_seed.max_fidelity():.4f}")
    
    return seed, convergence, limit_seed


def demo_recursive_discovery(engine):
    """Demo: Recursive discovery of transfer paths."""
    print("\n" + "="*60)
    print("  DEMO 5: RECURSIVE TRANSFER DISCOVERY")
    print("="*60)
    
    discovery = create_recursive_transfer_discovery(engine, max_depth=5)
    
    caps = list(engine.capability_index.keys())
    print(f"\nDiscovering paths between {len(caps)} capabilities...")
    
    found = 0
    for i, src in enumerate(caps[:5]):
        for tgt in caps[i+1:6]:
            morphism = discovery(src, tgt)
            if morphism:
                print(f"  {src} → {tgt}: fidelity={morphism.fidelity:.3f}")
                found += 1
    
    print(f"\nFound {found} provisional transfer paths")
    return discovery


def demo_cross_faculty_synthesis():
    """Demo: Synthesize cross-faculty capabilities."""
    print("\n" + "="*60)
    print("  DEMO 6: CROSS-FACULTY SYNTHESIS")
    print("="*60)
    
    engine = TransferEngine()
    meta_learner = MetaTransferLearner(engine)
    
    faculty_root = FractalFaculty(
        name="demo_root",
        capability="demo_synthesis",
        core="demo_core",
        sub_faculties=[],
        transfer_morphisms=[],
        generation=0
    )
    registry = TransferRegistry()
    synthesizer = FabricaUltimaSynthesizer(faculty_root, registry, meta_learner)
    
    faculty_names = ["math", "physics", "logic", "computation", "transfer"]
    result = synthesizer.synthesize_cross_faculty_capability(faculty_names)
    
    if result:
        print(f"\nSynthesized capability: {result.name}")
        print(f"Faculty: {result.faculty}")
        print(f"Requires: {result.requires}")
        print(f"Provides: {result.provides}")
        print(f"Description: {result.description}")
    else:
        print("\nSynthesis returned None (no compatible morphisms found)")
    
    return result


def demo_full_autonomous_engine():
    """Demo: Run the complete autonomous engine."""
    print("\n" + "="*60)
    print("  DEMO 7: FULL AUTONOMOUS RECONCILIATION ENGINE")
    print("="*60)
    
    # Demo is discovery only; keep its output separate from production attainment.
    with tempfile.TemporaryDirectory() as tmp:
        engine = create_autonomous_engine(
            [str(Path(__file__).resolve().parent / 'Core')],
            ledger_path=str(Path(tmp) / 'demo_cycles.jsonl'))
        results = engine.run_autonomous()
        for result in results:
            print('Assessment:', result.assessment)
            print('Behavioral fidelity:', result.excelsior_fidelity if result.excelsior_fidelity is not None else 'UNMEASURED')
    print('Final engine status:', engine.get_status())
    
    return engine, results


if __name__ == "__main__":
    print("╔══════════════════════════════════════════════════════════════╗")
    print("║  FABRICA ULTIMA — AUTONOMOUS INTEGRATION DEMO               ║")
    print("║  Glory Chasing • Monster Slaying • Treasure Acquiring       ║")
    print("╚══════════════════════════════════════════════════════════════╝")
    
    components = demo_estate_scanning()
    caps_map = demo_capability_extraction(components)
    transfer_engine = demo_transfer_morphisms(caps_map)
    seed, convergence, limit_seed = demo_excelsior_convergence()
    discovery = demo_recursive_discovery(transfer_engine)
    synthesis = demo_cross_faculty_synthesis()
    full_engine, results = demo_full_autonomous_engine()
    
    print("\n" + "="*60)
    print("  DEMONSTRATIONS COMPLETE — DISCOVERY AND RESEARCH ONLY")
    print("="*60)
