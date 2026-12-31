# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/configured_hive_provider.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .hive_capsule_executor import execute_hive_capsule
from .provider_connection_manager import load_registry
from .worker_interface import ModelProvider
from .json_stdio_provider import JsonStdioProvider, JsonStdioProviderConfig

SCHEMA = "PB_LOCAL_HIVE_PROVIDER_ACTIVATION_V1"
SUPPORTED_EXECUTION_KINDS = {"LOCAL_MODEL", "STDIO_ADAPTER"}
MAX_ATTEMPTS_CEILING = 3
MAX_TIMEOUT_SECONDS = 300.0


@dataclass(frozen=True)
class ProviderExecutionPolicy:
    max_attempts: int = 1
    timeout_seconds: float = 120.0
    max_request_bytes: int = 2_000_000
    max_response_bytes: int = 2_000_000
    estimated_request_cost_usd: float = 0.0
    allowed_privacy_classes: tuple[str, ...] = ("PUBLIC", "PROJECT_PRIVATE")


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        **extra,
        "execution_performed": False,
        "durable_mutation_performed": False,
        "promotion_performed": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "EXECUTION_RESULT_ONLY",
    }


def _validate_policy(policy: ProviderExecutionPolicy) -> str | None:
    if not isinstance(policy, ProviderExecutionPolicy):
        return "EXECUTION_POLICY_INVALID"
    if (
        not isinstance(policy.max_attempts, int)
        or isinstance(policy.max_attempts, bool)
        or policy.max_attempts < 1
        or policy.max_attempts > MAX_ATTEMPTS_CEILING
    ):
        return "MAX_ATTEMPTS_OUT_OF_RANGE"
    if (
        not isinstance(policy.timeout_seconds, (int, float))
        or isinstance(policy.timeout_seconds, bool)
        or policy.timeout_seconds <= 0
        or policy.timeout_seconds > MAX_TIMEOUT_SECONDS
    ):
        return "TIMEOUT_OUT_OF_RANGE"
    if policy.max_request_bytes <= 0 or policy.max_response_bytes <= 0:
        return "SIZE_LIMIT_INVALID"
    if (
        not isinstance(policy.estimated_request_cost_usd, (int, float))
        or isinstance(policy.estimated_request_cost_usd, bool)
        or policy.estimated_request_cost_usd < 0
    ):
        return "ESTIMATED_REQUEST_COST_INVALID"
    if not policy.allowed_privacy_classes or any(
        not isinstance(value, str) or not value
        for value in policy.allowed_privacy_classes
    ):
        return "ALLOWED_PRIVACY_CLASSES_INVALID"
    return None


def _select_provider_entry(
    registry: Mapping[str, Any],
    *,
    provider_id: str | None,
) -> dict[str, Any]:
    providers = registry.get("providers") or []
    if not isinstance(providers, list):
        return _fail("PROVIDER_REGISTRY_ENTRIES_INVALID")
    if provider_id is None:
        eligible = [
            dict(row)
            for row in providers
            if isinstance(row, Mapping)
            and row.get("enabled") is True
            and row.get("status") == "CONFIGURED"
        ]
        if not eligible:
            return _fail("NO_ENABLED_CONFIGURED_PROVIDER")
        if len(eligible) != 1:
            return _fail(
                "PROVIDER_SELECTION_AMBIGUOUS",
                eligible_provider_ids=sorted(
                    str(row.get("provider_id")) for row in eligible
                ),
            )
        entry = eligible[0]
    else:
        matches = [
            dict(row)
            for row in providers
            if isinstance(row, Mapping) and row.get("provider_id") == provider_id
        ]
        if not matches:
            return _fail("PROVIDER_NOT_CONFIGURED", provider_id=provider_id)
        entry = matches[0]
        if entry.get("enabled") is not True or entry.get("status") != "CONFIGURED":
            return _fail("PROVIDER_NOT_ENABLED", provider_id=provider_id)

    kind = entry.get("kind")
    if kind not in SUPPORTED_EXECUTION_KINDS:
        return _fail(
            "PROVIDER_KIND_NOT_EXECUTABLE_BY_LOCAL_HIVE",
            provider_id=entry.get("provider_id"),
            provider_kind=kind,
        )
    endpoint_ref = entry.get("endpoint_ref")
    if not isinstance(endpoint_ref, str) or not endpoint_ref:
        return _fail(
            "PROVIDER_ENDPOINT_REF_REQUIRED",
            provider_id=entry.get("provider_id"),
        )
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "entry": entry,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }


def _normalize_usage(usage: Mapping[str, Any] | None) -> dict[str, float | int] | None:
    usage = usage or {}
    requests = usage.get("requests_last_hour", 0)
    cost = usage.get("cost_usd_today", 0.0)
    if (
        not isinstance(requests, int)
        or isinstance(requests, bool)
        or requests < 0
        or not isinstance(cost, (int, float))
        or isinstance(cost, bool)
        or cost < 0
    ):
        return None
    return {"requests_last_hour": requests, "cost_usd_today": float(cost)}


def _budget_check(
    entry: Mapping[str, Any],
    *,
    usage: Mapping[str, float | int],
    attempts_already_performed: int,
    estimated_request_cost_usd: float,
) -> dict[str, Any]:
    budget = entry.get("budget_policy") or {}
    if not isinstance(budget, Mapping):
        return _fail("PROVIDER_BUDGET_POLICY_INVALID")
    projected_requests = int(usage["requests_last_hour"]) + attempts_already_performed + 1
    projected_cost = (
        float(usage["cost_usd_today"])
        + (attempts_already_performed + 1) * estimated_request_cost_usd
    )
    request_limit = budget.get("max_requests_per_hour")
    cost_limit = budget.get("max_cost_usd_per_day")
    if request_limit is not None and projected_requests > request_limit:
        return _fail(
            "PROVIDER_REQUEST_BUDGET_EXCEEDED",
            projected_requests_last_hour=projected_requests,
            max_requests_per_hour=request_limit,
        )
    if cost_limit is not None and projected_cost > float(cost_limit):
        return _fail(
            "PROVIDER_COST_BUDGET_EXCEEDED",
            projected_cost_usd_today=projected_cost,
            max_cost_usd_per_day=float(cost_limit),
        )
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "projected_requests_last_hour": projected_requests,
        "projected_cost_usd_today": projected_cost,
        "max_requests_per_hour": request_limit,
        "max_cost_usd_per_day": cost_limit,
        "authority_effect": "NONE",
        "control_plane_effect": "ANALYSIS_ONLY",
    }


def _build_stdio_provider(
    entry: Mapping[str, Any],
    *,
    policy: ProviderExecutionPolicy,
    command_resolver: Callable[[str], Sequence[str]],
    secret_resolver: Callable[[str], str] | None,
) -> dict[str, Any]:
    endpoint_ref = str(entry["endpoint_ref"])
    try:
        command = tuple(command_resolver(endpoint_ref))
    except Exception as exc:
        return _fail(
            "PROVIDER_COMMAND_RESOLUTION_FAILED",
            provider_id=entry.get("provider_id"),
            error_class=type(exc).__name__,
        )
    if not command or any(not isinstance(item, str) or not item for item in command):
        return _fail("PROVIDER_COMMAND_INVALID", provider_id=entry.get("provider_id"))

    environment: list[tuple[str, str]] = []
    secret_ref = entry.get("secret_ref")
    secret_resolved = False
    if secret_ref is not None:
        if secret_resolver is None:
            return _fail(
                "PROVIDER_SECRET_RESOLVER_REQUIRED",
                provider_id=entry.get("provider_id"),
            )
        try:
            secret_value = secret_resolver(str(secret_ref))
        except Exception as exc:
            return _fail(
                "PROVIDER_SECRET_RESOLUTION_FAILED",
                provider_id=entry.get("provider_id"),
                error_class=type(exc).__name__,
            )
        if not isinstance(secret_value, str) or not secret_value:
            return _fail(
                "PROVIDER_SECRET_RESOLUTION_EMPTY",
                provider_id=entry.get("provider_id"),
            )
        # Raw secret material exists only inside the adapter construction boundary.
        # It is never returned in activation metadata or written to the registry.
        environment.append(("PB_PROVIDER_SECRET", secret_value))
        secret_resolved = True

    provider: ModelProvider = JsonStdioProvider(
        JsonStdioProviderConfig(
            command=command,
            provider_id=str(entry["provider_id"]),
            timeout_seconds=float(policy.timeout_seconds),
            max_request_bytes=policy.max_request_bytes,
            max_response_bytes=policy.max_response_bytes,
            allowed_privacy_classes=tuple(policy.allowed_privacy_classes),
            environment=tuple(environment),
            inherit_environment=False,
        )
    )
    return {
        "schema": SCHEMA,
        "status": "PASS",
        "provider": provider,
        "provider_id": entry.get("provider_id"),
        "provider_kind": entry.get("kind"),
        "endpoint_ref": endpoint_ref,
        "secret_ref_present": secret_ref is not None,
        "secret_resolved_inside_adapter_boundary": secret_resolved,
        "raw_secret_returned": False,
        "authority_effect": "NONE",
        "control_plane_effect": "EXECUTION_ADAPTER_ONLY",
    }


def execute_configured_hive_capsule(
    *,
    registry_path: Path,
    provider_id: str | None,
    capsule: Mapping[str, Any],
    subject_id: str,
    context_items: Sequence[Mapping[str, Any]],
    command_resolver: Callable[[str], Sequence[str]],
    secret_resolver: Callable[[str], str] | None = None,
    usage: Mapping[str, Any] | None = None,
    policy: ProviderExecutionPolicy = ProviderExecutionPolicy(),
) -> dict[str, Any]:
    policy_error = _validate_policy(policy)
    if policy_error:
        return _fail(policy_error)
    normalized_usage = _normalize_usage(usage)
    if normalized_usage is None:
        return _fail("PROVIDER_USAGE_INVALID")
    try:
        registry = load_registry(registry_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:  # type: ignore[name-defined]
        return _fail(
            "PROVIDER_REGISTRY_LOAD_FAILED",
            error_class=type(exc).__name__,
        )

    selected = _select_provider_entry(registry, provider_id=provider_id)
    if selected.get("status") != "PASS":
        return selected
    entry = selected["entry"]

    initial_budget = _budget_check(
        entry,
        usage=normalized_usage,
        attempts_already_performed=0,
        estimated_request_cost_usd=policy.estimated_request_cost_usd,
    )
    if initial_budget.get("status") != "PASS":
        return initial_budget

    built = _build_stdio_provider(
        entry,
        policy=policy,
        command_resolver=command_resolver,
        secret_resolver=secret_resolver,
    )
    if built.get("status") != "PASS":
        return built
    provider = built.pop("provider")

    attempts: list[dict[str, Any]] = []
    last_result: dict[str, Any] | None = None
    for attempt_index in range(policy.max_attempts):
        budget = _budget_check(
            entry,
            usage=normalized_usage,
            attempts_already_performed=attempt_index,
            estimated_request_cost_usd=policy.estimated_request_cost_usd,
        )
        if budget.get("status") != "PASS":
            return {
                **budget,
                "provider_id": entry.get("provider_id"),
                "provider_kind": entry.get("kind"),
                "attempts": attempts,
                "attempt_count": len(attempts),
                "provider_activation": built,
            }
        result = execute_hive_capsule(
            provider=provider,
            capsule=capsule,
            subject_id=subject_id,
            context_items=context_items,
            allowed_privacy_classes=policy.allowed_privacy_classes,
        )
        last_result = result
        attempts.append(
            {
                "attempt": attempt_index + 1,
                "status": result.get("status"),
                "reason": result.get("reason"),
                "budget": budget,
            }
        )
        if result.get("status") == "READY_FOR_VALIDATION":
            return {
                "schema": SCHEMA,
                "status": "READY_FOR_VALIDATION",
                "provider_id": entry.get("provider_id"),
                "provider_kind": entry.get("kind"),
                "provider_activation": built,
                "attempts": attempts,
                "attempt_count": len(attempts),
                "execution_result": result,
                "execution_performed": True,
                "durable_mutation_performed": False,
                "promotion_performed": False,
                "authority_granted": False,
                "authority_effect": "NONE",
                "control_plane_effect": "EXECUTION_RESULT_ONLY",
            }
        if result.get("reason") != "PROVIDER_EXECUTION_FAILED":
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "HIVE_CAPSULE_EXECUTION_REJECTED",
                "provider_id": entry.get("provider_id"),
                "provider_kind": entry.get("kind"),
                "provider_activation": built,
                "attempts": attempts,
                "attempt_count": len(attempts),
                "execution_result": result,
                "execution_performed": bool(result.get("execution_performed")),
                "durable_mutation_performed": False,
                "promotion_performed": False,
                "authority_granted": False,
                "authority_effect": "NONE",
                "control_plane_effect": "EXECUTION_RESULT_ONLY",
            }

    return _fail(
        "PROVIDER_EXECUTION_RETRIES_EXHAUSTED",
        provider_id=entry.get("provider_id"),
        provider_kind=entry.get("kind"),
        provider_activation=built,
        attempts=attempts,
        attempt_count=len(attempts),
        last_execution_result=last_result,
    )
