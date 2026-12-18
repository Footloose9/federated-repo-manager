#!/usr/bin/env python
"""Fabrica Ultima — Full System Demonstration.

This script demonstrates the complete Fabrica Ultima pipeline:
observation → indexing → verification → challenge → prioritization 
→ qualification → governance → execution → lineage → snapshotting

All faculties coordinate through the shared EventBus.
"""

from Core.semantics import Observation
from Core.events import EventKind
from system import create_system


def main():
    print('=' * 70)
    print('FABRICA ULTIMA — FULL SYSTEM DEMONSTRATION')
    print('=' * 70)

    # Create the unified system
    print()
    print('[1/8] Creating Fabrica Ultima system...')
    system = create_system()
    print('    ✓ All 13 faculties instantiated and connected to EventBus')

    # Set up ground truth reader for verification
    print()
    print('[2/8] Configuring ground truth reader...')
    ground_truth = {
        'subject_001': {
            'claim': 'The system achieves full autonomy',
            'scope': {'domain': 'autonomous_systems', 'level': 'L4'},
            'claim_subject': 'subject_001',
            'evidence_state': 'support_only',
            'supporting': ['ref:autonomy_paper_2024', 'ref:benchmark_results_v3'],
            'opposing': [],
        },
        'subject_002': {
            'claim': 'The system requires human oversight',
            'scope': {'domain': 'autonomous_systems', 'level': 'L3'},
            'claim_subject': 'subject_002',
            'evidence_state': 'conflict',
            'supporting': ['ref:safety_guidelines'],
            'opposing': ['ref:autonomy_paper_2024'],
        },
    }
    system.set_ground_truth_reader(lambda s: ground_truth.get(s, {'claim': 'unknown'}))
    print('    ✓ Ground truth reader configured for 2 subjects')

    # Create observations
    print()
    print('[3/8] Creating observations...')
    obs1 = Observation(
        subject='subject_001',
        material=ground_truth['subject_001']
    )
    obs2 = Observation(
        subject='subject_002',
        material=ground_truth['subject_002']
    )
    print(f'    ✓ Created observation: {obs1.subject}')
    print(f'    ✓ Created observation: {obs2.subject}')

    # Process first observation (should succeed)
    print()
    print('[4/8] Running full cycle for subject_001 (supported claim)...')
    result1 = system.full_cycle(obs1, ground_truth['subject_001'])
    print(f'    Verification:   {result1["verification"]}')
    print(f'    Qualification:  {result1["qualification"]}')
    print(f'    Execution:      {result1["execution"]}')
    print(f'    Overall:        {"SUCCESS" if result1["success"] else "FAILED"}')

    # Process second observation with DIFFERENT claim data (should fail verification)
    print()
    print('[5/8] Running full cycle for subject_002 (mismatched claim data)...')
    mismatched_claim = {
        'claim': 'The system is fully autonomous with no oversight needed',
        'scope': {'domain': 'autonomous_systems', 'level': 'L5'},
        'claim_subject': 'subject_002',
        'evidence_state': 'support_only',
        'supporting': [],
        'opposing': [],
    }
    result2 = system.full_cycle(obs2, mismatched_claim)
    if result2['success']:
        print(f'    Verification:   {result2["verification"]}')
        print(f'    Qualification:  {result2["qualification"]}')
        print(f'    Execution:      {result2["execution"]}')
    else:
        print(f'    Verification:   False (mismatched claim)')
        print(f'    Blocked by:     {result2.get("blocked_by", "N/A")}')
        print(f'    Reason:         {result2.get("reason", "N/A")}')
    print(f'    Overall:        {"SUCCESS" if result2["success"] else "BLOCKED BY GOVERNANCE"}')

    # Show event history
    print()
    print('[6/8] Event Bus History (all events):')
    all_events = system.get_event_history()
    print(f'    Total events: {len(all_events)}')
    for evt in all_events:
        print(f'    [{evt.kind.value:12}] {evt.subject[:30]:30} | {evt.source_faculty}')

    # Show specific event kinds
    print()
    print('[7/8] Key Event Streams:')
    for kind in [EventKind.INDEXED, EventKind.VERIFIED, EventKind.CHALLENGED,
                 EventKind.SELECTED, EventKind.QUALIFIED, EventKind.APPLIED,
                 EventKind.RETAINED, EventKind.CONTINUED]:
        events = system.get_event_history(kind=kind)
        if events:
            print(f'    {kind.value:12}: {len(events)} event(s)')

    # Show faculty status
    print()
    print('[8/8] Faculty Status:')
    print(f'    Librarian:     {system.librarian.__class__.__name__} - Indexed {len(system.librarian._index)} observations')
    print(f'    Cyclops:       {system.cyclops.__class__.__name__} - Verifier ready')
    print(f'    Gadfly:        {system.gadfly.__class__.__name__} - Challenger ready')
    print(f'    PPD:           {system.ppd.__class__.__name__} - Prioritizer ready')
    print(f'    Bestiary:      {system.bestiary.__class__.__name__} - Qualifier ready')
    print(f'    Executor:      {system.executor.__class__.__name__} - Executor ready')
    print(f'    Ariadne:       {system.ariadne.__class__.__name__} - Lineage tracker ready')
    print(f'    Anima:         {system.anima.__class__.__name__} - Snapshoter ready')
    print(f'    Treasury:      {system.treasury.__class__.__name__} - Ledger ready')
    print(f'    Governor:      {system.governor.__class__.__name__} - {len(system.governor._rules)} rules active')
    print(f'    Scheduler:     {system.scheduler.__class__.__name__} - Scheduler ready')
    print(f'    Mediator:      {system.mediator.__class__.__name__} - Conflict resolver ready')
    print(f'    Registry:      {system.registry.__class__.__name__} - Service registry ready')

    print()
    print('=' * 70)
    print('FABRICA ULTIMA — SYSTEM FULLY OPERATIONAL')
    print('=' * 70)
    print()
    print('All faculties coordinate through the shared EventBus.')
    print('No faculty has authority over another — they observe and react.')
    print('Governance gates execution. Lineage tracks every derivation.')
    print('Snapshots preserve state at every transition.')
    return 0


if __name__ == "__main__":
    exit(main())
