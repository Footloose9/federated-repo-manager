import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_45ad4620dd90', 'C:_3052d3e8052e', 'C:_4a0a02ec8107', 'C:_0ef61389f8cd', 'C:_4dc7bdf95ff9', 'C:_6a4a964c75f6', 'C:_434f85dff362', 'C:_c70f5e910dd6', 'C:_e69a73e630c9']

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