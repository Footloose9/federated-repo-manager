"""
Fabrica Ultima Capability Classifier — content-based faculty assignment.

Classifies capabilities according to core Fabrica Ultima terminology by analyzing
their distilled content: doc_type, symbols, sections, claims, imports, etc.
"""
from __future__ import annotations
import re
from typing import Any
from dataclasses import dataclass

# Core faculty terminology and their classification signatures
FACULTY_SIGNATURES = {
    # pneuma: continuity, vitality, system health, monitoring, heartbeat
    'pneuma': {
        'keywords': ['heartbeat', 'health', 'monitor', 'vital', 'pulse', 'alive', 'breath',
                     'continuity', 'watchdog', 'liveness', 'daemon', 'service', 'uptime',
                     'resilience', 'recovery', 'restart', 'supervision'],
        'imports': ['psutil', 'systemd', 'supervisor', 'watchdog'],
        'patterns': [r'health.?check', r'liveness.?probe', r'heartbeat', r'watchdog'],
        'sections': ['health', 'monitoring', 'supervision', 'recovery'],
    },
    
    # ariadne: navigation, pathfinding, graph traversal, threading
    'ariadne': {
        'keywords': ['path', 'route', 'navigate', 'graph', 'traverse', 'thread', 'maze',
                     'waypoint', 'breadcrumb', 'topology', 'network', 'connection',
                     'spanning', 'shortest', 'dijkstra', 'astar', 'bfs', 'dfs'],
        'imports': ['networkx', 'igraph', 'graph'],
        'patterns': [r'path.?find', r'graph.?travers', r'shortest.?path', r'route.?plan'],
        'sections': ['navigation', 'routing', 'graph', 'topology', 'pathfinding'],
    },
    
    # anima: cognition, AI/ML, learning, inference, reasoning, psyche
    'anima': {
        'keywords': ['model', 'inference', 'learning', 'train', 'predict', 'neural',
                     'embedding', 'vector', 'attention', 'transformer', 'llm', 'agent',
                     'cognitive', 'reason', 'belief', 'memory', 'recall', 'context',
                     'prompt', 'completion', 'token', 'latent', 'representation'],
        'imports': ['torch', 'tensorflow', 'transformers', 'openai', 'anthropic',
                    'langchain', 'llama', 'onnx', 'sklearn'],
        'patterns': [r'model.?infer', r'train.?loop', r'attention', r'embedding',
                     r'prompt.?engineer', r'agent.?loop'],
        'sections': ['model', 'inference', 'training', 'agents', 'cognitive', 'memory'],
    },
    
    # cyclops: vision, perception, observation, imaging, optical
    'cyclops': {
        'keywords': ['vision', 'image', 'visual', 'camera', 'frame', 'pixel', 'opencv',
                     'detect', 'recognize', 'segment', 'classify', 'track', 'optical',
                     'perception', 'sight', 'view', 'render', 'display', 'screen'],
        'imports': ['cv2', 'PIL', 'opencv', 'imageio', 'matplotlib', 'pygame'],
        'patterns': [r'image.?process', r'object.?detect', r'computer.?vision',
                     r'visual.?inspect', r'frame.?analy'],
        'sections': ['vision', 'perception', 'imaging', 'detection', 'recognition'],
    },
    
    # gadfly: provocation, testing, counterexamples, fuzzing, chaos
    'gadfly': {
        'keywords': ['test', 'fuzz', 'chaos', 'adversarial', 'counterexample', 'break',
                     'crash', 'fault', 'inject', 'mutate', 'property', 'invariant',
                     'assert', 'verify', 'validate', 'stress', 'load', 'benchmark',
                     'regression', 'mock', 'stub', 'spy'],
        'imports': ['pytest', 'hypothesis', 'fuzz', 'chaos', 'mock', 'unittest'],
        'patterns': [r'test.?', r'fuzz', r'chaos.?engineer', r'property.?test',
                     r'counter.?example', r'invariant.?check'],
        'sections': ['testing', 'fuzzing', 'chaos', 'validation', 'verification'],
    },
    
    # librarian: knowledge organization, indexing, cataloging, documentation
    'librarian': {
        'keywords': ['index', 'catalog', 'archive', 'document', 'knowledge', 'search',
                     'retrieve', 'query', 'taxonomy', 'ontology', 'classify', 'tag',
                     'metadata', 'bibliography', 'reference', 'citation', 'library',
                     'collection', 'curate', 'organize'],
        'imports': ['elasticsearch', 'whoosh', 'sqlite', 'tantivy', 'meilisearch'],
        'patterns': [r'index.?', r'search.?', r'catalog', r'document.?store',
                     r'knowledge.?base', r'retriev'],
        'sections': ['documentation', 'indexing', 'search', 'catalog', 'archive'],
    },
    
    # coordination: orchestration, workflow, scheduling, choreography
    'coordination': {
        'keywords': ['orchestrat', 'workflow', 'pipeline', 'choreograph', 'coordinate',
                     'schedule', 'dispatch', 'queue', 'batch', 'parallel', 'sequence',
                     'dependency', 'dag', 'task', 'job', 'stage', 'phase', 'step'],
        'imports': ['airflow', 'prefect', 'dagster', 'temporal', 'celery', 'rq'],
        'patterns': [r'workflow', r'orchestrat', r'task.?queue', r'dag', r'pipeline'],
        'sections': ['workflow', 'orchestration', 'scheduling', 'coordination', 'pipeline'],
    },
    
    # executor: execution, runtime, running code, processes, tasks
    'executor': {
        'keywords': ['execute', 'run', 'spawn', 'process', 'thread', 'worker', 'pool',
                     'subprocess', 'command', 'shell', 'script', 'runtime', 'invoke',
                     'dispatch', 'launch', 'daemon', 'service', 'container'],
        'imports': ['subprocess', 'multiprocessing', 'threading', 'concurrent', 'asyncio'],
        'patterns': [r'execute', r'spawn.?process', r'run.?command', r'worker.?pool'],
        'sections': ['execution', 'runtime', 'process', 'worker', 'subprocess'],
    },
    
    # governor: policy, rules, governance, compliance, authority
    'governor': {
        'keywords': ['policy', 'rule', 'govern', 'compliance', 'authority', 'permit',
                     'license', 'audit', 'enforce', 'regulat', 'standard', 'mandate',
                     'directive', 'constitution', 'charter', 'jurisdiction'],
        'imports': ['opa', 'rego', 'policy'],
        'patterns': [r'policy.?enforce', r'compliance.?check', r'rule.?engine',
                     r'governance', r'autorizat'],
        'sections': ['governance', 'policy', 'compliance', 'rules', 'audit'],
    },
    
    # mediator: communication, bridging, translation, messaging, broker
    'mediator': {
        'keywords': ['mediate', 'bridge', 'translate', 'broker', 'proxy', 'gateway',
                     'adapter', 'facade', 'interface', 'protocol', 'serialize',
                     'deserialize', 'marshal', 'unmarshal', 'transform', 'convert',
                     'message', 'event', 'bus', 'pubsub', 'queue'],
        'imports': ['grpc', 'protobuf', 'kafka', 'rabbitmq', 'nats', 'redis', 'zmq'],
        'patterns': [r'bridge', r'mediat', r'protocol.?translat', r'message.?bus',
                     r'event.?bridge', r'serialize'],
        'sections': ['mediation', 'bridging', 'messaging', 'protocol', 'integration'],
    },
    
    # ppd: purpose-plan-do, intent, goal, objective, planning
    'ppd': {
        'keywords': ['purpose', 'plan', 'intent', 'goal', 'objective', 'strategy',
                     'roadmap', 'milestone', 'deliverable', 'outcome', 'target',
                     'mission', 'vision', 'scope', 'requirement', 'specification'],
        'imports': [],
        'patterns': [r'purpose', r'plan.?', r'goal.?', r'objective', r'roadmap',
                     r'requirement', r'specification'],
        'sections': ['planning', 'purpose', 'goals', 'objectives', 'requirements'],
    },
    
    # registry: registration, discovery, service, naming, directory
    'registry': {
        'keywords': ['register', 'discover', 'service', 'endpoint', 'directory',
                     'naming', 'lookup', 'resolve', 'catalog', 'instance', 'node',
                     'cluster', 'consul', 'etcd', 'zookeeper', 'dns', 'srv'],
        'imports': ['consul', 'etcd', 'zookeeper', 'dns'],
        'patterns': [r'service.?discover', r'register.?service', r'health.?endpoint',
                     r'service.?mesh', r'load.?balance'],
        'sections': ['registry', 'discovery', 'service', 'naming', 'directory'],
    },
    
    # scheduler: timing, cron, calendar, temporal, recurring
    'scheduler': {
        'keywords': ['schedule', 'cron', 'timer', 'calendar', 'recur', 'periodic',
                     'interval', 'deadline', 'timeout', 'delay', 'sleep', 'wait',
                     'crontab', 'quartz', 'apscheduler', 'timezone', 'utc'],
        'imports': ['apscheduler', 'cron', 'schedule', 'quartz'],
        'patterns': [r'cron', r'schedul', r'timer', r'periodic', r'deadline'],
        'sections': ['scheduling', 'timing', 'calendar', 'cron', 'temporal'],
    },
    
    # treasury: resources, budget, cost, accounting, finance, allocation
    'treasury': {
        'keywords': ['budget', 'cost', 'price', 'resource', 'allocate', 'quota',
                     'limit', 'accounting', 'billing', 'meter', 'usage', 'consume',
                     'spend', 'expense', 'revenue', 'profit', 'capital', 'fund',
                     'investment', 'roi', 'economy'],
        'imports': ['billing', 'stripe', 'aws', 'gcp', 'azure'],
        'patterns': [r'budget', r'cost.?optim', r'resource.?allocat', r'quota',
                     r'meter.?usage', r'billing'],
        'sections': ['budget', 'cost', 'resources', 'billing', 'accounting'],
    },
    
    # mathematics: math, logic, proof, theorem, algebra, calculus, statistics
    'mathematics': {
        'keywords': ['math', 'proof', 'theorem', 'lemma', 'axiom', 'algebra', 'calculus',
                     'statistics', 'probability', 'optimization', 'linear', 'matrix',
                     'vector', 'tensor', 'geometry', 'topology', 'category', 'type',
                     'logic', 'proposition', 'predicate', 'quantifier', 'induction'],
        'imports': ['numpy', 'scipy', 'sympy', 'z3', 'coq', 'lean', 'agda'],
        'patterns': [r'proof', r'theorem', r'lemma', r'optimiz', r'matrix',
                     r'linear.?algebra', r'category.?theor', r'type.?theor'],
        'sections': ['mathematics', 'proofs', 'logic', 'optimization', 'algebra'],
    },
    
    # scm: source control, git, version control, repository, diff, merge
    'scm': {
        'keywords': ['git', 'commit', 'branch', 'merge', 'diff', 'rebase', 'cherry',
                     'push', 'pull', 'clone', 'fork', 'remote', 'origin', 'upstream',
                     'repository', 'repo', 'version', 'tag', 'release', 'changelog',
                     'blame', 'history', 'log', 'ref', 'refspec'],
        'imports': ['git', 'dulwich', 'pygit2', 'gitpython'],
        'patterns': [r'git.?', r'commit', r'branch', r'merge.?conflict', r'rebase',
                     r'version.?control', r'changelog'],
        'sections': ['git', 'version control', 'repository', 'branching', 'merging'],
    },
    
    # slm: semantic language model, NLP, linguistics, semantics
    'slm': {
        'keywords': ['semantic', 'language', 'nlp', 'linguistic', 'parse', 'tokenize',
                     'grammar', 'syntax', 'morphology', 'phonology', 'discourse',
                     'pragmatics', 'meaning', 'interpret', 'understand', 'comprehend',
                     'translate', 'summarize', 'entail', 'coref'],
        'imports': ['spacy', 'nltk', 'stanza', 'transformers', 'sentencepiece'],
        'patterns': [r'semantic', r'language.?model', r'nlp', r'parse.?tree',
                     r'dependency.?parse', r'coref.?resol'],
        'sections': ['semantics', 'nlp', 'linguistics', 'parsing', 'understanding'],
    },
    
    # blender: blending, composition, mixing, fusion, synthesis, combining
    'blender': {
        'keywords': ['blend', 'compose', 'mix', 'fuse', 'synthesize', 'combine',
                     'merge', 'integrate', 'aggregate', 'ensemble', 'hybrid',
                     'cross', 'interpolate', 'morph', 'transform', 'adapt'],
        'imports': [],
        'patterns': [r'blend', r'compose', r'synthes', r'ensemble', r'hybrid',
                     r'cross.?transfer', r'interpolate'],
        'sections': ['blending', 'composition', 'synthesis', 'fusion', 'ensemble'],
    },
    
    # hermes: messaging, communication, delivery, protocol, herald
    'hermes': {
        'keywords': ['message', 'deliver', 'herald', 'courier', 'dispatch', 'send',
                     'receive', 'transport', 'channel', 'connection', 'socket',
                     'stream', 'packet', 'frame', 'protocol', 'handshake', 'ack',
                     'retry', 'timeout', 'reliable', 'ordered', 'broadcast'],
        'imports': ['socket', 'asyncio', 'websockets', 'http', 'grpc'],
        'patterns': [r'message.?deliver', r'transport', r'channel', r'protocol',
                     r'handshake', r'broadcast', r'reliable.?messag'],
        'sections': ['messaging', 'delivery', 'transport', 'protocol', 'communication'],
    },
    
    # god_mode: elevated, admin, root, privilege, superuser, override
    'god_mode': {
        'keywords': ['admin', 'root', 'superuser', 'privilege', 'sudo', 'elevated',
                     'override', 'bypass', 'unrestricted', 'full.?access', 'master',
                     'control', 'authority', 'supreme', 'omnipotent'],
        'imports': [],
        'patterns': [r'admin', r'root.?access', r'superuser', r'privilege.?escala',
                     r'override', r'god.?mode'],
        'sections': ['administration', 'privileges', 'override', 'god mode'],
    },
    
    # bestiary: monsters, creatures, entities, catalog of anomalies
    'bestiary': {
        'keywords': ['monster', 'creature', 'entity', 'beast', 'anomaly', 'aberration',
                     'mutant', 'horror', 'threat', 'adversary', 'enemy', 'foe',
                     'catalog', 'taxonomy', 'classification', 'specimen'],
        'imports': [],
        'patterns': [r'monster', r'creature', r'anomaly', r'bestiary', r'specimen',
                     r'threat.?model', r'adversar'],
        'sections': ['bestiary', 'monsters', 'creatures', 'anomalies', 'threats'],
    },
    
    # core: fundamental, base, essential, primitive, foundation
    'core': {
        'keywords': ['core', 'base', 'fundamental', 'essential', 'primitive', 'foundation',
                     'root', 'primary', 'basic', 'elemental', 'axiomatic', 'kernel'],
        'imports': [],
        'patterns': [r'^core', r'base.?class', r'fundamental', r'primitive'],
        'sections': ['core', 'foundation', 'base', 'primitives'],
    },
}

# Default faculty for unclassifiable content
DEFAULT_FACULTY = 'core'


def classify_capability(capability_name: str, rec: dict[str, Any]) -> str:
    """
    Classify a capability into a faculty based on its distilled content.
    
    Args:
        capability_name: The capability name (e.g., "assimilated.foo.abc123")
        rec: The distillation record with keys like doc_type, symbols, sections,
             claims, imports, json_keys, body, etc.
    
    Returns:
        Faculty name (one of the FACULTY_SIGNATURES keys)
    """
    # Extract features from the record
    doc_type = rec.get('doc_type', '')
    symbols = rec.get('symbols', [])
    sections = rec.get('sections', [])
    claims = rec.get('claims', [])
    imports = rec.get('imports', [])
    json_keys = rec.get('json_keys', [])
    body = rec.get('body', '')
    title = rec.get('title', '')
    
    # Build searchable text corpus
    text_parts = [title, body]
    text_parts.extend([s.get('title', '') for s in sections if isinstance(s, dict)])
    text_parts.extend([c.get('text', '') for c in claims if isinstance(c, dict)])
    text_parts.extend([s.get('name', '') for s in symbols if isinstance(s, dict)])
    text_parts.extend(json_keys)
    text_parts.extend(imports)
    
    corpus = ' '.join(text_parts).lower()
    
    # Score each faculty
    scores = {}
    for faculty, sig in FACULTY_SIGNATURES.items():
        score = 0
        
        # Keyword matches in corpus
        for kw in sig['keywords']:
            if kw.lower() in corpus:
                score += 2
        
        # Import matches
        for imp in imports:
            for sig_imp in sig['imports']:
                if sig_imp.lower() in imp.lower():
                    score += 3
        
        # Pattern matches (regex)
        for pattern in sig['patterns']:
            if re.search(pattern, corpus, re.IGNORECASE):
                score += 3
        
        # Section title matches
        for sec in sections:
            sec_title = sec.get('title', '').lower() if isinstance(sec, dict) else str(sec).lower()
            for sec_kw in sig['sections']:
                if sec_kw.lower() in sec_title:
                    score += 2
        
        # Doc type bonus
        if doc_type == 'python' and faculty in ['executor', 'scm', 'mathematics', 'anima']:
            score += 1
        elif doc_type == 'markdown' and faculty in ['librarian', 'ppd', 'bestiary']:
            score += 1
        elif doc_type in ('json', 'jsonl') and faculty in ['registry', 'mediator', 'treasury']:
            score += 1
        
        if score > 0:
            scores[faculty] = score
    
    if not scores:
        return DEFAULT_FACULTY
    
    # Return highest scoring faculty
    return max(scores, key=scores.get)


def reclassify_assimilation_capabilities(engine) -> dict[str, int]:
    """
    Re-classify all Assimilation-faculty capabilities into proper faculties.
    
    Args:
        engine: The AutonomousReconciliationEngine instance
        
    Returns:
        Dict mapping faculty -> count of reclassified capabilities
    """
    from Core.events import Capability
    
    idx = engine.transfer_engine.capability_index
    store = getattr(engine, '_assimilation_store', {})
    
    # Find all Assimilation capabilities
    assimil_caps = {
        name: cap for name, cap in idx.items()
        if getattr(cap, 'faculty', None) == 'Assimilation'
    }
    
    print(f"[CLASSIFIER] Found {len(assimil_caps)} Assimilation capabilities to reclassify")
    
    reclassified = {}
    faculty_counts = {}
    
    for name, cap in assimil_caps.items():
        # Get the distillation record
        rec = store.get(name)
        if not rec:
            continue
        
        # Classify based on content
        new_faculty = classify_capability(name, rec)
        
        if new_faculty != 'Assimilation':
            # Create new capability with correct faculty (same name overwrites in index)
            new_cap = Capability(
                name=cap.name,
                faculty=new_faculty,
                input_contract=cap.input_contract,
                output_contract=cap.output_contract,
                description=cap.description,
                version=cap.version,
                requires=cap.requires,
                provides=cap.provides,
            )
            
            # Register new capability (overwrites old in capability_index)
            engine.transfer_engine.register_capability(new_cap)
            
            reclassified[name] = new_faculty
            faculty_counts[new_faculty] = faculty_counts.get(new_faculty, 0) + 1
    
    print(f"[CLASSIFIER] Reclassified {len(reclassified)} capabilities")
    for fac, cnt in sorted(faculty_counts.items(), key=lambda x: -x[1]):
        print(f"[CLASSIFIER]   {fac}: {cnt}")
    
    return faculty_counts


if __name__ == '__main__':
    # Quick test
    test_rec = {
        'doc_type': 'python',
        'title': 'test_gadfly_counterexamples',
        'body': 'def test_counterexample(): ... pytest ... hypothesis ... fuzz ...',
        'symbols': [{'name': 'test_counterexample', 'kind': 'function'}],
        'imports': ['pytest', 'hypothesis'],
        'sections': [],
        'claims': [],
        'json_keys': [],
    }
    print(classify_capability('test.cap', test_rec))  # Should be 'gadfly'
    
    test_rec2 = {
        'doc_type': 'markdown',
        'title': 'navigation_guide',
        'body': '# Navigation\nPathfinding with Dijkstra and A* algorithms...',
        'symbols': [],
        'imports': [],
        'sections': [{'title': 'Pathfinding'}, {'title': 'Graph Traversal'}],
        'claims': [{'text': 'A* finds shortest paths'}],
        'json_keys': [],
    }
    print(classify_capability('nav.cap', test_rec2))  # Should be 'ariadne'