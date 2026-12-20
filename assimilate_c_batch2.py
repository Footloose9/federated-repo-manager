import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_8db432353fb7', 'C:_e1a76da740d3', 'C:_3f7948b4a1f9', 'C:_8a83fcbeadc0', 'C:_aec9141a3fc2', 'C:_e3d3c4755966', 'C:_c30865b74978', 'C:_fe40aafc1535', 'C:_a0055dae568b', 'C:_55ad0d849967', 'C:_9d17865baa89', 'C:_f1a8d4f48ae2', 'C:_d83d9f11e28c', 'C:_ad9cfee1d32a', 'C:_ab9f529e2481', 'C:_56c1b691085f', 'C:_1175766a29d2', 'C:_4d0a1dcb5b9f', 'C:_ceecbda81fcd', 'C:_3f5169df1153']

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