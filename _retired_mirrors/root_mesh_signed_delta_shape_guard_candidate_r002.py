"""Isolated scalar/container shape guard layered above the reviewed candidate.

This noncanonical candidate only rejects malformed input before the existing
candidate and unchanged base receiver run. It does not open a transport,
mutate Root or Project Brain state, or grant authority.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from root_mesh_signed_delta_candidate_adapter_r001 import CandidateOfflineDeltaReceiver


class StrictCandidateOfflineDeltaReceiver:
    """Fail-closed shape guard for values that otherwise reach int/hash/key paths."""

    def __init__(self, state_path: Path, receiver_peer: str):
        self._base = CandidateOfflineDeltaReceiver(state_path, receiver_peer)

    @property
    def head(self) -> str:
        return self._base.head

    @property
    def state(self) -> dict[str, Any]:
        return self._base.state

    def deliver(self, envelope: Any, *, now: Any) -> dict[str, Any]:
        if not isinstance(envelope, dict):
            return {"status": "REJECTED", "reason": "MALFORMED_ENVELOPE"}
        authorization = envelope.get("authorization")
        if not isinstance(authorization, dict):
            return {"status": "REJECTED", "reason": "MALFORMED_AUTHORIZATION"}
        if not isinstance(envelope.get("payload"), dict):
            return {"status": "REJECTED", "reason": "MALFORMED_PAYLOAD"}
        if type(envelope.get("envelope_id")) is not str:
            return {"status": "REJECTED", "reason": "MALFORMED_ENVELOPE_ID"}
        if type(envelope.get("created_at")) is not int or type(envelope.get("expires_at")) is not int:
            return {"status": "REJECTED", "reason": "MALFORMED_TIME"}
        if type(authorization.get("expires_at")) is not int:
            return {"status": "REJECTED", "reason": "MALFORMED_AUTHORIZATION_EXPIRY"}
        if type(now) is not int:
            return {"status": "REJECTED", "reason": "MALFORMED_NOW"}
        return self._base.deliver(envelope, now=now)
