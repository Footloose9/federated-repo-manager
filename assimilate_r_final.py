import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['R:_4ea03ac1b0e3', 'R:_5b11507a8d76', 'R:_40354b7fc6eb', 'R:_23e78a6fc0c2', 'R:_3764ef69899b']

god = GodModeContinuous(enable_reconciliation_engine=False)
god.load_state()
print("Loaded", len(god.catalog.components), "components")

for comp_id in ids:
    comp = god.catalog.components.get(comp_id)
    if comp:
        print("Assimilating:", comp.path)
        result = god.engine.process_component(comp)
        action = result.get("action", "unknown")
        caps = result.get("capabilities", {})
        ext = caps.get("capabilities_extracted", 0)
        new = caps.get("capabilities_new", 0)
        print("  ->", action, "extracted=", ext, "new=", new)
        god._persist_component(comp)
    else:
        print("Component", comp_id, "not found")

god.save_state()
print("Done")