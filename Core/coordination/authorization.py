# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/security/authorization.py
# Only import paths are changed to the FU coordination package (S6 assimilation).

class AuthorizationError(Exception):
    pass


def authorize_and_audit(
    store, *, actor_id, subject_id, domain_id, capability, audit_event_id,
    created_at_utc=None, details=None
):
    """Evaluate current durable authority and record the decision before disclosure."""
    if not audit_event_id:
        raise AuthorizationError("missing_audit_event_id")
    decision=store.evaluate_compartment_authority(
        actor_id=actor_id,
        subject_id=subject_id,
        domain_id=domain_id,
        capability=capability
    )
    grant_refs=list(decision.get("grant_refs") or [])
    store.record_security_audit({
        "audit_event_id":audit_event_id,
        "event_type":"AUTHORIZATION_EVALUATED",
        "actor_id":actor_id or None,
        "subject_id":subject_id or None,
        "domain_id":domain_id or None,
        "capability":capability or None,
        "grant_id":grant_refs[0] if len(grant_refs)==1 else None,
        "decision":decision["decision"],
        "reason_code":decision["reason_code"],
        "details":{
            "grant_refs":grant_refs,
            **(details or {})
        },
        "created_at_utc":created_at_utc
    })
    return decision
