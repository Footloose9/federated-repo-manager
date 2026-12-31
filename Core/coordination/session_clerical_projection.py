# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/session_clerical_projection.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone

EVENT_SCHEMA = "PB_SESSION_COORDINATION_EVENT_V1"
OUTPUT_SCHEMA = "PB_SESSION_CLERICAL_PROJECTION_V1"
PACKET_SCHEMA = "PB_CLERICAL_WORK_PACKET_V1"

EVENT_TYPES = {
    "SESSION_ONLINE", "SESSION_HEARTBEAT", "WORK_INTENT",
    "CHECKPOINT_PUBLISHED", "RESULT_READY", "WORK_COMPLETE",
    "WORK_BLOCKED", "WORK_SUPERSEDED", "CANONICAL_STATE_CHANGED",
    "EVIDENCE_PUBLISHED", "SYNC_ACK",
}

MATERIAL_STAGE = {
    "WORK_INTENT": "DEPENDENCY_COLLISION",
    "CHECKPOINT_PUBLISHED": "RESULT_EVIDENCE_INTAKE",
    "RESULT_READY": "RESULT_EVIDENCE_INTAKE",
    "EVIDENCE_PUBLISHED": "RESULT_EVIDENCE_INTAKE",
    "WORK_COMPLETE": "COMPLETION_ARCHIVE",
    "WORK_BLOCKED": "COMPLETION_ARCHIVE",
    "WORK_SUPERSEDED": "COMPLETION_ARCHIVE",
    "CANONICAL_STATE_CHANGED": "SYNCHRONIZE",
}

REVALIDATION_TYPES = {
    "CHECKPOINT_PUBLISHED", "RESULT_READY", "WORK_COMPLETE",
    "WORK_BLOCKED", "WORK_SUPERSEDED", "CANONICAL_STATE_CHANGED",
    "EVIDENCE_PUBLISHED",
}

TERMINAL_TYPES = {
    "WORK_COMPLETE": "COMPLETE",
    "WORK_BLOCKED": "BLOCKED",
    "WORK_SUPERSEDED": "SUPERSEDED",
}


def _canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable_id(prefix, value):
    digest = hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"


def _fail(reason, **extra):
    out = {
        "schema": OUTPUT_SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    out.update(extra)
    return out


def _parse_time(value):
    if not isinstance(value, str) or not value:
        raise ValueError("INVALID_EMITTED_AT")
    raw = value[:-1] + "+00:00" if value.endswith("Z") else value
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        raise ValueError("EMITTED_AT_MUST_BE_TIMEZONE_AWARE")
    return dt.astimezone(timezone.utc)


def _string_list(value, *, required=False):
    if value is None:
        return None if required else []
    if not isinstance(value, list):
        return None
    if any(not isinstance(item, str) or not item for item in value):
        return None
    return sorted(set(value))


def _normalize_event(raw):
    if not isinstance(raw, dict):
        return _fail("EVENT_NOT_OBJECT")
    required = [
        "schema", "event_id", "event_type", "session_id",
        "observed_main_ref", "emitted_at_utc", "source_refs",
        "authority_effect", "control_plane_effect",
    ]
    missing = [key for key in required if raw.get(key) in (None, "")]
    if missing:
        return _fail("EVENT_REQUIRED_FIELD_MISSING", missing=missing)
    if raw.get("schema") != EVENT_SCHEMA:
        return _fail("EVENT_SCHEMA_MISMATCH", event_id=raw.get("event_id"))
    if raw.get("event_type") not in EVENT_TYPES:
        return _fail("EVENT_TYPE_UNSUPPORTED", event_id=raw.get("event_id"))
    if raw.get("authority_effect") != "NONE":
        return _fail("EVENT_AUTHORITY_EFFECT_INVALID", event_id=raw.get("event_id"))
    if raw.get("control_plane_effect") != "COORDINATION_ONLY":
        return _fail("EVENT_CONTROL_PLANE_EFFECT_INVALID", event_id=raw.get("event_id"))
    source_refs = _string_list(raw.get("source_refs"), required=True)
    if not source_refs:
        return _fail("EVENT_SOURCE_REFS_INVALID", event_id=raw.get("event_id"))
    collision_scopes = _string_list(raw.get("collision_scopes"))
    related_refs = _string_list(raw.get("related_refs"))
    supersedes = _string_list(raw.get("supersedes_event_ids"))
    dependency_refs = _string_list(raw.get("dependency_refs"))
    affected_work_refs = _string_list(raw.get("affected_work_refs"))
    invalidated_assumption_refs = _string_list(raw.get("invalidated_assumption_refs"))
    satisfied_dependency_refs = _string_list(raw.get("satisfied_dependency_refs"))
    superseded_work_refs = _string_list(raw.get("superseded_work_refs"))
    reselection_required = raw.get("reselection_required", False)
    if (
        collision_scopes is None
        or related_refs is None
        or supersedes is None
        or dependency_refs is None
        or affected_work_refs is None
        or invalidated_assumption_refs is None
        or satisfied_dependency_refs is None
        or superseded_work_refs is None
    ):
        return _fail("EVENT_LIST_FIELD_INVALID", event_id=raw.get("event_id"))
    if not isinstance(reselection_required, bool):
        return _fail("EVENT_RESELECTION_REQUIRED_INVALID", event_id=raw.get("event_id"))
    try:
        emitted = _parse_time(raw.get("emitted_at_utc"))
    except Exception as exc:
        return _fail(str(exc), event_id=raw.get("event_id"))
    event = deepcopy(raw)
    event["source_refs"] = source_refs
    event["collision_scopes"] = collision_scopes
    event["related_refs"] = related_refs
    event["supersedes_event_ids"] = supersedes
    event["dependency_refs"] = dependency_refs
    event["affected_work_refs"] = affected_work_refs
    event["invalidated_assumption_refs"] = invalidated_assumption_refs
    event["satisfied_dependency_refs"] = satisfied_dependency_refs
    event["superseded_work_refs"] = superseded_work_refs
    event["reselection_required"] = reselection_required
    event["_emitted_utc"] = emitted.isoformat()
    if event["event_type"] in {"WORK_INTENT", "WORK_COMPLETE", "WORK_BLOCKED", "WORK_SUPERSEDED"}:
        if not isinstance(event.get("work_id"), str) or not event.get("work_id"):
            return _fail("WORK_EVENT_REQUIRES_WORK_ID", event_id=event.get("event_id"))
    return {"status": "PASS", "event": event}


def _event_order(event):
    projection_order = event.get("_projection_order")
    if isinstance(projection_order, int) and not isinstance(projection_order, bool):
        return (0, projection_order, event["event_id"])
    return (1, event["_emitted_utc"], event["event_id"])


def _clean_event(event):
    clean = deepcopy(event)
    clean.pop("_emitted_utc", None)
    clean.pop("_projection_order", None)
    return clean


def _packet_for(event):
    stage = MATERIAL_STAGE[event["event_type"]]
    next_stage = {
        "DEPENDENCY_COLLISION": ["CLERICAL_ROUTING"],
        "RESULT_EVIDENCE_INTAKE": ["VALIDATION", "CLERICAL_ROUTING"],
        "COMPLETION_ARCHIVE": ["SYNCHRONIZE"],
        "SYNCHRONIZE": ["CLERICAL_ROUTING"],
    }[stage]
    privacy_class = event.get("privacy_class") or "PRIVATE_ROOT"
    basis = {"event_id": event["event_id"], "stage": stage}
    return {
        "schema": PACKET_SCHEMA,
        "packet_id": _stable_id("PB_CLERICAL_PACKET", basis),
        "work_id": event.get("work_id"),
        "object_id": event.get("object_id"),
        "event_id": event["event_id"],
        "stage": stage,
        "prior_stage_refs": [],
        "source_refs": event["source_refs"],
        "observed_main_ref": event["observed_main_ref"],
        "currentness_refs": [event["event_id"]],
        "collision_refs": event.get("collision_scopes", []),
        "dependency_refs": event.get("dependency_refs", []),
        "required_capability": "COORDINATION_CLERICAL",
        "privacy_class": privacy_class,
        "evidence_requirement": None,
        "decision_required": False,
        "decision_class": None,
        "next_eligible_stages": next_stage,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def project_session_coordination(events, *, seen_event_ids=None):
    if not isinstance(events, list):
        return _fail("EVENTS_NOT_ARRAY")
    seen = _string_list(seen_event_ids)
    if seen is None:
        return _fail("SEEN_EVENT_IDS_INVALID")

    by_id = {}
    for raw in events:
        normalized = _normalize_event(raw)
        if normalized.get("status") != "PASS":
            return normalized
        event = normalized["event"]
        prior = by_id.get(event["event_id"])
        if prior is not None:
            left = _clean_event(prior)
            right = _clean_event(event)
            if left != right:
                return _fail("EVENT_IDENTITY_COLLISION", event_id=event["event_id"])
            continue
        by_id[event["event_id"]] = event

    ordered = sorted(by_id.values(), key=_event_order)
    revision_basis = [_clean_event(event) for event in ordered]
    feed_revision = _stable_id("PB_COORD_FEED", revision_basis)

    sessions = {}
    for event in ordered:
        sid = event["session_id"]
        sessions[sid] = {
            "session_id": sid,
            "last_event_id": event["event_id"],
            "last_event_type": event["event_type"],
            "last_seen_at": event["_emitted_utc"],
            "observed_main_ref": event["observed_main_ref"],
            "liveness_state": "OBSERVED_ACTIVE" if event["event_type"] in {"SESSION_ONLINE", "SESSION_HEARTBEAT", "SYNC_ACK"} else "OBSERVED",
            "death_inferred": False,
        }

    work_latest = {}
    for event in ordered:
        wid = event.get("work_id")
        if not wid or event["event_type"] not in {"WORK_INTENT", *TERMINAL_TYPES.keys()}:
            continue
        prior = work_latest.get(wid)
        if prior is None:
            work_latest[wid] = event
            continue
        prior_terminal = prior["event_type"] in TERMINAL_TYPES
        event_terminal = event["event_type"] in TERMINAL_TYPES
        if prior_terminal and not event_terminal:
            # Terminal work is monotonic for a stable work identity. A stale/later-dated
            # intent cannot resurrect completed/cancelled/blocked work without an
            # explicit reopen/reissue transition, which this schema does not define.
            continue
        if event_terminal and not prior_terminal:
            work_latest[wid] = event
            continue
        if _event_order(event) >= _event_order(prior):
            work_latest[wid] = event

    active_intents = []
    terminal_work = []
    for wid in sorted(work_latest):
        event = work_latest[wid]
        if event["event_type"] == "WORK_INTENT":
            active_intents.append({
                "work_id": wid,
                "session_id": event["session_id"],
                "event_id": event["event_id"],
                "collision_scopes": event.get("collision_scopes", []),
                "observed_main_ref": event["observed_main_ref"],
            })
        else:
            terminal_work.append({
                "work_id": wid,
                "session_id": event["session_id"],
                "event_id": event["event_id"],
                "state": TERMINAL_TYPES[event["event_type"]],
            })

    collisions = []
    for i, left in enumerate(active_intents):
        left_scopes = set(left["collision_scopes"])
        for right in active_intents[i + 1:]:
            if left["session_id"] == right["session_id"]:
                continue
            overlap = sorted(left_scopes.intersection(right["collision_scopes"]))
            if overlap:
                collisions.append({
                    "collision_id": _stable_id("PB_COORD_COLLISION", {"left": left["event_id"], "right": right["event_id"], "scopes": overlap}),
                    "left_work_id": left["work_id"],
                    "right_work_id": right["work_id"],
                    "left_session_id": left["session_id"],
                    "right_session_id": right["session_id"],
                    "overlap_scopes": overlap,
                    "resolution_required": "REVALIDATE_THEN_EXISTING_CLAIM_LEASE_RULES",
                    "grants_authority": False,
                })

    seen_set = set(seen)
    unseen = [event for event in ordered if event["event_id"] not in seen_set]
    unseen_clean = []
    packets = []
    triggers = []
    for event in unseen:
        clean = _clean_event(event)
        unseen_clean.append(clean)
        if event["event_type"] in MATERIAL_STAGE:
            packets.append(_packet_for(event))
        if event["event_type"] in REVALIDATION_TYPES:
            triggers.append({
                "event_id": event["event_id"],
                "event_type": event["event_type"],
                "work_id": event.get("work_id"),
                "observed_main_ref": event["observed_main_ref"],
                "affected_work_refs": event.get("affected_work_refs", []),
                "invalidated_assumption_refs": event.get("invalidated_assumption_refs", []),
                "satisfied_dependency_refs": event.get("satisfied_dependency_refs", []),
                "superseded_work_refs": event.get("superseded_work_refs", []),
                "reselection_required": event.get("reselection_required", False),
                "requires_bounded_revalidation": True,
            })

    return {
        "schema": OUTPUT_SCHEMA,
        "status": "PASS",
        "feed_revision": feed_revision,
        "event_count": len(ordered),
        "seen_event_count": len(seen_set.intersection(by_id.keys())),
        "unseen_events": unseen_clean,
        "next_cursor": {
            "feed_revision": feed_revision,
            "seen_event_ids": sorted(by_id.keys()),
        },
        "sessions": [sessions[key] for key in sorted(sessions)],
        "active_work_intents": active_intents,
        "terminal_work": terminal_work,
        "collision_warnings": sorted(collisions, key=lambda row: row["collision_id"]),
        "revalidation_triggers": triggers,
        "clerical_packets": sorted(packets, key=lambda row: row["packet_id"]),
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
