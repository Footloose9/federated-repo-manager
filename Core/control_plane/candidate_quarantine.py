"""Immutable local evidence artifacts, not a candidate/authority registry.

The caller chooses an authorized evidence directory. No Store access, source
publication, cleanup, rule installation or candidate execution occurs here.
Discovery reads and verifies the artifacts rather than maintaining an index.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Mapping

from Core.control_plane.transition_assurance import STATES, _fresh, _strings as _refs, evaluate_failed_retry
from Core.control_plane.trace_gap import _time as parse_utc
from Core.control_plane.evidence_custody import _canonical_json as _bytes

SCHEMA = 'PB_CANDIDATE_QUARANTINE_V1'
FAILURES = {'QUARANTINED_FAILED', 'CANARY_FAILED'}
TERMINAL = {'REJECTED', 'SEMANTICALLY_SUPERSEDED'}


def _ref(value):
    return 'PB_QUARANTINE_EVIDENCE:' + hashlib.sha256(_bytes(value)).hexdigest()


def _fail(reason):
    return {'schema': SCHEMA, 'status': 'FAIL_CLOSED', 'reason': reason,
            'authority_effect': 'NONE', 'mutation_performed': False}


def build_quarantine_evidence(*, provenance: Mapping, state: str,
        failure_learning: Mapping | None = None, predecessor_ref: str | None = None,
        validation: Mapping | None = None, now_utc: str) -> dict:
    """Bind canonical identities and R001 causal evidence to one immutable event."""
    required = ('candidate_ref', 'candidate_commit', 'candidate_tree', 'base_commit',
                'worker_id', 'session_id', 'lane_id', 'input_fingerprint',
                'known_good_predecessor', 'unlock_condition', 'safe_retry_boundary', 'retry_policy')
    if (not isinstance(provenance, Mapping) or any(not isinstance(provenance.get(k), str) or not provenance[k] for k in required)
            or not _refs(provenance.get('evidence_refs')) or not isinstance(provenance.get('dependency_state'), Mapping)
            or any(not re.fullmatch('[0-9a-f]{40}', provenance[k]) for k in ('candidate_commit', 'candidate_tree', 'base_commit'))):
        return _fail('EXACT_SOURCE_LANE_PROVENANCE_REQUIRED')
    if not isinstance(state,str) or state not in STATES:return _fail('QUARANTINE_STATE_INVALID')
    try:parse_utc(now_utc)
    except (ValueError,TypeError,AttributeError):return _fail('RECORDING_TIME_INVALID')
    if predecessor_ref is not None and (not isinstance(predecessor_ref,str) or not re.fullmatch('PB_QUARANTINE_EVIDENCE:[0-9a-f]{64}', predecessor_ref)):return _fail('PREDECESSOR_REF_INVALID')
    if failure_learning is not None and not isinstance(failure_learning,Mapping):return _fail('FAILURE_LEARNING_INVALID')
    if validation is not None and not isinstance(validation,Mapping):return _fail('VALIDATION_INVALID')
    receipt = dict(failure_learning or {})
    if state in FAILURES:
        if any(not isinstance(receipt.get(k),Mapping) for k in ('incident','causal','prevention')):return _fail('BOUND_FAILURE_LEARNING_REQUIRED')
        retry = evaluate_failed_retry(receipt=receipt, candidate_ref=provenance['candidate_ref'],
                input_fingerprint=provenance['input_fingerprint'], retry_boundary=provenance['safe_retry_boundary'])
        incident = receipt.get('incident', {})
        if (retry.get('status') != 'PASS' or retry.get('retry_state') != 'SUPPRESS_IDENTICAL_FAILED_ATTEMPT'
                or any(incident.get(k) != provenance[k] for k in ('known_good_predecessor', 'unlock_condition', 'safe_retry_boundary'))):
            return _fail('BOUND_FAILURE_LEARNING_REQUIRED')
    validation = dict(validation or {})
    if state in {'VALIDATED', 'CANARY_PASSED', 'PROMOTABLE', 'PROMOTED', 'CONVERGED'}:
        if (validation.get('passed') is not True or validation.get('candidate_commit') != provenance['candidate_commit']
                or validation.get('input_fingerprint') != provenance['input_fingerprint']
                or validation.get('currentness') not in {'EXACT_CURRENT', 'MATERIALLY_CURRENT'}
                or not _refs(validation.get('evidence_refs')) or not _fresh(validation, now_utc)):
            return _fail('CURRENT_EXACT_VALIDATION_REQUIRED')
    basis = {'schema': SCHEMA, 'evidence_profile':'IMMUTABLE_CAUSAL_EVENT_V1', 'provenance': dict(provenance), 'state': state,
             'failure_learning': receipt, 'predecessor_ref': predecessor_ref,
             'validation': validation, 'recorded_at_utc': now_utc,
             'supersession_state':'SEMANTICALLY_SUPERSEDED' if state=='SEMANTICALLY_SUPERSEDED' else 'NOT_PROVEN',
             'authority_effect': 'NONE', 'control_plane_effect': 'LOCAL_EVIDENCE_ONLY'}
    return {'status': 'PASS', **basis, 'event_ref': _ref(basis)}


def _validated(event):
    if not isinstance(event, Mapping) or event.get('status') != 'PASS' or event.get('schema') != SCHEMA:return False
    basis = {k: v for k, v in event.items() if k not in {'event_ref', 'status'}}
    if event.get('event_ref') != _ref(basis):return False
    rebuilt = build_quarantine_evidence(provenance=event.get('provenance', {}), state=event.get('state'),
            failure_learning=event.get('failure_learning'), predecessor_ref=event.get('predecessor_ref'),
            validation=event.get('validation'), now_utc=event.get('recorded_at_utc'))
    return rebuilt.get('event_ref') == event.get('event_ref')


def _root(root):
    path = Path(root).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):raise ValueError('EVIDENCE_ROOT_SYMLINK')
    if not path.is_dir():raise ValueError('EXISTING_AUTHORIZED_EVIDENCE_DIRECTORY_REQUIRED')
    return path


def _read(root):
    records = {}
    for path in sorted(root.glob('quarantine-*.json')):
        # Evidence directories also contain publication/validation receipts.
        # Only this writer's content-addressed event namespace is an event.
        if not re.fullmatch(r'quarantine-[0-9a-f]{64}\.json',path.name):continue
        if path.is_symlink() or not path.is_file():raise ValueError('EVIDENCE_PATH_INVALID')
        event = json.loads(path.read_text(encoding='utf-8'))
        if not _validated(event) or path.name != 'quarantine-' + event['event_ref'].split(':')[1] + '.json':raise ValueError('EVIDENCE_DIGEST_INVALID')
        records[event['event_ref']] = event
    for event in records.values():
        prev = event.get('predecessor_ref')
        if prev:
            if prev not in records:raise ValueError('EVIDENCE_PREDECESSOR_MISSING')
            a, b = event['provenance'], records[prev]['provenance']
            if any(a[k] != b[k] for k in ('candidate_ref', 'candidate_commit', 'input_fingerprint', 'safe_retry_boundary')):
                raise ValueError('EVIDENCE_PREDECESSOR_BINDING_MISMATCH')
            if records[prev]['state'] in TERMINAL:raise ValueError('TERMINAL_EVIDENCE_CANNOT_BE_UNLOCKED')
            if records[prev]['state'] in FAILURES and event['state'] not in FAILURES | TERMINAL:
                retry=evaluate_failed_retry(receipt=records[prev]['failure_learning'],candidate_ref=a['candidate_ref'],
                        input_fingerprint=a['input_fingerprint'],retry_boundary=a['safe_retry_boundary'],
                        now_utc=event['recorded_at_utc'],unlock_evidence=event['validation'])
                if retry.get('retry_state')!='REVALIDATION_REQUIRED':raise ValueError('FAILED_CANDIDATE_UNLOCK_UNPROVEN')
    return records


def append_quarantine_evidence(*, evidence_dir, event: Mapping) -> dict:
    """Exclusive append; durable evidence only. Existing bytes never overwritten."""
    if not _validated(event):return _fail('QUARANTINE_EVIDENCE_INVALID')
    temporary = None
    try:
        root = _root(evidence_dir)
        records = _read(root)
        prev = event.get('predecessor_ref')
        if prev and prev not in records:return _fail('EVIDENCE_PREDECESSOR_MISSING')
        if prev:
            a, b = event['provenance'], records[prev]['provenance']
            if any(a[k] != b[k] for k in ('candidate_ref', 'candidate_commit', 'input_fingerprint', 'safe_retry_boundary')):
                return _fail('EVIDENCE_PREDECESSOR_BINDING_MISMATCH')
            if records[prev]['state'] in TERMINAL:return _fail('TERMINAL_EVIDENCE_CANNOT_BE_UNLOCKED')
            if records[prev]['state'] in FAILURES and event['state'] not in FAILURES | TERMINAL:
                unlock = event.get('validation', {})
                retry = evaluate_failed_retry(receipt=records[prev]['failure_learning'], candidate_ref=a['candidate_ref'],
                        input_fingerprint=a['input_fingerprint'], retry_boundary=a['safe_retry_boundary'],
                        now_utc=event['recorded_at_utc'], unlock_evidence=unlock)
                if retry.get('retry_state') != 'REVALIDATION_REQUIRED':return _fail('FAILED_CANDIDATE_UNLOCK_UNPROVEN')
        destination = root / ('quarantine-' + event['event_ref'].split(':')[1] + '.json')
        payload = _bytes(event) + b'\n'
        if destination.exists():
            if destination.read_bytes() != payload:return _fail('EXISTING_EVIDENCE_BYTES_DIFFER')
            return {'schema': SCHEMA, 'status': 'PASS', 'publication_state': 'ALREADY_PRESENT',
                    'event_ref': event['event_ref'], 'durability_verified': True, 'authority_effect': 'NONE', 'mutation_performed': False}
        fd, temporary = tempfile.mkstemp(prefix='.quarantine-append-', dir=root)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(payload); stream.flush(); os.fsync(stream.fileno())
        try:os.link(temporary, destination)  # Atomic no-overwrite on supported filesystems.
        except FileExistsError:
            if destination.is_symlink() or destination.read_bytes() != payload:return _fail('CONCURRENT_EVIDENCE_CONFLICT')
        if os.name != 'nt':
            directory_fd = os.open(root, os.O_RDONLY)
            try:os.fsync(directory_fd)
            finally:os.close(directory_fd)
        return {'schema': SCHEMA, 'status': 'PASS', 'publication_state': 'APPENDED',
                'event_ref': event['event_ref'], 'durability_verified': True, 'authority_effect': 'NONE',
                'control_plane_effect': 'LOCAL_EVIDENCE_ONLY', 'mutation_performed': True}
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return _fail(type(exc).__name__ + ':' + str(exc))
    finally:
        if temporary:
            try:os.unlink(temporary)
            except FileNotFoundError:pass


def discover_quarantine(*, evidence_dir, candidate_ref=None, input_fingerprint=None,
        retry_boundary=None, now_utc=None, unlock_evidence=None) -> dict:
    """A later session can discover failures by input fingerprint, across branches."""
    legacy=[]
    try:
        root=_root(evidence_dir);records = _read(root)
        marker=root/'PB_CANDIDATE_QUARANTINED.json'
        if marker.exists():
            if marker.is_symlink():raise ValueError('EVIDENCE_PATH_INVALID')
            value=json.loads(marker.read_text(encoding='utf-8-sig'))
            if not isinstance(value,dict) or value.get('schema')!=SCHEMA:raise ValueError('LEGACY_MARKER_INVALID')
            legacy=[{'schema':SCHEMA,'status':value.get('status'),'receipt_ref':value.get('receipt_ref'),
                     'provenance_state':'AMBIGUOUS','authority_effect':'NONE'}]
    except (OSError, ValueError, TypeError, KeyError) as exc:return _fail(type(exc).__name__ + ':' + str(exc))
    matches = [e for e in records.values() if (candidate_ref is None or e['provenance']['candidate_ref'] == candidate_ref)
               and (input_fingerprint is None or e['provenance']['input_fingerprint'] == input_fingerprint)]
    previous = {e['predecessor_ref'] for e in matches if e['predecessor_ref']}
    tips = [e for e in matches if e['event_ref'] not in previous]
    groups = {}
    for tip in tips:
        p = tip['provenance']; groups.setdefault((p['candidate_ref'], p['candidate_commit'], p['input_fingerprint'], p['safe_retry_boundary']), []).append(tip)
    if legacy or any(len(v) > 1 for v in groups.values()):state = 'AMBIGUOUS'
    elif not tips:state = 'NO_EVIDENCE'
    else:state = 'DISCOVERED'
    retry = []
    for event in tips:
        if event['state'] in FAILURES and retry_boundary == event['provenance']['safe_retry_boundary']:
            p = event['provenance']
            retry.append(evaluate_failed_retry(receipt=event['failure_learning'], candidate_ref=p['candidate_ref'],
                         input_fingerprint=p['input_fingerprint'], retry_boundary=retry_boundary,
                         now_utc=now_utc, unlock_evidence=unlock_evidence))
    return {'schema': SCHEMA, 'status': 'PASS', 'discovery_state': state,
            'events': sorted(matches, key=lambda e: e['event_ref']), 'tips': sorted(tips, key=lambda e: e['event_ref']),
            'legacy_unbound_evidence':legacy,
            'retry_recommendations': retry, 'authority_effect': 'NONE', 'mutation_performed': False,
            'cleanup_authorized': False, 'rule_installed': False}
