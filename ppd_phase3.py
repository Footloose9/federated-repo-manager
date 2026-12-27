from god_mode_continuous import DeepEstateScanner, DeepAssimilationEngine, GodModeContinuous

# Initialize scanner and scan
scanner = DeepEstateScanner(roots=['C:/Users/iamhu/FabricaUltima'])
scanner.scan_all()
catalog = scanner.catalog

# Initialize god mode WITH reconciliation engine
god = GodModeContinuous(enable_reconciliation_engine=True)
god.load_state()

engine = DeepAssimilationEngine(
    catalog=catalog,
    god_mode_ref=god,
    reconciliation_engine=god.reconciliation_engine,
)

# PPD PHASE 3: Process third faculty chunk
print('=== PPD PHASE 3: Third Faculty Chunk ===')
print('Processing: documentation category (reference guides)\n')

result = engine.run_assimilation_cycle(categories=['documentation'])
print(f'Assimilated: {result["assimilated"]}')
print(f'Retired: {result["retired"]}')
print(f'Capabilities indexed: {len(engine.capability_assimilator.capability_index)}')

# Show some sample capabilities
caps = list(engine.capability_assimilator.capability_index.values())[:3]
print('\nSample capabilities:')
for cap in caps:
    print(f'  Type: {cap.get("type", "N/A")}')
    print(f'  Name: {cap.get("name", "N/A")}')
    print(f'  Fingerprint: {cap.get("fingerprint", "N/A")[:16]}...')
    print()

# Check reconciliation state after phase 3
changes = god.get_recent_changes()
print(f'Recent changes after Phase 3: {len(changes)} items')
if changes:
    print(f'  Most recent: {changes[0]}')

print('\n=== PPD PHASE 3 COMPLETE ===')
print('Third faculty chunk processed successfully')
print('System ready for Phase 4')