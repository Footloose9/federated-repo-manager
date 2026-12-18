"""Ariadne — lineage tracking and frontier derivation.

Tracks the lineage of observations and changes. Derives the next
frontier of work from retained learning. No authority — only derives
and tracks.
"""
from dataclasses import dataclass
from typing import Any
from Core.events import Event, EventKind, EventBus
from enum import Enum


@dataclass(frozen=True, slots=True)
class LineageEntry:
    """A single step in the lineage."""
    subject: str
    event_id: str
    kind: str  # EventKind value
    timestamp: str
    summary: str


@dataclass(frozen=True, slots=True)
class Lineage:
    """Complete lineage for a subject."""
    subject: str
    entries: list[LineageEntry]


@dataclass(frozen=True, slots=True)
class Frontier:
    """The next frontier of work."""
    subjects: list[str]
    derived_from: list[str]  # event_ids that led to this front
    reason: str = ""

# === R002 RESEARCH INTEGRATION: Observation Classification ===
# Seven categories from research Section 8:
# 1. INDEPENDENT - Unrelated observations of different things
# 2. DERIVATIVE - One observation derived from another
# 3. SAME_IDENTITY_DIFFERENT_EXPRESSION - Same thing, different representation (Challenge A)
# 4. SAME_IDENTITY_DIFFERENT_STATE - Same evolving thing, different state
# 5. DISTINCT_IDENTITY - Genuinely different things
# 6. CAUSALLY_RELATED - Related but non-identical (Challenge D)
# 7. UNRESOLVED - Insufficient evidence to classify

from enum import Enum

class ObservationCategory(Enum):
    INDEPENDENT = "independent"
    DERIVATIVE = "derivative"
    SAME_IDENTITY_DIFFERENT_EXPRESSION = "same_identity_different_expression"
    SAME_IDENTITY_DIFFERENT_STATE = "same_identity_different_state"
    DISTINCT_IDENTITY = "distinct_identity"
    CAUSALLY_RELATED = "causally_related"
    UNRESOLVED = "unresolved"

@dataclass(frozen=True, slots=True)
class ObservationClassification:
    """Result of classifying an observation pair."""
    category: ObservationCategory
    confidence: float
    evidence: dict
    scm_result: dict | None = None
    lineage_result: dict | None = None
    causal_result: dict | None = None

class AriadneClassifier:
    """R002: Classify observation pairs into 7 categories."""
    
    def __init__(self, event_bus: EventBus, scm_faculty=None, librarian=None):
        self._bus = event_bus
        self._scm = scm_faculty
        self._librarian = librarian
    
    def classify(self, obs_a: 'Observation', obs_b: 'Observation',
                 lineage_a: list = None, lineage_b: list = None) -> ObservationClassification:
        """
        Classify the relationship between two observations.
        
        Research basis:
        - Challenge A: Same Gram matrix ≠ identical coordinates
        - Challenge C: Cyclic permutation preserves Gram but changes subject labels
        - Challenge D: X=Y observationally but X→Y vs Y→X causally
        """
        # 1. Structural equivalence check (SCM)
        scm_result = None
        if self._scm:
            vec_a = self._extract_vectors(obs_a)
            vec_b = self._extract_vectors(obs_b)
            if vec_a and vec_b:
                scm_result = self._scm.verify_challenge_a(vec_a, vec_b).__dict__
        
        # 2. Causal lineage check (Ariadne)
        lineage_result = self._compare_lineage(lineage_a, lineage_b)
        
        # 3. Causal direction check (Challenge D)
        causal_result = self._check_causal_direction(obs_a, obs_b)
        
        # 4. Determine category
        category, confidence, evidence = self._determine_category(
            scm_result, lineage_result, causal_result
        )
        
        return ObservationClassification(
            category=category,
            confidence=confidence,
            evidence=evidence,
            scm_result=scm_result,
            lineage_result=lineage_result,
            causal_result=causal_result
        )
    
    def _extract_vectors(self, obs: 'Observation') -> list[list[int]] | None:
        """Extract vector representation from observation material."""
        # Implementation depends on observation structure
        mat = obs.material if isinstance(obs.material, dict) else {}
        return mat.get('vectors') or mat.get('embedding') or None
    
    def _compare_lineage(self, lineage_a: list, lineage_b: list) -> dict:
        """Compare causal lineages for common origin."""
        if not lineage_a or not lineage_b:
            return {'match': False, 'common_origin': None}
        
        # Check for shared event_ids
        events_a = {e.get('event_id') for e in lineage_a if isinstance(e, dict)}
        events_b = {e.get('event_id') for e in lineage_b if isinstance(e, dict)}
        common = events_a & events_b
        
        return {
            'match': len(common) > 0,
            'common_origin': list(common)[0] if common else None,
            'lineage_a_events': list(events_a),
            'lineage_b_events': list(events_b)
        }
    
    def _check_causal_direction(self, obs_a: 'Observation', obs_b: 'Observation') -> dict:
        """Check if observations imply causal direction (Challenge D)."""
        # Placeholder - requires intervention evidence
        return {
            'direction_identified': False,
            'observational_equivalence': True,
            'interventional_evidence': None
        }
    
    def _determine_category(self, scm: dict, lineage: dict, causal: dict) -> tuple:
        """Determine the observation category from evidence."""
        
        structurally_equiv = scm.get('equivalent', False) if scm else False
        distinction_preserved = scm.get('distinction_preserved', False) if scm else False
        same_lineage = lineage.get('match', False) if lineage else False
        direction_known = causal.get('direction_identified', False) if causal else False
        
        if structurally_equiv and distinction_preserved and same_lineage:
            return (ObservationCategory.SAME_IDENTITY_DIFFERENT_EXPRESSION, 0.9,
                    {'basis': 'Challenge A verified: same structure, different coords, same lineage'})
        
        if structurally_equiv and distinction_preserved and not same_lineage:
            return (ObservationCategory.CAUSALLY_RELATED, 0.7,
                    {'basis': 'Same geometry, different origin - Challenge C/D territory'})
        
        if structurally_equiv and not distinction_preserved:
            return (ObservationCategory.UNRESOLVED, 0.3,
                    {'basis': 'Collapsed representation (Challenge B) - cannot determine'})
        
        if not structurally_equiv and same_lineage:
            return (ObservationCategory.SAME_IDENTITY_DIFFERENT_STATE, 0.8,
                    {'basis': 'Same causal lineage, different structure'})
        
        if not structurally_equiv and not same_lineage and direction_known:
            return (ObservationCategory.CAUSALLY_RELATED, 0.6,
                    {'basis': 'Causal direction identified but different structures'})
        
        if not structurally_equiv and not same_lineage:
            return (ObservationCategory.DISTINCT_IDENTITY, 0.5,
                    {'basis': 'Different structure, different lineage - default distinct'})
        
        return (ObservationCategory.UNRESOLVED, 0.1, {'basis': 'Insufficient evidence'})



class Ariadne:
    """Lineage and frontier faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus

    def trace_lineage(self, subject: str) -> Lineage:
        """Trace the full lineage of a subject through events."""
        # Get all events for this subject
        events = self._bus.history(subject=subject)

        entries = []
        for evt in events:
            entries.append(LineageEntry(
                subject=evt.subject,
                event_id=evt.event_id,
                kind=evt.kind.value,
                timestamp=evt.timestamp,
                summary=f"{evt.source_faculty}: {evt.kind.value}",
            ))

        return Lineage(subject=subject, entries=entries)

    def derive_frontier(self, retained_events: list[Event],
                        limit: int | None = None) -> Frontier:
        """Derive the next frontier from retained learning events."""
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("Nonnegative explicit view limit required")
        # Extract subjects from RETAINED events
        subjects = []
        event_ids = []
        for evt in retained_events:
            if evt.kind == EventKind.RETAINED:
                # RETAINED events have claim_fingerprint as subject
                subjects.append(evt.subject)
                event_ids.append(evt.event_id)

        # Deduplicate preserving order
        seen = set()
        unique_subjects = []
        for s in subjects:
            if s not in seen:
                seen.add(s)
                unique_subjects.append(s)

        frontier = Frontier(
            subjects=unique_subjects[:limit],
            derived_from=event_ids,
            reason=f"Derived from {len(event_ids)} retained learning events",
        )

        # Emit event
        evt = Event(
            kind=EventKind.CONTINUED,
            subject="frontier",
            payload={
                "next_subjects": frontier.subjects,
                "derived_from": frontier.derived_from,
                "reason": frontier.reason,
            },
            source_faculty="ariadne",
        )
        self._bus.publish(evt)

        return frontier


    def project_dependencies(self, nodes, requirements):
        """Scoped, pure prerequisite projection; assimilated ALL_OF/ANY_OF,
        SOFT and CAUSE_ONLY semantics from the historical resolver.
        Completion is the caller's evidence-qualified claim, not authority.
        No historical mission, priorities, hardware assurance or global gate.
        """
        if type(nodes) is not list or type(requirements) is not list:
            raise TypeError("Explicit nodes and requirements required")
        index={}
        for n in nodes:
            ident=n["id"]
            if type(ident) is not str or not ident or ident in index:
                raise ValueError("Invalid or duplicate node identity")
            if type(n["satisfied"]) is not bool:
                raise ValueError("Explicit satisfaction state required")
            if n["satisfied"] and not n.get("evidence_ref"):
                raise ValueError("Satisfied node missing evidence")
            index[ident]=n
        upstream={k:set() for k in index};seen=set()
        for r in requirements:
            kind,target,inputs=r["kind"],r["target"],r["inputs"]
            if kind not in ("ALL_OF","ANY_OF","SOFT","CAUSE_ONLY") or target not in index:
                raise ValueError("Unknown requirement")
            if (type(inputs) is not list or not inputs or len(inputs)!=len(set(inputs))
                or any(x not in index or x==target for x in inputs)):
                raise ValueError("Invalid requirement endpoints")
            key=(kind,target,tuple(sorted(inputs)))
            if key in seen:raise ValueError("Duplicate relationship")
            seen.add(key)
            if kind in ("ALL_OF","ANY_OF"):upstream[target].update(inputs)
        # Find cycles per reachable dependency. A cyclic scope cannot veto
        # an unrelated node; soft and causal relationships never block.
        def cycle_reachable(start):
            active=set();done=set()
            def visit(x):
                if x in active:return True
                if x in done:return False
                active.add(x)
                found=any(visit(y) for y in upstream[x])
                active.remove(x);done.add(x)
                return found
            return visit(start)
        rows={}
        for ident,n in index.items():
            groups=[];blockers=[]
            if cycle_reachable(ident):blockers.append("HARD_DEPENDENCY_CYCLE")
            for r in requirements:
                if r["target"]!=ident:continue
                hits=[x for x in r["inputs"] if index[x]["satisfied"]]
                misses=[x for x in r["inputs"] if not index[x]["satisfied"]]
                blocked=(r["kind"]=="ALL_OF" and bool(misses)) or (r["kind"]=="ANY_OF" and not hits)
                if blocked:blockers.append({"kind":r["kind"],"unsatisfied":misses})
                groups.append({"kind":r["kind"],"satisfied":hits,"unsatisfied":misses,"blocks":blocked})
            rows[ident]={"satisfied":n["satisfied"],"evidence_ref":n.get("evidence_ref"),
                "review":n["review"],"requirements":groups,"blockers":blockers,
                "review_eligible":not n["satisfied"] and not blockers}
        upstream={ident:set() for ident in rows}
        downstream={ident:set() for ident in rows}
        for ident,row in rows.items():
            if not row["satisfied"]:
                for blocker in row["blockers"]:
                    if isinstance(blocker,dict):
                        for prerequisite in blocker["unsatisfied"]:
                            upstream[ident].add(prerequisite)
                            downstream[prerequisite].add(ident)

        def reachable(start, edges):
            seen={start}
            pending=list(edges[start])
            while pending:
                node=pending.pop()
                if node not in seen:
                    seen.add(node)
                    pending.extend(edges[node]-seen)
            return seen-{start}

        frontier=[ident for ident,row in rows.items() if row["review_eligible"]]
        ranked=[]
        for ident in frontier:
            priority=index[ident].get("base_priority",0)
            if type(priority) is not int:
                raise ValueError(f"base_priority must be an integer for {ident}")
            count=len(reachable(ident,downstream))
            ranked.append({"id":ident,"priority_score":priority+min(20,5*count),
                           "blocked_descendant_count":count})
        ranked.sort(key=lambda row:(-row["priority_score"],-row["blocked_descendant_count"],row["id"]))
        unmet={ident:sorted(node for node in reachable(ident,upstream)
                            if not upstream[node] and "HARD_DEPENDENCY_CYCLE" not in rows[node]["blockers"])
               for ident in rows}
        return {"nodes":rows,"frontier":frontier,"ranked_review_candidates":ranked,
                "unmet_prerequisite_frontier":unmet,
                "authority_effect":"NONE","scope":"dependency review only; no effect dispatch"}


    def project_skeleton_keys(self, nodes, requirements, *, scope):
        """Recursive structural and evidence fingerprints of declared prerequisites.

        Adapt the recovered Skeleton Key's structure/attainment distinction.
        A prerequisite relation is not permission; a fingerprint is not proof.
        Cyclic scopes remain unresolved without blocking unrelated nodes.
        """
        import hashlib,json
        def digest(x):
            return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),
                ensure_ascii=True,allow_nan=False).encode()).hexdigest()
        if type(scope) is not str or not scope:raise ValueError("Scope required")
        projection=self.project_dependencies(nodes,requirements)
        index={n["id"]:n for n in nodes}
        built={};visiting=set()
        def visit(ident):
            if ident in built:return built[ident]
            if ident in visiting:raise ValueError("Hard dependency cycle")
            visiting.add(ident)
            try:
                hard=[r for r in requirements if r["target"]==ident and r["kind"] in ("ALL_OF","ANY_OF")]
                hard=sorted(hard,key=lambda r:(r["kind"],sorted(r["inputs"])))
                structural=[];evidence=[]
                for r in hard:
                    deps=[visit(x) for x in sorted(r["inputs"])]
                    structural.append({"kind":r["kind"],"inputs":[{"id":x["id"],"key":x["structure_sha256"]} for x in deps]})
                    evidence.append({"kind":r["kind"],"inputs":[{"id":x["id"],"attainment":x["attainment_sha256"]} for x in deps]})
                body={"scope":scope,"id":ident,"review":index[ident]["review"],"hard_requirements":structural}
                k=digest(body)
                state={"structure_sha256":k,"satisfied":index[ident]["satisfied"],
                       "evidence_ref":index[ident].get("evidence_ref"),"prerequisite_evidence":evidence}
                row=projection["nodes"][ident]
                door=("DEMONSTRATED_SCOPED_PREDICATE" if row["satisfied"] and not row["blockers"]
                      else "UNMET_OR_CONTRADICTORY_REQUIREMENTS" if row["blockers"]
                      else "DECLARED_REQUIREMENTS_MET_REVIEW_PENDING")
                built[ident]={"id":ident,"structure":body,"structure_sha256":k,
                    "attainment_sha256":digest(state),"door":door,"actual_general_capability_unlock":"NOT_INFERRED"}
                return built[ident]
            finally:
                visiting.remove(ident)
        unresolved={}
        for ident in sorted(index):
            try:visit(ident)
            except ValueError as exc:unresolved[ident]=str(exc)
        return {"scope":scope,"keys":built,"unresolved":unresolved,
                "nonblocking_relationships":[r for r in requirements if r["kind"] in ("SOFT","CAUSE_ONLY")],
                "authority_effect":"NONE"}

    def project_observation_stream(self, subject: str, stream: str) -> dict:
        # A declared stream is a relation among occurrences, not a global
        # currentness authority. No time or arrival-order tie breaking.
        groups = {}
        for event in self._bus.history():
            groups.setdefault(event.event_id, []).append(event)
        relevant = {eid: rows for eid,rows in groups.items()
                    if any(e.kind is EventKind.INDEXED and e.source_faculty == 'librarian'
                           and e.payload.get('subject') == subject and e.payload.get('causal_stream') == stream
                           for e in rows)}
        nodes = {}
        diagnostics = {}
        for eid, rows in relevant.items():
            if any(e != rows[0] for e in rows):
                diagnostics[eid] = 'CONFLICTING_OCCURRENCE_IDENTITY'
            else:
                nodes[eid] = rows[0]
        valid = set()
        for eid in nodes:
            path = set()
            x = eid
            while x is not None and x not in valid:
                if x in path:
                    diagnostics[eid] = 'CAUSAL_CYCLE'
                    break
                if x not in nodes:
                    diagnostics[eid] = 'UNRESOLVED_OR_OUT_OF_SCOPE_PREDECESSOR'
                    break
                path.add(x)
                x = nodes[x].causal_parent
            else:
                valid.update(path)
        roots = sorted(eid for eid in valid if nodes[eid].causal_parent is None)
        parents = {nodes[eid].causal_parent for eid in valid}
        heads = sorted(valid - parents)
        status = ('UNRESOLVED' if diagnostics else
                  'EMPTY' if not heads else
                  'COMPETING_HEADS' if len(heads) != 1 or len(roots) != 1 else 'UNIQUE_DECLARED_HEAD')
        return {'subject':subject,'stream':stream,'roots':roots,'heads':heads,
                'status':status,'diagnostics':diagnostics,'authority_effect':'NONE'}

    def get_retained_events(self) -> list[Event]:
        """Get all RETAINED events from the bus."""
        return self._bus.history(kind=EventKind.RETAINED)


def create_ariadne(event_bus: EventBus) -> Ariadne:
    """Factory for creating an Ariadne instance."""
    return Ariadne(event_bus)


__all__ = [
    "LineageEntry",
    "Lineage",
    "Frontier",
    "Ariadne",
    "create_ariadne",
]
