import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "C:_8766230d5510", "C:_40133b2fb73d", "C:_0840caff60bc",
    "C:_0c424c04dd90", "C:_f3b3c09e7435", "C:_98fdceb48cac", "C:_3be806e18bc8",
    "C:_9d4541de04b8", "C:_083c47e3f30c", "C:_993a90d0f082",
    "C:_7d6f6f421fc7", "C:_eb10ed1cc731",
    "C:_85769ed16bd1", "C:_8f4c149b96e9",
]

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
