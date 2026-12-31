# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/frontier_persistence.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
from copy import deepcopy

from .dependencies import DEPENDENCY_KINDS
from .goals import GOAL_KINDS, GOAL_STATUSES
from .knowledge_frontier import FRONTIER_KINDS, validate_value_vector


class FrontierPersistenceError(Exception):
    pass


def _clean_store_metadata(obj):
    out=deepcopy(obj)
    out.pop("_state_version",None)
    out.pop("_source_ids",None)
    return out


def _require_type(obj, expected):
    if not isinstance(obj, dict):
        raise FrontierPersistenceError("object_not_mapping")
    if obj.get("object_type") != expected:
        raise FrontierPersistenceError("wrong_object_type")


def persist_goal(store, goal, *, source_ids=None, expected_state_version=None):
    _require_type(goal, "GOAL")
    if goal.get("goal_kind") not in GOAL_KINDS:
        raise FrontierPersistenceError("invalid_goal_kind")
    if goal.get("goal_status") not in GOAL_STATUSES:
        raise FrontierPersistenceError("invalid_goal_status")
    return store.upsert_object(
        _clean_store_metadata(goal), source_ids=source_ids,
        expected_state_version=expected_state_version,
    )


def persist_dependency(store, dependency, *, source_ids=None, expected_state_version=None):
    _require_type(dependency, "DEPENDENCY")
    if dependency.get("dependency_kind") not in DEPENDENCY_KINDS:
        raise FrontierPersistenceError("invalid_dependency_kind")
    return store.upsert_object(
        _clean_store_metadata(dependency), source_ids=source_ids,
        expected_state_version=expected_state_version,
    )


def persist_frontier_item(store, item, *, source_ids=None, expected_state_version=None):
    _require_type(item, "FRONTIER_ITEM")
    if item.get("frontier_kind") not in FRONTIER_KINDS:
        raise FrontierPersistenceError("invalid_frontier_kind")
    valid=validate_value_vector(item.get("value_vector"))
    if valid.get("status") != "PASS":
        raise FrontierPersistenceError(valid.get("reason","invalid_value_vector"))
    return store.upsert_object(
        _clean_store_metadata(item), source_ids=source_ids,
        expected_state_version=expected_state_version,
    )


def load_frontier_projection(
    store, *, subject_id, domain_id, privacy_classes=None,
    include_goal=True, include_dependency=True, include_frontier=True,
):
    types=[]
    if include_goal:
        types.append("GOAL")
    if include_dependency:
        types.append("DEPENDENCY")
    if include_frontier:
        types.append("FRONTIER_ITEM")
    objects=store.list_objects(
        subject_id=subject_id,domain_id=domain_id,
        object_types=types,privacy_classes=privacy_classes,
    )
    return {
        "schema":"PB_FRONTIER_PERSISTENT_PROJECTION_V1",
        "subject_id":subject_id,
        "domain_id":domain_id,
        "object_types":types,
        "objects":objects,
        "object_state_versions":{
            obj["object_id"]:obj["_state_version"] for obj in objects
        },
    }
