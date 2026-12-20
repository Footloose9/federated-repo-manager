
import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "C:_1ebf4aab0ca3", "C:_07ea8fd400e9", "C:_faaeec8121ce"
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
