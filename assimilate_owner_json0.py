import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_6389a3be2d1b', 'C:_1202ad9bbd36', 'C:_027c43db6a19', 'C:_ba727e162c0a', 'C:_628ab240baae', 'C:_f95959d433b9', 'C:_0fb343ed970d', 'C:_cbe43da60953', 'C:_e86ab95a7ff2', 'C:_9a6a66b23fb0']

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