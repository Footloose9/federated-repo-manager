#!/usr/bin/env python3
"""R002 optional source-backed stratified work/causal/collision facet.

Consumes original R015, R176/R177 and R247 through unchanged R001 verifier.
No graph/lease/admission owner, selected source, scheduler or protected effect.
"""
from __future__ import annotations
import collections
import hashlib
import importlib.util
import itertools
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

W = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
HERE = Path(__file__).resolve().parent
R001 = W/"ROOT_M001_LANE_GRAPH_R001_R015_R176_R177_R247_20261118_P6W2"/"r001_existing_lanes_readonly.py"
R001_SHA = "4E4DED569D8D5FBF96563FAE3096F3FD7EA77AE76D3C5A89801853DB7DEFE6C4"
GRAPH_NAME = "R002_LANE_STRATA_SOURCE_DERIVED.json"
MERMAID_NAME = "R002_LANE_PREREQUISITE_CONFLICTS.mmd"
LEVELS = ("MISSION","CAPABILITY","MILESTONE","GOAL","FRONTIER","TASK","SUBTASK","OPERATION")
ORIGINAL_STATUS = "PASS_OWNER_LOCAL_CURRENT_SOURCE_BOUNDED_READONLY"

class Hold(RuntimeError):
    pass

def require(ok, why):
    if not ok: raise Hold("R002_REFUSED:" + why)

def sha(raw):
    return hashlib.sha256(raw).hexdigest().upper()

def canon(obj):
    return json.dumps(obj,ensure_ascii=True,allow_nan=False,sort_keys=True,
                      separators=(",",":")).encode()

def loads(raw):
    def uniq(pairs):
        result = {}
        for k,v in pairs:
            require(k not in result, "DUPLICATE_JSON_KEY")
            result[k]=v
        return result
    return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=uniq,
          parse_constant=lambda x: (_ for _ in ()).throw(Hold("NONFINITE_JSON")))

def original():
    require(sha(R001.read_bytes()) == R001_SHA, "R001_PINNED_VERIFIER_CHANGED")
    spec=importlib.util.spec_from_file_location("r002_verified_original_r001", R001)
    require(spec is not None and spec.loader is not None, "R001_ORIGINAL_IMPORT_REFUSED")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def display_layer(n):
    """Pure display facet, not a native work level or execution authority."""
    k=n.get("kind","")
    ident=n.get("id","")
    if ident == "root" or k=="ARCHITECTURE:SOVEREIGN_SYSTEM":
        return "MISSION_VIEW"
    if k=="WORK_ROUTE":return "WORKSTREAM_VIEW"
    if k=="WORK_GATE":return "GATE_VIEW"
    if k=="FRONTIER_GAP":return "FRONTIER_VIEW"
    if k=="ARCHITECTURE:CONVERGENCE_WORK_ITEM":return "TASK_VIEW"
    if k=="WORK_RECORD_REFERENCE":return "WORK_REFERENCE_VIEW"
    if k=="COLLISION_SCOPE_REFERENCE":return "RESOURCE_SCOPE_VIEW"
    if k=="VERIFIED_CAUSAL_RESULT":return "EVIDENCE_VIEW"
    if k=="ARCHITECTURE:TYPED_CONSTITUENT":return "CONSTITUENT_VIEW"
    if k=="ARCHITECTURE:SCOPED_DOMAIN":return "DOMAIN_VIEW"
    if k.startswith("CAPABILITY") or k=="ARCHITECTURE:ROOT_INTERNAL_SOFTWARE":
        return "CAPABILITY_VIEW"
    if k=="ARCHITECTURE:HUMAN_GOVERNANCE":return "GOVERNANCE_VIEW"
    return "CONTEXT_VIEW"

def members_by_role(h, role):
    members=h.get("members")
    require(type(members) is list and 1<=len(members)<=30, "INVALID_HYPEREDGE_MEMBERS")
    ids=[]
    for m in members:
        require(type(m) is dict and type(m.get("role")) is str
                and type(m.get("id")) is str, "MALFORMED_HYPEREDGE_MEMBER")
        if m["role"]==role:ids.append(m["id"])
    return ids

def effective_work_status(card):
    # Source-only contract cannot become a native task, even if its own fields
    # make affirmative local claims.
    return {
      "source_discovery":"INDEX_ONLY_UNADMITTED",
      "root_native_work_authorized":False,
      "authenticated_actor_lease_verified":False,
      "selected_release_authorized":False,
      "dispatchable":False,
      "eligibility":"UNKNOWN_OR_NATIVE_GATE_NOT_ESTABLISHED"
    }

def acyclic(edges):
    """Kahn ordering: cycles in declared hard prerequisites fail closed."""
    ahead=collections.defaultdict(set)
    incoming=collections.defaultdict(int)
    nodes=set()
    for a,b in edges:
        require(type(a) is str and type(b) is str and a and b and a!=b,
                "MALFORMED_OR_SELF_HARD_PREREQ")
        nodes.update((a,b))
        if b not in ahead[a]:
            ahead[a].add(b)
            incoming[b]+=1
        incoming.setdefault(a,0)
    queue=collections.deque(sorted(k for k in nodes if incoming[k]==0))
    examined=0
    while queue:
        x=queue.popleft()
        examined+=1
        for dest in sorted(ahead.get(x,())):
            incoming[dest]-=1
            if incoming[dest]==0:queue.append(dest)
    require(examined==len(nodes),"HARD_PREREQUISITE_CYCLE")
    return len(edges)

def collision_pairs(offers, gate):
    """Match incumbent R001 deterministic bounded source-only comparison.
    Retain all target groups; never treat an advisory sample as a lease."""
    bytarget=collections.defaultdict(list)
    for row in offers:
        for target in row["typed_offer"]["promotion_targets"]:
            bytarget[target].append(row)
    edges=[]
    groups=[]
    evaluated=set()
    for target, grouped in sorted(bytarget.items()):
        if len(grouped)<2:continue
        members=sorted({x["source_folder"] for x in grouped})
        groups.append({"target":target,"source_contract_count":len(members),
                       "work_folders":members,
                       "live_worker_or_native_lease_claimed":False})
    for target, grouped in sorted(bytarget.items()):
        if len(grouped)<2:continue
        for a,b in itertools.combinations(grouped,2):
            pair=tuple(sorted((a["source_folder"],b["source_folder"])))
            if pair in evaluated:continue
            if len(evaluated)>=2000:break
            evaluated.add(pair)
            decision=gate.compare(a["typed_offer"],b["typed_offer"])
            edges.append({
               "work_a":pair[0], "work_b":pair[1],
               "r247_decision":decision["decision"],
               "declared_shared_targets":decision["shared_promotion_targets"],
               "workspace_collision":decision["workspace_collision"],
               "source_only_not_active_workers":True,
               "native_lease_verified":False})
        if len(evaluated)>=2000:break
    return groups,edges


def exact_work_identities(records):
    """Keep every pinned source row; coalesce only exact-byte copies of
    a declared identity with one unambiguous original folder."""
    groups=collections.defaultdict(list)
    for row in records:
        wid=row["work_id"]
        if wid is not None:
            groups[wid].append(row)
    identities={}
    for wid,rows in sorted(groups.items()):
        if len(rows)==1:
            identities[wid]=rows[0]["source_folder"]
            continue
        require(len({r["source_hash"] for r in rows})==1,
                "DUPLICATE_DECLARED_WORK_ID_CONFLICTING_BYTES")
        primary=[r for r in rows if r["source_folder"]==wid]
        require(len(primary)==1,"DUPLICATE_DECLARED_WORK_ID_PRIMARY_UNRESOLVED")
        identities[wid]=primary[0]["source_folder"]
        for row in rows:
            if row is not primary[0]:
                row["byte_identical_alias_of"]=identities[wid]
    return identities

def scan(root,index,gate):
    records=[]
    qualified={}
    raw_work={}
    untyped=collections.Counter()
    for ix in index["contract_records"]:
        folder=ix["folder"]
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,190}",folder) is not None,
                "UNSAFE_R176_FOLDER")
        path=W/folder/"ROOT_WORK.json"
        require(not path.parent.is_symlink()
                and not getattr(path.parent, "is_junction", lambda:False)(),
                "R176_CONTRACT_DIR_REPARSE")
        content=root.safe_bytes(path,262144)
        require(sha(content)==ix["contract_sha256"],"CONTRACT_SOURCE_GENERATION_MOVED")
        card=loads(content)
        require(type(card) is dict and ix["admission"]=="INDEX_ONLY_UNADMITTED",
                "CONTRACT_NOT_INDEX_ONLY")
        wid=card.get("work_id")
        if type(wid) is not str:wid=None;untyped["missing_work_id"]+=1
        parent=card.get("parent") if type(card.get("parent")) is str else None
        if parent is None:untyped["missing_parent"]+=1
        priority=card.get("priority") if type(card.get("priority")) is str else None
        if priority is None:untyped["missing_priority"]+=1
        level=card.get("work_level") if type(card.get("work_level")) is str else None
        if level is None:untyped["unknown_work_level"]+=1
        elif level not in LEVELS:untyped["unqualified_work_level"]+=1;level=None
        scope=("work_id","effect_mode","promotion_targets","workspace","native_authority")
        typed=None
        if all(k in card for k in scope):
            try:typed=gate.normalize_offer(card)
            except (TypeError, ValueError, RuntimeError):untyped["invalid_r247_offer"]+=1
        else:untyped["incomplete_r247_offer"]+=1
        if card.get("native_authority") not in (None,"UNQUALIFIED") or card.get("root_native_accepted") is True:
            untyped["UNTRUSTED_NATIVE_ASSERTION"]+=1
        prereqs=card.get("hard_prerequisite_work_ids")
        legacy=card.get("prerequisite_work_ids")
        if prereqs is not None and legacy is not None:
            require(prereqs==legacy,"CONFLICTING_DECLARED_PREREQUISITES")
        requested=prereqs if prereqs is not None else legacy
        if requested is not None:
            require(type(requested) is list and len(requested)<=40 and
                    all(type(x) is str and x.strip() for x in requested) and
                    len(set(requested))==len(requested),
                    "MALFORMED_HARD_PREREQUISITE_ARRAY")
        if typed is not None:
            qualified[folder]={"source_folder":folder,"typed_offer":typed}
        records.append({
          "source_folder":folder,"source_hash":sha(content),
          "source_schema":ix.get("schema"),
          "work_id":wid,"declared_parent":parent,"declared_priority":priority,
          "declared_work_level":level or "UNKNOWN",
          "effect_mode":card.get("effect_mode") if isinstance(card.get("effect_mode"),str) else None,
          "r247_qualified":typed is not None,
          "r247_promotion_targets":typed["promotion_targets"] if typed is not None else [],
          "declared_hard_prerequisites":requested,
          **effective_work_status(card)
        })
    require(len(records)==index["source_verified_contract_count"],
            "R176_INDEXED_COUNT_NOT_RECONCILED")
    identities=exact_work_identities(records)
    hard=[]
    missing=[]
    parents=[]
    unresolved_parents=0
    for row in records:
        if row["work_id"] is not None and row.get("byte_identical_alias_of") is None:
            for dep in row["declared_hard_prerequisites"] or []:
                if dep in identities: hard.append((dep,row["work_id"]))
                else:missing.append({"work_id":row["work_id"],"missing_prerequisite":dep})
            if row["declared_parent"] in identities:
                parents.append({"parent_work_id":row["declared_parent"],
                                "child_work_id":row["work_id"],
                                "source":"DECLARED_R176_PARENT_REF_ONLY"})
            elif row["declared_parent"] is not None:unresolved_parents+=1
    acyclic(hard)
    # Parent containment is also acyclic if genuine indexed work ID linked.
    acyclic([(x["parent_work_id"],x["child_work_id"]) for x in parents])
    groups,pairs=collision_pairs(list(qualified.values()),gate)
    occurrences=sum(g["source_contract_count"]*(g["source_contract_count"]-1)//2 for g in groups)
    return {"indexed_work_contracts":records,"declared_parent_links":parents,
        "declared_hard_prerequisite_edges":[{"upstream_work_id":a,"downstream_work_id":b,
               "admission":"DECLARED_UNADMITTED_NOT_EXECUTION_GRANTED"} for a,b in hard],
        "unresolved_hard_prerequisites":missing,
        "missing_or_unqualified":dict(sorted(untyped.items())),
        "unresolved_parent_hints_count":unresolved_parents,
        "R247_shared_target_groups":groups,"R247_pair_classifications":pairs,
        "R247_collision_comparison_scope":{"sample_limit":2000,"sampled_distinct_pairs":len(pairs),
          "potential_pair_occurrences_across_target_groups":occurrences,
          "exhaustive_distinct_coverage_proven":len(pairs)==occurrences,
          "advisory_source_only":True,"native_lease_verified":False}}

def typed_r015(graph):
    nodes=graph["nodes"];edges=graph["hyperedges"]
    known={}
    for n in nodes:
        require(type(n) is dict and type(n.get("id")) is str
                and type(n.get("kind")) is str,"INVALID_ORIGINAL_R015_NODE")
        nid=n["id"]
        require(nid not in known,"DUPLICATE_ORIGINAL_R015_NODE")
        known[nid]=n
    edgeids=set()
    deps=[]
    blocks=[]
    routing=[]
    reference=[]
    results=[]
    for e in edges:
        require(type(e) is dict and type(e.get("id")) is str
                and e["id"] not in edgeids,"ORIGINAL_R015_EDGE_DUPLICATE")
        edgeids.add(e["id"])
        for member in e["members"]:
            require(member["id"] in known,"ORIGINAL_R015_DANGLING_HYPEREDGE_MEMBER")
        kind=e["relation"]
        if kind=="LEAPFROG_ORDERED_PREREQUISITE":
            ups=members_by_role(e,"upstream")
            downs=members_by_role(e,"downstream")
            streams=members_by_role(e,"workstream")
            require(len(ups)==len(downs)==len(streams)==1,
                    "MALFORMED_ORDERED_R015_PREREQUISITE")
            deps.append({"upstream":ups[0],"downstream":downs[0],
               "source_hyperedge_id":e["id"],"workstream":streams[0],
               "observed_state":e["state"],
               "classification":"DEPENDENCY_ONLY_NOT_ELIGIBILITY_OR_AUTHORITY"})
        elif kind=="FRONTIER_BLOCKED_BY_CAPABILITY_SET":
            fs=members_by_role(e,"frontier")
            caps=members_by_role(e,"required_capability")
            require(len(fs)==1 and len(caps)>0,"MALFORMED_FRONTIER_CAPABILITY_SET")
            blocks.append({"frontier":fs[0],"requires":caps,
                           "source_hyperedge_id":e["id"],
                           "classification":"DIAGNOSTIC_NOT_NATIVE_WORK_ADMISSION"})
        elif kind=="ROOT_MISSION_WORK_ROUTE":
            route=members_by_role(e,"work")
            require(len(route)==1,"MALFORMED_ROOT_MISSION_ROUTE")
            routing.append({"workstream":route[0],"source_hyperedge_id":e["id"],
                            "native_execution_grant":False})
        elif kind=="ARCHITECTURE:TRACKED_BY_WORK_ITEM":
            reference.append({"source_hyperedge_id":e["id"],"members":e["members"],
                              "classification":"HISTORICAL_CAPABILITY_TRACKED_BY_WORK"})
        elif kind=="SOURCE_VERIFIED_RESULT_FOR_WORK_AND_SCOPES":
            works=members_by_role(e,"work")
            scopes=members_by_role(e,"scope")
            ids=members_by_role(e,"result")
            require(len(works)==len(ids)==1 and len(scopes)>=1,
                    "MALFORMED_SOURCE_RESULT_HYPEREDGE")
            results.append({"work":works[0],"scope_refs":scopes,
                            "result_event_node":ids[0],"source_hyperedge_id":e["id"],
                            "not_a_current_lease":True})
    acyclic([(e["upstream"],e["downstream"]) for e in deps])
    return {"node_views":[{"source_node_id":n["id"],"source_kind":n["kind"],
           "display_layer":display_layer(n),
           "native_work_level":"UNKNOWN",
           "native_root_accepted":False} for n in nodes],
           "original_hyperedge_relation_counts":dict(sorted(collections.Counter(
              e["relation"] for e in edges).items())),
           "ordered_dependency_evidence":deps,
           "frontier_capability_requirements":blocks,
           "mission_workstreams":routing,
           "historical_architecture_tracking":reference,
           "source_result_causal_receipts":results}

def build():
    require(sys.platform=="win32" and HERE.parent==W, "ROOT_OWNER_LOCAL_SCOPE_REQUIRED")
    root=original()
    upstream=root.build()
    require(upstream.get("status")==ORIGINAL_STATUS and upstream.get("root_native_acceptance") is False,
            "ORIGINAL_R001_CURRENT_CHECK_NOT_PASS")
    sourcepins=upstream["source_pins"]
    idx, i_sha = root.source(root.R176)
    require(i_sha==sourcepins["R176_current"]["sha256"],"R176_GENERATION_DRIFT")
    r177, r_sha=root.source(root.R177)
    require(r_sha==sourcepins["R177_current"]["sha256"],"R177_GENERATION_DRIFT")
    root.validate_pair(idx,r177,i_sha)
    r015, p_sha=root.source(root.R015)
    require(p_sha==sourcepins["R015_current"]["sha256"],"R015_GENERATION_DRIFT")
    name=r015["graph_snapshot_name"]
    require(root.GRAPH_RE.fullmatch(name) is not None,"R015_POINTER_UNQUALIFIED")
    path=root.R015.parent/name
    raw=root.safe_bytes(path,8000000)
    require(sha(raw)==r015["graph_snapshot_sha256"],"R015_GRAPH_SOURCE_DRIFT")
    graph=loads(raw)
    require(graph.get("root_native_accepted") is False
            and graph["counts"]==r015["graph_counts"],"R015_GRAPH_AUTHORITY_OR_COUNT_DRIFT")
    gate=root.load_collision_gate()
    indexed=scan(root,idx,gate)
    r015view=typed_r015(graph)
    prev=upstream["R247_existing_collision_readmodel"]
    count=sum(1 for w in indexed["indexed_work_contracts"] if w["r247_qualified"])
    require(count==prev["counts"]["R247_TYPED_OFFERS"],"R247_TYPED_COUNT_NOT_RECONCILED")
    require(len(indexed["R247_shared_target_groups"])==prev["shared_target_groups"],
            "R247_SHARED_TARGET_COUNT_NOT_RECONCILED")
    require(len(indexed["R247_pair_classifications"])==prev["original_R247_compared_distinct_pairs"],
            "R247_PAIR_COMPARISON_NOT_RECONCILED")
    require(indexed["R247_collision_comparison_scope"]["potential_pair_occurrences_across_target_groups"]==prev["potential_pair_occurrences_across_target_groups"],"R247_PAIR_OCCURRENCE_CENSUS_DRIFT")
    actual=collections.Counter(x["r247_decision"] for x in indexed["R247_pair_classifications"])
    require(dict(actual)==prev["original_R247_sampled_pair_decisions"],
            "R247_DECISION_COHORT_DIVERGED")
    expected=r015view["original_hyperedge_relation_counts"]
    require(len(r015view["ordered_dependency_evidence"])==
            expected.get("LEAPFROG_ORDERED_PREREQUISITE",0),
            "R015_ORDERED_EDGE_COUNT_DRIFT")
    require(len(r015view["frontier_capability_requirements"])==
            expected.get("FRONTIER_BLOCKED_BY_CAPABILITY_SET",0),
            "R015_FRONTIER_EDGE_COUNT_DRIFT")
    require(len(r015view["source_result_causal_receipts"])==
            expected.get("SOURCE_VERIFIED_RESULT_FOR_WORK_AND_SCOPES",0),
            "R015_CAUSAL_RESULT_COUNT_DRIFT")
    require(len(r015view["node_views"])==r015["graph_counts"]["nodes"],
            "R015_TYPED_NODE_COUNT_DRIFT")
    work_ids={w["work_id"]:w["source_folder"] for w in indexed["indexed_work_contracts"]
              if w["work_id"] is not None and w.get("byte_identical_alias_of") is None}
    match=[]
    for node in r015view["node_views"]:
        nid=node["source_node_id"]
        prefix="work:record:"
        if nid.startswith(prefix):
            name=nid[len(prefix):]
            if name in work_ids:
                match.append({"original_R015_node_id":nid,
                              "R176_source_folder":work_ids[name],
                              "join_rule":"EXACT_SAME_DECLARED_WORK_ID_NOT_AUTHORITY"})
    node_types=collections.Counter(n["display_layer"] for n in r015view["node_views"])
    original_repo_head=upstream["R176_R177_join"]["selected_head_at_source_capture"]
    current_repo=upstream["R176_R177_join"]["selected_git_independent_observation"]
    require(current_repo.get("head")==original_repo_head
            and current_repo.get("tracked_clean") is True,
            "SELECTED_SOURCE_NOT_COLD_CLEAN")
    cp={
       "schema":"BG_ORIGINAL_M001_R002_TYPED_LANE_SOURCE_DERIVATIVE_V1",
       "status":"PASS_SOURCE_CURRENT_STRATIFIED_VIEW_UNADMITTED",
       "classification":"OWNER_LOCAL_CANDIDATE_READONLY_NOT_NEW_ROOT_SCHEDULER_OR_GRAPH_AUTHORITY",
       "captured_utc":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
       "root_authority_effect":"NONE",
       "root_currentness":"NOT_ESTABLISHED",
       "root_native_accepted":False,
       "selected_source_mutation_performed":False,
       "pb_controls_root_work":False,
       "registered_worker_ids":0,
       "native_work_leases_issued":0,
       "native_dispatch_authorized":False,
       "R001_verified_source_sha256":R001_SHA,
       "R001_semantic_sha256":upstream["semantic_sha256"],
       "source_pins":sourcepins,
       "R015_snapshot_sha256":sha(raw),
       "selected_original_git_head":original_repo_head,
       "R015_graph_observed_at_utc":graph.get("observed_at_utc"),
       "R015_graph_live_freshness_verified":False,
       "R015_original_memberships_source_status":"HASH_VERIFIED_AT_CAPTURE_NOT_NATIVE_CURRENTNESS",
       "R015_typed_projection":r015view,
       "R015_display_layer_counts":dict(sorted(node_types.items())),
       "R176_R177_indexed_unadmitted":idx["source_verified_contract_count"],
       "R176_source_paired_semantic_fingerprint":idx["fingerprint_sha256"],
       "indexed_work_projection":indexed,
       "exact_R015_to_R176_work_identity_links":match,
       "exact_R015_to_R176_work_identity_link_count":len(match),
       "historical_R033_dependency_nodes":upstream["R033_historical_prerequisite_overlay"]["node_count"],
       "historical_R033_dependency_edges":upstream["R033_historical_prerequisite_overlay"]["prerequisite_edge_count"],
       "R033_historical_as_current_exec_fence":False,
       "native_eligibility": {
           "independently_authorized_count":0,
           "indexed_contract_count":idx["source_verified_contract_count"],
           "all_unadmitted":True,
           "native_actor_lease_unverified":True,
           "priority_never_overrides_authority_or_collision":True,
           "live_worker_identity_unverified":True,
           "missing_level_is_unknown_not_TASK":True,
           "older_dependencies_are_evidence_only":True},
       "existing_consumer_reuse":"R015_R176_R177_R247_R200_ROOT_HOME_REVIEW_ONLY",
       "next_gate":"EXACT_CURRENT_SELECTED_CONSUMER_SOURCE_CAS_INDEPENDENT_COLD_ACCEPTANCE"
    }
    # Re-read all root-original sources and graph snapshot after crosswalk.
    for name in ("R176_current","R177_current","R015_current","R247_original_gate","original_AGENTS"):
        path=Path(sourcepins[name]["path"])
        require(sha(root.safe_bytes(path))==sourcepins[name]["sha256"],
                "SOURCE_CHANGED_AFTER_TYPED_PROJECTION:"+name)
    graphpath=root.R015.parent/r015["graph_snapshot_name"]
    require(sha(root.safe_bytes(graphpath))==cp["R015_snapshot_sha256"],
            "R015_GRAPH_SNAPSHOT_CHANGED_POST_CHECK")
    cp["semantic_sha256"]=sha(canon({
        "sources": {k:v["sha256"] for k,v in sourcepins.items()},
        "R015":cp["R015_snapshot_sha256"],
        "R001":upstream["semantic_sha256"],
        "selected_head":original_repo_head,
        "typed_views":r015view,
        "indexed_work":indexed,
        "identity_links":match}))
    return cp

def mermaid(cp):
    nodes={}
    lines=["flowchart LR",
       "%% R002 derived from existing R015/R176/R247; source-evidence only.",
       "%% Arrow != authenticated work grant, lease, priority authority, or Root currentness.",
       "subgraph TRACKS [Verified R015 workstreams and hard-edge evidence]"]
    def ident(s):
        require(type(s) is str and len(s)<=250 and len(s)>0,"BAD_MERMAID_REF")
        return "X"+sha(s.encode())[:13]
    def node(s,label=None):
        if s not in nodes:
            k=ident(s)
            v=str(label if label is not None else s)
            v=re.sub(r'[^A-Za-z0-9:_./ -]',' ',v).strip()[:66]
            lines.append('  '+k+'["'+v+'"]')
            nodes[s]=k
        return nodes[s]
    root=node("root","Original Root M001")
    g=cp["R015_typed_projection"]
    for route in g["mission_workstreams"]:
        lines.append("  "+root+" -->|source route, not native| "+
                     node(route["workstream"]))
    for e in g["ordered_dependency_evidence"]:
        a=node(e["upstream"]);b=node(e["downstream"])
        lines.append("  "+a+" -->|dependency evidence| "+b)
    lines.append("end")
    lines.append("subgraph FRONTIERS [Original frontier capability requirements]")
    for e in g["frontier_capability_requirements"]:
        f=node(e["frontier"])
        for cap in e["requires"]:
            lines.append("  "+node(cap)+" -.->|required; status unknown| "+f)
    lines.append("end")
    lines.append("subgraph COLLISIONS [Original R247 shared promotion targets]")
    for i,group in enumerate(cp["indexed_work_projection"]["R247_shared_target_groups"]):
        target=node("r247:"+group["target"],group["target"])
        for name in group["work_folders"][:3]:
            lines.append("  "+node("folder:"+name,name[:55])+" -.- "+target)
        if len(group["work_folders"])>3:
            extra=node("remaining:"+str(i),str(len(group["work_folders"])-3)+" additional source offers")
            lines.append("  "+extra+" -.- "+target)
    lines.append("end")
    lines.append("%% Source-only view: none of the depicted workers/targets is an authenticated active lease.")
    return "\n".join(lines)+"\n"

def inspect_summary(cp):
    idx=cp["indexed_work_projection"]
    missing=idx["missing_or_unqualified"]
    kinds=collections.Counter(x["r247_decision"] for x in idx["R247_pair_classifications"])
    return {"status":cp["status"],"schema":cp["schema"],
       "semantic_sha256":cp["semantic_sha256"],
       "R015_original_nodes":len(cp["R015_typed_projection"]["node_views"]),
       "R015_ordered_dependency_evidence":len(cp["R015_typed_projection"]["ordered_dependency_evidence"]),
       "R015_frontier_sets":len(cp["R015_typed_projection"]["frontier_capability_requirements"]),
       "R015_source_result_evidence":len(cp["R015_typed_projection"]["source_result_causal_receipts"]),
       "R176_indexed_unadmitted":cp["R176_R177_indexed_unadmitted"],
       "R176_source_missing_work_level":missing.get("unknown_work_level",0),
       "exact_work_identity_links":cp["exact_R015_to_R176_work_identity_link_count"],
       "R247_target_overlap_groups":len(idx["R247_shared_target_groups"]),
       "R247_collision_pair_decisions":dict(sorted(kinds.items())),
       "native_root_accepted":False}

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("inspect","seal","verify"))
    args=parser.parse_args()
    cp=build()
    summary=inspect_summary(cp)
    graphpath=HERE/GRAPH_NAME
    mermaidpath=HERE/MERMAID_NAME
    diagram=mermaid(cp).encode("utf-8")
    if args.action=="seal":
        require(not graphpath.exists() and not mermaidpath.exists(),
                "NO_OVERWRITE_EXISTING_SOURCE_SEAL")
        payload=json.dumps(cp,sort_keys=True,indent=2,ensure_ascii=True,
                          allow_nan=False).encode("utf-8")+b"\n"
        for p,content in ((graphpath,payload),(mermaidpath,diagram)):
            with p.open("xb") as f:
                f.write(content);f.flush();os.fsync(f.fileno())
            require(sha(p.read_bytes())==sha(content),"NEW_SEAL_DISK_READBACK_DRIFT")
        summary["readmodel_sha256"]=sha(payload)
        summary["mermaid_sha256"]=sha(diagram)
    elif args.action=="verify":
        sealed=loads(graphpath.read_bytes())
        require(sealed.get("semantic_sha256")==cp["semantic_sha256"],
                "CURRENT_SOURCE_SEMANTIC_DRIFT")
        require(sealed.get("source_pins")==cp["source_pins"],
                "CURRENT_SOURCE_PIN_DRIFT")
        require(sha(mermaid(cp).encode("utf-8"))==sha(mermaidpath.read_bytes()),
                "MERMAID_SOURCE_DRIFT")
        summary["readmodel_sha256"]=sha(graphpath.read_bytes())
        summary["mermaid_sha256"]=sha(mermaidpath.read_bytes())
    print(json.dumps(summary,sort_keys=True,separators=(",",":")))
    return 0 if cp["status"].startswith("PASS") else 3

if __name__=="__main__":
    try:sys.exit(main())
    except (OSError,ValueError,TypeError,KeyError,Hold) as exc:
        print(json.dumps({"status":"REFUSED","reason":str(exc)[:240],
             "authority_effect":"NONE","root_native_accepted":False}))
        sys.exit(4)
