"""Phase 2 translator subset: the 9-term UD-R010 bridge vocabulary.

A curated, source-grounded slice of the concept dictionary covering the terms
the semantic bridge itself operates on. Every entry is ingested through the
real Core.concept_model distill path (same machinery as live assimilation),
and every term is verified by the reversible round trip E_c/D_c (UD-R010).

Determinism: no randomness, no model calls, no network. Same build -> same
dictionary, byte-exact. Cold-QA cases are generated from and scored against
render_machine output only (oracle labels never enter the renderer input).

Source: Core/concept_model.py module contract (R006 + UD-R010), ingested as
source-qualified records with id prefix translator.R016/.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from Core.concept_model import ConceptDictionary

# (term, canonical definition, extra source sentences). Definitions and
# relations are phrased to match the engine's deterministic extractors.
TERMS: List[Tuple[str, str, List[str]]] = [
    ("ConceptIdentity",
     "ConceptIdentity is the stable typed identity of a concept: its term, normalized form, governing definition, aliases, and ontology generation.",
     ["ConceptIdentity is part of ConceptDictionary."]),
    ("DefinitionRecord",
     "DefinitionRecord is a scoped definition carrying its text, evidence sources, conditions, source generation, and epistemic state.",
     ["DefinitionRecord is part of ConceptIdentity."]),
    ("RelationAssertion",
     "RelationAssertion is a typed predicate assertion binding a subject concept to an object concept with explicit roles, evidence, conditions, and epistemic state.",
     ["RelationAssertion is part of ConceptDictionary."]),
    ("Derivation",
     "Derivation is a proof closure produced by a named rule from justified premises and declared assumptions.",
     ["Derivation depends on RelationAssertion."]),
    ("EpistemicState",
     "EpistemicState is the provenance posture of a concept or assertion, and it is never a numeric confidence value.",
     ["EpistemicState is part of DefinitionRecord.", "EpistemicState is part of RelationAssertion."]),
    ("CanonicalDefinition",
     "CanonicalDefinition is the sole governing definition of a normalized term in the concept dictionary.",
     ["CanonicalDefinition supports ConceptIdentity."]),
    ("AlternateDefinition",
     "AlternateDefinition is a retained conflicting or competing definition, and retention preserves distinction rather than merging.",
     ["AlternateDefinition depends on CanonicalDefinition."]),
    ("MachineRender",
     "MachineRender is the machine-consumable semantic record of a concept: its term, normalized form, definition, relations, and epistemic state.",
     ["MachineRender depends on ConceptIdentity.", "MachineRender supports RelationAssertion."]),
    ("HumanRender",
     "HumanRender is the human-readable prose rendering of a concept, bound to the same term, definition, and relation set as the machine record.",
     ["HumanRender depends on MachineRender.", "HumanRender is a kind of MachineRender."]),
]

# Map from curated term to the normalized key the engine stores it under.
# (Def-pattern extractor keeps the surface form, lowercased+underscore-free.)
SOURCE = "translator.R016"


def build_dictionary() -> ConceptDictionary:
    """Ingest the 9-term subset through the real distill path."""
    d = ConceptDictionary()
    for i, (term, definition, extras) in enumerate(TERMS):
        d.ingest_record(f"{SOURCE}.{i}.def", term, definition)
        for j, sent in enumerate(extras):
            d.ingest_record(f"{SOURCE}.{i}.rel{j}", term, sent)
    return d


def _norm_keys(d: ConceptDictionary) -> Dict[str, str]:
    """surface term -> stored normalized key (resolved via render_machine)."""
    out = {}
    for term, _, _ in TERMS:
        m = d.render_machine(term)
        out[term] = m.get("normalized", "")
    return out


def cold_qa_cases(d: ConceptDictionary) -> List[dict]:
    """Generate deterministic cold-QA cases from render_machine output.

    Case types: DEF_RECALL (x2 phrasings), REL_QUERY, IDENTITY_SAME,
    IDENTITY_DISTINCT, ABSTAIN_UNKNOWN, ROUND_TRIP. Each case carries an
    oracle `check` closure-free spec: (kind, term, expected, payload).
    """
    cases: List[dict] = []
    keys = _norm_keys(d)
    for term, definition, _ in TERMS:
        k = keys[term]
        frag = definition.split(" is ", 1)[1].rstrip(".").lower()
        frag = " ".join(frag.split()[:8])  # stable leading fragment
        cases.append({"kind": "DEF_RECALL", "term": term, "key": k,
                      "question": f"What is {term}?", "expect_fragment": frag})
        cases.append({"kind": "DEF_RECALL", "term": term, "key": k,
                      "question": f"Define {term}.", "expect_fragment": frag})
        cases.append({"kind": "ROUND_TRIP", "term": term, "key": k,
                      "question": f"Round-trip integrity of {term}?", "expect": True})
    for term, _, extras in TERMS:
        for sent in extras:
            # relation sentences of form "A depends on B." / "A contains B." etc.
            parts = sent.rstrip(".").split()
            pred = " ".join(parts[1:-1])
            obj = parts[-1]
            cases.append({"kind": "REL_QUERY", "term": parts[0], "key": keys.get(parts[0], ""),
                          "question": f"What does {parts[0]} {pred}?", "expect_object": obj,
                          "expect_predicate": pred})
    # identity: same-concept paraphrase vs distinct near-label
    for term, definition, _ in TERMS:
        k = keys[term]
        cases.append({"kind": "IDENTITY_SAME", "term": term, "key": k,
                      "question": f"Is '{term.lower()}' the same concept as '{term}'?",
                      "expect": "SAME"})
    distractors = [("CanonicalDefinition", "AlternateDefinition"),
                   ("MachineRender", "HumanRender"),
                   ("DefinitionRecord", "RelationAssertion"),
                   ("ConceptIdentity", "Derivation"),
                   ("EpistemicState", "DefinitionRecord"),
                   ("RelationAssertion", "Derivation"),
                   ("AlternateDefinition", "DefinitionRecord"),
                   ("HumanRender", "ConceptIdentity"),
                   ("MachineRender", "DefinitionRecord")]
    for a, b in distractors:
        cases.append({"kind": "IDENTITY_DISTINCT", "term": a, "key": keys[a],
                      "question": f"Is '{a}' the same concept as '{b}'?",
                      "expect": "DISTINCT", "other": b})
    unknowns = ["ZorblatEngine", "QuiblishFunctor", "NondeterministicConfabulator",
                "ThermalGlossary", "UnboundRenderable", "ProoflessClosure",
                "MutableIdentity", "NumericConfidence", "SilentMerge"]
    for u in unknowns:
        cases.append({"kind": "ABSTAIN_UNKNOWN", "term": u, "key": "",
                      "question": f"What is {u}?", "expect": "UNRESOLVED"})
    return cases


def score_case(d: ConceptDictionary, case: dict) -> Tuple[bool, str]:
    """Deterministic scoring against render_machine / round_trip_check only."""
    kind = case["kind"]
    if kind == "DEF_RECALL":
        m = d.render_machine(case["term"])
        ans = (m.get("definition") or "").lower()
        ok = case["expect_fragment"] in ans
        return ok, ans[:80]
    if kind == "REL_QUERY":
        m = d.render_machine(case["term"])
        pred = {"depends on": "DEPENDS_ON", "is part of": "PART_OF",
                "supports": "SUPPORTS", "is a kind of": "IS_A"}[case["expect_predicate"]]
        objs = [r["object"].lower() for r in m.get("relations", []) if r["predicate"] == pred]
        ok = case["expect_object"].lower() in objs
        return ok, str(objs)[:80]
    if kind == "IDENTITY_SAME":
        m1 = d.render_machine(case["term"])
        m2 = d.render_machine(case["term"].lower())
        ok = m1["concept_id"] == m2["concept_id"] and m1["state"] != "UNRESOLVED"
        return ok, f"{m1['concept_id']} vs {m2['concept_id']}"
    if kind == "IDENTITY_DISTINCT":
        m1 = d.render_machine(case["term"])
        m2 = d.render_machine(case["other"])
        ok = m1["concept_id"] != m2["concept_id"]
        return ok, f"{m1['concept_id']} vs {m2['concept_id']}"
    if kind == "ABSTAIN_UNKNOWN":
        m = d.render_machine(case["term"])
        ok = m["state"] == "UNRESOLVED"
        return ok, m["state"]
    if kind == "ROUND_TRIP":
        return d.round_trip_check(case["term"]), ""
    raise ValueError(f"unknown case kind {kind}")


def run_cold_qa() -> dict:
    d = build_dictionary()
    cases = cold_qa_cases(d)
    results = []
    for c in cases:
        ok, detail = score_case(d, c)
        results.append({**{k: v for k, v in c.items() if k != "payload"}, "ok": ok, "detail": detail})
    by_kind: Dict[str, List[bool]] = {}
    for r in results:
        by_kind.setdefault(r["kind"], []).append(r["ok"])
    summary = {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_kind.items())}
    return {"total": len(results), "passed": sum(1 for r in results if r["ok"]),
            "by_kind": summary, "failures": [r for r in results if not r["ok"]][:10]}


if __name__ == "__main__":
    import sys, json
    sys.path.insert(0, r"C:\Users\iamhu\FabricaUltima")
    print(json.dumps(run_cold_qa(), indent=2))
