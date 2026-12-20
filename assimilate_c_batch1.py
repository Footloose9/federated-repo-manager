import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_7c38b0e057d9', 'C:_5af39f2885c6', 'C:_8630e205485d', 'C:_c5ff80285ecf', 'C:_ef357c5b251c', 'C:_2b0f5c12aa86', 'C:_1232c3944d69', 'C:_b88f406bb85e', 'C:_e1ebbb61e09b', 'C:_a4e632bc90ab', 'C:_16f2f8f9cde8', 'C:_51cb6455b441', 'C:_9859ac3bbabf', 'C:_8dbb4e506bc5', 'C:_6e1c91454f11', 'C:_9d3c23f8e089', 'C:_1d571849c687', 'C:_9668a60e6f91', 'C:_f97cdb8ca19b', 'C:_c24814c378e3']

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