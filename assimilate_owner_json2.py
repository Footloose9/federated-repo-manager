import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_17e191d43898', 'C:_cddabc517daf', 'C:_b09326bb481b', 'C:_00471af8afdf', 'C:_41f4294f477d', 'C:_35ab8857d313', 'C:_dcca0a7492b2', 'C:_f62f94178eb8', 'C:_4192fc762d0a', 'C:_a80456acfbbd']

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