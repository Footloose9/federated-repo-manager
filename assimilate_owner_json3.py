import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_66af4c696fa5', 'C:_698b8dc54e42', 'C:_01cc9886cb53', 'C:_37bb6c3257df', 'C:_3fc615a257b6', 'C:_4c7b115c6a70', 'C:_e5eb96fa9622', 'C:_cf812cd0ab0d', 'C:_8b84bd94dffb', 'C:_6bfe025a7b0d']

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