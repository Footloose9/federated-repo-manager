import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "C:_b4363ec32b53",  # test_clean_inheritance.py
    "C:_e6ce2a2ad098",  # test_composition.py
    "C:_7d2a045e72e5",  # test_content_store.py
    "C:_62223e99b426",  # test_coordination.py
    "C:_b7ca71cbc79f",  # test_cyclops.py
    "C:_a363784ac0ee",  # test_event_delivery.py
    "C:_4f66bd6d9e7b",  # test_executor.py
    "C:_95e277eea3a3",  # test_gadfly.py
    "C:_493d2cde9b04",  # test_governor.py
    "C:_8d68951f9c24",  # test_librarian.py
    "C:_61f32eea8347",  # test_lifecycle.py
    "C:_30178d601184",  # test_mathematics.py
    "C:_87a3e8caf88e",  # test_mediator.py
    "C:_0a4af52c10aa",  # test_pneuma_continuity.py
    "C:_e86d840e43c8",  # test_ppd.py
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
