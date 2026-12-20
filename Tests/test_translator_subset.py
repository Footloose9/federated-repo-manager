"""Phase 2 translator bridge guard: the 9-term UD-R010 subset must pass all
deterministic cold-QA classes (definition recall, relation lookup, identity
same/distinct, fail-closed abstention, round-trip integrity)."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from Core.translator_subset import run_cold_qa


def test_translator_subset_cold_qa():
    out = run_cold_qa()
    assert out["passed"] == out["total"], f"cold-QA failures: {out['failures']}"
    assert out["total"] >= 60


if __name__ == "__main__":
    test_translator_subset_cold_qa()
    print("TRANSLATOR SUBSET GUARD PASS")
