"""Anima — continuity and preservation.

Preserves state across sessions. Handles session recovery and
continuity. No authority — only preserves and restores.
"""
from dataclasses import dataclass, asdict, fields
from copy import deepcopy
import json
import os
import tempfile
from pathlib import Path
from Core.content_store import ContentStore, ContentKey
from typing import Any
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class SessionState:
    """Serializable session state."""
    session_id: str
    events: list[dict]  # Serialized events
    metadata: dict
    timestamp: str


@dataclass(frozen=True, slots=True)
class ContinuityResult:
    """Result of a continuity operation."""
    success: bool
    restored_events: int
    session_id: str
    error: str | None = None


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)

def _event_wire(event):
    raw = asdict(event)
    raw['kind'] = event.kind.value
    return raw

def _decode_wire(raw):
    if type(raw) is not dict or set(raw) != {f.name for f in fields(Event)}:
        raise ValueError('missing or unknown event fields')
    for key in ('event_id', 'kind', 'subject', 'source_faculty', 'timestamp'):
        if type(raw[key]) is not str or not raw[key]:
            raise ValueError('invalid ' + key)
    if type(raw['payload']) is not dict:
        raise ValueError('invalid payload')
    parent = raw['causal_parent']
    if parent is not None and (type(parent) is not str or not parent):
        raise ValueError('invalid causal parent')
    _canonical(raw)
    data = deepcopy(raw)
    data['kind'] = EventKind(data['kind'])
    return Event(**data)

def _validate_causal_graph(records):
    done = set()
    for event_id in records:
        path = set()
        current = event_id
        while current in records and current not in done:
            if current in path:
                raise ValueError('causal cycle: ' + current)
            path.add(current)
            current = records[current]['causal_parent']
        done.update(path)


class Anima:
    """Continuity and preservation faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus

    def snapshot(self, session_id: str, metadata: dict | None = None) -> SessionState:
        """Create a snapshot of the current event bus state."""
        events = self._bus.history()
        return SessionState(session_id, [_event_wire(e) for e in events],
            deepcopy(metadata) if metadata is not None else {},
            events[-1].timestamp if events else '')

    def restore(self, state: SessionState) -> ContinuityResult:
        # Serial restoration only. No historical effect callbacks.
        try:
            proposed = {}
            for e in self._bus.history():
                raw = _event_wire(e)
                _decode_wire(raw)
                if e.event_id in proposed and _canonical(proposed[e.event_id]) != _canonical(raw):
                    raise ValueError('conflicting existing event identity')
                proposed[e.event_id] = raw
            additions = []
            for raw in state.events:
                evt = _decode_wire(raw)
                normalized = _event_wire(evt)
                if evt.event_id in proposed:
                    if _canonical(proposed[evt.event_id]) != _canonical(normalized):
                        raise ValueError('conflicting event identity: ' + evt.event_id)
                    continue
                proposed[evt.event_id] = normalized
                additions.append(evt)
            _validate_causal_graph(proposed)
        except Exception as exc:
            return ContinuityResult(False, 0, state.session_id, str(exc))
        self._bus._history.extend(additions)
        return ContinuityResult(True, len(additions), state.session_id)

    def persist_snapshot(self, store: ContentStore, session_id: str, metadata: dict | None = None) -> ContentKey:
        # Explicit local checkpoint; no timestamp-based selection or side effect replay.
        state = self.snapshot(session_id, metadata)
        raw = asdict(state)
        records = {}
        for event in state.events:
            decoded = _decode_wire(event)
            prior = records.get(decoded.event_id)
            if prior is not None and _canonical(prior) != _canonical(event):
                raise ValueError('conflicting event identity')
            records[decoded.event_id] = event
        _validate_causal_graph(records)
        payload = _canonical({'schema': 'anima.session.v1', 'state': raw}).encode('utf-8')
        if type(state.session_id) is not str or not state.session_id.strip() or type(state.metadata) is not dict:
            raise ValueError('invalid session identity or metadata')
        with tempfile.NamedTemporaryFile(mode='wb', delete=False) as out:
            path = Path(out.name)
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        try:
            key = store.put(path)
            if store.verify(key).read_bytes() != payload:
                raise ValueError('checkpoint readback mismatch')
            return key
        finally:
            path.unlink(missing_ok=True)

    def restore_checkpoint(self, store: ContentStore, key: ContentKey) -> ContinuityResult:
        try:
            data = json.loads(store.verify(key).read_bytes())
            if type(data) is not dict or set(data) != {'schema', 'state'} or data['schema'] != 'anima.session.v1':
                raise ValueError('invalid checkpoint schema')
            raw = data['state']
            if type(raw) is not dict or set(raw) != {f.name for f in fields(SessionState)}:
                raise ValueError('invalid session fields')
            if type(raw['session_id']) is not str or not raw['session_id'].strip() or type(raw['events']) is not list or type(raw['metadata']) is not dict or type(raw['timestamp']) is not str:
                raise ValueError('invalid session data')
            _canonical(raw)
            return self.restore(SessionState(**raw))
        except Exception as exc:
            return ContinuityResult(False, 0, 'unresolved_checkpoint', str(exc))

    def continue_from(self, session_id: str,
                      state_loader: callable) -> ContinuityResult:
        """Continue from a previous session."""
        try:
            state = state_loader(session_id)
            return self.restore(state)
        except Exception as e:
            return ContinuityResult(
                success=False,
                restored_events=0,
                session_id=session_id,
                error=str(e),
            )


def create_anima(event_bus: EventBus) -> Anima:
    """Factory for creating an Anima instance."""
    return Anima(event_bus)


__all__ = [
    "SessionState",
    "ContinuityResult",
    "Anima",
    "create_anima",
]