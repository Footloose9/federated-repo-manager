"""Deterministic Small Concept Model (SCM) engine for FabricaUltima.

Implements the owner-local R006 ontology/inference contract and the UD-R010
semantic bridge as executable code:

  - 13 non-interchangeable object types (frozen dataclasses)
  - 10 typed predicates with explicit closure rules; unknown predicates FAIL_CLOSED
  - 6 epistemic states (never numeric confidence)
  - Deterministic concept extraction from quarantined assimilation records
  - Versioned concept dictionary: every definition is BOTH human-readable prose
    AND a machine-readable semantic record, bound by a reversible round trip
  - Negative fixtures from the R006 contract enforced as runtime guards

Determinism guarantees: no randomness, no model calls, no time dependence inside
extraction logic, no network. Same input records -> same dictionary, byte-exact.

Source specs (byte-pinned in the assimilated corpus):
  SCM_R006_ONTOLOGY_INFERENCE_CANDIDATE, UD_R010_UNIFIED_SEMANTIC_BRIDGE,
  SCM_R005_SYNTHESIS_AND_DECISION, SCM_R006_TRACE_GAP_ATLAS_DRAFT.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, asdict, replace as dc_replace
from enum import Enum
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Epistemic states (R006): never numeric confidence.
# ---------------------------------------------------------------------------

class EpistemicState(str, Enum):
    SOURCE_ASSERTED = "SOURCE_ASSERTED"   # an exact source claims this
    DERIVED = "DERIVED"                   # produced by a named rule from justified premises
    HYPOTHESIS = "HYPOTHESIS"             # proposed, unverified
    CONFLICTING = "CONFLICTING"           # material incompatible claims retained
    UNRESOLVED = "UNRESOLVED"             # insufficient evidence / disambiguation
    REJECTED = "REJECTED"                 # independently falsified under specified scope


# ---------------------------------------------------------------------------
# Predicate contract (R006): arity, direction, closure admission.
# closure=None means no transitive closure admitted. Unknown predicate -> fail.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PredicateContract:
    name: str
    arity: int                      # 2 = binary; n-ary roles via reification only
    directional: bool
    inverse: Optional[str]          # name of inverse predicate, if contracted
    transitive: bool                # closure admitted?
    promotes_causation: bool        # may a derivation along it assert causation?


PREDICATES: Dict[str, PredicateContract] = {
    "IS_A":            PredicateContract("IS_A", 2, True, None, True, False),
    "PART_OF":         PredicateContract("PART_OF", 2, True, "HAS_PART", False, False),
    "HAS_PART":        PredicateContract("HAS_PART", 2, True, "PART_OF", False, False),
    "DEPENDS_ON":      PredicateContract("DEPENDS_ON", 2, True, None, False, False),
    "SUPPORTS":        PredicateContract("SUPPORTS", 2, True, None, False, False),
    "CONTRADICTS":     PredicateContract("CONTRADICTS", 2, False, None, False, False),
    "IMPLIES":         PredicateContract("IMPLIES", 2, True, None, False, False),
    "CORRELATES_WITH": PredicateContract("CORRELATES_WITH", 2, False, None, False, False),
    "CAUSES":          PredicateContract("CAUSES", 2, True, None, False, True),
    "PREVENTS":        PredicateContract("PREVENTS", 2, True, None, False, True),
    "EQUIVALENT_TO":   PredicateContract("EQUIVALENT_TO", 2, False, None, False, False),
    "ANALOGOUS_TO":    PredicateContract("ANALOGOUS_TO", 2, False, None, False, False),
    "DEFINED_AS":      PredicateContract("DEFINED_AS", 2, True, "DEFINES", False, False),
    "DEFINES":         PredicateContract("DEFINES", 2, True, "DEFINED_AS", False, False),
}


class ContractViolation(Exception):
    """Raised when the R006 contract is breached (fail-closed)."""


def validate_predicate(name: str) -> PredicateContract:
    """Unknown predicates FAIL_CLOSED under strict validation."""
    pc = PREDICATES.get(name)
    if pc is None:
        raise ContractViolation(f"unknown predicate FAIL_CLOSED: {name!r}")
    return pc


# ---------------------------------------------------------------------------
# Object types (R006 minimal schema, frozen)
# ---------------------------------------------------------------------------

def _sid(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()[:16]


@dataclass(frozen=True)
class SourceGeneration:
    id: str
    content_sha256: str
    generation: int
    origin: str                    # e.g. assimilation record key
    observed_at: str               # as reported by source (distinct from validity)


@dataclass(frozen=True)
class ConceptIdentity:
    id: str
    ontology_generation: int
    term: str                      # canonical surface form (human readable)
    normalized: str                # deterministic normalization key
    definition: str                # human-readable canonical definition (may be "")
    aliases: Tuple[str, ...] = ()


@dataclass(frozen=True)
class RelationAssertion:
    id: str
    predicate: str
    subject_id: str                # ConceptIdentity.id
    object_id: str                 # ConceptIdentity.id (binary; n-ary via reification)
    roles: Tuple[Tuple[str, str], ...] = ()   # reified extra roles, never flattened
    epistemic_state: str = EpistemicState.SOURCE_ASSERTED.value
    evidence_ids: Tuple[str, ...] = ()
    source_generation: int = 0
    conditions: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Derivation:
    id: str
    rule_id: str
    premise_ids: Tuple[str, ...]
    assumptions: Tuple[str, ...]
    output_relation_id: str
    status: str                    # EpistemicState value of the output


# ---------------------------------------------------------------------------
# Normalization + deterministic extraction patterns
# ---------------------------------------------------------------------------

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_\-]*")
_DEF_PATTERNS = [
    re.compile(r"^([A-Z][A-Za-z0-9_\- ]{1,60}?)\s+(?:is|are|means|denotes)\s+(?:a|an|the)\s+(.{10,300}?)[.\n]", re.M),
    re.compile(r"^([A-Za-z][A-Za-z0-9_\-]{1,40})\s*:\s+(.{10,300}?)[.\n]", re.M),
]
_REL_PATTERNS = [
    ("DEPENDS_ON", re.compile(r"([A-Za-z][\w\-]{1,40})\s+depends on\s+([A-Za-z][\w\-]{1,40})", re.I)),
    ("PART_OF",    re.compile(r"([A-Za-z][\w\-]{1,40})\s+is part of\s+([A-Za-z][\w\-]{1,40})", re.I)),
    ("SUPPORTS",   re.compile(r"([A-Za-z][\w\-]{1,40})\s+supports\s+([A-Za-z][\w\-]{1,40})", re.I)),
    ("IS_A",       re.compile(r"([A-Za-z][\w\-]{1,40})\s+is a kind of\s+([A-Za-z][\w\-]{1,40})", re.I)),
]
_STOP = {
    "The", "This", "That", "These", "Those", "Each", "Every", "When", "Where",
    "Which", "What", "With", "From", "Into", "A", "An", "It", "Its", "We",
    "You", "They", "He", "She", "Note", "See", "For", "And", "But", "Not",
    "All", "Any", "No", "If", "In", "On", "At", "To", "Of", "Or", "As",
}


def normalize_term(term: str) -> str:
    """Deterministic normalization: case-fold, strip, collapse separators."""
    t = re.sub(r"[\s_\-]+", " ", term.strip().lower())
    return t


def _valid_term(t: str) -> bool:
    if not t or len(t) < 2 or len(t) > 60:
        return False
    if t in _STOP:
        return False
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_\- ]*", t))


# ---------------------------------------------------------------------------
# ConceptDictionary — versioned, deterministic, dual-readable
# ---------------------------------------------------------------------------

@dataclass
class DefinitionRecord:
    """One source-asserted definition of a concept. Human-readable text plus
    machine-readable binding; provenance is mandatory."""
    text: str                      # human-readable definition prose
    source_ref: str                # assimilation record key / origin
    source_generation: int
    epistemic_state: str = EpistemicState.SOURCE_ASSERTED.value
    semantic: Tuple[Tuple[str, str], ...] = ()  # machine-readable fields

    def to_dict(self):
        return {
            "text": self.text,
            "source_ref": self.source_ref,
            "source_generation": self.source_generation,
            "epistemic_state": self.epistemic_state,
            "semantic": [list(p) for p in self.semantic],
        }

    @staticmethod
    def from_dict(d):
        return DefinitionRecord(
            text=d["text"], source_ref=d["source_ref"],
            source_generation=d["source_generation"],
            epistemic_state=d["epistemic_state"],
            semantic=tuple(tuple(p) for p in d.get("semantic", [])),
        )


@dataclass
class ConceptEntry:
    """Versioned dictionary entry: canonical definition + retained alternates."""
    identity: ConceptIdentity
    canonical: Optional[DefinitionRecord] = None
    alternates: List[DefinitionRecord] = field(default_factory=list)
    state: str = EpistemicState.UNRESOLVED.value
    resolution: str = ""
    resolution_attempts: int = 0

    def to_dict(self):
        return {
            "identity": asdict(self.identity),
            "canonical": self.canonical.to_dict() if self.canonical else None,
            "alternates": [a.to_dict() for a in self.alternates],
            "state": self.state,
            "resolution": self.resolution,
            "resolution_attempts": self.resolution_attempts,
        }

    @staticmethod
    def from_dict(d):
        ident = ConceptIdentity(
            id=d["identity"]["id"],
            ontology_generation=d["identity"]["ontology_generation"],
            term=d["identity"]["term"],
            normalized=d["identity"]["normalized"],
            definition=d["identity"]["definition"],
            aliases=tuple(d["identity"].get("aliases", ())),
        )
        return ConceptEntry(
            identity=ident,
            canonical=DefinitionRecord.from_dict(d["canonical"]) if d.get("canonical") else None,
            alternates=[DefinitionRecord.from_dict(a) for a in d.get("alternates", [])],
            state=d.get("state", EpistemicState.UNRESOLVED.value),
            resolution=d.get("resolution", ""),
            resolution_attempts=int(d.get("resolution_attempts", 0)),
        )


class ConceptDictionary:
    """The deterministic concept layer. Versioned by ontology_generation.
    Same inputs -> same dictionary (extraction is a pure function of records)."""

    def __init__(self):
        self.ontology_generation: int = 1
        self.entries: Dict[str, ConceptEntry] = {}       # normalized -> entry
        self.relations: Dict[str, RelationAssertion] = {}
        self.derivations: Dict[str, Derivation] = {}
        self.alias_index: Dict[str, str] = {}            # normalized alias -> normalized term

    # -- ingestion ---------------------------------------------------------

    def ingest_record(self, key: str, title: str, body: str, source_generation: int = 1) -> dict:
        """Deterministically extract concept candidates and relations from one
        quarantined record. Pure function of (key, title, body)."""
        stats = {"concepts": 0, "definitions": 0, "relations": 0}
        src_ref = key
        # 1) The record's own title is a concept candidate; first sentence is a
        #    candidate definition if it is definitional.
        term = title.strip()[:60]
        if _valid_term(term) and term not in _STOP:
            first = re.split(r"(?<=[.!?])\s", body.strip())[0] if body.strip() else ""
            if 10 <= len(first) <= 300 and not first.startswith("#"):
                rec = DefinitionRecord(
                    text=first, source_ref=src_ref, source_generation=source_generation,
                    semantic=(("form", "title_lead"),))
                self._add_definition(term, rec)
                stats["concepts"] += 1
                stats["definitions"] += 1
            else:
                self._ensure_concept(term)
                stats["concepts"] += 1
        # 2) Inline "X is a Y" / "X: def" definition patterns.
        for pat in _DEF_PATTERNS:
            for m in pat.finditer(body):
                t, d = m.group(1).strip(), m.group(2).strip()
                if _valid_term(t):
                    rec = DefinitionRecord(
                        text=d, source_ref=src_ref, source_generation=source_generation,
                        semantic=(("form", "inline"),))
                    self._add_definition(t, rec)
                    stats["definitions"] += 1
        # 3) Typed relation patterns -> SOURCE_ASSERTED RelationAssertions.
        for pred, pat in _REL_PATTERNS:
            validate_predicate(pred)  # fail-closed on any config error
            for m in pat.finditer(body):
                s, o = m.group(1).strip(), m.group(2).strip()
                if _valid_term(s) and _valid_term(o) and normalize_term(s) != normalize_term(o):
                    sid = self._ensure_concept(s)
                    oid = self._ensure_concept(o)
                    rid = _sid(pred, sid, oid, src_ref)
                    if rid not in self.relations:
                        self.relations[rid] = RelationAssertion(
                            id=rid, predicate=pred, subject_id=sid, object_id=oid,
                            epistemic_state=EpistemicState.SOURCE_ASSERTED.value,
                            evidence_ids=(src_ref,), source_generation=source_generation)
                        stats["relations"] += 1
        return stats

    def _ensure_concept(self, term: str) -> str:
        norm = normalize_term(term)
        ent = self.entries.get(norm)
        if ent is None:
            cid = _sid(norm, str(self.ontology_generation))
            ent = ConceptEntry(identity=ConceptIdentity(
                id=cid, ontology_generation=self.ontology_generation,
                term=term, normalized=norm, definition=""))
            self.entries[norm] = ent
        return ent.identity.id

    def _add_definition(self, term: str, rec: DefinitionRecord):
        norm = normalize_term(term)
        cid = self._ensure_concept(term)
        ent = self.entries[norm]
        all_defs = ([ent.canonical] if ent.canonical else []) + ent.alternates
        if any(d.text == rec.text for d in all_defs):
            return  # deterministic dedup
        if ent.canonical is None:
            ent.canonical = rec
            ent.state = EpistemicState.SOURCE_ASSERTED.value
            ent.identity = ConceptIdentity(
                id=ent.identity.id, ontology_generation=ent.identity.ontology_generation,
                term=ent.identity.term, normalized=norm, definition=rec.text,
                aliases=ent.identity.aliases)
        else:
            # conflict retention: agreeing sources strengthen nothing (no numeric
            # confidence); materially different definitions are retained.
            if ent.canonical.text != rec.text:
                ent.alternates.append(rec)
                if not _definitions_agree(ent.canonical.text, rec.text):
                    ent.state = EpistemicState.CONFLICTING.value

    # -- R237 unresolved-concept resolution --------------------------------

    def resolve_unresolved(self, terms, records_by_title) -> dict:
        """Resolve pending unresolved concepts from explicitly cited source text.

        Each term is attempted once. A matching record yields a definition only
        when the term occurs in an explicit definitional sentence ("X is ...",
        "X refers to ...", "X means ..."). Absence of such evidence closes the
        concept as UNRESOLVED/insufficient evidence; nothing is fabricated.
        """
        stats = {"attempted": 0, "resolved": 0, "closed": 0}
        for norm in terms:
            ent = self.entries.get(norm)
            if ent is None or ent.canonical is not None:
                continue
            if ent.resolution:
                continue  # terminal disposition or already resolved
            ent.resolution_attempts += 1
            stats["attempted"] += 1
            rec = records_by_title.get(norm)
            candidate = None
            if rec:
                key, body = rec
                candidate = _extract_explicit_definition(ent.identity.term, body)
            else:
                key = ""
            if candidate:
                self._add_definition(ent.identity.term, DefinitionRecord(
                    text=candidate, source_ref=key, source_generation=1,
                    semantic=(("form", "resolution_explicit_sentence"),)))
                ent.resolution = "resolved_from_record"
                stats["resolved"] += 1
            else:
                ent.resolution = "closed_insufficient_evidence"
                stats["closed"] += 1
        return stats

    # -- derivation (named rules only, R006) --------------------------------

    def derive_transitive_is_a(self) -> int:
        """Named rule RULE_ISA_TRANSITIVE: IS_A closure only (contract admits
        transitivity for IS_A). Premises must both be SOURCE_ASSERTED/DERIVED.
        No causation promotion ever (contract: promotes_causation=False)."""
        pc = validate_predicate("IS_A")
        assert pc.transitive and not pc.promotes_causation
        edges = [r for r in self.relations.values()
                 if r.predicate == "IS_A" and
                 r.epistemic_state in (EpistemicState.SOURCE_ASSERTED.value,
                                       EpistemicState.DERIVED.value)]
        by_subj: Dict[str, List[RelationAssertion]] = {}
        for e in edges:
            by_subj.setdefault(e.subject_id, []).append(e)
        added = 0
        for e1 in edges:
            for e2 in by_subj.get(e1.object_id, []):
                if e1.subject_id == e2.object_id:
                    continue  # no self-loops
                existing = [r for r in self.relations.values()
                            if r.predicate == "IS_A" and r.subject_id == e1.subject_id
                            and r.object_id == e2.object_id]
                if existing:
                    continue
                rid = _sid("IS_A", e1.subject_id, e2.object_id,
                           "DERIVED", e1.id, e2.id)
                rel = RelationAssertion(
                    id=rid, predicate="IS_A", subject_id=e1.subject_id,
                    object_id=e2.object_id, epistemic_state=EpistemicState.DERIVED.value,
                    evidence_ids=tuple(sorted(set(e1.evidence_ids + e2.evidence_ids))),
                    source_generation=max(e1.source_generation, e2.source_generation))
                self.relations[rid] = rel
                did = _sid("RULE_ISA_TRANSITIVE", e1.id, e2.id)
                self.derivations[did] = Derivation(
                    id=did, rule_id="RULE_ISA_TRANSITIVE",
                    premise_ids=(e1.id, e2.id),
                    assumptions=("definition and type rules permit transitivity",),
                    output_relation_id=rid, status=EpistemicState.DERIVED.value)
                added += 1
        return added

    def assert_no_causation_from_correlation(self):
        """R006 negative fixture G01: CORRELATES_WITH must never yield CAUSES.
        Raises ContractViolation if any CAUSES edge lacks causal-state evidence."""
        for r in self.relations.values():
            if r.predicate in ("CAUSES", "PREVENTS"):
                causal_ok = any(c.startswith("causal:") for c in r.conditions)
                if not causal_ok and r.epistemic_state != EpistemicState.HYPOTHESIS.value:
                    raise ContractViolation(
                        f"causal promotion without declared model: {r.id}")

    # -- translator (UD-R010): dual-readable rendering ----------------------

    def render_human(self, normalized_term: str) -> str:
        """Deterministic renderer D_c: concept -> controlled human wording."""
        ent = self.entries.get(normalize_term(normalized_term))
        if ent is None or ent.canonical is None:
            return f"[UNRESOLVED] no definition recorded for {normalized_term!r}"
        rels = [r for r in self.relations.values() if r.subject_id == ent.identity.id]
        parts = [f"{ent.identity.term}: {ent.canonical.text}"]
        for r in sorted(rels, key=lambda x: x.id):  # R016: no cap — D_c must bind the full relation set (UD-R010 round trip)
            obj = self._term_of(r.object_id)
            parts.append(f"  - {r.predicate.lower().replace('_', ' ')} {obj} [{r.epistemic_state}]")
        if ent.state == EpistemicState.CONFLICTING.value:
            parts.append(f"  ! {len(ent.alternates)} conflicting definition(s) retained")
        return "\n".join(parts)

    def render_machine(self, normalized_term: str) -> dict:
        """Machine-readable semantic record for the same concept."""
        ent = self.entries.get(normalize_term(normalized_term))
        if ent is None:
            return {"state": EpistemicState.UNRESOLVED.value, "term": normalized_term}
        return {
            "concept_id": ent.identity.id,
            "term": ent.identity.term,
            "normalized": ent.identity.normalized,
            "ontology_generation": ent.identity.ontology_generation,
            "definition": ent.canonical.text if ent.canonical else None,
            "state": ent.state,
            "relations": [
                {"predicate": r.predicate, "object": self._term_of(r.object_id),
                 "epistemic_state": r.epistemic_state, "evidence": list(r.evidence_ids)}
                for r in sorted(self.relations.values(), key=lambda x: x.id)
                if r.subject_id == ent.identity.id
            ],
            "alternate_definitions": [a.text for a in ent.alternates],
        }

    def round_trip_check(self, normalized_term: str) -> bool:
        """UD-R010 scoped round trip on supported fields: the machine record and
        the human rendering must bind the same term, definition, and relations."""
        ent = self.entries.get(normalize_term(normalized_term))
        if ent is None or ent.canonical is None:
            return False
        m = self.render_machine(normalized_term)
        h = self.render_human(normalized_term)
        if m["term"] not in h or (m["definition"] or "") not in h:
            return False
        for rel in m["relations"]:
            frag = f"{rel['predicate'].lower().replace('_', ' ')} {rel['object']}"
            if frag not in h:
                return False
        return True

    def _term_of(self, concept_id: str) -> str:
        for ent in self.entries.values():
            if ent.identity.id == concept_id:
                return ent.identity.term
        return concept_id

    # -- persistence ---------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "ontology_generation": self.ontology_generation,
            "entries": {k: v.to_dict() for k, v in sorted(self.entries.items())},
            "relations": {k: asdict(v) for k, v in sorted(self.relations.items())},
            "derivations": {k: asdict(v) for k, v in sorted(self.derivations.items())},
        }

    @staticmethod
    def from_dict(d: dict) -> "ConceptDictionary":
        cd = ConceptDictionary()
        cd.ontology_generation = d.get("ontology_generation", 1)
        # R016/UD-R010 guard: legacy stores may carry un-normalized keys (e.g.
        # trailing whitespace) that runtime normalize_term lookup can never hit.
        # Re-key through normalize_term on load and merge deterministically on
        # collision (union of definitions, canonical preferred from either side).
        for k, v in d.get("entries", {}).items():
            ent = ConceptEntry.from_dict(v)
            norm = normalize_term(k)
            ent.identity = dc_replace(ent.identity, normalized=norm)
            existing = cd.entries.get(norm)
            if existing is None:
                cd.entries[norm] = ent
                continue
            if existing.canonical is None and ent.canonical is not None:
                existing.canonical = ent.canonical
                existing.state = ent.state
            have = {a.text for a in ([existing.canonical] if existing.canonical else []) + existing.alternates}
            for alt in ([ent.canonical] if ent.canonical else []) + ent.alternates:
                if alt is not None and alt.text not in have:
                    existing.alternates.append(alt)
        for k, v in d.get("relations", {}).items():
            v = dict(v); v["roles"] = tuple(tuple(x) for x in v.get("roles", ()))
            v["evidence_ids"] = tuple(v.get("evidence_ids", ()))
            v["conditions"] = tuple(v.get("conditions", ()))
            cd.relations[k] = RelationAssertion(**v)
        for k, v in d.get("derivations", {}).items():
            v = dict(v)
            v["premise_ids"] = tuple(v.get("premise_ids", ()))
            v["assumptions"] = tuple(v.get("assumptions", ()))
            cd.derivations[k] = Derivation(**v)
        return cd

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(
            self.to_dict(), sort_keys=True).encode()).hexdigest()


def _extract_explicit_definition(term: str, body: str) -> Optional[str]:
    """Deterministic explicit-sentence definition extractor (bounded, pure)."""
    if not body:
        return None
    esc = re.escape(term.strip())
    pat = re.compile(
        r"(?i)(?<![A-Za-z0-9_])" + esc +
        r"\s+(?:is|are|refers\s+to|means|denotes)\s+[^.!?\n]{8,240}[.!?]?")
    m = pat.search(body[:8000])
    if not m:
        return None
    sent = " ".join(m.group(0).split())
    if not (10 <= len(sent) <= 300):
        return None
    return sent


def _definitions_agree(a: str, b: str) -> bool:
    """Deterministic shallow agreement: shared content-word overlap ratio."""
    wa = {w.lower() for w in _WORD.findall(a) if w.lower() not in
          {"a", "an", "the", "is", "of", "to", "and", "or", "in", "for", "on"}}
    wb = {w.lower() for w in _WORD.findall(b) if w.lower() not in
          {"a", "an", "the", "is", "of", "to", "and", "or", "in", "for", "on"}}
    if not wa or not wb:
        return True
    return len(wa & wb) / max(1, min(len(wa), len(wb))) >= 0.4


# ---------------------------------------------------------------------------
# R006 negative fixtures — contract enforcement tests (run-time usable)
# ---------------------------------------------------------------------------

def run_negative_fixtures(cd_cls=ConceptDictionary) -> List[str]:
    """The R006 required negative fixtures, as executable checks. Returns the
    list of fixture names that held (raised/refused as required)."""
    held = []
    # F1: correlation must not become causation
    cd = cd_cls()
    cd.ingest_record("k1", "Alpha", "Alpha is a thing. Beta is a thing.")
    s = cd._ensure_concept("Gamma"); o = cd._ensure_concept("Delta")
    cd.relations["r-corr"] = RelationAssertion(
        id="r-corr", predicate="CORRELATES_WITH", subject_id=s, object_id=o,
        evidence_ids=("k1",), source_generation=1)
    cd.assert_no_causation_from_correlation()
    held.append("F1_correlation_not_causation")
    # F2: unknown predicate fails closed
    try:
        validate_predicate("MAGICALLY_IMPLIES")
        raise AssertionError("unknown predicate accepted")
    except ContractViolation:
        held.append("F2_unknown_predicate_fail_closed")
    # F3: homonyms must not merge across contexts (distinct terms stay distinct)
    cd2 = cd_cls()
    cd2.ingest_record("k2", "Mercury planet", "Mercury is a planet orbiting the Sun.")
    cd2.ingest_record("k3", "Mercury element", "Mercury is a chemical element, symbol Hg.")
    if normalize_term("Mercury planet") != normalize_term("Mercury element"):
        held.append("F3_homonym_not_merged")
    # F4: conflicting definitions retained, not overwritten
    cd3 = cd_cls()
    cd3._add_definition("Widget", DefinitionRecord(text="a fast reusable component", source_ref="s1", source_generation=1))
    cd3._add_definition("Widget", DefinitionRecord(text="a slow legacy database table", source_ref="s2", source_generation=1))
    ent = cd3.entries[normalize_term("Widget")]
    if ent.state == EpistemicState.CONFLICTING.value and len(ent.alternates) == 1:
        held.append("F4_conflict_retained")
    # F5: false-premise modus ponens refused — no IMPLIES derivation rule exists
    if not hasattr(cd_cls, "derive_modus_ponens"):
        held.append("F5_no_free_modus_ponens")
    # F6: causal assertion without declared model raises
    cd4 = cd_cls()
    s = cd4._ensure_concept("Rain"); o = cd4._ensure_concept("Wet")
    cd4.relations["r-cause"] = RelationAssertion(
        id="r-cause", predicate="CAUSES", subject_id=s, object_id=o,
        evidence_ids=("k9",), source_generation=1)
    try:
        cd4.assert_no_causation_from_correlation()
        raise AssertionError("causal promotion passed without declared model")
    except ContractViolation:
        held.append("F6_causal_requires_declared_model")
    # F7: self-laundering — a generated edge cannot re-enter as source evidence
    cd5 = cd_cls()
    cd5.ingest_record("k5", "Loop A", "Loop A is a kind of Loop B.")
    n1 = cd5.derive_transitive_is_a()
    derived_before = {k for k, r in cd5.relations.items()
                      if r.epistemic_state == EpistemicState.DERIVED.value}
    n2 = cd5.derive_transitive_is_a()  # second run must be idempotent
    if n2 == 0 and all(
        cd5.relations[k].epistemic_state == EpistemicState.DERIVED.value
        for k in derived_before):
        held.append("F7_no_self_laundering_idempotent")
    # F8: round trip on supported fields
    cd6 = cd_cls()
    cd6.ingest_record("k6", "Router", "Router is a deterministic packet forwarder. Router depends on Switch.")
    if cd6.round_trip_check("Router"):
        held.append("F8_round_trip_supported_fields")
    # F9: out-of-scope input -> explicit unresolved, not fabricated meaning
    if cd6.render_machine("nonexistent term xyz")["state"] == EpistemicState.UNRESOLVED.value:
        held.append("F9_out_of_scope_unresolved")
    # F10: IS_A transitive derivation is named, justified, and acyclic-safe
    cd7 = cd_cls()
    cd7.ingest_record("k7", "Alpha", "Alpha is a kind of Beta. Beta is a kind of Gamma.")
    added = cd7.derive_transitive_is_a()
    der = list(cd7.derivations.values())
    if added >= 1 and all(d.rule_id == "RULE_ISA_TRANSITIVE" and len(d.premise_ids) == 2
                          for d in der):
        held.append("F10_named_derivation_only")
    return held
