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

# PPD PHASE 4: Process fourth faculty chunk
print('=== PPD PHASE 4: Fourth Faculty Chunk ===')
print('Processing: quarantine category (isolated/flagged components)\n')

result = engine.run_assimilation_cycle(categories=['quarantine'])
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

# Check reconciliation state after phase 4
changes = god.get_recent_changes()
print(f'Recent changes after Phase 4: {len(changes)} items')
if changes:
    print(f'  Most recent: {changes[0]}')

print('\n=== PPD PHASE 4 COMPLETE ===')
print('Fourth faculty chunk processed successfully')
print('System ready for Phase 5')