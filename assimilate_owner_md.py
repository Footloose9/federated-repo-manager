import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "C:_0bdd8b0aafec", "C:_2e5f715d7167", "C:_ea005406a143", "C:_e2e48917fc59",
    "C:_74fd52ea7e49", "C:_1ac2fae183bc", "C:_a7931341736e", "C:_306669557eba",
    "C:_5f6d8b60141d", "C:_b27a409ffb2a", "C:_46c97b4a1afd", "C:_42f4af71b43e",
    "C:_7e316ba6d128", "C:_809022302aaf", "C:_f68d6a618f92", "C:_6c2358d5c245",
    "C:_2e86c8f0e6c4", "C:_adfa70958298", "C:_33ff686bc636", "C:_c09762827503",
    "C:_12c8519074fb", "C:_b0589adc060d", "C:_08a2a2d2922d", "C:_b861d9e09613",
    "C:_fc234ae6b5c8",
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
