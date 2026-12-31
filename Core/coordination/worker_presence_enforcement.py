# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/worker_presence_enforcement.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .local_coordination_bridge import LocalCoordinationBridge
from .worker_presence_sidecar import current_sidecar_worker_registry
from .work_intent_presence_binding import bind_work_intent_to_presence

SCHEMA = "PB_WORKER_PRESENCE_ENFORCEMENT_V1"
HOSTED_SCHEMA = "PB_HOSTED_WORKER_PRESENCE_ATTESTATION_V1"

def _parse_utc(value: Any) -> datetime:
    if not isinstance(value,str) or not value:
        raise ValueError("UTC_TIMESTAMP_REQUIRED")
    d=datetime.fromisoformat(value.replace("Z","+00:00"))
    if d.tzinfo is None:
        raise ValueError("UTC_TIMESTAMP_OFFSET_REQUIRED")
    return d.astimezone(timezone.utc)

def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {"schema":SCHEMA,"status":"FAIL_CLOSED","reason":reason,**extra,
        "event_emitted":False,"authority_granted":False,
        "authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}
def _bind_hosted(
    event: Mapping[str,Any], attestation: Mapping[str,Any], now_utc: str
) -> dict[str,Any]:
    if attestation.get("schema")!=HOSTED_SCHEMA:
        return _fail("HOSTED_ATTESTATION_SCHEMA_MISMATCH")
    if attestation.get("status")!="VERIFIED_BY_ADAPTER":
        return _fail("HOSTED_ATTESTATION_NOT_VERIFIED")
    for key in ("session_id","process_id","worker_id","expires_at_utc","adapter_verification_ref"):
        if not isinstance(attestation.get(key),str) or not attestation.get(key):
            return _fail("HOSTED_ATTESTATION_FIELD_INVALID",field=key)
    if attestation["session_id"]!=event.get("session_id") or attestation["process_id"]!=event.get("process_id"):
        return _fail("HOSTED_ATTESTATION_IDENTITY_MISMATCH")
    try:
        if _parse_utc(attestation["expires_at_utc"])<=_parse_utc(now_utc):
            return _fail("HOSTED_ATTESTATION_EXPIRED")
    except ValueError:
        return _fail("HOSTED_ATTESTATION_TIME_INVALID")
    bound=deepcopy(dict(event))
    related=list(bound.get("related_refs") or [])
    related.extend([attestation["adapter_verification_ref"],"PB_PRESENCE_CLASS:HOSTED_ATTESTED"])
    bound["related_refs"]=sorted(set(related))
    return {"schema":SCHEMA,"status":"BOUND_HOSTED","bound_event":bound,
        "worker_id":attestation["worker_id"],"presence_expires_at_utc":attestation["expires_at_utc"],
        "presence_class":"HOSTED_ATTESTED","event_emitted":False,
        "authority_granted":False,"authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}
def prepare_enforced_work_intent(
    *, work_intent_event: Mapping[str,Any], now_utc: str,
    local_presence_store: Path|None=None,
    hosted_attestation: Mapping[str,Any]|None=None,
) -> dict[str,Any]:
    if not isinstance(work_intent_event,Mapping):
        return _fail("WORK_INTENT_NOT_OBJECT")
    if work_intent_event.get("event_type")!="WORK_INTENT":
        return _fail("EVENT_TYPE_NOT_WORK_INTENT")
    local=local_presence_store is not None
    hosted=hosted_attestation is not None
    if local==hosted:
        return _fail("EXACTLY_ONE_PRESENCE_MODE_REQUIRED")
    if local:
        registry=current_sidecar_worker_registry(local_presence_store,now_utc=now_utc)
        bound=bind_work_intent_to_presence(work_intent_event=work_intent_event,worker_registry=registry)
        if bound.get("status")!="BOUND":
            return _fail("LOCAL_PRESENCE_BINDING_FAILED",binding=bound)
        return {"schema":SCHEMA,"status":"BOUND_LOCAL","bound_event":bound["bound_event"],
            "worker_id":bound["worker_id"],"presence_expires_at_utc":bound["presence_expires_at_utc"],
            "presence_class":"LOCAL_SIDECAR","event_emitted":False,
            "authority_granted":False,"authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}
    return _bind_hosted(work_intent_event,hosted_attestation,now_utc)
def emit_enforced_work_intent(
    *, bridge: LocalCoordinationBridge, prepared: Mapping[str,Any]
) -> dict[str,Any]:
    if prepared.get("status") not in {"BOUND_LOCAL","BOUND_HOSTED"}:
        return _fail("PREPARED_BINDING_REQUIRED")
    event=prepared.get("bound_event")
    if not isinstance(event,Mapping):
        return _fail("BOUND_EVENT_REQUIRED")
    result=bridge.emit(event)
    return {"schema":SCHEMA,"status":"PASS" if result.get("status")=="PASS" else "FAIL_CLOSED",
        "presence_class":prepared.get("presence_class"),"worker_id":prepared.get("worker_id"),
        "presence_expires_at_utc":prepared.get("presence_expires_at_utc"),
        "event_emitted":result.get("status")=="PASS","bridge_result":result,
        "authority_granted":False,"authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}

def classify_legacy_unbound_intent(event: Mapping[str,Any]) -> dict[str,Any]:
    refs=set(event.get("related_refs") or []) if isinstance(event,Mapping) else set()
    bound=any(str(r).startswith("PB_WORKER_PRESENCE_SIDECAR:") or r=="PB_PRESENCE_CLASS:HOSTED_ATTESTED" for r in refs)
    return {"schema":SCHEMA,"status":"BOUND" if bound else "LEGACY_RECONCILIATION_REQUIRED",
        "automatic_release_performed":False,"reassignment_performed":False,
        "authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}
