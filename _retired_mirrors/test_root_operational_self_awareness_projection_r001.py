from __future__ import annotations

import runpy
from pathlib import Path


ADAPTER = Path(__file__).with_name("root_operational_self_awareness_projection_r001.py")


def main() -> int:
    namespace = runpy.run_path(str(ADAPTER), run_name="root_operational_self_awareness_projection_r001_test")
    result = namespace["build_projection"]()

    assert result["status"] == "PASS"
    assert result["same_facts_digest"] is True
    assert result["human_hud"]["facts_digest"] == result["brain_hud"]["facts_digest"]
    assert result["facts"]["capability_inventory"]["status"] == "PASS"
    assert result["facts"]["self_model"]["status"] == "PASS"
    assert result["facts"]["cause_effect_projection"]["status"] == "PASS"
    assert result["facts"]["counterfactual_projection"]["status"] == "PASS"
    assert result["facts"]["counterfactual_projection"]["new_evidence_created"] is False
    assert result["facts"]["causal_projection"]["status"] == "PASS"
    assert result["facts"]["causal_projection"]["relations"][0]["classification"] == "PROVEN"
    assert result["facts"]["root_state"]["cryptographic_currentness"] == "NOT_ESTABLISHED"
    assert result["facts"]["root_state"]["protected_store_mutation"] is False
    assert result["facts"]["next_work"]["eligible"] == "M056_FIXED_SCOPE_SELECTOR_INTEGRATION"
    assert result["human_hud"]["attention_required"] == []
    m056 = next(row for row in result["facts"]["capability_inventory"]["capabilities"] if row["capability_id"] == "M056_READ_SEARCH")
    assert m056["lifecycle_state"] == "VALIDATED"
    assert m056["currentness_state"] == "CURRENT"
    print("ROOT_OPERATIONAL_SELF_AWARENESS_PROJECTION_TEST_PASS")
    print(f"facts_digest={result['facts']['facts_digest']}")
    print(f"capability_inventory_ref={result['brain_hud']['capability_inventory_ref']}")
    print(f"next_work={result['facts']['next_work']['eligible']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
