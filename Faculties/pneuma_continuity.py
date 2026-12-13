"""Pneuma event-driven continuity, assimilated from the incumbent portal.
Preserves frame schema and existing material/legacy contracts.
Donor SHA256 F1A3D6F1CF874ABD058A7702B6DD1B6F47883F3E90DE9740F3F38D9E0846C756.
Reporting-only legacy changes are observations, not continuation triggers.
No dispatch, scheduler, state store or authority is created by this module.
"""
import hashlib,json

MATERIAL_FRONTIER_KEYS=("operational_eligibility_digest","consumer_ack_digest","adjudication_digest","new_evidence_digest","changed_understanding_digest","resolved_issue_digest")
REPORTING_ONLY_KEYS=("reporting_digest","proof_accounting_digest","monster_lifecycle_digest","causal_cycle_readback_sha256","lineage_accounting_readback_sha256","frame_sha256")

def _material_frontier(frontier):
    frontier=frontier if isinstance(frontier,dict) else {}
    return {key:frontier[key] for key in MATERIAL_FRONTIER_KEYS if key in frontier}

def _reporting_frontier(frontier):
    frontier=frontier if isinstance(frontier,dict) else {}
    return {key:frontier[key] for key in REPORTING_ONLY_KEYS if key in frontier}

def build_continuity_frame(event_id,source_generation,frontier,previous_anchor=None):
    frontier=dict(frontier or {})
    operational_generation=frontier.get("operational_generation_digest",source_generation)
    material_frontier=_material_frontier(frontier)
    reporting_frontier=_reporting_frontier(frontier)
    payload={'event_id':event_id,'source_generation':source_generation,'operational_generation':operational_generation,'material_frontier':material_frontier,'frontier':frontier,'previous_anchor':previous_anchor}
    h=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest().upper()
    return {'schema':'BG_ROOT_M001_PNEUMA_CONTINUITY_FRAME_R001','continuity_status':'RESUME_ANCHOR_BOUND','resume_anchor':event_id,'source_generation':source_generation,'operational_generation':operational_generation,'frontier':frontier,'material_frontier':material_frontier,'reporting_frontier':reporting_frontier,'previous_anchor':previous_anchor,'frame_sha256':h,'material_change_signal':'PENDING','material_change_basis':'OPERATIONAL_FRONTIER_AND_GENERATION' if material_frontier else 'LEGACY_FRONTIER_COMPATIBILITY','authority_effect':'NONE','native_root_accepted':False,'selected_source_modified':False}

def _legacy_material_frontier(frontier):
    """Retain legacy operational fields while excluding known reporting-only keys."""
    if not isinstance(frontier, dict):
        return frontier
    return {key: value for key, value in frontier.items()
            if key not in REPORTING_ONLY_KEYS}


def material_change(previous,current):
    previous=dict(previous or {});current=dict(current or {})
    if previous.get('operational_generation')!=current.get('operational_generation'):
        return True
    if previous.get('material_frontier') or current.get('material_frontier'):
        return previous.get('material_frontier')!=current.get('material_frontier')
    return _legacy_material_frontier(previous.get('frontier')) != _legacy_material_frontier(current.get('frontier'))

def close_cycle(previous,current):
    previous=dict(previous or {})
    changed=material_change(previous,current);current=dict(current);current['material_change_signal']='MATERIAL_CHANGE' if changed else 'STABLE_REPLAY';current['continuity_status']='CONTINUE_ELIGIBLE' if changed else 'STABLE_REPLAY_CLOSED';current['material_change_basis']='OPERATIONAL_FRONTIER_AND_GENERATION' if (current.get('material_frontier') or previous.get('material_frontier')) else 'LEGACY_FRONTIER_COMPATIBILITY';current['reporting_only_change_ignored']=bool(not changed and (previous.get('reporting_frontier')!=current.get('reporting_frontier')));return current



def build_materializer_acceptance_frame(capsule_id, materialization_result, context_refs, source_generation):
    """Build Pneuma continuity frame for materializer acceptance event."""
    materialization_performed = materialization_result.get("materialization_performed", False)
    status = materialization_result.get("status", "UNKNOWN")
    execution_locality = materialization_result.get("execution_locality")
    privacy_classification = materialization_result.get("privacy_classification")
    legacy_privacy_locality = materialization_result.get("legacy_privacy_locality")

    frontier = {
        "operational_generation_digest": source_generation,
        "consumer_ack_digest": capsule_id,
        "adjudication_digest": status,
        "materialization_performed": materialization_performed,
        "execution_locality": execution_locality,
        "privacy_classification": privacy_classification,
        "legacy_privacy_locality": legacy_privacy_locality,
        "context_refs_materialized": list(context_refs or []),
        "item_count": materialization_result.get("item_count", 0),
        "total_bytes": materialization_result.get("total_bytes", 0),
    }

    return build_continuity_frame(
        event_id=capsule_id,
        source_generation=source_generation,
        frontier=frontier
    )
