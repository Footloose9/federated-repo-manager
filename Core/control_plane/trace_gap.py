"""PB_TRACE_GAP_EXPERTISE_V1: pure analysis of already-authorized snapshots.

No Store access, authority evaluation, mutation, provider calls, or execution.
An adapter must enforce disclosure before constructing these typed inputs.
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import re
from typing import Literal

from Core.control_plane.canonical_json import canonical_json

Classification = Literal['PROVEN_MISSING', 'OBSERVED_MISSING', 'UNRESOLVED',
                         'UNOBSERVABLE', 'NOT_APPLICABLE']


def _ref(prefix, value):
    return prefix + ':' + sha256(canonical_json(value).encode('utf-8')).hexdigest()


def _time(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError('UTC_TIME_REQUIRED')
    return dt


def _text(*values):
    if any(not isinstance(x, str) or not x.strip() or x != x.strip() for x in values):
        raise ValueError('NONEMPTY_IDENTITY_REQUIRED')


@dataclass(frozen=True)
class Binding:
    canonical_main_ref: str
    runtime_epoch_id: str
    store_sha256: str
    source_ref: str
    source_sha256: str
    observed_at_utc: str
    expires_at_utc: str


@dataclass(frozen=True)
class Context:
    """Exact context; a missing component is not a wildcard or an alias."""
    work_id: str = ''
    worker_id: str = ''
    session_id: str = ''


@dataclass(frozen=True)
class Entity:
    object_id: str
    object_type: str
    source_ref: str


@dataclass(frozen=True)
class Relationship:
    """Same direction and identity vocabulary as ProjectBrainStore edges."""
    edge_id: str
    relation_type: str
    from_object_id: str
    to_object_id: str
    provenance_refs: tuple[str, ...]
    binding: Binding
    context: Context = Context()
    collision_scopes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Observation:
    scope_id: str
    relation_types: tuple[str, ...]
    object_ids: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    binding: Binding
    observable: bool = True
    exhaustive: bool = False
    # A closed-world inventory digest binds the precise disclosed input set.
    # A source's exhaustiveness is an adapter assertion, never inferred here.
    inventory_sha256: str = ''
    closure_basis_ref: str = ''
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class Expectation:
    expectation_id: str
    from_object_id: str
    to_object_id: str
    relation_type: str
    scope_id: str
    invariant_ref: str
    basis_refs: tuple[str, ...]
    consequence: str
    binding: Binding
    context: Context = Context()
    applicable: bool = True


@dataclass(frozen=True)
class TraceRequest:
    roots: tuple[str, ...]
    direction: Literal['UPSTREAM', 'DOWNSTREAM']
    current: Binding
    now_utc: str
    context: Context = Context()
    max_depth: int = 16
    max_nodes: int = 1000


def inventory_digest(entities, relationships):
    """Order-independent digest; exact duplicate records do not change meaning."""
    rows = {canonical_json(asdict(x)) for x in (*entities, *relationships)}
    return sha256(canonical_json(sorted(rows)).encode('utf-8')).hexdigest()


def _valid_binding(binding):
    if not isinstance(binding, Binding):
        raise ValueError('BINDING_REQUIRED')
    _text(*asdict(binding).values())
    if not re.fullmatch(r'main@[0-9a-f]{40}', binding.canonical_main_ref):
        raise ValueError('CANONICAL_COMMIT_REQUIRED')
    for digest in (binding.store_sha256, binding.source_sha256):
        if not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('SOURCE_DIGEST_REQUIRED')
    if _time(binding.observed_at_utc) >= _time(binding.expires_at_utc):
        raise ValueError('INVALID_FRESHNESS_INTERVAL')


def _current(binding, request):
    _valid_binding(binding)
    # Entire source binding, including the observation interval, must match.
    return binding == request.current and (
        _time(binding.observed_at_utc) <= _time(request.now_utc) < _time(binding.expires_at_utc))


def _unique(rows, field):
    result = {}
    for row in rows:
        key = getattr(row, field)
        _text(key)
        if key in result and result[key] != row:
            raise ValueError('CONTRADICTORY_IDENTITY')
        result[key] = row
    return dict(sorted(result.items()))


def _refs(refs):
    if not isinstance(refs, tuple):
        raise ValueError('IMMUTABLE_REFS_REQUIRED')
    _text(*refs)


def _context(context):
    if not isinstance(context, Context):
        raise ValueError('CONTEXT_REQUIRED')
    for value in asdict(context).values():
        if not isinstance(value, str) or value != value.strip():
            raise ValueError('CONTEXT_INVALID')


def trace(request: TraceRequest, *, entities: tuple[Entity, ...],
          relationships: tuple[Relationship, ...], observations: tuple[Observation, ...],
          expectations: tuple[Expectation, ...] = ()) -> dict:
    """Fail closed on malformed/contradictory evidence; no ambient currentness.

    PROVEN_MISSING means missing within the explicitly attested finite inventory,
    never universal absence. All source attestations remain visible limitations.
    """
    try:
        return _trace(request, entities, relationships, observations, expectations)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        return {'schema': 'PB_TRACE_RESULT_V1', 'status': 'FAIL_CLOSED',
                'reason': str(exc), 'authority_effect': 'NONE',
                'control_plane_effect': 'ANALYSIS_ONLY', 'authorized': False}


def _trace(r, entities, relationships, observations, expectations):
    if not isinstance(r, TraceRequest):
        raise ValueError('TYPED_REQUEST_REQUIRED')
    for rows, kind in ((entities, Entity), (relationships, Relationship),
                       (observations, Observation), (expectations, Expectation)):
        if not isinstance(rows, tuple) or any(not isinstance(x, kind) for x in rows):
            raise ValueError('TYPED_IMMUTABLE_INPUT_REQUIRED')
    _context(r.context)
    _refs(r.roots)
    if not r.roots or r.direction not in ('UPSTREAM', 'DOWNSTREAM'):
        raise ValueError('TRAVERSAL_REQUEST_INVALID')
    if type(r.max_depth) is not int or type(r.max_nodes) is not int or not (
            0 <= r.max_depth <= 1000 and 1 <= r.max_nodes <= 100000):
        raise ValueError('TRAVERSAL_BOUND_INVALID')
    if not _current(r.current, r):
        raise ValueError('STALE_REQUEST')
    nodes = _unique(entities, 'object_id')
    edges = _unique(relationships, 'edge_id')
    scopes = _unique(observations, 'scope_id')
    exps = _unique(expectations, 'expectation_id')
    for n in nodes.values():
        _text(n.object_type, n.source_ref)
    for edge in edges.values():
        _text(edge.relation_type, edge.from_object_id, edge.to_object_id)
        _refs(edge.provenance_refs)
        if not edge.provenance_refs:
            raise ValueError('EDGE_PROVENANCE_REQUIRED')
        _refs(edge.collision_scopes)
        _context(edge.context)
        _valid_binding(edge.binding)
    for scope in scopes.values():
        for refs in (scope.relation_types, scope.object_ids, scope.evidence_refs, scope.limitations):
            _refs(refs)
        _valid_binding(scope.binding)
        if type(scope.observable) is not bool or type(scope.exhaustive) is not bool:
            raise ValueError('OBSERVATION_FLAGS_INVALID')
        if not scope.evidence_refs or not scope.relation_types:
            raise ValueError('OBSERVATION_BASIS_REQUIRED')
        if scope.exhaustive:
            _text(scope.closure_basis_ref)
            if not scope.observable or scope.limitations:
                raise ValueError('INVALID_CLOSURE_ASSERTION')
            if scope.inventory_sha256 != inventory_digest(entities, relationships):
                raise ValueError('CLOSURE_INVENTORY_MISMATCH')
    for exp in exps.values():
        _text(exp.from_object_id, exp.to_object_id, exp.relation_type, exp.scope_id,
              exp.invariant_ref, exp.consequence)
        _refs(exp.basis_refs)
        if not exp.basis_refs or type(exp.applicable) is not bool:
            raise ValueError('EXPLICIT_EXPECTATION_BASIS_REQUIRED')
        _context(exp.context)
        _valid_binding(exp.binding)

    def covers(scope, edge):
        return (edge.relation_type in scope.relation_types and
                {edge.from_object_id, edge.to_object_id} <= set(scope.object_ids))

    usable, unresolved = {}, []
    for key, edge in edges.items():
        reason = None
        if not _current(edge.binding, r):
            reason = 'STALE_RELATIONSHIP'
        elif edge.context != r.context:
            reason = 'CONTEXT_MISMATCH'
        elif edge.from_object_id not in nodes or edge.to_object_id not in nodes:
            reason = 'ORPHANED_ENDPOINT'
        elif not any(s.observable and _current(s.binding, r) and covers(s, edge)
                     for s in scopes.values()):
            reason = 'UNOBSERVABLE_OR_OUTSIDE_SCOPE'
        if reason:
            # No hidden endpoint or provenance payload is copied into output.
            detail = {'reason': reason}
            if any(s.observable and covers(s, edge) for s in scopes.values()):
                detail.update(edge_id=key, provenance_refs=list(edge.provenance_refs),
                              collision_scopes=sorted(set(edge.collision_scopes)))
            unresolved.append(detail)
        else:
            usable[key] = edge

    visible_ids = {i for s in scopes.values() if s.observable and _current(s.binding, r)
                   for i in s.object_ids}
    roots = sorted(set(r.roots))
    if not set(roots) <= visible_ids:
        raise ValueError('ROOT_NOT_OBSERVABLE')
    if len(roots) > r.max_nodes:
        raise ValueError('ROOTS_EXCEED_NODE_BOUND')
    visited = set(roots) & nodes.keys()
    missing_roots = len(set(roots) - nodes.keys())
    queue = deque((x, 0) for x in sorted(visited))
    traversed, boundaries, revisits = set(), [], 0
    adjacency = {}
    for edge in usable.values():
        start, end = ((edge.from_object_id, edge.to_object_id) if r.direction == 'DOWNSTREAM'
                      else (edge.to_object_id, edge.from_object_id))
        adjacency.setdefault(start, []).append((edge.edge_id, end))
    while queue:
        node, depth = queue.popleft()
        for eid, peer in sorted(adjacency.get(node, [])):
            if peer in visited:
                traversed.add(eid)
                revisits += 1
            elif depth >= r.max_depth:
                boundaries.append({'edge_id': eid, 'reason': 'DEPTH_LIMIT'})
            elif len(visited) >= r.max_nodes:
                boundaries.append({'edge_id': eid, 'reason': 'NODE_LIMIT'})
            else:
                traversed.add(eid)
                visited.add(peer)
                queue.append((peer, depth + 1))

    gaps, satisfied, evaluated, unobservable_expectations = [], [], 0, 0
    for exp in exps.values():
        scope = scopes.get(exp.scope_id)
        classification = None
        limitations = list(scope.limitations) if scope else ['OBSERVATION_SCOPE_MISSING']
        if exp.context != r.context or not _current(exp.binding, r):
            classification = 'UNRESOLVED'
            limitations.append('EXPECTATION_STALE_OR_CONTEXT_MISMATCH')
        elif scope is None or not _current(scope.binding, r):
            classification = 'UNRESOLVED'
            limitations.append('OBSERVATION_MISSING_OR_STALE')
        elif not scope.observable:
            classification = 'UNOBSERVABLE'
        elif not covers(scope, exp):
            classification = 'UNOBSERVABLE'
            limitations.append('OUTSIDE_EXPLICIT_OBSERVATION_SCOPE')
        elif not exp.applicable:
            classification = 'NOT_APPLICABLE'
        else:
            evaluated += 1
            matching = [e for e in usable.values() if (
                e.from_object_id, e.to_object_id, e.relation_type, e.context) == (
                exp.from_object_id, exp.to_object_id, exp.relation_type, exp.context)]
            if matching:
                satisfied.append(exp.expectation_id)
                continue
            # An orphaned or stale matching assertion is unresolved, not proof of absence.
            ambiguous = any((e.from_object_id, e.to_object_id, e.relation_type) == (
                exp.from_object_id, exp.to_object_id, exp.relation_type) for e in edges.values())
            if ambiguous:
                classification = 'UNRESOLVED'
                limitations.append('MATCHING_ASSERTION_UNUSABLE')
            elif scope.exhaustive:
                classification = 'PROVEN_MISSING'
                limitations.append('PROOF_RELATIVE_TO_ATTESTED_FINITE_INVENTORY_ONLY')
            else:
                classification = 'OBSERVED_MISSING'
                limitations.append('SOURCE_EXHAUSTIVENESS_NOT_ESTABLISHED')
        if classification == 'UNOBSERVABLE':
            unobservable_expectations += 1
        # Expectations are preauthorized statements. For unobservable scopes disclose
        # only their public expectation ID and classification, never endpoint identities.
        gap = {'schema': 'PB_GAP_CANDIDATE_V1', 'expectation_id': exp.expectation_id,
               'classification': classification, 'observation_scope': exp.scope_id,
               'expected': None if classification == 'UNOBSERVABLE' else {
                   'from_object_id': exp.from_object_id, 'to_object_id': exp.to_object_id,
                   'relation_type': exp.relation_type, 'context': asdict(exp.context)},
               'expectation_basis': list(exp.basis_refs), 'invariant_ref': exp.invariant_ref,
               'expectation_binding': asdict(exp.binding),
               'observation_binding': asdict(scope.binding) if scope else None,
               'observation_evidence': list(scope.evidence_refs) if scope else [],
               'confidence': 'BOUNDED_PROOF' if classification == 'PROVEN_MISSING' else 'LIMITED',
               'limitations': sorted(set(limitations)), 'consequence': exp.consequence,
               'derived_expectation_is_observed_fact': False, 'gap_is_defect': False,
               'authority_effect': 'NONE', 'authorized': False}
        gap['gap_id'] = _ref('PB_GAP', gap)
        gaps.append(gap)

    closed = bool(scopes) and all(s.observable and s.exhaustive and _current(s.binding, r)
                                 for s in scopes.values())
    complete = closed and not (unresolved or boundaries or missing_roots or unobservable_expectations)
    no_gap = bool(exps) and complete and not gaps and len(satisfied) == len(exps)
    coverage = {'schema': 'PB_TRACE_COVERAGE_V1', 'entity_count': len(nodes),
                'relationship_count': len(edges), 'visited_entity_count': len(visited),
                'traversed_relationship_count': len(traversed),
                'unresolved_relationship_count': len(unresolved),
                'expectation_count': len(exps), 'evaluated_expectation_count': evaluated,
                'satisfied_expectation_count': len(satisfied), 'gap_candidate_count': len(gaps),
                'missing_root_count': missing_roots, 'revisit_count': revisits,
                'termination': 'BOUND_REACHED' if boundaries else 'QUEUE_EXHAUSTED',
                'boundaries': sorted(boundaries, key=lambda x: (x['edge_id'], x['reason'])),
                'finite_observation_closed': closed, 'bounded_traversal_complete': complete,
                'global_completeness_proven': False,
                'conclusion': 'NO_MATERIAL_GAP_FOUND_WITHIN_EXPLICIT_EXPECTATIONS' if no_gap else
                              'GAP_CANDIDATES_FOUND' if gaps else 'NO_GAP_OBSERVED',
                'scope_ids': sorted(scopes), 'authority_effect': 'NONE'}
    result = {'schema': 'PB_TRACE_RESULT_V1', 'status': 'PASS', 'binding': asdict(r.current),
              'context': asdict(r.context), 'roots': roots, 'direction': r.direction,
              'entities': [asdict(nodes[x]) for x in sorted(visited)],
              'relationships': [asdict(usable[x]) for x in sorted(traversed)],
              'unresolved_relationships': unresolved, 'gaps': gaps,
              'satisfied_expectation_ids': satisfied, 'coverage': coverage,
              'collision_scopes': sorted({c for e in edges.values() for c in e.collision_scopes
                                         if any(s.observable and covers(s, e) for s in scopes.values())}),
              'authority_effect': 'NONE', 'authorized': False,
              'control_plane_effect': 'ANALYSIS_ONLY',
              'limitations': ['INPUT_DISCLOSURE_MUST_BE_AUTHORIZED_BY_EXISTING_SECURITY_PROJECTION',
                              'SOURCE_CLOSURE_ATTESTATION_IS_NOT_INDEPENDENTLY_VERIFIED',
                              'COVERAGE_IS_NOT_GLOBAL_COMPLETENESS']}
    result['result_id'] = _ref('PB_TRACE_RESULT', result)
    return result


def propose_reconciliation(result: dict) -> dict:
    """Evidence-gathering/review suggestions only; deliberately no executable action."""
    if result.get('status') != 'PASS' or result.get('schema') != 'PB_TRACE_RESULT_V1':
        raise ValueError('PASS_TRACE_RESULT_REQUIRED')
    if result.get('result_id') != _ref('PB_TRACE_RESULT', {k:v for k,v in result.items() if k != 'result_id'}):
        raise ValueError('TRACE_RESULT_DIGEST_MISMATCH')
    proposal = {'schema': 'PB_RECONCILIATION_PROPOSAL_V1', 'trace_result_id': result['result_id'],
                'binding': result['binding'], 'collision_scopes': result['collision_scopes'],
                'steps': [{'gap_id': g['gap_id'], 'kind': 'REVIEW_EXPLICIT_EXPECTATION' if
                           g['classification'] == 'PROVEN_MISSING' else 'GATHER_BOUNDED_EVIDENCE'}
                          for g in result['gaps'] if g['classification'] != 'NOT_APPLICABLE'],
                'required_gates': ['CURRENTNESS', 'EXISTING_AUTHORITY', 'COLLISION', 'HUMAN_EFFECT_APPROVAL'],
                'permitted_effects': [], 'authorized': False, 'authority_effect': 'NONE',
                'execution_created': False, 'claim_created': False, 'lease_created': False,
                'control_plane_effect': 'ANALYSIS_ONLY'}
    proposal['proposal_id'] = _ref('PB_RECONCILIATION', proposal)
    return proposal


def from_work_landscape(projection: dict, binding: Binding):
    """Reuse canonical Work Landscape identities; never promote it to exhaustive."""
    if projection.get('schema') != 'PB_WORK_LANDSCAPE_PROJECTION_V1' or projection.get('status') != 'PASS':
        raise ValueError('PASS_WORK_LANDSCAPE_REQUIRED')
    if projection.get('canonical_main_ref') != binding.canonical_main_ref:
        raise ValueError('LANDSCAPE_SOURCE_MISMATCH')
    entities = tuple(Entity(n['node_id'], n['node_kind'], n['source_ref']) for n in projection['nodes'])
    edges = tuple(Relationship(_ref('PB_TRACE_EDGE', e), e['edge_kind'], e['from_id'], e['to_id'],
                               (binding.source_ref,), binding) for e in projection['edges'])
    scope = Observation('WORK_LANDSCAPE', tuple(sorted({e.relation_type for e in edges})),
                        tuple(sorted({n.object_id for n in entities})), (binding.source_ref,), binding,
                        limitations=('WORK_LANDSCAPE_IS_A_DERIVED_PARTIAL_PROJECTION',))
    return entities, edges, (scope,)
