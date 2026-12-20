"""Regression: render_human must bind the FULL relation set (no [:5] cap) so
UD-R010 round_trip_check holds for concepts with >5 relations.
Found by live-store audit R016: 16/8,607 canonical concepts failed round trip
solely because relations 6..n were dropped by the human renderer."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from Core.concept_model import ConceptDictionary


def _build_multi_relation_dict(n_rel=8):
    d = ConceptDictionary()
    d.ingest_record("t/0", "ZorblatEngine",
                    "ZorblatEngine is the timing core of the Test Rig.")
    for i in range(n_rel):
        d.ingest_record(f"t/{i+1}", "ZorblatEngine",
                        f"ZorblatEngine supports component{i} in the Test Rig.")
    return d


def test_round_trip_with_more_than_five_relations():
    d = _build_multi_relation_dict(8)
    m = d.render_machine("zorblatengine")
    assert m["definition"], "canonical definition must exist"
    assert len(m["relations"]) > 5, f"fixture must have >5 relations, got {len(m['relations'])}"
    h = d.render_human("zorblatengine")
    for rel in m["relations"]:
        frag = f"{rel['predicate'].lower().replace('_', ' ')} {rel['object']}"
        assert frag in h, f"relation {frag!r} missing from human render"
    assert d.round_trip_check("zorblatengine"), "round trip must hold for >5 relations"


def test_from_dict_rekeys_unnormalized_legacy_keys():
    """Legacy stores carried trailing-whitespace keys unreachable via
    normalize_term lookup (live audit R016: 326 such keys, 15 with canonical
    definitions). from_dict must re-key and merge deterministically."""
    d = _build_multi_relation_dict(1)
    blob = d.to_dict()
    k = next(k for k, v in blob["entries"].items() if v.get("canonical"))
    entry = blob["entries"].pop(k)
    entry["identity"]["normalized"] = k + " "  # legacy corruption
    blob["entries"][k + " "] = entry
    restored = ConceptDictionary.from_dict(blob)
    assert k + " " not in restored.entries
    assert k in restored.entries
    assert restored.render_machine(k)["definition"]
    assert restored.round_trip_check(k)


if __name__ == "__main__":
    test_round_trip_with_more_than_five_relations()
    test_from_dict_rekeys_unnormalized_legacy_keys()
    print("ROUND-TRIP REGRESSION PASS")
