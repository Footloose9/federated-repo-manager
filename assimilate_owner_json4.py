import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_8c966ff2e6fb', 'C:_140afb4c7b01', 'C:_1beb16ad0294', 'C:_a500a04ee8ce', 'C:_6a1bbbd3364c', 'C:_54d336b80e30', 'C:_492f82f0d839', 'C:_e452433b5c2b', 'C:_f4165736b6f4', 'C:_8d6b96297f22']

god = GodModeContinuous(enable_reconciliation_engine=False)
god.load_state()
print("Loaded", len(god.catalog.components), "components")

for comp_id in ids:
    comp = god.catalog.components.get(comp_id)
    if comp:
        print("Assimilating:", comp.path)
        result = god.engine.process_component(comp)
        action = result["action"]
        ext = result["capabilities"]["capabilities_extracted"]
        new = result["capabilities"]["capabilities_new"]
        print("  ->", action, "extracted=", ext, "new=", new)
        god._persist_component(comp)
    else:
        print("Component", comp_id, "not found")

god.save_state()
print("Done")