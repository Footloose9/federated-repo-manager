"""Mandatory witness enforcement for the protected effects implemented in Core.

The authority module names the effects that must not happen without a bound
approval.  This module is the production entry point those mutation seams call
before touching bytes.  It delegates to the pinned witness engine (which uses the
laptop + Pi ``tier_local`` quorum for protected local effects, or ``tier2`` with
the phone for high-risk effects) and fails closed: an import error, missing
attestation, bad digest, replay or denied quorum all raise.

Callers must pass the exact protected-effect name from
``Core.recomposition.authority.PROTECTED_EFFECTS``, a stable subject that names
the thing being changed, and a digest of the full parameter payload when the
approval must bind specific bytes.
"""
from __future__ import annotations

from typing import Any


class ProtectedEffectDenied(PermissionError):
    """Raised when the witness quorum does not authorize a protected effect."""

    def __init__(self, action: str, subject: str, reason: str, facets: dict | None = None):
        self.action = action
        self.subject = subject
        self.reason = reason
        self.facets = facets or {}
        super().__init__(f"protected effect {action!r} on {subject!r} denied: {reason}")


def require_witness(action: str, subject: str, *, params_digest: str = "") -> dict[str, Any]:
    """Return witness decision facets or raise ``ProtectedEffectDenied``.

    The action must be a declared protected effect.  Any failure is a denial;
    there is no caller-supplied approval/attestation shortcut here.
    """
    from Core.recomposition import authority

    if action not in authority.PROTECTED_EFFECTS:
        raise ProtectedEffectDenied(action, str(subject), "unknown_protected_effect")
    if not isinstance(subject, str) or not subject:
        raise ProtectedEffectDenied(action, str(subject), "empty_subject")
    try:
        from engine_state import protected_effect_engine as engine
    except Exception as exc:  # fail closed if the enforcement layer cannot load
        raise ProtectedEffectDenied(action, subject, f"enforcement_unavailable:{type(exc).__name__}") from exc
    try:
        ok, reason, facets = engine.decide(action, subject, params_digest=params_digest)
    except Exception as exc:  # fail closed on any gate/state error
        raise ProtectedEffectDenied(action, subject, f"enforcement_error:{type(exc).__name__}") from exc
    if not ok:
        raise ProtectedEffectDenied(action, subject, reason, facets)
    return facets
