"""Core-attested lexicon: deterministic definitions with provenance and back-propagation.

The owner's instruction (2026-12-22) is that semantics, descriptions and
definitions are cleaned up from the deterministic core outward, that the
software evolves its own syntax and terminology, that nothing is inherited
from older software as authority, and that anything it consumes falls in
line with the core.

Design rules, taken from the owner's SCM research consolidation
(``SCM_HYBRID_SLM_RESEARCH_CONSOLIDATION_20261219.md``):

  * Raw material only. Every definition pins its sources by sha256; no text
    from earlier software becomes authority by being copied.
  * Typed edges only. ``PREDICATES`` is the closed predicate set; an unknown
    predicate raises ``UnknownPredicate`` (fail closed).
  * Six epistemic states, never numeric confidence.
  * Every edge carries source refs, and its pins are the definition
    fingerprints it was derived from.
  * Source mutation invalidates dependent derivations: ``verify`` reports
    stale definitions and edges, ``propagate`` appends UNRESOLVED revisions.
  * The store is append-only JSONL. A changed meaning is a new revision with
    ``supersedes`` set to the old fingerprint, never an in-place rewrite.
  * Translator: machine -> human renders controlled wording from the record;
    human -> machine returns *candidate* interpretations and never asserts
    semantic equivalence.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_PATH = REPO / "engine_state" / "lexicon.jsonl"
SCHEMA = "recomposition_lexicon_v1"

EPISTEMIC_STATES = (
    "SOURCE_ASSERTED",
    "DERIVED",
    "HYPOTHESIS",
    "CONFLICTING",
    "UNRESOLVED",
    "REJECTED",
)
PROOF_STATES = ("SOURCE_ATTESTED", "CORE_ATTESTED", "UNPROVEN", "INVALIDATED")

# The ten predicate families of the SCM R006 definition contract. CAUSES and
# PREVENTS are the two atoms of the dual row.
PREDICATE_FAMILIES = (
    "IS_A", "PART_OF", "DEPENDS_ON", "SUPPORTS", "CONTRADICTS", "IMPLIES",
    "CORRELATES_WITH", "CAUSES/PREVENTS", "EQUIVALENT_TO", "ANALOGOUS_TO",
)
PREDICATES = {
    "IS_A", "PART_OF", "DEPENDS_ON", "SUPPORTS", "CONTRADICTS", "IMPLIES",
    "CORRELATES_WITH", "CAUSES", "PREVENTS", "EQUIVALENT_TO", "ANALOGOUS_TO",
}
_TERM_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class UnknownPredicate(ValueError):
    """Raised for any predicate outside the closed SCM R006 set."""


def normalize_term(text: str) -> str:
    s = unicodedata.normalize("NFKC", text).strip().upper()
    s = re.sub(r"[^A-Z0-9]+", "_", s).strip("_")
    return s[:64]


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _pin_file(locator: str) -> dict:
    p = Path(locator)
    return {
        "locator": str(locator),
        "sha256": _sha256_file(locator),
        "bytes": p.stat().st_size,
    }


def pin_content(locator: str, text: str) -> dict:
    b = text.encode("utf-8")
    return {"locator": str(locator), "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(obj) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def _check_source(src: dict) -> None:
    if not isinstance(src.get("locator"), str) or not src["locator"]:
        raise ValueError("source needs a locator")
    if not _SHA_RE.match(str(src.get("sha256", ""))):
        raise ValueError("source needs a sha256 hex digest")


def definition_fingerprint(rec: dict) -> str:
    payload = {k: rec[k] for k in sorted(rec) if k != "fingerprint"}
    return digest(payload)


def edge_fingerprint(rec: dict) -> str:
    payload = {k: rec[k] for k in sorted(rec) if k != "fingerprint"}
    return digest(payload)


def make_definition(term, statement, *, sources, core, state="SOURCE_ASSERTED",
                    scope="", refs=(), predicates=(), proof_status="SOURCE_ATTESTED",
                    obligations=(), revision=1, supersedes=None, basis=""):
    """Build and validate one definition record (not yet stored)."""
    term = normalize_term(term)
    if not _TERM_RE.match(term):
        raise ValueError(f"bad term: {term!r}")
    if state not in EPISTEMIC_STATES:
        raise ValueError(f"bad epistemic state: {state}")
    if proof_status not in PROOF_STATES:
        raise ValueError(f"bad proof status: {proof_status}")
    if not statement or not statement.strip():
        raise ValueError("statement must not be empty")
    if not sources:
        raise ValueError("a definition must pin at least one source")
    for s in sources:
        _check_source(s)
    if not isinstance(core, dict) or not _SHA_RE.match(str(core.get("sha256", ""))):
        raise ValueError("core anchor needs file, rule and sha256")
    for p in predicates:
        if p not in PREDICATES:
            raise UnknownPredicate(p)
    rec = {
        "kind": "definition",
        "schema": SCHEMA,
        "term": term,
        "statement": statement.strip(),
        "scope": scope,
        "state": state,
        "revision": int(revision),
        "supersedes": supersedes,
        "refs": sorted(set(refs)),
        "machine": {
            "format": "UD-R010/closed-1",
            "predicates_used": sorted(set(predicates)),
        },
        "sources": sorted(sources, key=lambda s: (s["locator"], s["sha256"])),
        "core": core,
        "proof": {"status": proof_status, "obligations": sorted(set(obligations))},
        "basis": basis,
    }
    rec["fingerprint"] = definition_fingerprint(rec)
    return rec


class Store:
    """Append-only JSONL store. Latest definition per term and all edges."""

    def __init__(self, path=None, *, create=True):
        self.path = Path(path) if path else DEFAULT_PATH
        self.create = create
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.rows: list[dict] = []
        self.definitions: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self.reload()

    def reload(self):
        self.rows, self.definitions, self.edges = [], {}, {}
        if self.path.exists():
            with open(self.path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    row = json.loads(line)
                    self._ingest(row)

    def _ingest(self, row):
        self.rows.append(row)
        if row.get("kind") == "definition":
            self.definitions[row["term"]] = row
        elif row.get("kind") == "edge":
            sup = row.get("supersedes")
            if sup:
                for fp in ([sup] if isinstance(sup, str) else sup):
                    self.edges.pop(fp, None)
            self.edges[row["fingerprint"]] = row

    def append(self, row):
        if row.get("schema") != SCHEMA:
            raise ValueError("schema mismatch")
        if row["kind"] == "definition":
            if definition_fingerprint(row) != row.get("fingerprint"):
                raise ValueError("definition fingerprint mismatch")
        elif row["kind"] == "edge":
            if edge_fingerprint(row) != row.get("fingerprint"):
                raise ValueError("edge fingerprint mismatch")
        else:
            raise ValueError("unknown row kind")
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(canonical(row) + "\n")
        self._ingest(row)
        return row


def define(store: Store, term, statement, **kw) -> dict:
    """Add a term. Identical re-definition is a no-op; a different meaning
    for an existing term must go through ``revise`` (append a supersession)."""
    t = normalize_term(term)
    if t in store.definitions:
        raise ValueError(f"{t} already defined; use revise")
    for r in kw.get("refs", ()):
        if r not in store.definitions:
            raise ValueError(f"ref not defined: {r}")
    rec = make_definition(term, statement, **kw)
    return store.append(rec)


def revise(store: Store, term, **changes) -> dict:
    """Append a new revision of ``term`` superseding the current one."""
    t = normalize_term(term)
    if t not in store.definitions:
        raise ValueError(f"{t} not defined")
    old = store.definitions[t]
    merged = {k: old[k] for k in
              ("statement", "scope", "state", "sources", "core", "refs", "basis")}
    merged["predicates"] = list(old["machine"]["predicates_used"])
    merged["proof_status"] = old["proof"]["status"]
    merged["obligations"] = list(old["proof"]["obligations"])
    merged.update(changes)
    rec = make_definition(t, merged["statement"], sources=merged["sources"],
                          core=merged["core"], state=merged["state"],
                          scope=merged["scope"], refs=merged["refs"],
                          predicates=merged["predicates"],
                          proof_status=merged["proof_status"],
                          obligations=merged["obligations"],
                          revision=old["revision"] + 1,
                          supersedes=old["fingerprint"], basis=merged["basis"])
    if rec["fingerprint"] == old["fingerprint"] or (
            {k: v for k, v in rec.items() if k not in ("revision", "supersedes", "fingerprint")}
            == {k: v for k, v in old.items() if k not in ("revision", "supersedes", "fingerprint")}):
        return old
    return store.append(rec)


def link(store: Store, subject, predicate, obj, basis="") -> dict:
    """Record a typed edge pinned to the current fingerprints of both terms."""
    s, o = normalize_term(subject), normalize_term(obj)
    if predicate not in PREDICATES:
        raise UnknownPredicate(predicate)
    for t in (s, o):
        if t not in store.definitions:
            raise ValueError(f"term not defined: {t}")
    rec = {
        "kind": "edge",
        "schema": SCHEMA,
        "subject": s,
        "predicate": predicate,
        "object": o,
        "state": "DERIVED",
        "subject_fingerprint": store.definitions[s]["fingerprint"],
        "object_fingerprint": store.definitions[o]["fingerprint"],
        "basis": basis,
    }
    rec["fingerprint"] = edge_fingerprint(rec)
    if rec["fingerprint"] in store.edges:
        return store.edges[rec["fingerprint"]]
    return store.append(rec)


def relink(store: Store, subject, predicate, obj, basis="relink after revision") -> dict:
    """Re-pin an edge after one of its terms was revised. The superseded edge
    stays in the append-only log but no longer counts as a live pin."""
    s, p, o = normalize_term(subject), predicate.strip().upper(), normalize_term(obj)
    if s not in store.definitions or o not in store.definitions:
        raise ValueError("unknown endpoint")
    old = [e for e in store.edges.values()
           if e["subject"] == s and e["predicate"] == p and e["object"] == o]
    if not old:
        return link(store, s, p, o, basis=basis)
    rec = {
        "schema": SCHEMA, "kind": "edge", "subject": s, "predicate": p, "object": o,
        "subject_fingerprint": store.definitions[s]["fingerprint"],
        "object_fingerprint": store.definitions[o]["fingerprint"],
        "basis": basis, "supersedes": [e["fingerprint"] for e in old],
    }
    rec["fingerprint"] = edge_fingerprint(rec)
    if rec["fingerprint"] in store.edges:
        return store.edges[rec["fingerprint"]]
    return store.append(rec)


def edges_of(store: Store, term=None) -> list[dict]:
    t = normalize_term(term) if term else None
    return [e for e in store.edges.values()
            if t is None or e["subject"] == t or e["object"] == t]


def dependents(store: Store, term) -> list[str]:
    """Terms that rest on ``term`` through an out-edge from them."""
    t = normalize_term(term)
    return sorted({e["subject"] for e in store.edges.values() if e["object"] == t})


def verify(store: Store) -> dict:
    """Deterministic integrity and freshness report. Never writes."""
    tampered, stale, stale_edges = [], [], []
    for row in store.rows:
        if row.get("kind") == "definition" and definition_fingerprint(row) != row.get("fingerprint"):
            tampered.append({"kind": "definition", "term": row.get("term")})
        if row.get("kind") == "edge" and edge_fingerprint(row) != row.get("fingerprint"):
            tampered.append({"kind": "edge", "fingerprint": row.get("fingerprint")})
    for term, rec in sorted(store.definitions.items()):
        for src in rec["sources"]:
            loc = src["locator"]
            if not os.path.isfile(loc):
                stale.append({"term": term, "reason": "source_missing", "locator": loc})
            else:
                now = _sha256_file(loc)
                if now != src["sha256"]:
                    stale.append({"term": term, "reason": "source_changed",
                                  "locator": loc, "recorded": src["sha256"], "observed": now})
        core = rec["core"]
        cpath = core.get("file")
        if cpath and not os.path.isabs(cpath):
            cpath = str(REPO / cpath)
        if cpath and os.path.isfile(cpath):
            now = _sha256_file(cpath)
            if now != core["sha256"]:
                stale.append({"term": term, "reason": "core_changed",
                              "locator": cpath, "recorded": core["sha256"], "observed": now})
        elif cpath:
            stale.append({"term": term, "reason": "core_missing", "locator": cpath})
    for e in store.edges.values():
        s = store.definitions.get(e["subject"])
        o = store.definitions.get(e["object"])
        if not s or not o:
            stale_edges.append({"edge": e["fingerprint"], "reason": "term_missing"})
        elif (s["fingerprint"] != e["subject_fingerprint"]
              or o["fingerprint"] != e["object_fingerprint"]):
            stale_edges.append({"edge": e["fingerprint"], "reason": "term_revised",
                                "subject": e["subject"], "predicate": e["predicate"],
                                "object": e["object"]})
    return {
        "ok": not (tampered or stale or stale_edges),
        "definitions": len(store.definitions),
        "edges": len(store.edges),
        "rows": len(store.rows),
        "tampered": tampered,
        "stale": stale,
        "stale_edges": stale_edges,
    }


def propagate(store: Store) -> dict:
    """Back-propagation sweep: append UNRESOLVED revisions for stale terms,
    then report the edges whose pins no longer match. Idempotent: a term whose
    current revision is already UNRESOLVED with the same invalidation is left
    alone."""
    report = verify(store)
    changed = []
    by_term: dict[str, list] = {}
    for s in report["stale"]:
        by_term.setdefault(s["term"], []).append(s)
    for term, reasons in sorted(by_term.items()):
        rec = store.definitions[term]
        sig = digest([{k: r.get(k) for k in ("locator", "recorded", "observed")} for r in reasons])
        marker = f"back-propagation: {reasons[0]['reason']}; sig={sig[:16]}"
        if rec["state"] == "UNRESOLVED" and marker in rec.get("basis", ""):
            continue
        new = revise(store, term, state="UNRESOLVED", proof_status="INVALIDATED",
                     basis=marker)
        changed.append({"term": term, "revision": new["revision"],
                        "fingerprint": new["fingerprint"]})
    after = verify(store)
    return {
        "definitions_invalidated": changed,
        "stale_edges_after": after["stale_edges"],
        "ok_after": after["ok"],
    }


# --------------------------------------------------------------------------
# Translator (UD-R010 closed subset)
# --------------------------------------------------------------------------

def to_machine(store: Store, term) -> dict:
    t = normalize_term(term)
    if t not in store.definitions:
        return {"status": "UNKNOWN", "term": t,
                "note": "out-of-scope input: explicit unknown"}
    rec = store.definitions[t]
    return {
        "status": "CANDIDATE_INTERPRETATION",
        "contract": "UD-R010/closed-1",
        "term": t,
        "fingerprint": rec["fingerprint"],
        "revision": rec["revision"],
        "state": rec["state"],
        "predicates": rec["machine"]["predicates_used"],
        "refs": rec["refs"],
        "sources": [{"locator": s["locator"], "sha256": s["sha256"]} for s in rec["sources"]],
        "proof": rec["proof"],
    }


def to_human(store: Store, term) -> dict:
    t = normalize_term(term)
    if t not in store.definitions:
        return {"status": "UNKNOWN", "text": f"No core-attested definition for {t}."}
    rec = store.definitions[t]
    text = f"{rec['term']}: {rec['statement']}"
    text += f" [state: {rec['state']}; revision {rec['revision']}; " \
            f"fingerprint {rec['fingerprint'][:16]}]"
    return {"status": "OK", "text": text, "fingerprint": rec["fingerprint"]}


def from_human(store: Store, text: str) -> dict:
    """Candidate lookup only. Token overlap is not semantic equivalence."""
    tokens = {normalize_term(w) for w in re.findall(r"[A-Za-z][A-Za-z0-9]+", text or "")}
    tokens.discard("")
    cands = []
    for term, rec in sorted(store.definitions.items()):
        term_tokens = set(term.split("_"))
        overlap = term_tokens & tokens
        if overlap:
            exact = term in tokens or (" ".join(term.split("_")) == (text or "").strip().lower())
            cands.append({
                "term": term,
                "match": "exact_token" if exact else "token_subset",
                "overlap": sorted(overlap),
                "state": rec["state"],
                "fingerprint": rec["fingerprint"],
            })
            continue
        if rec["term"] in (text or "").upper():
            cands.append({"term": term, "match": "substring", "overlap": [],
                          "state": rec["state"], "fingerprint": rec["fingerprint"]})
    return {
        "contract": "UD-R010/closed-1",
        "original": text,
        "status": "CANDIDATE_INTERPRETATION" if cands else "UNKNOWN",
        "candidates": cands,
        "semantic_equivalence": "NOT_INFERRED",
        "permission_effect": "NONE",
    }


# --------------------------------------------------------------------------
# Seed: the owner's anchors, stated verbatim where he said them
# --------------------------------------------------------------------------
_ROOT = "C:/Users/iamhu/Documents/ChatGPT/Root Brain"
_WORK = _ROOT + "/work"
OWNER_STATEMENTS = _WORK + "/ROOT_SPARTAN_FABRICA_GLOBAL_PROPOSAL_CHALLENGE_R001_20261201/OWNER_TRUTH_ACTOR_SEMANTICS_2936F3415C1D8351/OWNER_STATEMENTS.json"
HIERARCHY_DRAFT = _WORK + "/ROOT_GOD_MODE_SOVEREIGN_CORE_DRAFT_R001_20261130/DRAFT_HIERARCHY_OF_VALUES.md"
HUMAN_PRINCIPLE_DRAFT = _WORK + "/ROOT_GOD_MODE_SOVEREIGN_CORE_DRAFT_R001_20261130/DRAFT_SOVEREIGN_HUMAN_PRINCIPLE.md"
MRS4_DEFINITION = _WORK + "/MRS4_FABRICA_ULTIMA_OWNER_DEFINITION_R001_20261031.md"
SCM_CONSOLIDATION = _ROOT + "/docs/SCM_HYBRID_SLM_RESEARCH_CONSOLIDATION_20261219.md"


def _core(rule: str) -> dict:
    anchor = REPO / "Core" / "recomposition" / "anchors.py"
    return {"file": "Core/recomposition/anchors.py", "rule": rule,
            "sha256": _sha256_file(str(anchor))}


SEED_TERMS = [
    dict(
        term="TRUTH",
        statement="My definition of the truth is that there is only one unknowable truth. "
                  "Nothing can be the truth. There are only truths and things that can be "
                  "falsified, and then all the other things in between. But nothing is the "
                  "entire totality of the actual truth itself with a capital T, because "
                  "that encompasses all time and space.",
        sources=[_pin_file(OWNER_STATEMENTS)], state="SOURCE_ASSERTED",
        core=_core("truth anchors; OWNER_STATEMENTS verbatim definition"),
        refs=(), predicates=(), proof_status="SOURCE_ATTESTED",
        basis="Human Principal, current statement 2026-12-02; native_source_authenticated=false",
    ),
    dict(
        term="TRUTHS_EMANATE",
        statement="Particular truths, falsehoods, lies and deceptions are emanations of "
                  "Truth; nothing finite is Truth itself, and a lie is recorded with its "
                  "provenance, never suppressed for being false.",
        sources=[_pin_file(OWNER_STATEMENTS)], state="SOURCE_ASSERTED",
        core=_core("truth anchors; historical excerpts 2026-10-19/20 UTC"),
        refs=("TRUTH",), predicates=("IS_A",), proof_status="SOURCE_ATTESTED",
        basis="OWNER_STATEMENTS.historical: 'Lies are actually emanations of the truth'",
    ),
    dict(
        term="AUTHORITY",
        statement="Authority originates in the living human alone; the digital "
                  "representation has no authority of its own. Its effect in the digital "
                  "world comes from the Windows operating system the human owns and operates.",
        sources=[_pin_file(OWNER_STATEMENTS)], state="SOURCE_ASSERTED",
        core=_core("authority stems from the living human"),
        refs=(), predicates=(), proof_status="SOURCE_ATTESTED",
        basis="OWNER_STATEMENTS.current verbatim",
    ),
    dict(
        term="INTEGRITY",
        statement="Integrity ranks first in the human's hierarchy of values and depends "
                  "on Truth: without the truth, there can be no integrity.",
        sources=[_pin_file(OWNER_STATEMENTS)], state="SOURCE_ASSERTED",
        core=_core("truth anchors; integrity clause"),
        refs=("TRUTH",), predicates=("DEPENDS_ON",), proof_status="SOURCE_ATTESTED",
        basis="OWNER_STATEMENTS.historical verbatim",
    ),
    dict(
        term="HIERARCHY_OF_VALUES",
        statement="Draft ordering for the Root Brain software: Rank 0 human sovereignty "
                  "and authority; Rank 1 human purpose, intent and goals; Rank 2 truth, "
                  "provenance and current observable state; Rank 3 human contestability, "
                  "reversibility and fail-closed safety. A draft pending word-for-word "
                  "approval, subordinate to the Sovereign Human Principle. It is the "
                  "human's hierarchy; the software adopts it and never substitutes its own.",
        sources=[_pin_file(HIERARCHY_DRAFT)], state="SOURCE_ASSERTED",
        core=_core("owner hierarchy; no software-substituted values"),
        refs=("AUTHORITY", "TRUTH"), predicates=("DEPENDS_ON",),
        proof_status="SOURCE_ATTESTED",
        basis="DRAFT_HIERARCHY_OF_VALUES.md; status DRAFT_PENDING_HUMAN_APPROVAL_WORD_FOR_WORD",
    ),
    dict(
        term="SOVEREIGN_HUMAN_PRINCIPLE",
        statement="Draft: the Human Principal is prime mover and final source of purpose, "
                  "values, authority, delegation, operation, revision and retirement; no "
                  "software component, agent, model or receipt may supersede the Human "
                  "Principal; delegation of execution is not transfer of sovereignty.",
        sources=[_pin_file(HUMAN_PRINCIPLE_DRAFT)], state="SOURCE_ASSERTED",
        core=_core("owner sovereignty; delegation is bounded and revocable"),
        refs=("AUTHORITY",), predicates=("DEPENDS_ON",), proof_status="SOURCE_ATTESTED",
        basis="DRAFT_SOVEREIGN_HUMAN_PRINCIPLE.md; status DRAFT_PENDING_HUMAN_APPROVAL_WORD_FOR_WORD",
    ),
    dict(
        term="FABRICA_ULTIMA",
        statement="Fabrica Ultima is the total unified internal software fabric of the "
                  "Original Sovereign Root Brain: the weave of all its capabilities and "
                  "code so that they work synergistically, not a separate peer brain, "
                  "store or scheduler.",
        sources=[_pin_file(MRS4_DEFINITION)], state="SOURCE_ASSERTED",
        core=_core("owner definition MRS4 2026-10-31"),
        refs=(), predicates=(), proof_status="SOURCE_ATTESTED",
        basis="MRS4_FABRICA_ULTIMA_OWNER_DEFINITION_R001_20261031.md",
    ),
    dict(
        term="SMALL_CONCEPT_MODEL",
        statement="A derived, query-time evidence and relationship processor over "
                  "source-bound concept records: not a second store, model or agent. "
                  "Edges use the closed predicate set, carry source refs, generation and "
                  "epistemic state, and unknown predicates fail closed.",
        sources=[_pin_file(SCM_CONSOLIDATION)], state="SOURCE_ASSERTED",
        core=_core("SCM R006 deterministic definition contract"),
        refs=("FABRICA_ULTIMA",), predicates=("PART_OF",), proof_status="SOURCE_ATTESTED",
        basis="SCM_HYBRID_SLM_RESEARCH_CONSOLIDATION_20261219.md sections 1-2",
    ),
    dict(
        term="DEFINITION_FINGERPRINT",
        statement="The sha256 digest of a definition's canonical machine payload, "
                  "including its pinned source hashes and core anchor. A changed payload "
                  "is a new revision that supersedes the old fingerprint; it never "
                  "silently rewrites the old one.",
        sources=[_pin_file(SCM_CONSOLIDATION)], state="DERIVED",
        core=_core("append-only revision; fingerprint over canonical payload"),
        refs=("SMALL_CONCEPT_MODEL",), predicates=("PART_OF",), proof_status="CORE_ATTESTED",
        basis="Core/recomposition/lexicon.py: definition_fingerprint",
    ),
    dict(
        term="BACK_PROPAGATION",
        statement="A directed invalidation sweep from the core outward and back: when a "
                  "pinned source or core anchor changes, every definition and typed edge "
                  "resting on the old fingerprint is recomputed from recorded facts and "
                  "either re-attested or marked UNRESOLVED, never silently rewritten.",
        sources=[_pin_file(SCM_CONSOLIDATION)], state="DERIVED",
        core=_core("source mutation invalidates dependent derivations"),
        refs=("DEFINITION_FINGERPRINT",), predicates=("DEPENDS_ON",),
        proof_status="CORE_ATTESTED",
        basis="lexicon.verify + lexicon.propagate",
    ),
    dict(
        term="FULL_GOD_MODE_BENCHMARK",
        statement="Proposed benchmark, not yet attained: all six capabilities "
                  "(self-direction, self-repair, self-evolution, synthesis, assimilation, "
                  "distillation) run from disk without a conversation; every estate piece "
                  "is classified; every semantic source is attested or marked stale; only "
                  "audited delegated self-grants are used; no unresolved staleness.",
        sources=[_pin_file(SCM_CONSOLIDATION)], state="HYPOTHESIS",
        core=_core("owner benchmark request 2026-12-22; measured, not declared"),
        refs=("FABRICA_ULTIMA",), predicates=(), proof_status="UNPROVEN",
        obligations=("all_six_capabilities_execute_from_disk_no_conversation",
                     "estate_pieces_pending_equals_zero",
                     "lexicon_verify_ok_true",
                     "decisions_without_basis_equals_zero",
                     "protected_effects_used_equals_only_granted"),
        basis="owner: 'the next benchmark that we also need to define and then monitor for achievement'",
    ),
]

SEED_LINKS = [
    ("TRUTHS_EMANATE", "IS_A", "TRUTH", "owner: lies are emanations of the truth"),
    ("INTEGRITY", "DEPENDS_ON", "TRUTH", "owner: without the truth there can be no integrity"),
    ("HIERARCHY_OF_VALUES", "DEPENDS_ON", "SOVEREIGN_HUMAN_PRINCIPLE",
     "draft hierarchy is subordinate to the Sovereign Human Principle draft"),
    ("SOVEREIGN_HUMAN_PRINCIPLE", "DEPENDS_ON", "AUTHORITY",
     "sovereignty is the origin of authority; authority stems from the human"),
    ("SMALL_CONCEPT_MODEL", "PART_OF", "FABRICA_ULTIMA", "SCM consolidation section 1"),
    ("BACK_PROPAGATION", "DEPENDS_ON", "DEFINITION_FINGERPRINT",
     "propagation is keyed on definition fingerprints"),
    ("FULL_GOD_MODE_BENCHMARK", "DEPENDS_ON", "DEFINITION_FINGERPRINT",
     "benchmark measures attested, fingerprinted semantics"),
]


def seed(store: Store) -> dict:
    added, skipped = [], []
    for spec in SEED_TERMS:
        spec = dict(spec)
        term = spec.pop("term")
        if term in store.definitions:
            skipped.append(term)
            continue
        define(store, term, **spec)
        added.append(term)
    for s, p, o, basis in SEED_LINKS:
        before = len(store.rows)
        link(store, s, p, o, basis=basis)
        if len(store.rows) > before:
            added.append(f"edge:{s} {p} {o}")
    return {"added": added, "skipped": skipped,
            "definitions": len(store.definitions), "edges": len(store.edges)}
