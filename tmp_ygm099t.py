
import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "C:_de710487c489",  # god_mode_state.json
    "C:_1fc911095908",  # R002_INTEGRATION_PLAN.md
    "C:_f43e2dad39bf",  # API_FUNDING_ROUTE_SEPARATION_V1.md
    "C:_2136bc54d388",  # CONNECTOR_MCP_CONSOLIDATION_20261213.md
    "C:_b6f552a5e93d",  # FABRICA_ULTIMA_MASTER_DESIGN.md
    "C:_846698cca7fb",  # NATIVE_DOMAIN_METHODS.md
    "C:_9139b2555159",  # START_HERE.md
    "C:_2d138c78c700",  # Anima READ_FIRST.md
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
