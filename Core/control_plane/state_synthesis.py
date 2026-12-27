from collections import defaultdict, deque

SCHEMA="PB_CANONICAL_STATE_SYNTHESIS_V1"

class StateSynthesisError(Exception): pass

def dependency_order(graph):
    nodes=set(graph)
    for deps in graph.values(): nodes.update(deps)
    indegree={n:0 for n in nodes}; outgoing=defaultdict(set)
    for node,deps in graph.items():
        for dep in set(deps):
            outgoing[dep].add(node); indegree[node]+=1
    q=deque(sorted(n for n,d in indegree.items() if d==0)); out=[]
    while q:
        n=q.popleft(); out.append(n)
        for child in sorted(outgoing[n]):
            indegree[child]-=1
            if indegree[child]==0: q.append(child)
    if len(out)!=len(nodes): raise StateSynthesisError("dependency_cycle")
    return out

def affected_projections(graph, changed):
    affected=set(changed); progressed=True
    while progressed:
        progressed=False
        for node,deps in graph.items():
            if node not in affected and set(deps)&affected:
                affected.add(node); progressed=True
    return [n for n in dependency_order(graph) if n in affected and n not in set(changed)]

def convergence_health(*,canonical_generation,projections,required):
    states={}; stale=[]
    for name in required:
        p=projections.get(name)
        if not p: states[name]="FAILED"; stale.append(name); continue
        g=p.get("generation"); status=p.get("status"); currentness=p.get("currentness")
        if status in {"FAIL","FAILED","FAIL_CLOSED","ERROR"}: states[name]="FAILED"; stale.append(name)
        elif currentness in {"STALE","UNKNOWN","AMBIGUOUS"}: states[name]=currentness; stale.append(name)
        elif g==canonical_generation: states[name]="CURRENT"
        elif p.get("rebuilding"): states[name]="REBUILDING"; stale.append(name)
        else: states[name]="STALE"; stale.append(name)
    if not stale: overall="HEALTHY"
    elif any(states[n]=="FAILED" for n in stale): overall="FAIL_CLOSED"
    elif any(states[n]=="REBUILDING" for n in stale): overall="CONVERGING"
    else: overall="DEGRADED"
    return {"overall_state":overall,"canonical_generation":canonical_generation,"projection_states":states,"noncurrent":stale}

DEFAULT_DEPENDENCIES={
 "coherence":["portfolio","authority","claims","leases","workers"],
 "work_materialization":["coherence"],
 "ready_work":["work_materialization"],
 "scheduler":["ready_work"],"hive":["ready_work"],"foreman":["ready_work","workers"],
 "portal":["ready_work","scheduler","hive","foreman","workers"],
}

def synthesize(*,generation,canonical_inputs,projections,required=None,dependencies=None):
    dependencies=dependencies or DEFAULT_DEPENDENCIES
    required=required or ["ready_work","scheduler","hive","foreman","portal"]
    return {"schema":SCHEMA,"generation":generation,"dependency_order":dependency_order(dependencies),
      "canonical_inputs":canonical_inputs,"convergence":convergence_health(canonical_generation=generation,projections=projections,required=required)}
