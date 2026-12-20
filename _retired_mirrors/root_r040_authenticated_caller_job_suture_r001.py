"""R040 fail-closed caller-to-PB and local-evidence consumer suture.

This is an additive Root development artifact.  It does not register a
provider, mutate ProjectBrainStore, run R008, or expose runtime payloads.
The production provider registry is intentionally empty until an existing
authenticated provider is independently qualified.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Protocol


SCHEMA = "BG_R040_AUTHENTICATED_CALLER_JOB_SUTURE_R001"
CALLER_CONTEXT_SCHEMA = "PB_AUTHENTICATED_CALLER_PROVIDER_CONTEXT_V1"
PRODUCER_SNAPSHOT_SCHEMA = "PB_LOCAL_EVIDENCE_PRODUCER_SNAPSHOT_V1"
PRODUCTION_QUALIFIED_PROVIDER_REFS: frozenset[str] = frozenset()
R008_CONSUMER = "root_job_pending_list_r008.py"
R008_FRESHNESS_LIMIT_SECONDS = 3600
RETRIEVE = "RETRIEVE"
PRIVATE_ROOT = "PRIVATE_ROOT"

FORBIDDEN_SELF_ASSERTIONS = frozenset(
    {
        "authenticated",
        "caller_authenticated",
        "caller_identity",
        "windows_sid",
        "process_name",
        "environment",
        "token",
        "bearer_token",
        "authority_grant",
        "authority_grants",
        "grant_refs",
        "authorized_by",
    }
)

R008_REQUIRED_OUTPUT_FIELDS = (
    "job_id",
    "pending_or_executing_status",
    "terminal_or_expired",
    "created_at_utc",
    "last_observed_at_utc",
    "currentness",
    "provenance",
)
R008_OPTIONAL_OUTPUT_FIELDS = (
    "call_id",
    "owner",
    "device",
    "source_generation",
    "originating_operation",
    "result_reference",
)
LOCAL_PRODUCER_REQUIRED_FIELDS = (
    "job_id",
    "branch",
    "expected_head",
    "required_level",
    "disposition",
)
LOCAL_PRODUCER_SCOPE_FIELDS = (
    "subject_id",
    "domain_id",
    "privacy_class",
    "runtime_state_class",
)
TERMINAL_DISPOSITIONS = frozenset(
    {"COMPLETE", "SUPERSEDED", "CANCELLED", "FAILED", "EXPIRED"}
)


class CallerAuthProvider(Protocol):
    provider_ref: str
    qualification_status: str

    def verify(
        self, context: Mapping[str, Any], expected_scope: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        ...


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
        **extra,
    }


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def stable_hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest().upper()


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value or not value.endswith("Z"):
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _now(now: datetime | None) -> datetime:
    value = now or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc)


def classify_existing_transport_contract() -> dict[str, Any]:
    """Return nonsecret source-backed classification of the existing portal."""
    return {
        "schema": "BG_R040_TRANSPORT_BOUNDARY_CLASSIFICATION_V1",
        "transport": "PROJECT_BRAIN_LOCAL_DEVELOPER_PORTAL",
        "loopback_only": True,
        "token_required": True,
        "token_material_read": False,
        "transport_authentication": "LOOPBACK_TOKEN_GATE",
        "caller_identity": "NOT_BOUND_BY_PORTAL_CONTRACT",
        "device_binding": "NOT_BOUND_BY_PORTAL_CONTRACT",
        "session_binding": "NOT_BOUND_BY_PORTAL_CONTRACT",
        "request_proof": "NOT_BOUND",
        "retrieve_authorization": "SEPARATE_DURABLE_GRANT_REQUIRED",
        "private_root_disclosure": "SEPARATE_QUALIFIED_POLICY_REQUIRED",
        "provider_status": "NO_QUALIFIED_PROVIDER_REGISTERED",
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
    }


def classify_existing_worker_checkin_contract() -> dict[str, Any]:
    return {
        "schema": "PB_WORKER_CHECK_IN_V1",
        "worker_id_session_id_process_id": "SELF_DECLARED_METADATA",
        "authority_granted": False,
        "caller_authentication": "NOT_PROVIDED",
        "device_binding": "NOT_PROVIDED",
        "replay_protection": "NOT_PROVIDED",
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def evaluate_authenticated_caller(
    context: Mapping[str, Any] | None,
    expected_scope: Mapping[str, Any],
    *,
    provider: CallerAuthProvider | None = None,
    allowlisted_provider_refs: frozenset[str] = PRODUCTION_QUALIFIED_PROVIDER_REFS,
    now: datetime | None = None,
    replay_cache: set[str] | None = None,
) -> dict[str, Any]:
    """Validate a provider-issued context without accepting self-asserted auth.

    The live allowlist is intentionally empty.  Test-only providers may be
    supplied by the isolated test harness to exercise the interface; they are
    never production registration or authority evidence.
    """
    if context is None:
        return {
            "status": "UNAVAILABLE",
            "reason": "AUTH_PROVIDER_UNAVAILABLE",
            "authority_effect": "NONE",
        }
    if not isinstance(context, Mapping):
        return _fail("CALLER_CONTEXT_NOT_OBJECT")
    forbidden = sorted(FORBIDDEN_SELF_ASSERTIONS.intersection(context))
    if forbidden:
        return _fail("FORBIDDEN_SELF_ASSERTED_AUTH_FIELD", fields=forbidden)
    if context.get("schema") != CALLER_CONTEXT_SCHEMA:
        return _fail("CALLER_CONTEXT_SCHEMA_MISMATCH")
    required = (
        "provider_ref",
        "status",
        "principal_id",
        "actor_id",
        "subject_id",
        "device_id",
        "session_id",
        "audience",
        "issued_at_utc",
        "expires_at_utc",
        "nonce",
        "proof_ref",
        "grant_ref",
        "capability",
        "privacy_class",
        "domain_ids",
        "runtime_generation",
    )
    missing = [key for key in required if context.get(key) in (None, "")]
    if missing:
        return _fail("CALLER_CONTEXT_INCOMPLETE", missing=missing)
    if provider is None:
        return {
            "status": "UNAVAILABLE",
            "reason": "AUTH_PROVIDER_UNAVAILABLE",
            "provider_ref": context.get("provider_ref"),
            "authority_effect": "NONE",
        }
    provider_ref = getattr(provider, "provider_ref", None)
    if provider_ref not in allowlisted_provider_refs:
        return {
            "status": "UNAVAILABLE",
            "reason": "AUTH_PROVIDER_NOT_QUALIFIED",
            "provider_ref": provider_ref,
            "authority_effect": "NONE",
        }
    if getattr(provider, "qualification_status", None) != "QUALIFIED":
        return {
            "status": "UNAVAILABLE",
            "reason": "AUTH_PROVIDER_NOT_QUALIFIED",
            "provider_ref": provider_ref,
            "authority_effect": "NONE",
        }
    if context.get("status") != "PRESENTED":
        return _fail("CALLER_CONTEXT_STATUS_INVALID")

    issued = _parse_utc(context.get("issued_at_utc"))
    expires = _parse_utc(context.get("expires_at_utc"))
    current = _now(now)
    if issued is None or expires is None or expires <= issued:
        return _fail("CALLER_CONTEXT_TIME_INVALID")
    if issued > current or expires <= current:
        return _fail("CALLER_CONTEXT_EXPIRED_OR_NOT_YET_VALID")
    if (expires - issued).total_seconds() > 3600:
        return _fail("CALLER_CONTEXT_LIFETIME_TOO_LONG")

    nonce = context.get("nonce")
    if not isinstance(nonce, str) or not nonce:
        return _fail("CALLER_CONTEXT_NONCE_INVALID")
    if replay_cache is not None and nonce in replay_cache:
        return _fail("CALLER_CONTEXT_REPLAY")

    expected = dict(expected_scope)
    for field in ("actor_id", "subject_id", "device_id", "session_id", "audience", "runtime_generation"):
        if expected.get(field) is not None and context.get(field) != expected[field]:
            return _fail(f"CALLER_{field.upper()}_MISMATCH")
    if context.get("capability") != expected.get("capability", RETRIEVE):
        return _fail("CALLER_CAPABILITY_MISMATCH")
    if context.get("capability") != RETRIEVE:
        return _fail("CALLER_CAPABILITY_NOT_RETRIEVE")
    expected_domains = set(expected.get("domain_ids") or expected.get("domain_id") or [])
    observed_domains = context.get("domain_ids")
    if isinstance(observed_domains, str):
        observed_domains = [observed_domains]
    if not isinstance(observed_domains, list) or not observed_domains:
        return _fail("CALLER_DOMAIN_SCOPE_INVALID")
    if set(observed_domains) != expected_domains:
        return _fail("CALLER_DOMAIN_SCOPE_MISMATCH")
    if context.get("privacy_class") not in set(expected.get("privacy_classes") or []):
        return _fail("CALLER_PRIVACY_SCOPE_MISMATCH")
    if context.get("privacy_class") == PRIVATE_ROOT and not expected.get("private_root_allowed", False):
        return _fail("PRIVATE_ROOT_DISCLOSURE_DENIED")
    if context.get("grant_status") not in (None, "ACTIVE"):
        return _fail("CALLER_GRANT_REVOKED_OR_INVALID")

    try:
        verification = provider.verify(context, expected)
    except Exception:
        return _fail("AUTH_PROVIDER_VERIFICATION_FAILED")
    if not isinstance(verification, Mapping) or verification.get("status") != "VERIFIED":
        return _fail("AUTH_PROVIDER_REJECTED")
    if verification.get("grant_status") not in (None, "ACTIVE"):
        return _fail("CALLER_GRANT_REVOKED_OR_INVALID")
    if context.get("privacy_class") == PRIVATE_ROOT and verification.get("privacy_decision") != "ALLOW":
        return _fail("PRIVATE_ROOT_DISCLOSURE_DENIED")
    if replay_cache is not None:
        replay_cache.add(nonce)
    return {
        "status": "PASS",
        "reason": "QUALIFIED_PROVIDER_CONTEXT_VERIFIED",
        "provider_ref": provider_ref,
        "principal_id": context["principal_id"],
        "actor_id": context["actor_id"],
        "subject_id": context["subject_id"],
        "device_id": context["device_id"],
        "session_id": context["session_id"],
        "grant_ref": context["grant_ref"],
        "capability": RETRIEVE,
        "privacy_class": context["privacy_class"],
        "nonce_replay_checked": replay_cache is not None,
        "authority_effect": "NONE",
    }


def reconcile_job_producer_contract() -> dict[str, Any]:
    """Reconcile local producer fields with the R008 projection contract."""
    return {
        "schema": "BG_R040_JOB_PRODUCER_CONTRACT_RECONCILIATION_V1",
        "producer": {
            "schema": "PB_LOCAL_EVIDENCE_STORE_V1",
            "object_type": "LOCAL_EVIDENCE_JOB",
            "required_fields": list(LOCAL_PRODUCER_REQUIRED_FIELDS),
            "scope_fields": list(LOCAL_PRODUCER_SCOPE_FIELDS),
            "persisted_by": "src/core/local_evidence_store.py::persist_local_evidence_job",
            "selected_by": "src/core/local_evidence_store.py::list_runnable_local_evidence_jobs",
            "runtime_namespace": "LOCAL_EVIDENCE_JOB_ONLY",
            "state_effect": "PROJECT_BRAIN_STORE_WRITE_ON_PRODUCER_CALL; NOT_CALLED",
        },
        "r008": {
            "consumer": R008_CONSUMER,
            "required_output_fields": list(R008_REQUIRED_OUTPUT_FIELDS),
            "optional_output_fields": list(R008_OPTIONAL_OUTPUT_FIELDS),
            "missing_optional_values": "MUST_REMAIN_NULL_OR_EXPLICITLY_UNKNOWN; NEVER INFERRED",
            "covered_namespace": "LOCAL_EVIDENCE_JOB_ONLY",
            "not_covered": [
                "PB_WORK_CLAIMS",
                "PB_AUTHORITY_LEASES",
                "REMOTE_TOOL_CALLS",
                "EXECUTION_PROCESSES",
            ],
            "completeness": "PARTIAL_NAMESPACE",
            "empty_queue_rule": "INCOMPLETE_NAMESPACE_MUST_NOT_BE_REPORTED_EMPTY",
        },
        "currentness": {
            "historical_hash_match": True,
            "current_bounded_read": "R039_STRUCTURAL_ONLY",
            "producer_generation": "NOT_QUALIFIED",
            "complete_namespace": False,
            "native_operational_currentness": "NOT_ESTABLISHED",
            "authorized_execution": "NONE",
        },
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
    }


def validate_source_snapshot(snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(snapshot, Mapping):
        return _fail("JOB_PRODUCER_SNAPSHOT_UNAVAILABLE")
    if snapshot.get("schema") != PRODUCER_SNAPSHOT_SCHEMA:
        return _fail("JOB_PRODUCER_SNAPSHOT_SCHEMA_MISMATCH")
    required = (
        "producer_generation",
        "source_sha256",
        "observed_at_utc",
        "freshness_status",
        "namespace_completeness",
        "covered_namespace",
    )
    missing = [key for key in required if snapshot.get(key) in (None, "")]
    if missing:
        return _fail("JOB_PRODUCER_SNAPSHOT_INCOMPLETE", missing=missing)
    digest = str(snapshot.get("source_sha256"))
    if len(digest) != 64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
        return _fail("JOB_PRODUCER_SOURCE_DIGEST_INVALID")
    if snapshot.get("covered_namespace") != "LOCAL_EVIDENCE_JOB_ONLY":
        return _fail("JOB_PRODUCER_NAMESPACE_UNSUPPORTED")
    if snapshot.get("freshness_status") != "CURRENT_AT_BOUNDED_READ":
        return {
            "status": "UNKNOWN",
            "reason": "JOB_PRODUCER_CURRENTNESS_UNPROVEN",
            "authority_effect": "NONE",
        }
    if snapshot.get("namespace_completeness") != "COMPLETE_LOCAL_EVIDENCE_NAMESPACE":
        return {
            "status": "UNKNOWN",
            "reason": "JOB_NAMESPACE_INCOMPLETE_NOT_EMPTY",
            "authority_effect": "NONE",
        }
    return {"status": "PASS", "reason": "JOB_PRODUCER_SNAPSHOT_ACCEPTED", "authority_effect": "NONE"}


def validate_job_rows(
    rows: Any,
    *,
    expected_subject_id: str,
    expected_domain_id: str,
    namespace_complete: bool,
) -> dict[str, Any]:
    if not isinstance(rows, list):
        return _fail("JOB_ROWS_NOT_LIST")
    if not rows and not namespace_complete:
        return {
            "status": "UNKNOWN",
            "reason": "JOB_NAMESPACE_INCOMPLETE_NOT_EMPTY",
            "jobs": [],
            "authority_effect": "NONE",
        }
    accepted: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            return _fail("JOB_ROW_NOT_OBJECT", index=index)
        missing = [field for field in LOCAL_PRODUCER_REQUIRED_FIELDS if row.get(field) in (None, "")]
        if missing:
            return _fail("JOB_ROW_SCHEMA_MISMATCH", index=index, missing=missing)
        if row.get("object_type", "LOCAL_EVIDENCE_JOB") != "LOCAL_EVIDENCE_JOB":
            return _fail("JOB_ROW_OBJECT_TYPE_MISMATCH", index=index)
        if row.get("subject_id") != expected_subject_id or row.get("domain_id") != expected_domain_id:
            return _fail("JOB_ROW_SCOPE_MISMATCH", index=index)
        disposition = row.get("disposition")
        if not isinstance(disposition, str):
            return _fail("JOB_ROW_DISPOSITION_INVALID", index=index)
        accepted.append(
            {
                "job_id": row["job_id"],
                "disposition": disposition,
                "terminal_or_expired": disposition in TERMINAL_DISPOSITIONS,
                "owner": row.get("owner"),
                "device": row.get("device"),
                "missing_optional_fields": [
                    field for field in R008_OPTIONAL_OUTPUT_FIELDS if row.get(field) in (None, "")
                ],
            }
        )
    return {
        "status": "PASS",
        "jobs": accepted,
        "namespace_complete": namespace_complete,
        "unknown_owner_or_device_allowed": True,
        "authority_effect": "NONE",
    }


def secure_r008_boundary(
    *,
    caller_context: Mapping[str, Any] | None,
    expected_scope: Mapping[str, Any],
    provider: CallerAuthProvider | None = None,
    source_snapshot: Mapping[str, Any] | None = None,
    job_rows: Any = None,
    now: datetime | None = None,
    replay_cache: set[str] | None = None,
    allowlisted_provider_refs: frozenset[str] = PRODUCTION_QUALIFIED_PROVIDER_REFS,
) -> dict[str, Any]:
    caller = evaluate_authenticated_caller(
        caller_context,
        expected_scope,
        provider=provider,
        allowlisted_provider_refs=allowlisted_provider_refs,
        now=now,
        replay_cache=replay_cache,
    )
    if caller.get("status") != "PASS":
        return {
            "schema": SCHEMA,
            "status": "UNKNOWN_NOT_EMPTY" if caller.get("status") == "UNAVAILABLE" else "FAIL_CLOSED",
            "reason": caller.get("reason"),
            "caller": caller,
            "source_payload_returned": False,
            "r008_execution": "DEFERRED_CALLER_AUTHENTICATION_GATE",
            "authority_effect": "NONE",
            "control_plane_effect": "READ_ONLY",
        }
    source = validate_source_snapshot(source_snapshot)
    if source.get("status") != "PASS":
        return {
            "schema": SCHEMA,
            "status": source.get("status", "UNKNOWN"),
            "reason": source.get("reason"),
            "caller": caller,
            "source": source,
            "source_payload_returned": False,
            "r008_execution": "DEFERRED_SOURCE_CURRENTNESS_GATE",
            "authority_effect": "NONE",
            "control_plane_effect": "READ_ONLY",
        }
    rows = validate_job_rows(
        job_rows,
        expected_subject_id=str(expected_scope["subject_id"]),
        expected_domain_id=str(expected_scope["domain_id"]),
        namespace_complete=source_snapshot.get("namespace_completeness")
        == "COMPLETE_LOCAL_EVIDENCE_NAMESPACE",
    )
    if rows.get("status") != "PASS":
        return {
            "schema": SCHEMA,
            "status": rows.get("status", "FAIL_CLOSED"),
            "reason": rows.get("reason"),
            "caller": caller,
            "source": source,
            "source_payload_returned": False,
            "r008_execution": "DEFERRED_JOB_SCHEMA_GATE",
            "authority_effect": "NONE",
            "control_plane_effect": "READ_ONLY",
        }
    return {
        "schema": SCHEMA,
        "status": "QUALIFIED_TEST_ONLY",
        "caller": caller,
        "source": source,
        "jobs": rows["jobs"],
        "source_payload_returned": True,
        "r008_execution": "NOT_RUN",
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
    }


def run_live_preflight() -> dict[str, Any]:
    """Read existing R039 metadata only and preserve the R008 gate."""
    r039_path = Path(__file__).with_name("root_r039_reusable_current_source_consumer_r001.py")
    try:
        spec = importlib.util.spec_from_file_location("root_r039_for_r040", r039_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("r039_loader_unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        r039 = module.run_consumer()
    except Exception as exc:  # pragma: no cover - environment-specific readback
        r039 = {"status": "UNAVAILABLE", "reason": type(exc).__name__}
    return {
        "schema": SCHEMA,
        "status": "BLOCKED_UNQUALIFIED_CALLER_AND_PRODUCER",
        "transport": classify_existing_transport_contract(),
        "worker_checkin": classify_existing_worker_checkin_contract(),
        "job_producer": reconcile_job_producer_contract(),
        "r039_readback": {
            "status": r039.get("status"),
            "currentness": r039.get("currentness"),
            "r008": r039.get("r008"),
            "payload_returned": (r039.get("consumer") or {}).get("source_bundle", {}).get("payload_returned"),
        },
        "caller": {
            "provider_registry": "EMPTY",
            "authenticated_caller": "NOT_ESTABLISHED",
            "authenticated_device_session": "NOT_ESTABLISHED",
            "retrieve_grant": "NOT_EVALUATED_WITHOUT_AUTHENTICATED_CALLER",
            "private_root": "NOT_EVALUATED_WITHOUT_AUTHENTICATED_CALLER",
        },
        "r008": {
            "status": "UNKNOWN_NOT_EMPTY",
            "execution": "DEFERRED",
            "reason": "No qualified caller provider and no current complete job namespace; historical R039 source remains stale/unproven.",
        },
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
        "rollback": "Remove this additive adapter, tests, receipt and checkpoint only; no canonical PB or Root runtime mutation occurred.",
    }


if __name__ == "__main__":
    print(json.dumps(run_live_preflight(), indent=2, sort_keys=True))
