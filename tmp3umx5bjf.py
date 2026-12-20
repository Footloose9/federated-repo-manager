
import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "C:_af995dff6bc7", "C:_ce984949feba", "C:_3f517fa98274", "C:_ff8dee97a696",
    "C:_d7e608e9cab6", "C:_e631c06ef74a", "C:_9f5cc84ba204",
    "C:_d3861af8b584", "C:_45f471bbf840", "C:_66ff2e802413", "C:_c1b7b8d8a603",
    "C:_0c8197af47dd", "C:_7c66aeb97848", "C:_ede4599ce24d", "C:_9de1bb64432d",
    "C:_ec73c28106bf"
]

god = GodModeContinuous(enable_reconciliation_engine=False)
god.load_state()
print(f"Loaded {len(god.catalog.components)} components")

for comp_id in ids:
    comp = god.catalog.components.get(comp_id)
    if comp:
        print(f"Assimilating: {comp.path}")
        result = god.engine.process_component(comp)
        action = result["action"]
        ext = result["capabilities"]["capabilities_extracted"]
        new = result["capabilities"]["capabilities_new"]
        print(f"  -> {action}, extracted={ext}, new={new}")
        god._persist_component(comp)
    else:
        print(f"Component {comp_id} not found")

god.save_state()
print("Done")
