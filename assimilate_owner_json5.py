import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_75e5ad2435d1', 'C:_e100a79b24c7', 'C:_c15241a544ec', 'C:_8121e1d75f49', 'C:_17ed268d8513', 'C:_60c8dafd3d24', 'C:_1cdd1cddace2', 'C:_39e9c9bc1bad', 'C:_360b21e59cb7', 'C:_a1772c32e920']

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