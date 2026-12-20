
import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "R:_fb1015dcbb85",  # Faculties_god_mode_faculty.py
    "R:_de03d364de7b",  # treasure_monster_ledger.jsonl
    "R:_f71ea4f05047",  # Spartan300OwnerSourceConvergence
    "R:_c396667ab9a9",  # StandingAdaptiveContextR050
    "R:_780c7049dfd8",  # SuccessorLifecycleR026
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
