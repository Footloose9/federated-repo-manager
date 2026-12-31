# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/modules/domain_module.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
"""Generic deterministic registry support for Brain-native domain modules."""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

REGISTRY_SCHEMA = "PB_DOMAIN_MODULE_REGISTRY_V1"
ACTIVE = "ACTIVE"


class DomainModuleRegistryError(ValueError):
    pass


def validate_domain_module_registry(registry: Mapping[str, Any]) -> bool:
    if not isinstance(registry, Mapping) or registry.get("schema") != REGISTRY_SCHEMA:
        raise DomainModuleRegistryError("invalid_domain_module_registry_schema")
    if not isinstance(registry.get("version"), str) or not registry.get("version"):
        raise DomainModuleRegistryError("invalid_domain_module_registry_version")
    rows = registry.get("modules")
    if not isinstance(rows, list):
        raise DomainModuleRegistryError("domain_modules_not_array")

    seen_modules: set[str] = set()
    active_specialists: set[str] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            raise DomainModuleRegistryError("domain_module_not_object")
        module_id = row.get("module_id")
        specialist_id = row.get("specialist_id")
        if not isinstance(module_id, str) or not module_id:
            raise DomainModuleRegistryError("domain_module_id_invalid")
        if module_id in seen_modules:
            raise DomainModuleRegistryError("duplicate_domain_module_id")
        seen_modules.add(module_id)
        if not isinstance(specialist_id, str) or not specialist_id:
            raise DomainModuleRegistryError("domain_module_specialist_id_invalid")
        if row.get("status") not in {"ACTIVE", "DISABLED", "SPECIFICATION_TARGET"}:
            raise DomainModuleRegistryError("domain_module_status_invalid")
        if not isinstance(row.get("version"), str) or not row.get("version"):
            raise DomainModuleRegistryError("domain_module_version_invalid")
        if not isinstance(row.get("implementation"), str) or not row.get("implementation"):
            raise DomainModuleRegistryError("domain_module_implementation_invalid")
        domains = row.get("domains")
        if (
            not isinstance(domains, list)
            or not domains
            or any(not isinstance(x, str) or not x for x in domains)
            or len(domains) != len(set(domains))
        ):
            raise DomainModuleRegistryError("domain_module_domains_invalid")
        if row.get("authority_effect") != "NONE":
            raise DomainModuleRegistryError("domain_module_cannot_grant_authority")
        if row.get("control_plane_effect") != "COORDINATION_ONLY":
            raise DomainModuleRegistryError("domain_module_control_plane_effect_invalid")

        if row.get("status") == ACTIVE:
            if row.get("external_skill_required") is not False:
                raise DomainModuleRegistryError("active_brain_module_cannot_require_external_skill")
            if specialist_id in active_specialists:
                raise DomainModuleRegistryError("multiple_active_modules_for_specialist")
            active_specialists.add(specialist_id)
    return True


def resolve_specialist_module_refs(
    module_registry: Mapping[str, Any],
    *,
    specialist_ids: list[str],
) -> list[dict[str, Any]]:
    """Return bounded module-discovery metadata for selected specialists.

    Discovery grants no authority and carries no mutable current project state.
    """
    validate_domain_module_registry(module_registry)
    if not isinstance(specialist_ids, list) or any(
        not isinstance(x, str) or not x for x in specialist_ids
    ):
        raise DomainModuleRegistryError("specialist_ids_invalid")

    selected = set(specialist_ids)
    refs: list[dict[str, Any]] = []
    for row in module_registry["modules"]:
        if row["status"] != ACTIVE or row["specialist_id"] not in selected:
            continue
        refs.append({
            "module_id": row["module_id"],
            "module_version": row["version"],
            "specialist_id": row["specialist_id"],
            "implementation": row["implementation"],
            "domains": list(row["domains"]),
            "external_skill_required": False,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        })
    refs.sort(key=lambda x: (x["specialist_id"], x["module_id"], x["module_version"]))
    return refs


def validate_module_specialist_binding(
    module_registry: Mapping[str, Any],
    specialist_registry: Mapping[str, Any],
) -> dict[str, Any]:
    """Cross-check active module and specialist declarations without activating either."""
    validate_domain_module_registry(module_registry)
    if (
        not isinstance(specialist_registry, Mapping)
        or specialist_registry.get("schema") != "PB_SPECIALIST_REGISTRY_V1"
        or not isinstance(specialist_registry.get("specialists"), list)
    ):
        raise DomainModuleRegistryError("invalid_specialist_registry")

    specialists = {
        row.get("specialist_id"): row
        for row in specialist_registry["specialists"]
        if isinstance(row, Mapping) and row.get("specialist_id")
    }
    bindings = []
    for module in module_registry["modules"]:
        if module["status"] != ACTIVE:
            continue
        spec = specialists.get(module["specialist_id"])
        if spec is None:
            raise DomainModuleRegistryError("active_module_specialist_missing")
        if spec.get("status") != ACTIVE:
            raise DomainModuleRegistryError("active_module_specialist_not_active")
        if not set(module["domains"]).issubset(set(spec.get("domains") or [])):
            raise DomainModuleRegistryError("module_domain_not_covered_by_specialist")
        bindings.append({
            "module_id": module["module_id"],
            "module_version": module["version"],
            "specialist_id": module["specialist_id"],
            "implementation": module["implementation"],
        })

    return {
        "status": "PASS",
        "registry_version": module_registry["version"],
        "bindings": deepcopy(sorted(bindings, key=lambda x: x["module_id"])),
        "activation_performed": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
