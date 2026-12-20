"""Pure Root/Fabrica prerequisite and priority projection; never a scheduler or grant.

R001 is a source-only owner-local candidate. Evidence level in input is a
claim to be verified at the selected consumer; this projection cannot attest
any incoming assertion or authorize an effect.
"""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
import re
from typing import Any

SCHEMA = "BG_FABRICA_PREREQUISITE_CAUSAL_WORK_GRAPH_R001"
RESULT_SCHEMA = "BG_FABRICA_PREREQUISITE_CAUSAL_PROJECTION_R001"
MODES = frozenset(("ENGINEERING", "RELEASE", "PROTECTED_EFFECT", "ASSURANCE_G2"))
LEVEL = {"NOT_DONE": 0, "SOURCE_VERIFIED": 1,
         "SELECTED_CONSUMER_ACCEPTED": 2, "NATIVE_PROTECTED_ACCEPTED": 3}
KINDS = frozenset(("ALL_OF", "ANY_OF", "SOFT", "CAUSE_ONLY"))
MODE_COMPLETION = {"ENGINEERING": "SOURCE_VERIFIED",
                   "RELEASE": "SELECTED_CONSUMER_ACCEPTED",
                   "PROTECTED_EFFECT": "NATIVE_PROTECTED_ACCEPTED",
                   "ASSURANCE_G2": "NATIVE_PROTECTED_ACCEPTED"}
OWNERS = frozenset(("ORIGINAL_ROOT_M001", "PROJECT_BRAIN_CONSTITUENT",
                    "ROOT_DOMAIN_CONSTITUENT", "REPLACEABLE_PROVIDER"))
STATE = frozenset(("CLEAR", "HELD", "UNKNOWN"))

class Refused(ValueError):
    pass

def require(value: bool, reason: str) -> None:
    if not value:
        raise Refused(reason)

def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")

def strict_json(source: bytes) -> dict:
    require(type(source) is bytes and 0 < len(source) <= 262144,
            "INPUT_BYTES_INVALID")
    def unique(pairs):
        result = {}
        for name, value in pairs:
            require(name not in result, "DUPLICATE_JSON_KEY")
            result[name] = value
        return result
    try:
        result = json.loads(source.decode("utf-8-sig"),
                            object_pairs_hook=unique)
    except Refused:
        raise
    except (UnicodeError, ValueError) as exc:
        raise Refused("JSON_INVALID") from exc
    require(type(result) is dict, "GRAPH_NOT_OBJECT")
    return result

def validate(graph: dict, *, _strict_cycles: bool = True) -> tuple[dict, list]:
    require(type(_strict_cycles) is bool, "CYCLE_VALIDATION_MODE_INVALID")
    require(type(graph) is dict and graph.get("schema") == SCHEMA,
            "GRAPH_SCHEMA_INVALID")
    require(graph.get("mission") == "ORIGINAL_ROOT_M001_FABRICA_RECONSTRUCTION",
            "ROOT_MISSION_INVALID")
    require(graph.get("authority_effect") == "NONE" and
            graph.get("native_root_accepted") is False and
            graph.get("dispatchable") is False, "FALSE_AUTHORITY_OR_DISPATCH")
    nodes = graph.get("nodes")
    requirements = graph.get("requirements")
    require(type(nodes) is list and 0 < len(nodes) <= 256 and
            type(requirements) is list and len(requirements) <= 2048,
            "GRAPH_BOUNDS")
    index = {}
    for node in nodes:
        require(type(node) is dict, "NODE_NOT_OBJECT")
        ident = node.get("id")
        require(type(ident) is str and re.fullmatch(r"[A-Z][A-Z0-9_]{1,95}", ident),
                "NODE_ID_INVALID")
        require(ident not in index, "DUPLICATE_NODE_ID")
        require(type(node.get("owner")) is str and node["owner"] in OWNERS, "NODE_OWNER_INVALID")
        priority = node.get("priority")
        require(type(priority) is int and 0 <= priority <= 100,
                "NODE_PRIORITY_INVALID")
        level = node.get("evidence_level")
        require(type(level) is str and level in LEVEL, "NODE_EVIDENCE_LEVEL_INVALID")
        require(node.get("source_integrity") in ("MATCH", "DRIFT", "UNKNOWN"),
                "NODE_SOURCE_INTEGRITY_INVALID")
        if level != "NOT_DONE":
            require(type(node.get("evidence_ref")) is str and
                    len(node["evidence_ref"]) >= 12,
                    "ACCEPTED_LEVEL_WITHOUT_EVIDENCE_REF")
        require(type(node.get("resource_state")) is str and
                type(node.get("collision_state")) is str and
                node["resource_state"] in STATE and node["collision_state"] in STATE,
                "NODE_CURRENT_RESOURCE_OR_COLLISION_UNKNOWN_SCHEMA")
        require(type(node.get("optional_hardware_assurance")) is bool,
                "NODE_ASSURANCE_ROLE_MISSING")
        require(type(node.get("acceptance")) is str and
                len(node["acceptance"]) >= 12, "NODE_ACCEPTANCE_UNDEFINED")
        require(node.get("claims_native_root_acceptance", False) is False and
                node.get("claims_execution_authority", False) is False,
                "NODE_FALSE_NATIVE_AUTHORITY_CLAIM")
        index[ident] = node
    validated = []
    seen = set()
    edges_by_mode = defaultdict(lambda: defaultdict(set))
    for req in requirements:
        require(type(req) is dict, "REQUIREMENT_NOT_OBJECT")
        target = req.get("target")
        kind = req.get("kind")
        modes = req.get("for_modes")
        inputs = req.get("inputs")
        require(type(target) is str and target in index and
                type(kind) is str and kind in KINDS,
                "REQUIREMENT_TARGET_OR_KIND")
        require(type(modes) is list and modes and
                all(type(m) is str for m in modes), "REQUIREMENT_MODES_INVALID")
        require(len(modes) == len(set(modes)) and set(modes) <= MODES,
                "REQUIREMENT_MODES_INVALID")
        require(type(inputs) is list and inputs and len(inputs) <= 32 and
                all(type(i) is dict for i in inputs),
                "REQUIREMENT_INPUTS_INVALID")
        ids = []
        for entry in inputs:
            source = entry.get("work_id")
            require(type(source) is str and source in index and source != target,
                    "REQUIREMENT_UNRESOLVED_OR_SELF_DEPENDENCY")
            require(type(entry.get("minimum_level")) is str and
                    entry["minimum_level"] in LEVEL and
                    entry["minimum_level"] != "NOT_DONE",
                    "REQUIREMENT_MINIMUM_EVIDENCE_INVALID")
            ids.append(source)
            for mode in modes:
                if kind in ("ALL_OF", "ANY_OF"):
                    edges_by_mode[mode][target].add(source)
                if (index[source]["optional_hardware_assurance"] and
                    kind in ("ALL_OF", "ANY_OF") and mode != "ASSURANCE_G2"):
                    raise Refused("HARDWARE_ASSURANCE_MISCLASSIFIED_AS_OPERATIONS_GATE")
                if (index[source]["owner"] == "PROJECT_BRAIN_CONSTITUENT"
                    and index[target]["owner"] == "ORIGINAL_ROOT_M001"
                    and kind in ("ALL_OF", "ANY_OF")):
                    ref = req.get("explicit_root_dependency_ref")
                    require(type(ref) is str and len(ref) >= 12,
                            "PB_READY_WORK_IS_NOT_ROOT_PREREQUISITE")
                if (index[source]["owner"] == "REPLACEABLE_PROVIDER" and
                    kind in ("ALL_OF", "ANY_OF")):
                    require(type(req.get("offline_fallback")) is str and
                            len(req["offline_fallback"]) >= 12,
                            "PROVIDER_HARD_DEPENDENCY_WITHOUT_EXIT_FALLBACK")
        require(len(ids) == len(set(ids)), "DUPLICATE_REQUIREMENT_SOURCE")
        key = (target, kind, tuple(sorted(modes)), tuple(sorted(ids)))
        require(key not in seen, "DUPLICATE_REQUIREMENT")
        seen.add(key)
        validated.append(req)
    # Cycles are checked per operation; irrelevant constraints cannot veto
    # an independent operation, and ALL_OF/ANY_OF are conservative alike.
    for mode in (sorted(MODES) if _strict_cycles else ()):
        active, visited = set(), set()
        def visit(node):
            require(node not in active, "ACTIVE_PREREQUISITE_CYCLE:" + mode)
            if node in visited:
                return
            active.add(node)
            for upstream in sorted(edges_by_mode[mode][node]):
                visit(upstream)
            active.remove(node)
            visited.add(node)
        for node in sorted(index):
            visit(node)
    return index, validated

def evaluate(graph: dict, mode: str, target_id: str | None = None, *, scoped_review: bool = False) -> dict:
    require(type(mode) is str and mode in MODES, "UNKNOWN_EXECUTION_MODE")
    require(type(scoped_review) is bool, "SCOPED_REVIEW_MODE_INVALID")
    index, requirements = validate(graph, _strict_cycles=not scoped_review)
    require(target_id is None or (type(target_id) is str and
            target_id in index), "TARGET_NOT_FOUND")
    active = [r for r in requirements if mode in r["for_modes"]]
    blocking = [r for r in active if r["kind"] in ("ALL_OF", "ANY_OF")]
    upstream = defaultdict(set)
    downstream = defaultdict(set)
    def satisfies(entry):
        node = index[entry["work_id"]]
        return (LEVEL[node["evidence_level"]] >= LEVEL[entry["minimum_level"]]
                and node["source_integrity"] == "MATCH"
                and bool(node.get("evidence_ref")))

    unmet_groups = defaultdict(list)
    for r in blocking:
        if scoped_review:
            missed = [i["work_id"] for i in r["inputs"] if not satisfies(i)]
            if not missed or (r["kind"] == "ANY_OF" and len(missed) < len(r["inputs"])):
                continue
            ids = missed
            unmet_groups[r["target"]].append((r["kind"], tuple(sorted(ids))))
        else:
            ids = [i["work_id"] for i in r["inputs"]]
        for ident in ids:
            upstream[r["target"]].add(ident)
            downstream[ident].add(r["target"])
    # A least-fixed-point layer projection is only a structural possibility
    # calculation. It must never satisfy an actual evidence predicate.
    structural_layers = {}
    cycle_components = []
    cycle_held = set()
    if scoped_review:
        remaining = set(index)
        layer = 0
        while remaining:
            ready = {ident for ident in remaining if all(
                (all(x in structural_layers for x in ids) if kind == "ALL_OF"
                 else any(x in structural_layers for x in ids))
                for kind, ids in unmet_groups[ident])}
            if not ready:
                break
            structural_layers.update({ident: layer for ident in ready})
            remaining -= ready
            layer += 1
        # Strongly connected components of the *unmet potential* graph.
        # A potential cycle with a modeled alternative starting route is not
        # called a structural deadlock. Local gates are assessed separately.
        def reach(ident, graph):
            seen = {ident}
            pending = [ident]
            while pending:
                for nxt in graph[pending.pop()]:
                    if nxt not in seen:
                        seen.add(nxt)
                        pending.append(nxt)
            return seen
        unexamined = set(index)
        while unexamined:
            ident = min(unexamined)
            component = reach(ident, upstream) & reach(ident, downstream)
            unexamined -= component
            if len(component) > 1:
                held = component & remaining
                cycle_components.append({
                    "members": sorted(component),
                    "no_modeled_start_members": sorted(held),
                    "classification": "NO_MODELED_START_FOR_SOME_MEMBERS" if held
                                      else "POTENTIAL_CYCLE_WITH_MODELED_START_ROUTE",
                })
                cycle_held.update(held)

    def assess(ident):
        item = index[ident]
        reasons = []
        if item["source_integrity"] == "DRIFT":
            reasons.append("SOURCE_DRIFT")
        if item["resource_state"] != "CLEAR":
            reasons.append("RESOURCE_" + item["resource_state"])
        if item["collision_state"] != "CLEAR":
            reasons.append("COLLISION_" + item["collision_state"])
        groups = []
        for r in active:
            if r["target"] != ident:
                continue
            hits = sorted(i["work_id"] for i in r["inputs"] if satisfies(i))
            misses = sorted(i["work_id"] for i in r["inputs"] if not satisfies(i))
            if r["kind"] == "ALL_OF" and misses:
                reasons.append("PREREQUISITE_ALL_OF:" + ",".join(misses))
            if r["kind"] == "ANY_OF" and not hits:
                reasons.append("PREREQUISITE_ANY_OF:" + ",".join(misses))
            groups.append({"kind": r["kind"], "source_ids": sorted(
                i["work_id"] for i in r["inputs"]), "satisfied": hits,
                "unsatisfied": misses, "blocks": r["kind"] in ("ALL_OF", "ANY_OF")})
        if scoped_review and ident in cycle_held:
            reasons.append("CAUSAL_ORDER_CYCLE_NO_MODELED_START")
        return reasons, groups
    def descendants(ident):
        seen = set()
        queue = list(downstream[ident])
        while queue:
            nxt = queue.pop()
            if nxt in seen:
                continue
            seen.add(nxt)
            queue.extend(downstream[nxt])
        if scoped_review:
            seen.discard(ident)
        return seen
    def depth(ident):
        if scoped_review:
            return structural_layers.get(ident)
        if not upstream[ident]:
            return 0
        return 1 + max(depth(x) for x in upstream[ident])
    assessed = {}
    ranked = []
    for ident in sorted(index):
        reasons, groups = assess(ident)
        blocked_descendants = sum(bool(assess(x)[0]) for x in descendants(ident))
        score = index[ident]["priority"] + min(20, 5 * blocked_descendants)
        assessed[ident] = {
            "evidence_level": index[ident]["evidence_level"],
            "prerequisite_review_eligible": not reasons,
            "review_action_needed": LEVEL[index[ident]["evidence_level"]] <
                LEVEL[MODE_COMPLETION[mode]],
            "blockers": reasons, "requirements": groups,
            "owner": index[ident]["owner"], "base_priority": index[ident]["priority"],
            "review_rank_score": score, "dependency_depth": depth(ident),
            "downstream_blocked_count": blocked_descendants,
            "native_effect_authority_granted": False,
            "dispatchable": False,
        }
        if not reasons and assessed[ident]["review_action_needed"]:
            ranked.append(ident)
    ranked.sort(key=lambda x: (-assessed[x]["review_rank_score"],
                                -assessed[x]["downstream_blocked_count"], x))
    def frontier(ident):
        # Leaf unmet prerequisites are candidate next work, never grants.
        leaves = set()
        visited = set()
        def walk(cur):
            if cur in visited:
                return
            visited.add(cur)
            unresolved = []
            for req in blocking:
                if req["target"] != cur:
                    continue
                missed = [i["work_id"] for i in req["inputs"] if not satisfies(i)]
                if req["kind"] == "ALL_OF":
                    unresolved.extend(missed)
                elif req["kind"] == "ANY_OF" and len(missed) == len(req["inputs"]):
                    unresolved.extend(missed)
            if not unresolved:
                leaves.add(cur)
            else:
                for p in unresolved:
                    walk(p)
        walk(ident)
        return sorted(x for x in leaves if
                      LEVEL[index[x]["evidence_level"]] < LEVEL[MODE_COMPLETION[mode]]
                      or index[x]["source_integrity"] != "MATCH")
    result = {
        "schema": RESULT_SCHEMA, "status": "PASS_READ_ONLY_PREREQUISITE_PROJECTION",
        "mode": mode, "mission": graph["mission"], "input_sha256": sha256(
            canonical(graph)).hexdigest().upper(),
        "target_id": target_id, "work": assessed,
        "ranked_review_candidates": ranked,
        "target_unmet_prerequisite_frontier": frontier(target_id) if target_id else [],
        "soft_and_causal_edges": [r for r in active if r["kind"] in ("SOFT", "CAUSE_ONLY")],
        "priority_is_authority": False,
        "input_claims_are_independently_attested": False,
        "selected_consumer_acceptance_verified": False,
        "root_work_dispatched": False, "native_root_accepted": False,
        "protected_effect_authorized": False, "authority_effect": "NONE",
        "requires_fresh_effect_side_authority_and_consumer_readback": True,
    }
    if scoped_review:
        for ident, row in assessed.items():
            row["source_resolution_required"] = index[ident]["source_integrity"] != "MATCH"
            row["effect_readiness_established"] = False
            row["structural_layer_is_hypothetical"] = True
        result["causal_order_review"] = {
            "mode": mode,
            "cycle_components": cycle_components,
            "structurally_unreachable_members": sorted(set(index) - set(structural_layers)),
            "ranking_uses_unmet_potential_edges": True,
            "structural_layers_are_not_evidence": True,
            "all_effect_authority_and_currentness_gates_retained": True,
            "strict_impact_api_unchanged": True,
        }
    return result


def classify_blocker_impact(graph: dict, mode: str, blocker_id: str, target_ids: list[str], *, scoped_review: bool = False) -> dict:
    """Review-only dependency impact. No state mutation, repair, scheduler or grant.

    A blocker denotes unavailable prerequisite evidence for one exact node.
    Scope is an explicit set of targets in one operation mode; not the whole Root.
    NECESSARY means every currently modeled satisfaction route for at least one
    required group needs the blocker. ALTERNATIVE means some route needs it.
    A satisfied ANY_OF group is not traversed. Soft/causal edges never veto.
    Separate resource, collision, source and effect gates remain untouched.
    """
    require(type(scoped_review) is bool, "SCOPED_REVIEW_MODE_INVALID")
    index, _ = validate(graph, _strict_cycles=not scoped_review)
    require(type(blocker_id) is str and blocker_id in index, "BLOCKER_ID_UNKNOWN")
    require(type(target_ids) is list and target_ids and
            all(type(x) is str and x in index and x != blocker_id for x in target_ids)
            and len(target_ids) == len(set(target_ids)), "BLOCKER_TARGET_SCOPE_INVALID")
    result = evaluate(graph, mode, scoped_review=scoped_review)
    assessed = result["work"]
    memo = {}
    # Distinguish feasible necessary dependencies from potential paths.
    # This closure uses hypothetical availability only; no evidence is created.
    cycle_aware = scoped_review and bool(result["causal_order_review"]["cycle_components"])
    unresolved = set()
    potential = set()
    if cycle_aware:
        groups = {ident: [(g["kind"], tuple(g["unsatisfied"]))
                  for g in row["requirements"] if g["kind"] in ("ALL_OF","ANY_OF")
                  and g["unsatisfied"] and not (g["kind"] == "ANY_OF" and g["satisfied"])]
                  for ident,row in assessed.items()}
        def closure(withheld=None):
            available = set()
            while True:
                new = {i for i in index if i != withheld and i not in available and all(
                    (all(x in available for x in ids) if kind == "ALL_OF"
                     else any(x in available for x in ids))
                    for kind,ids in groups[i])}
                if not new:
                    return available
                available.update(new)
        feasible = closure()
        without_blocker = closure(blocker_id)
        # Reachability over unmet potential edges is conservative, not an
        # asserted executable proof of an alternative causal route.
        possible_paths = {blocker_id}
        while True:
            new = {i for i in index if any(x in possible_paths for _,ids in groups[i] for x in ids)}
            if new <= possible_paths:
                break
            possible_paths.update(new)
        unresolved = set(index) - feasible
        potential = (feasible & without_blocker & possible_paths) - {blocker_id}

    def classify(ident):
        if ident == blocker_id:
            return (True, True)
        if ident in memo:
            return memo[ident]
        possible = necessary = False
        for group in assessed[ident]["requirements"]:
            kind = group["kind"]
            missing = group["unsatisfied"]
            if kind not in ("ALL_OF", "ANY_OF") or not missing:
                continue
            if kind == "ANY_OF" and group["satisfied"]:
                continue
            paths = [classify(x) for x in missing]
            possible = possible or any(p[0] for p in paths)
            necessary = necessary or (any(p[1] for p in paths) if kind == "ALL_OF"
                                      else all(p[1] for p in paths))
        memo[ident] = (possible, necessary)
        return memo[ident]
    rows = {}
    for ident in sorted(target_ids):
        if cycle_aware:
            necessary = ident in feasible and ident not in without_blocker
            possible = necessary
        else:
            possible, necessary = classify(ident)
        assessment = assessed[ident]
        # Symbolic counterfactual: only direct evidence from blocker becomes
        # sufficient. This does not assert that evidence exists, nor that the
        # blocker can be repaired. Downstream nodes are never marked complete.
        direct = False
        residual_groups = []
        for g in assessment["requirements"]:
            if g["kind"] not in ("ALL_OF", "ANY_OF") or not g["unsatisfied"]:
                continue
            if g["kind"] == "ANY_OF" and g["satisfied"]:
                continue
            missing = g["unsatisfied"]
            direct = direct or blocker_id in missing
            remaining = [x for x in missing if x != blocker_id]
            unsatisfied = bool(remaining) if g["kind"] == "ALL_OF" else blocker_id not in missing
            if unsatisfied:
                residual_groups.append({"kind":g["kind"],"unsatisfied":remaining})
        other = [x for x in assessment["blockers"] if not x.startswith("PREREQUISITE_")]
        classification = ("UNRESOLVED_NO_MODELED_START" if ident in unresolved else
                          "POTENTIAL_ALTERNATIVE" if ident in potential else
                          "NECESSARY" if necessary else "ALTERNATIVE" if possible else "NONE")
        rows[ident] = {
            "impact": classification,
            "direct_missing_evidence": direct,
            "modeled_direct_dependencies_clear_if_resolved": direct and not residual_groups,
            "modeled_review_eligible_if_resolved": direct and not residual_groups and not other
                                                   and assessment["review_action_needed"],
            "remaining_direct_groups": residual_groups,
            "remaining_local_gates": other,
            "current_review_eligible": assessment["prerequisite_review_eligible"]
                                       and assessment["review_action_needed"],
            "review_action_needed": assessment["review_action_needed"],
            "base_priority": index[ident]["priority"],
            "source_integrity": index[ident]["source_integrity"],
            "dispatchable":False,
        }
    mandatory = [x for x,v in rows.items() if v["impact"]=="NECESSARY"]
    alternative = [x for x,v in rows.items() if v["impact"]=="ALTERNATIVE"]
    unaffected = [x for x,v in rows.items() if v["impact"]=="NONE"]
    unresolved_targets = [x for x,v in rows.items() if v["impact"]=="UNRESOLVED_NO_MODELED_START"]
    potential_targets = [x for x,v in rows.items() if v["impact"]=="POTENTIAL_ALTERNATIVE"]
    n=len(rows)
    scope_class = ("COMPLETE_WITHIN_DECLARED_TARGET_SCOPE" if len(mandatory)==n else
                   "PARTIAL_WITHIN_DECLARED_TARGET_SCOPE" if mandatory or alternative else
                   "NO_MODELED_CAUSAL_BLOCKAGE")
    if unresolved_targets or potential_targets:
        scope_class = "PARTIAL_WITH_UNRESOLVED_OR_POTENTIAL_CAUSAL_ORDER"
    out = {
        "schema":"BG_FABRICA_SCOPED_BLOCKER_IMPACT_REVIEW_V1",
        "mode":mode,"blocker_id":blocker_id,"input_sha256":result["input_sha256"],
        "scope_class":scope_class,"scope_target_count":n,"necessary_targets":mandatory,
        "alternative_targets":alternative,"unaffected_targets":unaffected,
        "necessary_fraction":{"numerator":len(mandatory),"denominator":n},
        "possible_fraction":{"numerator":len(mandatory)+len(alternative),"denominator":n},
        "priority_weight":{"necessary":sum(rows[x]["base_priority"] for x in mandatory),
                           "possible":sum(rows[x]["base_priority"] for x in mandatory+alternative),
                           "total":sum(v["base_priority"] for v in rows.values())},
        "targets":rows,
        "unaffected_ranked_review_candidates":[x for x in result["ranked_review_candidates"]
                                               if x in unaffected],
        "revisit_anchor":{"mode":mode,"blocker_id":blocker_id,"target_ids":sorted(target_ids),
                          "input_sha256":result["input_sha256"],
                          "recompute_on":"CHANGED_EVIDENCE_DEPENDENCY_RESOURCE_COLLISION_OR_SCOPE"},
        "complete_global_census":False,"input_claims_independently_attested":False,
        "hypothetical_repair_is_evidence":False,"root_work_dispatched":False,
        "native_root_accepted":False,"authority_effect":"NONE",
    }
    if scoped_review:
        out["unresolved_targets"] = unresolved_targets
        out["potential_alternative_targets"] = potential_targets
        out["possible_fraction_is_confirmed_modeled_classifications_only"] = True
        out["potential_or_unresolved_fraction"] = {
            "numerator":len(unresolved_targets)+len(potential_targets),"denominator":n}
        out["causal_order_review"] = result["causal_order_review"]
        out["impact_semantics"] = "FINITE_MODELED_NECESSITY__POTENTIAL_PATH_NOT_PROVEN_ALTERNATIVE"
        out["revisit_anchor"]["scoped_review"] = True
    return out
