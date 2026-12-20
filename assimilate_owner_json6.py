import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_94a8e5bcfb29', 'C:_bcff976b59bf', 'C:_c299c3d2c7bd', 'C:_f966b87501c0', 'C:_d52f7503c8b5', 'C:_8fbf055e462d', 'C:_5fca26dc17ff', 'C:_2d0cd8e3322b', 'C:_0c6ac954f049', 'C:_6104204d1263']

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