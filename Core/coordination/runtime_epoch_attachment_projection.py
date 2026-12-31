# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/bootstrap/runtime_epoch_attachment_projection.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
import hashlib
import json
from copy import deepcopy

EPOCH_SCHEMA = "PB_RUNTIME_EPOCH_MANIFEST_V1"
OUTPUT_SCHEMA = "PB_RUNTIME_EPOCH_ATTACHMENT_PROJECTION_V1"
ATTACHMENT_SCHEMA = "PB_CURRENT_STATE_RUNTIME_ATTACHMENT_V1"
ATTACHMENT_CONTRACT_REF = (
    "PR60@8e4477007efa80a5eafebbe8a12c5b6b619ad6d9:"
    "PB_CURRENT_STATE_RUNTIME_ATTACHMENT_V1"
)
FAIL_CLOSED = "FAIL_CLOSED"


def _fail(reason, **extra):
    return {
        "status": FAIL_CLOSED,
        "schema": OUTPUT_SCHEMA,
        "reason": reason,
        **extra,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def _canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _semantic_ref(manifest):
    digest = hashlib.sha256(_canonical_json(manifest).encode("utf-8")).hexdigest()
    return f"{EPOCH_SCHEMA}:{digest}"


def _nonempty_string(value):
    return isinstance(value, str) and bool(value)


def _unique_nonempty_strings(value):
    return (
        isinstance(value, list)
        and bool(value)
        and all(_nonempty_string(x) for x in value)
        and len(value) == len(set(value))
    )


def _sha256_hex(value):
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _strict_int(value, minimum):
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value >= minimum
    )


def _exact_keys(value, allowed):
    return isinstance(value, dict) and set(value) <= set(allowed)


def validate_epoch_manifest_for_attachment(manifest):
    if not isinstance(manifest, dict):
        return _fail("EPOCH_MANIFEST_NOT_OBJECT")

    if manifest.get("schema") != EPOCH_SCHEMA:
        return _fail("EPOCH_MANIFEST_SCHEMA_MISMATCH")

    required = (
        "schema",
        "runtime_epoch_id",
        "epoch_status",
        "lineage_class",
        "canonical_main_ref",
        "brain_store",
        "claim_state",
        "scheduler_binding",
        "scope",
        "authority_binding",
        "evidence_refs",
        "activation_decision_ref",
        "authority_effect",
        "control_plane_effect",
    )
    missing = [key for key in required if key not in manifest]
    if missing:
        return _fail("EPOCH_MANIFEST_INCOMPLETE", missing=missing)

    allowed_top = set(required) | {"limitations"}
    unexpected = sorted(set(manifest) - allowed_top)
    if unexpected:
        return _fail("EPOCH_MANIFEST_UNEXPECTED_FIELDS", fields=unexpected)

    if manifest.get("epoch_status") != "CURRENT_RUNTIME_EPOCH":
        return _fail(
            "RUNTIME_EPOCH_NOT_ACTIVATED",
            observed_epoch_status=manifest.get("epoch_status"),
        )

    if manifest.get("lineage_class") not in {
        "RECOVERED_CONTINUITY",
        "FRESH_GENESIS",
    }:
        return _fail("EPOCH_LINEAGE_CLASS_INVALID")

    if not _nonempty_string(manifest.get("runtime_epoch_id")):
        return _fail("RUNTIME_EPOCH_ID_INVALID")

    if not _nonempty_string(manifest.get("canonical_main_ref")):
        return _fail("CANONICAL_MAIN_REF_UNRESOLVED")

    if not _nonempty_string(manifest.get("activation_decision_ref")):
        return _fail("ACTIVATION_DECISION_REF_REQUIRED")

    if manifest.get("authority_effect") != "NONE":
        return _fail("EPOCH_MANIFEST_AUTHORITY_EFFECT_INVALID")

    if manifest.get("control_plane_effect") != "COORDINATION_ONLY":
        return _fail("EPOCH_MANIFEST_CONTROL_PLANE_EFFECT_INVALID")

    brain_store = manifest.get("brain_store")
    if not _exact_keys(brain_store, {"path", "sha256", "schema_version"}):
        return _fail("BRAIN_STORE_BINDING_INVALID")
    if not _nonempty_string(brain_store.get("path")):
        return _fail("BRAIN_STORE_PATH_UNRESOLVED")
    if not _sha256_hex(brain_store.get("sha256")):
        return _fail("BRAIN_STORE_SHA256_INVALID")
    if not _strict_int(brain_store.get("schema_version"), 1):
        return _fail("BRAIN_STORE_SCHEMA_VERSION_INVALID")

    claim_state = manifest.get("claim_state")
    if not _exact_keys(
        claim_state,
        {"path", "sha256", "schema", "state_version", "binding_class"},
    ):
        return _fail("CLAIM_STATE_BINDING_INVALID")
    if not _nonempty_string(claim_state.get("path")):
        return _fail("CLAIM_STATE_PATH_UNRESOLVED")
    if not _sha256_hex(claim_state.get("sha256")):
        return _fail("CLAIM_STATE_SHA256_INVALID")
    if claim_state.get("schema") != "HF_TASK_CLAIM_STATE_V1":
        return _fail("CLAIM_STATE_SCHEMA_MISMATCH")
    if not _strict_int(claim_state.get("state_version"), 0):
        return _fail("CLAIM_STATE_VERSION_INVALID")

    expected_claim_binding = {
        "RECOVERED_CONTINUITY": "RECOVERED_CURRENTNESS_PROVEN",
        "FRESH_GENESIS": "FRESH_GENESIS_BOUND",
    }[manifest["lineage_class"]]
    if claim_state.get("binding_class") != expected_claim_binding:
        return _fail(
            "CLAIM_STATE_LINEAGE_BINDING_MISMATCH",
            expected=expected_claim_binding,
            observed=claim_state.get("binding_class"),
        )

    scheduler = manifest.get("scheduler_binding")
    if not _exact_keys(
        scheduler,
        {"binding_class", "path", "sha256", "source_version_ref"},
    ):
        return _fail("SCHEDULER_BINDING_INVALID")
    binding_class = scheduler.get("binding_class")
    if binding_class != "CURRENT_OBSERVATION":
        return _fail(
            "CURRENT_SCHEDULER_OBSERVATION_REQUIRED",
            observed_binding_class=binding_class,
        )
    if not _nonempty_string(scheduler.get("path")):
        return _fail("SCHEDULE_RESULTS_PATH_UNRESOLVED")
    if not _sha256_hex(scheduler.get("sha256")):
        return _fail("SCHEDULE_RESULTS_SHA256_INVALID")
    if not _nonempty_string(scheduler.get("source_version_ref")):
        return _fail("SCHEDULE_SOURCE_VERSION_REF_UNRESOLVED")

    scope = manifest.get("scope")
    if not _exact_keys(scope, {"actor_id", "subject_id", "domains"}):
        return _fail("RUNTIME_SCOPE_INVALID")
    if not _nonempty_string(scope.get("actor_id")):
        return _fail("ACTOR_ID_UNRESOLVED")
    if not _nonempty_string(scope.get("subject_id")):
        return _fail("SUBJECT_ID_UNRESOLVED")
    if not _unique_nonempty_strings(scope.get("domains")):
        return _fail("DOMAIN_SCOPE_UNRESOLVED")

    authority = manifest.get("authority_binding")
    if not _exact_keys(
        authority,
        {"capability", "grant_refs", "authority_state_ref"},
    ):
        return _fail("AUTHORITY_BINDING_INVALID")
    if authority.get("capability") != "RETRIEVE":
        return _fail("RETRIEVE_AUTHORITY_BINDING_REQUIRED")
    if not _unique_nonempty_strings(authority.get("grant_refs")):
        return _fail("ACTIVE_GRANT_REFS_REQUIRED")
    if not _nonempty_string(authority.get("authority_state_ref")):
        return _fail("AUTHORITY_STATE_REF_REQUIRED")

    evidence_refs = manifest.get("evidence_refs")
    if not _unique_nonempty_strings(evidence_refs):
        return _fail("EVIDENCE_REFS_REQUIRED")

    limitations = manifest.get("limitations")
    if limitations is not None:
        if limitations != [] and not _unique_nonempty_strings(limitations):
            return _fail("LIMITATIONS_INVALID")

    return {
        "status": "PASS",
        "manifest": deepcopy(manifest),
    }


def project_runtime_epoch_to_attachment(manifest, *, privacy_classes):
    if not _unique_nonempty_strings(privacy_classes):
        return _fail("PRIVACY_SCOPE_REQUIRED")

    valid = validate_epoch_manifest_for_attachment(manifest)
    if valid["status"] != "PASS":
        return valid

    m = valid["manifest"]
    scope = m["scope"]
    scheduler = m["scheduler_binding"]

    attachment_manifest = {
        "schema": ATTACHMENT_SCHEMA,
        "canonical_main_ref": m["canonical_main_ref"],
        "brain_db_path": m["brain_store"]["path"],
        "claim_state_path": m["claim_state"]["path"],
        "schedule_results_path": scheduler["path"],
        "actor_id": scope["actor_id"],
        "subject_id": scope["subject_id"],
        "domains": sorted(scope["domains"]),
        "privacy_classes": sorted(privacy_classes),
        "generated_at_utc": None,
    }

    return {
        "status": "PASS",
        "schema": OUTPUT_SCHEMA,
        "runtime_epoch_id": m["runtime_epoch_id"],
        "runtime_epoch_manifest_ref": _semantic_ref(m),
        "lineage_class": m["lineage_class"],
        "activation_decision_ref": m["activation_decision_ref"],
        "authority_state_ref": m["authority_binding"]["authority_state_ref"],
        "grant_refs": sorted(m["authority_binding"]["grant_refs"]),
        "scheduler_source_version_ref": scheduler["source_version_ref"],
        "privacy_classes": sorted(privacy_classes),
        "attachment_contract_ref": ATTACHMENT_CONTRACT_REF,
        "attachment_manifest": attachment_manifest,
        "evidence_refs": sorted(m["evidence_refs"]),
        "limitations": [
            "PROJECTION_DOES_NOT_REVERIFY_BOUND_ARTIFACT_BYTES",
            "PR60_MUST_REINSPECT_RUNTIME_ARTIFACTS",
            "CURRENT_RUNTIME_EPOCH_DOES_NOT_IMPLY_READY_WORK",
            "ATTACHMENT_MANIFEST_DOES_NOT_GRANT_AUTHORITY",
            "PRIVACY_SCOPE_IS_EXPLICIT_PER_ATTACHMENT_PROJECTION",
        ],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
