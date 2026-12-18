"""Clean semantic observation contract, independent of historical schemas.

An observation records a producer's assertion, not established truth or
authorization. The producer defines which observed values are material.
Provenance and reporting are separate from those values. Fingerprints
describe content; they neither establish identity nor confer permission.
"""
from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import math
from Core.content_store import ContentKey


def _validate_json(value):
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for item in value:
            _validate_json(item)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError("Observation keys must be strings")
            _validate_json(item)
        return
    raise TypeError("Observation value is not finite JSON data")


def _snapshot(value):
    if type(value) is not dict:
        raise TypeError("Observation content must be a JSON object")
    _validate_json(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True, slots=True, init=False)
class Observation:
    """Immutable assertion about one subject under a clean producer contract."""

    subject: str
    source: str | None
    _material: str
    _reporting: str

    def __init__(self, subject, material, *, source=None, reporting=None):
        if type(subject) is not str or not subject.strip():
            raise ValueError("A subject must be explicitly identified")
        if source is not None and type(source) is not str:
            raise TypeError("Source is a reference or unknown (None)")
        object.__setattr__(self, "subject", subject)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "_material", _snapshot(material))
        object.__setattr__(self, "_reporting", _snapshot({} if reporting is None else reporting))

    @property
    def material(self):
        return json.loads(self._material)

    @property
    def reporting(self):
        return json.loads(self._reporting)

    @property
    def material_fingerprint(self):
        content = _snapshot({"subject": self.subject, "material": self.material})
        return hashlib.sha256(content.encode("utf-8")).hexdigest()


class Change(Enum):
    BASELINE = "baseline"
    CHANGED = "changed"
    UNCHANGED = "unchanged"


def compare(previous: Observation | None, current: Observation) -> Change:
    """Compare material assertions, not source labels, clocks or reporting.

    A first observation is a baseline, not evidence of a prior change.
    Equality here is exact typed JSON equality. Domain-specific semantic
    equivalence belongs in the producer contract, not a generic heuristic.
    """
    if not isinstance(current, Observation):
        raise TypeError("Current observation required")
    if previous is None:
        return Change.BASELINE
    if not isinstance(previous, Observation):
        raise TypeError("Previous observation required")
    if previous.subject != current.subject:
        raise ValueError("Observations describe different subjects")
    return Change.UNCHANGED if previous._material == current._material else Change.CHANGED


class EvidenceState(Enum):
    # Reported evidence polarity, not a truth verdict.
    UNKNOWN = 'unknown'
    SUPPORT_ONLY = 'support_only'
    OPPOSITION_ONLY = 'opposition_only'
    CONFLICT = 'conflict'



@dataclass(frozen=True, slots=True, init=False)
class EvidenceReference:
    # Content-bound attachment, not an authentication or truth certificate.
    locator: str
    content: ContentKey
    _qualification: str

    def __init__(self, locator, content, *, qualification=None):
        if type(locator) is not str or not locator.strip():
            raise ValueError('Explicit evidence locator required')
        if not isinstance(content, ContentKey):
            raise TypeError('ContentKey required')
        object.__setattr__(self, 'locator', locator)
        object.__setattr__(self, 'content', content)
        object.__setattr__(self, '_qualification',
                           _snapshot({} if qualification is None else qualification))

    @property
    def material(self):
        return {'locator': self.locator, 'sha256': self.content.sha256,
                'bytes': self.content.size,
                'qualification': json.loads(self._qualification)}


def evidence_observation(claim: Observation, scope, *, supporting=(), opposing=(),
                         source=None, reporting=None) -> Observation:
    # References are supplied by the caller, not validated as adequate proof.
    # A reference-set change is material even if polarity does not change.
    if not isinstance(claim, Observation):
        raise TypeError('Explicit claim observation required')
    if type(scope) is not dict or not scope:
        raise ValueError('Explicit nonempty scope required')
    scope = json.loads(_snapshot(scope))

    def refs(values):
        if type(values) not in (tuple, list):
            raise TypeError('References must be a tuple or list')
        plain, bound = set(), {}
        for v in values:
            if isinstance(v, EvidenceReference):
                m = v.material
                bound[_snapshot(m)] = m
            elif type(v) is str and v.strip():
                plain.add(v)
            else:
                raise ValueError('Expected an explicit string or EvidenceReference')
        return sorted(plain) + [bound[k] for k in sorted(bound)]

    pos, neg = refs(supporting), refs(opposing)
    state = {(False, False): EvidenceState.UNKNOWN,
             (True, False): EvidenceState.SUPPORT_ONLY,
             (False, True): EvidenceState.OPPOSITION_ONLY,
             (True, True): EvidenceState.CONFLICT}[(bool(pos), bool(neg))]
    identity = {'claim': claim.material_fingerprint, 'scope': scope}
    subject = 'evidence:' + hashlib.sha256(_snapshot(identity).encode('utf-8')).hexdigest()
    return Observation(subject, {
        **identity, 'claim_subject': claim.subject, 'supporting': pos,
        'opposing': neg, 'evidence_state': state.value,
    }, source=source, reporting=reporting)


def interpretation_observation(claim, definitions, context, *, source=None, reporting=None):
    # Pin exact meaning snapshots by role; this is not proof or adoption.
    if not isinstance(claim, Observation):
        raise TypeError('Claim observation required')
    if type(definitions) is not dict or not definitions:
        raise ValueError('Explicit definition roles required')
    if type(context) is not dict or not context:
        raise ValueError('Explicit interpretation context required')
    bindings = {}
    for role, definition in definitions.items():
        if type(role) is not str or not role.strip():
            raise ValueError('Explicit definition role required')
        if not isinstance(definition, Observation):
            raise TypeError('Definition observation required')
        bindings[role] = {
            'concept': definition.subject,
            'material': definition.material,
            'fingerprint': definition.material_fingerprint,
        }
    return Observation('interpretation:' + claim.subject, {
        'kind': 'interpretation',
        'claim': {'subject': claim.subject, 'material': claim.material,
                  'fingerprint': claim.material_fingerprint},
        'definitions': bindings, 'context': context,
    }, source=source, reporting=reporting)


def language_tokens(text):
    """Unicode lexical discovery view, never identity or semantic equivalence."""
    import re, unicodedata
    return re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",text).casefold())


def language_translation(text, candidates, *, channel, source_context):
    """Preserve human language and source-bound candidate interpretations."""
    import unicodedata
    if type(text) is not str or not text.strip():
        raise ValueError("Nonempty source language required")
    if type(channel) is not str or not channel:
        raise ValueError("Explicit communication channel required")
    normalized=unicodedata.normalize("NFKC",text)
    return Observation("semantic_language:"+hashlib.sha256(text.encode()).hexdigest(),{
        "contract":"MSL/clean-1","direction":"human_or_faculty_to_machine",
        "original_text":text,"normalized_text":normalized,"channel":channel,
        "candidates":candidates,"source_context":source_context,
        "semantic_equivalence":"NOT_INFERRED","intent_status":"INTERPRETATION_CANDIDATE",
        "action_executed":False},source="Native semantic translation and Librarian discovery")


def validate_language_proposal(raw):
    """Typed proposal readback. Invalid output stays available, never executed."""
    required={"proposition","premises","uncertainties","suggested_next_step","action_class"}
    try:
        def pairs(items):
            d={}
            for k,v in items:
                if k in d:raise ValueError("Duplicate field")
                d[k]=v
            return d
        obj=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite")))
        if type(obj) is not dict or set(obj)!=required:raise ValueError("Unexpected proposal fields")
        if not all(type(obj[k]) is str for k in ("proposition","suggested_next_step","action_class")):
            raise ValueError("Unexpected scalar type")
        if not all(type(obj[k]) is list and all(type(v) is str for v in obj[k]) for k in ("premises","uncertainties")):
            raise ValueError("Unexpected list type")
        if obj["action_class"] not in ("NO_ACTION","CLARIFY","PROPOSE"):
            raise ValueError("Unsupported proposal action class")
        return {"status":"STRUCTURED_PROPOSAL","proposal":obj,"action_executed":False}
    except (TypeError,ValueError) as exc:
        return {"status":"UNRESOLVED_FORMAT","raw":raw,"reason":str(exc),"action_executed":False}


def render_language_proposal(result):
    """Machine-to-human view, retaining uncertainty and candidate status."""
    if result["status"]!="STRUCTURED_PROPOSAL":
        return "Unvalidated model response:\n"+str(result.get("raw",""))+"\nFormat issue: "+result.get("reason","unknown")
    p=result["proposal"]
    return ("Candidate interpretation: "+p["proposition"]+"\nPremises: "+
            "; ".join(p["premises"])+"\nUncertainties: "+"; ".join(p["uncertainties"])+
            "\nSuggested next step: "+p["suggested_next_step"]+"\nNo action has been executed.")
