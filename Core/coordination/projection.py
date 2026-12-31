# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/security/projection.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from .authorization import authorize_and_audit
from .bounded_context import compile_context
from .bounded import export_corpus


def _denied_projection(kind, decision, *, audit_event_id, subject_id, domain_id):
    return {
        "schema":"PROJECT_BRAIN_CONTROLLED_PROJECTION_V1",
        "projection_kind":kind,
        "decision":decision["decision"],
        "reason_code":decision["reason_code"],
        "grant_refs":list(decision.get("grant_refs") or []),
        "audit_event_id":audit_event_id,
        "subject_id":subject_id,
        "domain_id":domain_id,
        "payload":None
    }


def _pre_release_recheck(
    store, *, actor_id, subject_id, domain_id, capability,
    audit_event_id, created_at_utc, projection_kind
):
    return authorize_and_audit(
        store,
        actor_id=actor_id,
        subject_id=subject_id,
        domain_id=domain_id,
        capability=capability,
        audit_event_id=f"{audit_event_id}:PRE_RELEASE",
        created_at_utc=created_at_utc,
        details={
            "projection_kind":projection_kind,
            "phase":"PRE_RELEASE_RECHECK"
        }
    )


def controlled_context_projection(
    store, query, *, actor_id, subject_id, domain_id, audit_event_id,
    allowed_privacy_classes=None, max_chars=12000, limit=20, created_at_utc=None
):
    decision=authorize_and_audit(
        store,
        actor_id=actor_id,
        subject_id=subject_id,
        domain_id=domain_id,
        capability="RETRIEVE",
        audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,
        details={"projection_kind":"CONTEXT","phase":"INITIAL"}
    )
    if decision["decision"] != "ALLOW":
        return _denied_projection(
            "CONTEXT",decision,audit_event_id=audit_event_id,
            subject_id=subject_id,domain_id=domain_id
        )
    payload=compile_context(
        store,query,subject_id=subject_id,domain_id=domain_id,
        allowed_privacy_classes=allowed_privacy_classes,
        max_chars=max_chars,limit=limit
    )
    final=_pre_release_recheck(
        store,actor_id=actor_id,subject_id=subject_id,domain_id=domain_id,
        capability="RETRIEVE",audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,projection_kind="CONTEXT"
    )
    if final["decision"] != "ALLOW":
        return _denied_projection(
            "CONTEXT",final,audit_event_id=f"{audit_event_id}:PRE_RELEASE",
            subject_id=subject_id,domain_id=domain_id
        )
    return {
        "schema":"PROJECT_BRAIN_CONTROLLED_PROJECTION_V1",
        "projection_kind":"CONTEXT",
        "decision":"ALLOW",
        "reason_code":final["reason_code"],
        "grant_refs":list(final.get("grant_refs") or []),
        "audit_event_id":f"{audit_event_id}:PRE_RELEASE",
        "subject_id":subject_id,
        "domain_id":domain_id,
        "payload":payload
    }


def controlled_export_projection(
    store, *, actor_id, subject_id, domain_id, audit_event_id,
    allowed_privacy_classes=None, created_at_utc=None
):
    decision=authorize_and_audit(
        store,
        actor_id=actor_id,
        subject_id=subject_id,
        domain_id=domain_id,
        capability="EXPORT",
        audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,
        details={"projection_kind":"EXPORT","phase":"INITIAL"}
    )
    if decision["decision"] != "ALLOW":
        return _denied_projection(
            "EXPORT",decision,audit_event_id=audit_event_id,
            subject_id=subject_id,domain_id=domain_id
        )
    payload=export_corpus(
        store,subject_id=subject_id,domain_id=domain_id,
        allowed_privacy_classes=allowed_privacy_classes
    )
    final=_pre_release_recheck(
        store,actor_id=actor_id,subject_id=subject_id,domain_id=domain_id,
        capability="EXPORT",audit_event_id=audit_event_id,
        created_at_utc=created_at_utc,projection_kind="EXPORT"
    )
    if final["decision"] != "ALLOW":
        return _denied_projection(
            "EXPORT",final,audit_event_id=f"{audit_event_id}:PRE_RELEASE",
            subject_id=subject_id,domain_id=domain_id
        )
    return {
        "schema":"PROJECT_BRAIN_CONTROLLED_PROJECTION_V1",
        "projection_kind":"EXPORT",
        "decision":"ALLOW",
        "reason_code":final["reason_code"],
        "grant_refs":list(final.get("grant_refs") or []),
        "audit_event_id":f"{audit_event_id}:PRE_RELEASE",
        "subject_id":subject_id,
        "domain_id":domain_id,
        "payload":payload
    }
