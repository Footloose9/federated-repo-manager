# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/product/provider_connection_manager.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

SCHEMA = "PB_PROVIDER_CONNECTION_REGISTRY_V1"
ENTRY_SCHEMA = "PB_PROVIDER_CONNECTION_V1"
ALLOWED_KINDS = {"LOCAL_MODEL", "DIRECT_API", "STDIO_ADAPTER"}
FORBIDDEN_SECRET_FIELDS = {
    "api_key","token","secret","password","credential","credentials",
    "bearer_token","private_key",
}

def _canonical(v: Any) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def _stable(prefix: str, v: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(v).encode("utf-8")).hexdigest()

def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_name(path.name+".tmp")
    tmp.write_text(json.dumps(value,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    tmp.replace(path)
def _validate_entry(entry: Mapping[str,Any]) -> dict[str,Any]:
    if not isinstance(entry,Mapping):
        return {"status":"FAIL_CLOSED","reason":"ENTRY_NOT_OBJECT"}
    leaked=FORBIDDEN_SECRET_FIELDS.intersection(entry.keys())
    if leaked:
        return {"status":"FAIL_CLOSED","reason":"RAW_SECRET_FIELD_FORBIDDEN","fields":sorted(leaked)}
    provider_id=entry.get("provider_id")
    kind=entry.get("kind")
    if not isinstance(provider_id,str) or not provider_id:
        return {"status":"FAIL_CLOSED","reason":"PROVIDER_ID_REQUIRED"}
    if kind not in ALLOWED_KINDS:
        return {"status":"FAIL_CLOSED","reason":"PROVIDER_KIND_INVALID"}
    secret_ref=entry.get("secret_ref")
    if kind=="DIRECT_API" and (not isinstance(secret_ref,str) or not secret_ref):
        return {"status":"FAIL_CLOSED","reason":"DIRECT_API_SECRET_REF_REQUIRED"}
    if secret_ref is not None and (not isinstance(secret_ref,str) or not secret_ref.startswith("OS_SECRET_REF:")):
        return {"status":"FAIL_CLOSED","reason":"SECRET_REF_MUST_BE_OS_SECRET_REFERENCE"}
    budget=entry.get("budget_policy") or {}
    if not isinstance(budget,Mapping):
        return {"status":"FAIL_CLOSED","reason":"BUDGET_POLICY_INVALID"}
    for key in ("max_requests_per_hour","max_cost_usd_per_day"):
        val=budget.get(key)
        if val is not None and (not isinstance(val,(int,float)) or isinstance(val,bool) or val<0):
            return {"status":"FAIL_CLOSED","reason":"BUDGET_VALUE_INVALID","field":key}
    return {"status":"PASS"}
def build_provider_connection(
    *,
    provider_id: str,
    kind: str,
    display_name: str,
    endpoint_ref: str | None = None,
    secret_ref: str | None = None,
    budget_policy: Mapping[str,Any] | None = None,
    enabled: bool = True,
) -> dict[str,Any]:
    entry={
        "schema":ENTRY_SCHEMA,
        "provider_id":provider_id,
        "kind":kind,
        "display_name":display_name,
        "endpoint_ref":endpoint_ref,
        "secret_ref":secret_ref,
        "budget_policy":dict(budget_policy or {}),
        "enabled":bool(enabled),
        "status":"CONFIGURED",
        "brain_identity":False,
        "credentials_embedded":False,
        "authority_granted":False,
    }
    valid=_validate_entry(entry)
    if valid["status"]!="PASS":
        return {"schema":ENTRY_SCHEMA,**valid,"authority_granted":False}
    entry["connection_ref"]=_stable("PB_PROVIDER_CONNECTION",{
        "provider_id":provider_id,"kind":kind,"endpoint_ref":endpoint_ref,
        "secret_ref":secret_ref,"budget_policy":entry["budget_policy"],
    })
    return entry
def load_registry(path: Path) -> dict[str,Any]:
    if not path.exists():
        return {"schema":SCHEMA,"status":"PASS","providers":[],
            "secret_material_present":False,"authority_granted":False}
    value=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value,dict) or value.get("schema")!=SCHEMA:
        raise ValueError("PROVIDER_REGISTRY_SCHEMA_INVALID")
    for entry in value.get("providers") or []:
        valid=_validate_entry(entry)
        if valid["status"]!="PASS":
            raise ValueError("PROVIDER_REGISTRY_ENTRY_INVALID:"+valid["reason"])
    return value

def upsert_provider(path: Path, *, entry: Mapping[str,Any]) -> dict[str,Any]:
    valid=_validate_entry(entry)
    if valid["status"]!="PASS":
        return {"schema":SCHEMA,"status":"FAIL_CLOSED","reason":valid["reason"],
            "registry_mutated":False,"authority_granted":False}
    reg=load_registry(path)
    providers=[dict(x) for x in reg.get("providers") or [] if x.get("provider_id")!=entry.get("provider_id")]
    providers.append(dict(entry))
    providers.sort(key=lambda x:str(x.get("provider_id")))
    out={"schema":SCHEMA,"status":"PASS","providers":providers,
         "secret_material_present":False,"authority_granted":False,
         "authority_effect":"NONE","control_plane_effect":"LOCAL_CONFIGURATION_ONLY"}
    _atomic_json(path,out)
    return {**out,"registry_mutated":True}
def revoke_provider(path: Path, *, provider_id: str) -> dict[str,Any]:
    reg=load_registry(path)
    found=False
    providers=[]
    for item in reg.get("providers") or []:
        row=dict(item)
        if row.get("provider_id")==provider_id:
            row["enabled"]=False
            row["status"]="REVOKED"
            found=True
        providers.append(row)
    if not found:
        return {"schema":SCHEMA,"status":"ABSENT","provider_id":provider_id,
            "registry_mutated":False,"authority_granted":False}
    out={"schema":SCHEMA,"status":"PASS","providers":providers,
         "secret_material_present":False,"authority_granted":False,
         "authority_effect":"NONE","control_plane_effect":"LOCAL_CONFIGURATION_ONLY"}
    _atomic_json(path,out)
    return {**out,"registry_mutated":True}

def provider_status(registry: Mapping[str,Any]) -> dict[str,Any]:
    rows=[]
    for p in registry.get("providers") or []:
        rows.append({
            "provider_id":p.get("provider_id"),"kind":p.get("kind"),
            "display_name":p.get("display_name"),"enabled":p.get("enabled"),
            "status":p.get("status"),"has_secret_ref":bool(p.get("secret_ref")),
            "budget_policy":dict(p.get("budget_policy") or {}),
            "brain_identity":False,
        })
    return {"schema":"PB_PROVIDER_CONNECTION_STATUS_V1","status":"PASS",
        "providers":rows,"secret_material_present":False,
        "provider_count":len(rows),"authority_granted":False}
