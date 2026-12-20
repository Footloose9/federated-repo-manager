import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = ['C:_c0e08401f07b', 'C:_4d8b3000a09b', 'C:_0ee5a164abe0', 'C:_f7050cb5be37', 'C:_773b35ece57d', 'C:_b812950ee1b3', 'C:_655a62db61ee', 'C:_71b89791fa46', 'C:_41f48e8db816', 'C:_8fb9455558ad', 'C:_2224091514e2', 'C:_c2e92a958440', 'C:_0b3e321a3cf6', 'C:_427762ca7e07', 'C:_8f0fa8713c0b', 'C:_fbc109e09234', 'C:_453889bb1255', 'C:_0be0b9200708', 'C:_53b55bb08156', 'C:_a8d4994e261f', 'C:_92fee5df3c10', 'C:_2042e39bb3f8', 'C:_d8754ae8a22a', 'C:_53d1fd6584df', 'C:_75b4afd00f3d', 'C:_7bd8a150a4e3', 'C:_1df64d7c7d30', 'C:_0a08dc591199', 'C:_5b4e9b98e68f', 'C:_20963fb6de48', 'C:_45ad4620dd90', 'C:_3052d3e8052e', 'C:_4a0a02ec8107', 'C:_0ef61389f8cd', 'C:_4dc7bdf95ff9', 'C:_6a4a964c75f6', 'C:_434f85dff362', 'C:_c70f5e910dd6', 'C:_e69a73e630c9']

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