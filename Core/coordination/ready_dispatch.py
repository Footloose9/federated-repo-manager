# Provenance: copied verbatim from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/ready_dispatch.py.
# Schemas, validation order and fail-closed reasons unchanged (S4 assimilation).
from copy import deepcopy

FAIL_CLOSED = "FAIL_CLOSED"
DISPATCH_MODES = {"DIRECTED_DISPATCH", "OPPORTUNISTIC_DISPATCH"}
READY = "READY"
ALLOW = "ALLOW"
SATISFIED = "SATISFIED"
FREE = "FREE"

GATING_FIELDS = (
    "work_id", "domain_id", "readiness", "dependency_state",
    "authority_state", "blocker_scope", "occupation_state",
    "capability_requirements", "context_refs", "completion_criteria",
    "checkpoint_requirement", "selection_vector",
)


def _fail(reason, **extra):
    return {"status": FAIL_CLOSED, "reason": reason, **extra}


def _stable_unique(values):
    return sorted(set(values or []))


def _normalize_vector(vector):
    if not isinstance(vector, dict) or not vector:
        return _fail("SELECTION_VECTOR_REQUIRED")
    dimensions = vector.get("dimensions")
    values = vector.get("values")
    if not isinstance(dimensions, list) or not dimensions:
        return _fail("SELECTION_VECTOR_DIMENSIONS_REQUIRED")
    if not isinstance(values, list) or len(values) != len(dimensions):
        return _fail("SELECTION_VECTOR_ARITY_MISMATCH")
    if len(set(dimensions)) != len(dimensions):
        return _fail("SELECTION_VECTOR_DIMENSIONS_NOT_UNIQUE")
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return _fail("SELECTION_VECTOR_VALUE_INVALID")
    return {
        "status": "PASS",
        "vector": {"dimensions": list(dimensions), "values": list(values)},
    }


def project_ready_work_item(work):
    """Project one authoritative work record into the derived Ready Work Index.

    This function does not create or change task, authority, claim, lease, or execution state.
    """
    if not isinstance(work, dict):
        return _fail("WORK_RECORD_NOT_OBJECT")
    missing = [field for field in GATING_FIELDS if field not in work]
    if missing:
        # Historical exact-orphan Human Gate records are review-only ledger
        # entries, not runnable work. Preserve them in the durable catalog
        # without promoting missing execution fields or allowing offers.
        work_id = work.get("work_id")
        if (
            isinstance(work_id, str)
            and work_id.startswith("PB_HUMAN_GATE:EXACT_ORPHAN_RECONCILIATION:")
            and isinstance(work.get("domain_id"), str)
            and bool(work["domain_id"])
            and work.get("authority_state") == "REVIEW_REQUIRED"
            and "readiness" not in work
        ):
            return {
                "status": "NOT_INDEXED",
                "reason": "LEGACY_HUMAN_GATE_REVIEW_ONLY",
                "work_id": work_id,
                "missing_operational_fields": missing,
            }
        return _fail("READY_INDEX_INPUT_INCOMPLETE", missing=missing, work_id=work_id)

    if work["readiness"] != READY:
        return {"status": "NOT_INDEXED", "reason": "NOT_READY", "work_id": work["work_id"]}
    if work["dependency_state"] != SATISFIED:
        return {"status": "NOT_INDEXED", "reason": "DEPENDENCIES_NOT_SATISFIED", "work_id": work["work_id"]}
    if work["authority_state"] != ALLOW:
        return {"status": "NOT_INDEXED", "reason": "AUTHORITY_PREREQUISITE_NOT_CURRENT", "work_id": work["work_id"]}
    if work["blocker_scope"]:
        return {"status": "NOT_INDEXED", "reason": "BLOCKER_SCOPE_NONEMPTY", "work_id": work["work_id"]}
    if work["occupation_state"] != FREE:
        return {"status": "NOT_INDEXED", "reason": "WORK_OCCUPIED", "work_id": work["work_id"]}

    capabilities = work["capability_requirements"]
    context_refs = work["context_refs"]
    completion = work["completion_criteria"]
    if not isinstance(capabilities, list) or not isinstance(context_refs, list) or not context_refs:
        return _fail("READY_INDEX_REQUIRED_LIST_INVALID", work_id=work["work_id"])
    if not isinstance(completion, list) or not completion:
        return _fail("COMPLETION_CRITERIA_REQUIRED", work_id=work["work_id"])

    vector = _normalize_vector(work["selection_vector"])
    if vector["status"] != "PASS":
        return {**vector, "work_id": work["work_id"]}

    entry = {
        "work_id": work["work_id"],
        "domain_id": work["domain_id"],
        "work_quantum": work.get("work_quantum") or work["work_id"],
        "readiness": READY,
        "dependency_state": SATISFIED,
        "blocker_scope": [],
        "authority_state": ALLOW,
        "authority_refs": _stable_unique(work.get("authority_refs")),
        "structural_unlock_vector": deepcopy(work.get("structural_unlock_vector")),
        "evidence_need": deepcopy(work.get("evidence_need")),
        "risk": deepcopy(work.get("risk")),
        "cost_time": deepcopy(work.get("cost_time")),
        "capability_requirements": _stable_unique(capabilities),
        "privacy_locality": deepcopy(work.get("privacy_locality")),
        "provider_runtime_constraints": deepcopy(work.get("provider_runtime_constraints")),
        "collision_scope": _stable_unique(work.get("collision_scope")),
        "occupation_state": FREE,
        "selection_vector": vector["vector"],
        "temporary_role": work.get("temporary_role"),
        "context_refs": _stable_unique(context_refs),
        "completion_criteria": list(completion),
        "evidence_requirement": deepcopy(work.get("evidence_requirement")),
        "checkpoint_requirement": deepcopy(work["checkpoint_requirement"]),
        "provenance_refs": _stable_unique(work.get("provenance_refs")),
    }
    return {"status": "INDEXED", "entry": entry}


def build_ready_work_index(work_records, *, source_state_ref):
    """Deterministically rebuild the non-authoritative index from authoritative records."""
    if not source_state_ref:
        return _fail("SOURCE_STATE_REF_REQUIRED")
    if not isinstance(work_records, list):
        return _fail("WORK_RECORDS_NOT_ARRAY")

    entries, excluded, failures = [], [], []
    seen = set()
    for work in sorted(work_records, key=lambda row: str(row.get("work_id", ""))):
        result = project_ready_work_item(work)
        if result["status"] == "INDEXED":
            work_id = result["entry"]["work_id"]
            if work_id in seen:
                failures.append(_fail("DUPLICATE_WORK_ID", work_id=work_id))
                continue
            seen.add(work_id)
            entries.append(result["entry"])
        elif result["status"] == "NOT_INDEXED":
            excluded.append(result)
        else:
            failures.append(result)

    return {
        "status": "PASS" if not failures else FAIL_CLOSED,
        "source_state_ref": source_state_ref,
        "authoritative": False,
        "rebuildable": True,
        "entries": entries,
        "excluded": excluded,
        "failures": failures,
    }


def _check_in_valid(check_in):
    if not isinstance(check_in, dict):
        return _fail("SESSION_CHECK_IN_NOT_OBJECT")
    required = ("session_id", "process_id", "dispatch_mode", "capabilities", "constraints")
    missing = [key for key in required if key not in check_in]
    if missing:
        return _fail("SESSION_CHECK_IN_INCOMPLETE", missing=missing)
    if check_in["dispatch_mode"] not in DISPATCH_MODES:
        return _fail("INVALID_DISPATCH_MODE")
    if not isinstance(check_in["capabilities"], list) or not isinstance(check_in["constraints"], dict):
        return _fail("INVALID_SESSION_CAPABILITIES_OR_CONSTRAINTS")
    if check_in["dispatch_mode"] == "DIRECTED_DISPATCH" and not check_in.get("directed_target"):
        return _fail("DIRECTED_TARGET_REQUIRED")
    return {"status": "PASS"}


def _compatible(entry, check_in):
    capabilities = set(check_in["capabilities"])
    required = set(entry["capability_requirements"])
    if not required <= capabilities:
        return False, ["CAPABILITY"]

    constraints = check_in["constraints"]
    allowed_domains = set(constraints.get("allowed_domains") or ["*"])
    if "*" not in allowed_domains and entry["domain_id"] not in allowed_domains:
        return False, ["DOMAIN"]

    denied_collision = set(constraints.get("denied_collision_scopes") or [])
    if denied_collision & set(entry.get("collision_scope") or []):
        return False, ["COLLISION_SCOPE"]

    locality = constraints.get("privacy_locality")
    entry_locality = entry.get("privacy_locality")
    if locality is not None and entry_locality is not None and locality != entry_locality:
        return False, ["PRIVACY_LOCALITY"]

    providers = set(constraints.get("available_providers") or [])
    required_providers = set((entry.get("provider_runtime_constraints") or {}).get("required_providers") or [])
    if required_providers and not required_providers <= providers:
        return False, ["PROVIDER_RUNTIME"]

    return True, []


def _vector_sort_key(entry):
    values = entry["selection_vector"]["values"]
    normalized = []
    for value in values:
        if isinstance(value, (int, float)):
            normalized.append(-float(value))
        else:
            normalized.append(str(value))
    return tuple(normalized) + (entry["work_id"],)


def build_dispatch_queue(ready_index, check_in):
    """Return a deterministic derived queue; queue position never grants authority."""
    valid = _check_in_valid(check_in)
    if valid["status"] != "PASS":
        return valid
    if not isinstance(ready_index, dict) or ready_index.get("status") != "PASS":
        return _fail("READY_INDEX_NOT_VALID")

    candidates, rejected = [], []
    target = check_in.get("directed_target")
    for entry in ready_index["entries"]:
        if check_in["dispatch_mode"] == "DIRECTED_DISPATCH":
            target_match = (
                target == entry["work_id"]
                or target == entry["domain_id"]
                or target in set(entry.get("collision_scope") or [])
            )
            if not target_match:
                continue
        ok, reasons = _compatible(entry, check_in)
        if ok:
            candidates.append(deepcopy(entry))
        else:
            rejected.append({"work_id": entry["work_id"], "reason_codes": reasons})

    candidates.sort(key=_vector_sort_key)
    return {
        "status": "PASS",
        "dispatch_mode": check_in["dispatch_mode"],
        "authoritative": False,
        "queue_position_grants_authority": False,
        "entries": candidates,
        "rejected": rejected,
        "source_state_ref": ready_index["source_state_ref"],
    }


def session_context_envelope(entry, check_in):
    return {
        "schema": "PB_SESSION_CONTEXT_ENVELOPE_V1",
        "session_id": check_in["session_id"],
        "process_id": check_in["process_id"],
        "work_id": entry["work_id"],
        "domain_id": entry["domain_id"],
        "context_refs": list(entry["context_refs"]),
        "privacy_locality": deepcopy(entry.get("privacy_locality")),
        "provider_runtime_constraints": deepcopy(entry.get("provider_runtime_constraints")),
        "bounded": True,
        "authoritative": False,
    }


def dispatch_offer(ready_index, check_in):
    """Select one compatible item and return an offer only; no claim, lease, or authority mutation."""
    queue = build_dispatch_queue(ready_index, check_in)
    if queue.get("status") != "PASS":
        return queue
    if not queue["entries"]:
        return {
            "status": "NO_OFFER",
            "dispatch_mode": check_in["dispatch_mode"],
            "source_state_ref": queue["source_state_ref"],
        }

    entry = queue["entries"][0]
    return {
        "status": "DISPATCH_OFFER",
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
        "work_quantum": entry["work_quantum"],
        "work_id": entry["work_id"],
        "domain_id": entry["domain_id"],
        "source_state_ref": queue["source_state_ref"],
        "capability_requirements": list(entry["capability_requirements"]),
        "temporary_role": entry.get("temporary_role"),
        "selection_rationale": {
            "selection_vector": deepcopy(entry["selection_vector"]),
            "deterministic_tiebreaker": entry["work_id"],
        },
        "collision_occupation_state": {
            "collision_scope": list(entry.get("collision_scope") or []),
            "occupation_state": entry["occupation_state"],
        },
        "authority_state": {
            "state": entry["authority_state"],
            "refs": list(entry.get("authority_refs") or []),
            "offer_grants_authority": False,
        },
        "context_envelope": session_context_envelope(entry, check_in),
        "completion_criteria": list(entry["completion_criteria"]),
        "evidence_requirement": deepcopy(entry.get("evidence_requirement")),
        "checkpoint_requirement": deepcopy(entry["checkpoint_requirement"]),
    }
