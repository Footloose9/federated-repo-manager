import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_01a0264770f3', 'C:_608781d7dcff', 'C:_a3ab05ca09cc', 'C:_564d04cf8ee3', 'C:_f94b302afe80', 'C:_53619840a8f9', 'C:_a87f3ba65bf6', 'C:_f838b4278baa', 'C:_08535fc4850c', 'C:_f134796fc1ea', 'C:_fd210a9517be', 'C:_4d9b02ddb779', 'C:_ecda3e96bfdc', 'C:_22bde9c9e5f0', 'C:_9144f8e63a33', 'C:_2e1b8aac19df', 'C:_d87a4d684d0c', 'C:_094fbe16eba0', 'C:_89454f2501b2', 'C:_1102241308b8', 'C:_66af4c696fa5', 'C:_698b8dc54e42', 'C:_01cc9886cb53', 'C:_37bb6c3257df', 'C:_3fc615a257b6', 'C:_4c7b115c6a70', 'C:_e5eb96fa9622', 'C:_cf812cd0ab0d', 'C:_8b84bd94dffb', 'C:_6bfe025a7b0d', 'C:_2908434d24f2', 'C:_9df819d4aad2', 'C:_1f2625f49cf5', 'C:_cbd3a0eed940']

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