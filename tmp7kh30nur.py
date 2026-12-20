
import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")
from god_mode_continuous import GodModeContinuous

ids = [
    "R:_fbb15257ca63", "R:_f8662da6ce88", "R:_e8faedd040f7", "R:_e8979e3593c3",
    "R:_e204eb7e6004", "R:_d79f07ab7272", "R:_bc489a148eb0", "R:_bb91f7554617",
    "R:_b3dc7697053c", "R:_b1b04f05ba70", "R:_a5f89a1eb2bb", "R:_949086ed0bcd",
    "R:_7b66adcf5997", "R:_6143c90223c2", "R:_5ca65ba98f6a"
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
