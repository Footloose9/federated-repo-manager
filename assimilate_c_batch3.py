import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_225eab4c2c5e', 'C:_93ddeebc7046', 'C:_c19e4a8d84aa', 'C:_e4625cf65505', 'C:_20edc21fbe52', 'C:_e2a84bb2d342', 'C:_cbb3d4d33904', 'C:_658d186c59bd', 'C:_9e9902c35472', 'C:_eb861c4fb3b7', 'C:_c0cd266372b8', 'C:_d62b3ba43054', 'C:_487d6e339004', 'C:_cf1be6a82600', 'C:_0a20700804b9', 'C:_d8a3679a4041', 'C:_6457148e90de', 'C:_2ae2eb111658', 'C:_5b78a238740e', 'C:_235f87a82977']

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