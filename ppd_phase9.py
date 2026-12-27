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

# PPD PHASE 9: other category (catch-all)
print('=== PPD PHASE 9: other faculty chunk ===')
print('Processing: other category (catch-all/residual components)\n')

result = engine.run_assimilation_cycle(categories=['other'])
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

# Check reconciliation state after phase 9
changes = god.get_recent_changes()
print(f'Recent changes after Phase 9: {len(changes)} items')
if changes:
    print(f'  Most recent: {changes[0]}')

print('\n=== PPD PHASE 9 COMPLETE ===')
print('Other faculty chunk processed successfully')
print('PPD 9-of-9 category sequence COMPLETE')
print('Full dependent sequence from core outward finished')