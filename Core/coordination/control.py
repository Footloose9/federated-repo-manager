# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/bootstrap/control.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
import hashlib
import json
from copy import deepcopy

from .authorization import authorize_and_audit
from .projection import controlled_context_projection
from .frontier_projection import resolve_durable_frontier_projections
from .domain_module import resolve_specialist_module_refs

ALLOWED_OUTPUT_TYPES={
    "OBSERVATION","CLAIM","INFERENCE","CONFLICT","INFORMATION_GAP",
    "DEPENDENCY_UPDATE","FRONTIER_CANDIDATE","TASK_CANDIDATE",
    "HUMAN_QUERY_CANDIDATE","ACTION_INTENT","NO_DELTA"
}
ALLOWED_PRIVACY_CLASSES={"PRIVATE_ROOT","SENSITIVE_DOMAIN","PROJECT_PRIVATE","SHARED_EXPLICIT","PUBLIC"}
FORBIDDEN_AUTHORITY_FIELDS={
    "authority_grant","authority_grants","grant_refs","authorized_by",
    "authority_projection","authority_decision","disclosure_grant"
}
MUTABLE_SKILL_STATE_MARKERS={
    "repository_head_sha","current_task_state","current_authority_grant",
    "active_lease","current_ledger_pin","current_frontier_item",
    "migration_census","scheduler_state"
}

class BootstrapError(Exception):
    pass

def canonical_json(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)

def stable_hash(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()

def validate_bootstrap_request(request):
    if not isinstance(request,dict) or request.get("schema")!="PB_BOOTSTRAP_REQUEST_V1":
        raise BootstrapError("invalid_bootstrap_request_schema")
    required=("request_id","actor_id","requested_capability","subject_id")
    for name in required:
        if not request.get(name):
            raise BootstrapError(f"missing_{name}")
    forbidden=FORBIDDEN_AUTHORITY_FIELDS.intersection(request)
    if forbidden:
        raise BootstrapError("caller_declared_authority_forbidden")
    domains=request.get("requested_domains") or []
    if len(domains)!=len(set(domains)):
        raise BootstrapError("duplicate_requested_domain")
    max_chars=request.get("max_context_chars",12000)
    if not isinstance(max_chars,int) or max_chars<256 or max_chars>100000:
        raise BootstrapError("invalid_max_context_chars")
    return True

def validate_specialist_registry(registry):
    if not isinstance(registry,dict) or registry.get("schema")!="PB_SPECIALIST_REGISTRY_V1":
        raise BootstrapError("invalid_specialist_registry_schema")
    specialists=registry.get("specialists")
    if not isinstance(specialists,list):
        raise BootstrapError("invalid_specialist_registry")
    seen=set()
    for spec in specialists:
        sid=spec.get("specialist_id")
        if not sid or sid in seen:
            raise BootstrapError("duplicate_or_missing_specialist_id")
        seen.add(sid)
        if spec.get("status") not in {"ACTIVE","DISABLED","SPECIFICATION_TARGET"}:
            raise BootstrapError("invalid_specialist_status")
        if not spec.get("domains") or not spec.get("capabilities"):
            raise BootstrapError("specialist_missing_domain_or_capability")
        if not set(spec.get("supported_outputs") or []).issubset(ALLOWED_OUTPUT_TYPES):
            raise BootstrapError("unsupported_specialist_output")
        if not set(spec.get("allowed_privacy_classes") or []).issubset(ALLOWED_PRIVACY_CLASSES):
            raise BootstrapError("unsupported_specialist_privacy_class")
    return True

def eligible_specialists(registry, *, requested_capability, requested_domains, privacy_classes):
    validate_specialist_registry(registry)
    requested_domains=set(requested_domains or [])
    privacy_classes=set(privacy_classes or [])
    eligible=[]
    reasons={}
    for spec in registry["specialists"]:
        sid=spec["specialist_id"]; reject=[]
        if spec["status"]!="ACTIVE":
            reject.append("NOT_ACTIVE")
        if requested_capability not in set(spec["capabilities"]):
            reject.append("CAPABILITY_MISMATCH")
        if requested_domains and not requested_domains.intersection(spec["domains"]):
            reject.append("DOMAIN_MISMATCH")
        allowed=set(spec.get("allowed_privacy_classes") or [])
        if privacy_classes and not privacy_classes.issubset(allowed):
            reject.append("PRIVACY_CLASS_MISMATCH")
        reasons[sid]=reject or ["ELIGIBLE"]
        if not reject:
            eligible.append(spec)
    eligible.sort(key=lambda s:(-int(s.get("priority",0)),s["specialist_id"]))
    return eligible,reasons

def _authority_projection(store, request, domains):
    projections=[]
    for index,domain_id in enumerate(domains):
        decision=authorize_and_audit(
            store,
            actor_id=request["actor_id"],
            subject_id=request["subject_id"],
            domain_id=domain_id,
            capability=request["requested_capability"],
            audit_event_id=f'BOOTSTRAP:{request["request_id"]}:AUTH:{index}',
            details={"bootstrap_request_id":request["request_id"]}
        )
        projections.append({
            "domain_id":domain_id,
            "capability":request["requested_capability"],
            "decision":decision["decision"],
            "reason_code":decision["reason_code"],
            "grant_refs":list(decision.get("grant_refs") or [])
        })
    return projections

def _minimal_context(store, request, domains, privacy_classes):
    if not request.get("query"):
        return []
    items=[]
    for index,domain_id in enumerate(domains):
        projection=controlled_context_projection(
            store,
            request["query"],
            actor_id=request["actor_id"],
            subject_id=request["subject_id"],
            domain_id=domain_id,
            audit_event_id=f'BOOTSTRAP:{request["request_id"]}:CONTEXT:{index}',
            allowed_privacy_classes=privacy_classes,
            max_chars=request.get("max_context_chars",12000)
        )
        if projection["decision"]=="ALLOW" and projection.get("payload"):
            for item in projection["payload"].get("items",[]):
                bounded={
                    "object_id":item["object_id"],
                    "domain_id":item["domain_id"],
                    "privacy_class":item["privacy_class"],
                    "text":item["text"],
                    "source_ids":list(item.get("source_ids") or [])
                }
                items.append(bounded)
    return items

def resolve_bootstrap(store, request, registry, *, privacy_classes=None, state_refs=None, module_registry=None):
    validate_bootstrap_request(request)
    validate_specialist_registry(registry)
    domains=sorted(set(request.get("requested_domains") or []))
    if not domains:
        return {
            "schema":"PB_BOOTSTRAP_RESULT_V1","request_id":request["request_id"],
            "decision":"FAIL_CLOSED","reason_codes":["UNRESOLVED_DOMAIN"],
            "authority_projection":{"source":"CURRENT_DURABLE_AUTHORITY","domains":[]},
            "eligible_specialist_ids":[],"selected_specialist_ids":[],
            "context_envelope":None,"state_refs":state_refs or {}
        }

    privacy_classes=sorted(set(privacy_classes or ["PROJECT_PRIVATE","SHARED_EXPLICIT","PUBLIC"]))
    durable=resolve_durable_frontier_projections(
        store,
        actor_id=request["actor_id"],
        subject_id=request["subject_id"],
        domains=domains,
        request_id=request["request_id"],
        privacy_classes=privacy_classes,
    )
    goal_projection=durable["goal_projection"]
    dependency_projection=durable["dependency_projection"]
    frontier_projection=durable["frontier_projection"]
    authority=_authority_projection(store,request,domains)
    denied=[a for a in authority if a["decision"]!="ALLOW"]
    eligible,reasons=eligible_specialists(
        registry,requested_capability=request["requested_capability"],
        requested_domains=domains,privacy_classes=privacy_classes
    )
    eligible_ids=[s["specialist_id"] for s in eligible]
    if denied:
        return {
            "schema":"PB_BOOTSTRAP_RESULT_V1","request_id":request["request_id"],
            "decision":"DENY","reason_codes":sorted({a["reason_code"] for a in denied}),
            "authority_projection":{"source":"CURRENT_DURABLE_AUTHORITY","domains":authority},
            "eligible_specialist_ids":eligible_ids,"selected_specialist_ids":[],
            "context_envelope":None,"state_refs":state_refs or {},
            "_specialist_reasons":reasons
        }
    if not eligible:
        return {
            "schema":"PB_BOOTSTRAP_RESULT_V1","request_id":request["request_id"],
            "decision":"FAIL_CLOSED","reason_codes":["NO_ELIGIBLE_SPECIALIST"],
            "authority_projection":{"source":"CURRENT_DURABLE_AUTHORITY","domains":authority},
            "eligible_specialist_ids":[],"selected_specialist_ids":[],
            "context_envelope":None,"state_refs":state_refs or {},
            "_specialist_reasons":reasons
        }

    selected=[eligible[0]["specialist_id"]]
    specialist_modules=(
        resolve_specialist_module_refs(module_registry,specialist_ids=selected)
        if module_registry is not None else []
    )
    context_items=_minimal_context(store,request,domains,privacy_classes)
    envelope_core={
        "schema":"PB_WORK_CONTEXT_ENVELOPE_V1",
        "envelope_id":f'CTX:{request["request_id"]}',
        "request_id":request["request_id"],
        "actor_id":request["actor_id"],
        "subject_id":request["subject_id"],
        "requested_capability":request["requested_capability"],
        "resolved_domains":domains,
        "authority_projection":{"source":"CURRENT_DURABLE_AUTHORITY","domains":authority},
        "specialist_ids":selected,
        "specialist_modules":specialist_modules,
        "context_items":context_items,
        "prohibited_actions":sorted(set(sum((s.get("prohibited_authority") or [] for s in eligible if s["specialist_id"] in selected),[]))),
        "state_refs":{
            **(state_refs or {}),
            "goal_projection":deepcopy(goal_projection),
            "dependency_projection":deepcopy(dependency_projection),
            "frontier_projection":deepcopy(frontier_projection)
        }
    }
    envelope=deepcopy(envelope_core)
    envelope["context_hash"]=stable_hash(envelope_core)
    return {
        "schema":"PB_BOOTSTRAP_RESULT_V1","request_id":request["request_id"],
        "decision":"ALLOW","reason_codes":["CURRENT_DURABLE_AUTHORITY_CONFIRMED","ELIGIBLE_SPECIALIST_SELECTED"],
        "authority_projection":envelope["authority_projection"],
        "eligible_specialist_ids":eligible_ids,"selected_specialist_ids":selected,
        "context_envelope":envelope,"state_refs":state_refs or {},
        "_specialist_reasons":reasons
    }

def validate_specialist_return(envelope, registry, work_context):
    validate_specialist_registry(registry)
    if not isinstance(envelope,dict) or envelope.get("schema")!="PB_SPECIALIST_RETURN_ENVELOPE_V1":
        raise BootstrapError("invalid_specialist_return_schema")
    for name in ("return_id","request_id","envelope_id","specialist_id","output_type","payload","provenance"):
        if envelope.get(name) is None or envelope.get(name)=="":
            raise BootstrapError(f"missing_{name}")
    if envelope["request_id"]!=work_context.get("request_id") or envelope["envelope_id"]!=work_context.get("envelope_id"):
        raise BootstrapError("return_context_identity_mismatch")
    if envelope["specialist_id"] not in set(work_context.get("specialist_ids") or []):
        raise BootstrapError("specialist_not_selected")
    specs={s["specialist_id"]:s for s in registry["specialists"]}
    spec=specs.get(envelope["specialist_id"])
    if not spec or spec["status"]!="ACTIVE":
        raise BootstrapError("specialist_not_active")
    if envelope["output_type"] not in set(spec["supported_outputs"]):
        raise BootstrapError("specialist_output_not_supported")
    if not isinstance(envelope["provenance"],list) or not envelope["provenance"]:
        raise BootstrapError("missing_provenance")
    if FORBIDDEN_AUTHORITY_FIELDS.intersection(envelope.get("payload") or {}):
        raise BootstrapError("specialist_cannot_manufacture_authority")
    return {
        "status":"VALID_CANDIDATE",
        "durable_transition_authorized":False,
        "requires_deterministic_evaluation":True
    }

def validate_future_skill_manifest(manifest):
    if not isinstance(manifest,dict):
        raise BootstrapError("skill_manifest_not_object")
    leaked=sorted(MUTABLE_SKILL_STATE_MARKERS.intersection(manifest))
    if leaked:
        raise BootstrapError("mutable_current_state_in_skill:"+",".join(leaked))
    return True
