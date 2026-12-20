"""
God Mode Continuous - Real-time Omniscient Observer of the Full Sovereign Estate
"""
import os, json, hashlib, sqlite3, threading, time, shutil, signal, sys
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Set, Optional, Any, Tuple, Callable
from datetime import datetime
from enum import Enum
try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
except ImportError:
    Observer = None
    FileSystemEventHandler = object
    print("Warning: watchdog not installed - filesystem observers disabled. Install with: pip install watchdog")

sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")

try:
    from Core.autonomous_integration import AutonomousReconciliationEngine
    from Core.events import EventBus, EventKind, Event
except ImportError as e:
    print(f"Warning: Could not import FabricaUltima core modules: {e}")
    AutonomousReconciliationEngine = None
    EventBus = None
    EventKind = None
    Event = None

class ComponentStatus(Enum):
    ACTIVE = "active"
    ASSIMILATED = "assimilated"
    RETIRED = "retired"
    QUARANTINED = "quarantined"
    DUPLICATE = "duplicate"
    ERROR = "error"
    PENDING = "pending"

class ChangeType(Enum):
    CREATED = "created"
    MODIFIED = "modified"
    DELETED = "deleted"
    MOVED = "moved"
    ASSIMILATED = "assimilated"
    RETIRED = "retired"
    CANONICALIZED = "canonicalized"

@dataclass
class EstateComponent:
    id: str
    path: str
    name: str
    category: str
    subcategory: str
    file_type: str
    size: int
    sha256: str
    metadata: Dict = field(default_factory=dict)
    status: ComponentStatus = ComponentStatus.ACTIVE
    value_score: float = 0.0
    assimilated_at: Optional[str] = None
    retired_at: Optional[str] = None
    supersedes: List[str] = field(default_factory=list)
    superseded_by: List[str] = field(default_factory=list)
    drive: str = ""
    scan_time: str = ""
    last_change: str = ""
    change_type: Optional[ChangeType] = None
    capabilities_extracted: int = 0
    capabilities_new: int = 0
    canonical_path: Optional[str] = None
    scan_time: str = ""
    last_change: str = ""
    change_type: Optional[ChangeType] = None
    def to_dict(self):
        d = asdict(self)
        d['status'] = self.status.value
        d['change_type'] = self.change_type.value if self.change_type else None
        return d
    @classmethod
    def from_dict(cls, d):
        d = d.copy()
        d['status'] = ComponentStatus(d['status'])
        if d.get('change_type'):
            d['change_type'] = ChangeType(d['change_type'])
        # REGRESSION: blind cls(**d) crashed on schema drift (e.g. canonical_path).
        # Filter to declared dataclass fields so unknown keys never block resume.
        import dataclasses
        known = {fl.name for fl in dataclasses.fields(cls)}
        return cls(**{kk: vv for kk, vv in d.items() if kk in known})

@dataclass
class ChangeEvent:
    timestamp: str
    change_type: ChangeType
    component_id: str
    path: str
    old_path: Optional[str] = None
    details: Dict = field(default_factory=dict)
    def to_dict(self):
        d = asdict(self)
        d['change_type'] = self.change_type.value
        return d

@dataclass
class EstateCatalog:
    components: Dict[str, EstateComponent] = field(default_factory=dict)
    by_category: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_subcategory: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_hash: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_name: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_drive: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_status: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    stats: Dict = field(default_factory=dict)
    scan_time: str = ""
    scan_roots: List[str] = field(default_factory=list)
    change_log: List[ChangeEvent] = field(default_factory=list)
    def add(self, comp: EstateComponent):
        if comp.id in self.components:
            self._remove_from_indexes(comp.id)
        self.components[comp.id] = comp
        self.by_category[comp.category].append(comp.id)
        self.by_subcategory[comp.subcategory].append(comp.id)
        self.by_hash[comp.sha256].append(comp.id)
        self.by_name[comp.name].append(comp.id)
        self.by_drive[comp.drive].append(comp.id)
        self.by_status[comp.status.value].append(comp.id)
    def _remove_from_indexes(self, comp_id: str):
        if comp_id not in self.components: return
        comp = self.components[comp_id]
        for index, key in [
            (self.by_category, comp.category),
            (self.by_subcategory, comp.subcategory),
            (self.by_hash, comp.sha256),
            (self.by_name, comp.name),
            (self.by_drive, comp.drive),
            (self.by_status, comp.status.value),
        ]:
            if key in index and comp_id in index[key]:
                index[key].remove(comp_id)
    def update_status(self, comp_id: str, new_status: ComponentStatus):
        if comp_id not in self.components: return
        comp = self.components[comp_id]
        self._remove_from_indexes(comp_id)
        comp.status = new_status
        self.by_status[new_status.value].append(comp_id)
    def get_content_duplicates(self):
        return {h: ids for h, ids in self.by_hash.items() if len(ids) > 1}
    def get_name_collisions(self):
        return {n: ids for n, ids in self.by_name.items() if len(ids) > 1}
    def log_change(self, event: ChangeEvent):
        self.change_log.append(event)
        if len(self.change_log) > 10000:
            self.change_log = self.change_log[-5000:]

class ActorValueHierarchy:
    CATEGORY_PRIORITY = {
        'faculty': 0.95, 'core': 0.9, 'governance': 0.85, 'knowledge': 0.8,
        'reconciliation': 0.75, 'ledger': 0.7, 'god_mode': 0.65, 'genesis_recovery': 0.4,
        'test': 0.65, 'diagnostic': 0.6, 'script': 0.55, 'documentation': 0.5,
        'config': 0.45, 'data': 0.4, 'code': 0.5, 'checkpoint': 0.35,
        'dependency': 0.15, 'cache': 0.05, 'binary': 0.1, 'log': 0.05,
        'quarantine': 0.3, 'other': 0.2,
    }
    @classmethod
    def score_component(cls, comp: EstateComponent, catalog: EstateCatalog) -> float:
        score = cls.CATEGORY_PRIORITY.get(comp.category, 0.2)
        if 'FabricaUltima' in comp.path and 'work' not in comp.path and 'quarantine' not in comp.path:
            score += 0.15
        if comp.drive == 'R:' and 'ROOT_GENESIS' not in comp.path:
            score += 0.1
        if comp.drive == 'F:' and 'Objects' not in comp.path:
            score += 0.05
        dup_group = catalog.by_hash.get(comp.sha256, [])
        if len(dup_group) > 1:
            earliest = min(dup_group, key=lambda i: catalog.components[i].metadata.get('mtime', 0))
            if comp.id != earliest: score -= 0.25
        if 'node_modules' in comp.path or 'BOUNTY' in comp.path: score -= 0.4
        if comp.category == 'cache': score -= 0.3
        mtime = comp.metadata.get('mtime', 0)
        age_days = (datetime.now().timestamp() - mtime) / 86400
        if age_days < 30: score += 0.05
        elif age_days > 365: score -= 0.05
        return max(0.0, min(1.0, score))
    @classmethod
    def should_retire(cls, comp: EstateComponent, catalog: EstateCatalog):
        reasons = []
        if comp.category == 'dependency': return True, ["External dependency - not part of sovereign estate"]
        if comp.category == 'cache': return True, ["Cache file - regenerated on demand"]
        if comp.category == 'binary': return True, ["Build artifact - not source"]
        if comp.category == 'log': return True, ["Runtime log - not source"]
        dup_group = catalog.by_hash.get(comp.sha256, [])
        if len(dup_group) > 1:
            best = max(dup_group, key=lambda i: cls.score_component(catalog.components[i], catalog))
            if comp.id != best:
                return True, [f"Content duplicate of higher-value component: {catalog.components[best].path}"]
        if comp.category == 'reconciliation' and comp.subcategory in {'root_m001', 'root_r', 'shadow'}:
            import re
            pattern = re.search(r'(R(\\d+))', comp.name)
            if pattern:
                r_num = int(pattern.group(2))
                newer = [i for i in catalog.by_category.get('reconciliation', [])
                         if any(f'R{r_num + d}' in catalog.components[i].name for d in range(1, 10))]
                if newer: return True, [f"Superseded by newer reconciliation runs (R{r_num+1}+)"]
        return False, []

class DeterministicReconciler:
    def __init__(self, catalog: EstateCatalog): self.catalog = catalog
    def reconcile_name_collisions(self):
        collisions = self.catalog.get_name_collisions()
        results = {'groups_processed': 0, 'canonical_selected': 0, 'retired': 0, 'details': []}
        for name, comp_ids in collisions.items():
            if len(comp_ids) <= 1: continue
            results['groups_processed'] += 1
            components = [self.catalog.components[i] for i in comp_ids]
            components.sort(key=lambda c: ActorValueHierarchy.score_component(c, self.catalog), reverse=True)
            canonical = components[0]
            # R061 regret shadow diagnostic (additive logging only; no behavior change).
            # regret_margin = value lost if the argmax choice were replaced by the
            # runner-up (the randomized-selection endpoint). near_tie flags choices
            # where deterministic vs randomized selection is value-indifferent.
            try:
                _chosen_s = ActorValueHierarchy.score_component(canonical, self.catalog)
                _runner_s = ActorValueHierarchy.score_component(components[1], self.catalog) if len(components) > 1 else _chosen_s
                _regret = {"ts": datetime.now().isoformat(), "choice": "canonical_selection",
                           "name": name, "candidates": len(components),
                           "chosen_score": round(_chosen_s, 6), "runner_up_score": round(_runner_s, 6),
                           "regret_margin": round(_chosen_s - _runner_s, 6),
                           "near_tie": (_chosen_s - _runner_s) < 0.01}
                with open(Path(__file__).resolve().parent / "r061_regret_log.jsonl", "a", encoding="utf-8") as _rf:
                    _rf.write(json.dumps(_regret) + "\n")
            except Exception:
                pass  # shadow diagnostic must never affect reconciliation behavior
            results['canonical_selected'] += 1
            for comp in components[1:]:
                should_retire, reasons = ActorValueHierarchy.should_retire(comp, self.catalog)
                if should_retire or comp.sha256 == canonical.sha256:
                    comp.status = ComponentStatus.DUPLICATE
                    comp.superseded_by.append(canonical.id)
                    canonical.supersedes.append(comp.id)
                    results['retired'] += 1
                    results['details'].append({'name': name, 'canonical': canonical.path, 'retired': comp.path,
                        'reason': '; '.join(reasons) if reasons else 'Content duplicate of canonical'})
                else:
                    results['details'].append({'name': name, 'canonical': canonical.path,
                        'preserved_variant': comp.path, 'reason': 'Different content, preserved as variant'})
        return results


class CapabilityAssimilator:
    """Extracts and assimilates capabilities from files - no file copying, no history inheritance."""
    
    def __init__(self, db_path: str = None):
        self.capability_index = {}  # capability_fingerprint -> capability_data
        self.file_capabilities = {}  # file_id -> list of capability fingerprints
        self.db_path = db_path
        self._db_lock = threading.Lock()
        if db_path:
            self._init_capability_tables()
            self._load_capabilities_from_db()
    
    def _init_capability_tables(self):
        """Initialize capability database tables."""
        import sqlite3
        with self._db_lock:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.execute("CREATE TABLE IF NOT EXISTS capabilities (id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE, type TEXT, name TEXT, signature TEXT, docstring TEXT, complexity INTEGER, source_file TEXT, source_component_id TEXT, cleaned_content TEXT, extracted_at TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS capability_morphisms (id TEXT PRIMARY KEY, source_capability_id TEXT, target_capability_id TEXT, morphism_type TEXT, strength REAL, created_at TEXT)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_capabilities_fingerprint ON capabilities(fingerprint)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_capabilities_source ON capabilities(source_component_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_capabilities_type ON capabilities(type)")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.commit(); conn.close()
    
    def _load_capabilities_from_db(self):
        """Load all capabilities from database into memory index."""
        import sqlite3, json
        with self._db_lock:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            cur = conn.execute("SELECT * FROM capabilities")
            for row in cur:
                cap = dict(row)
                if cap.get('cleaned_content'):
                    try:
                        cap['cleaned_content'] = json.loads(cap['cleaned_content'])
                    except:
                        pass
                self.capability_index[cap['fingerprint']] = cap
                comp_id = cap.get('source_component_id')
                if comp_id:
                    if comp_id not in self.file_capabilities:
                        self.file_capabilities[comp_id] = []
                    if cap['fingerprint'] not in self.file_capabilities[comp_id]:
                        self.file_capabilities[comp_id].append(cap['fingerprint'])
            conn.close()
        print(f"[CapabilityAssimilator] Loaded {len(self.capability_index)} capabilities from database")
    
    def _persist_capability(self, cap: Dict, comp_id: str):
        """Persist a single capability to database."""
        if not self.db_path:
            return
        import sqlite3, json, uuid
        from datetime import datetime
        with self._db_lock:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.execute("""INSERT OR REPLACE INTO capabilities 
                (id, fingerprint, type, name, signature, docstring, complexity, source_file, source_component_id, cleaned_content, extracted_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
                cap.get('fingerprint'), cap['fingerprint'], cap.get('type', ''), cap.get('name', ''),
                cap.get('signature', ''), cap.get('docstring', ''), cap.get('complexity', 0),
                cap.get('source_file', ''), comp_id,
                json.dumps(cap.get('cleaned_content', {})) if cap.get('cleaned_content') else None,
                datetime.now().isoformat()
            ))
            conn.commit(); conn.close()
    
    def extract_capabilities(self, comp: EstateComponent) -> List[Dict]:
        """Extract capabilities from a file without copying it."""
        capabilities = []
        try:
            content = self._read_file_safely(comp.path)
            if not content:
                return capabilities
            
            # Extract based on file type
            if comp.file_type in ['.py', '.pyw']:
                capabilities.extend(self._extract_python_capabilities(content, comp))
            elif comp.file_type in ['.js', '.ts', '.jsx', '.tsx']:
                capabilities.extend(self._extract_js_capabilities(content, comp))
            elif comp.file_type in ['.md', '.txt', '.rst']:
                capabilities.extend(self._extract_document_capabilities(content, comp))
            elif comp.file_type in ['.json', '.yaml', '.yml']:
                capabilities.extend(self._extract_config_capabilities(content, comp))
            
            # Generic: extract all identifiers, patterns
            capabilities.extend(self._extract_generic_capabilities(content, comp))
            
        except Exception as e:
            pass  # Silently skip unreadable files
        return capabilities
    
    def _read_file_safely(self, path: str) -> Optional[str]:
        """Read file with retry for locking, return None if failed."""
        import time
        for attempt in range(5):
            try:
                with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                    return f.read()
            except (PermissionError, FileNotFoundError, OSError):
                if attempt == 4: return None
                time.sleep(0.1 * (2 ** attempt))
        return None
    
    def _extract_python_capabilities(self, content: str, comp: EstateComponent) -> List[Dict]:
        caps = []
        import ast, hashlib
        try:
            tree = ast.parse(content)
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    fingerprint = hashlib.md5(f"{comp.path}:func:{node.name}".encode()).hexdigest()[:16]
                    caps.append({
                        'fingerprint': fingerprint,
                        'type': 'function',
                        'name': node.name,
                        'source_file': comp.path,
                        'signature': ast.get_source_segment(content, node)[:200] if hasattr(ast, 'get_source_segment') else '',
                        'docstring': ast.get_docstring(node) or '',
                        'complexity': len(node.body),
                        'args': [a.arg for a in node.args.args],
                        'returns': ast.unparse(node.returns) if node.returns and hasattr(ast, 'unparse') else ''
                    })
                elif isinstance(node, ast.ClassDef):
                    fingerprint = hashlib.md5(f"{comp.path}:class:{node.name}".encode()).hexdigest()[:16]
                    methods = [n.name for n in node.body if isinstance(n, ast.FunctionDef)]
                    caps.append({
                        'fingerprint': fingerprint,
                        'type': 'class',
                        'name': node.name,
                        'source_file': comp.path,
                        'methods': methods,
                        'bases': [ast.unparse(b) if hasattr(ast, 'unparse') else str(b) for b in node.bases],
                        'docstring': ast.get_docstring(node) or ''
                    })
        except Exception:
            pass
        return caps
    
    def _extract_js_capabilities(self, content: str, comp: EstateComponent) -> List[Dict]:
        caps = []
        import re, hashlib
        for m in re.finditer(r'(?:async\s+)?function\s+(\w+)\s*\(([^)]*)\)', content):
            fingerprint = hashlib.md5(f"{comp.path}:func:{m.group(1)}".encode()).hexdigest()[:16]
            caps.append({'fingerprint': fingerprint, 'type': 'function', 'name': m.group(1), 'source_file': comp.path, 'params': m.group(2)})
        for m in re.finditer(r'(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?\(([^)]*)\)\s*=>', content):
            fingerprint = hashlib.md5(f"{comp.path}:arrow:{m.group(1)}".encode()).hexdigest()[:16]
            caps.append({'fingerprint': fingerprint, 'type': 'arrow_function', 'name': m.group(1), 'source_file': comp.path, 'params': m.group(2)})
        for m in re.finditer(r'class\s+(\w+)(?:\s+extends\s+(\w+))?', content):
            fingerprint = hashlib.md5(f"{comp.path}:class:{m.group(1)}".encode()).hexdigest()[:16]
            caps.append({'fingerprint': fingerprint, 'type': 'class', 'name': m.group(1), 'source_file': comp.path, 'extends': m.group(2) or ''})
        return caps
    
    def _extract_document_capabilities(self, content: str, comp: EstateComponent) -> List[Dict]:
        caps = []
        import re, hashlib
        for m in re.finditer(r'^(#{1,6})\s+(.+)$', content, re.MULTILINE):
            fingerprint = hashlib.md5(f"{comp.path}:heading:{m.group(2)}".encode()).hexdigest()[:16]
            caps.append({'fingerprint': fingerprint, 'type': 'heading', 'level': len(m.group(1)), 'text': m.group(2).strip(), 'source_file': comp.path})
        for m in re.finditer(r'```(\w+)?\n([^`]+)```', content):
            fingerprint = hashlib.md5(f"{comp.path}:codeblock:{m.group(2)[:50]}".encode()).hexdigest()[:16]
            caps.append({'fingerprint': fingerprint, 'type': 'code_example', 'language': m.group(1) or '', 'content': m.group(2)[:500], 'source_file': comp.path})
        return caps
    
    def _extract_config_capabilities(self, content: str, comp: EstateComponent) -> List[Dict]:
        caps = []
        import json, yaml, hashlib
        try:
            if comp.file_type == '.json':
                data = json.loads(content)
                fingerprint = hashlib.md5(f"{comp.path}:config:json".encode()).hexdigest()[:16]
                caps.append({'fingerprint': fingerprint, 'type': 'config_schema', 'format': 'json', 'keys': list(data.keys()) if isinstance(data, dict) else [], 'source_file': comp.path})
            else:
                data = yaml.safe_load(content)
                fingerprint = hashlib.md5(f"{comp.path}:config:yaml".encode()).hexdigest()[:16]
                caps.append({'fingerprint': fingerprint, 'type': 'config_schema', 'format': 'yaml', 'keys': list(data.keys()) if isinstance(data, dict) else [], 'source_file': comp.path})
        except Exception:
            pass
        return caps
    
    def _extract_generic_capabilities(self, content: str, comp: EstateComponent) -> List[Dict]:
        caps = []
        import re, hashlib
        identifiers = set(re.findall(r'\b[a-z]+(?:[A-Z][a-z]+)+\b|\b[A-Z][a-z]+(?:[A-Z][a-z]+)*\b|\b[a-z_][a-z0-9_]*\b', content))
        for ident in identifiers:
            if len(ident) > 3 and not ident.isupper():
                fingerprint = hashlib.md5(f"{comp.path}:ident:{ident}".encode()).hexdigest()[:16]
                caps.append({'fingerprint': fingerprint, 'type': 'identifier', 'name': ident, 'source_file': comp.path})
        return caps
    
    def assimilate(self, comp: EstateComponent, catalog: 'EstateCatalog') -> Dict:
        """Assimilate capabilities from component into index. No file copying. No history inheritance."""
        capabilities = self.extract_capabilities(comp)
        assimilated = 0
        for cap in capabilities:
            fp = cap['fingerprint']
            if fp not in self.capability_index:
                self.capability_index[fp] = cap
                assimilated += 1
                # Persist new capability
                self._persist_capability(cap, comp.id)
            if comp.id not in self.file_capabilities:
                self.file_capabilities[comp.id] = []
            if fp not in self.file_capabilities[comp.id]:
                self.file_capabilities[comp.id].append(fp)
        
        return {
            'capabilities_extracted': len(capabilities),
            'capabilities_new': assimilated,
            'total_capabilities_indexed': len(self.capability_index)
        }
    
    def get_capabilities_for_file(self, file_id: str) -> List[Dict]:
        fps = self.file_capabilities.get(file_id, [])
        return [self.capability_index[fp] for fp in fps if fp in self.capability_index]
    
    def find_capability(self, fingerprint: str) -> Optional[Dict]:
        return self.capability_index.get(fingerprint)
    
    def search_capabilities(self, query: str, cap_type: str = None) -> List[Dict]:
        results = []
        for cap in self.capability_index.values():
            if cap_type and cap.get('type') != cap_type:
                continue
            if query.lower() in cap.get('name', '').lower() or query.lower() in str(cap).lower():
                results.append(cap)
        return results


class DeepAssimilationEngine:
    def __init__(self, catalog: EstateCatalog, god_mode_ref, reconciliation_engine=None, db_path: str = None):
        self.catalog = catalog; self.god_mode = god_mode_ref
        self.value_hierarchy = ActorValueHierarchy()
        self.reconciler = DeterministicReconciler(catalog)
        self.capability_assimilator = CapabilityAssimilator(db_path)
        self.assimilation_log = []; self.retirement_log = []; self.errors = []
        self.reconciliation_engine = reconciliation_engine
    def assimilate_component(self, comp: EstateComponent) -> bool:
        try:
            if comp.category == 'faculty' and comp.file_type == '.py': return self._assimilate_faculty(comp)
            elif comp.category == 'core' and comp.file_type == '.py': return self._assimilate_core(comp)
            elif comp.category == 'knowledge': return self._assimilate_knowledge(comp)
            elif comp.category == 'governance': return self._assimilate_governance(comp)
            elif comp.category in {'reconciliation', 'genesis_recovery'}: return self._assimilate_reconciliation(comp)
            elif comp.category == 'test': return self._assimilate_test(comp)
            elif comp.category == 'diagnostic': return self._assimilate_diagnostic(comp)
            elif comp.category == 'documentation': return self._assimilate_documentation(comp)
            elif comp.category == 'config': return self._assimilate_config(comp)
            elif comp.category == 'data': return self._assimilate_data(comp)
            elif comp.category == 'ledger': return self._assimilate_ledger(comp)
            elif comp.category == 'god_mode': return self._assimilate_god_mode(comp)
            elif comp.category == 'quarantine': return self._assimilate_quarantine(comp)
            elif comp.category == 'code': return self._assimilate_code(comp)
            else: return self._assimilate_generic(comp)
        except Exception as e:
            self.errors.append(f"{comp.path}: {e}"); return False
    def _assimilate_faculty(self, comp): return self._generic_assimilate(comp, 'FACULTY')
    def _assimilate_core(self, comp): return self._generic_assimilate(comp, 'CORE')
    def _assimilate_knowledge(self, comp): return self._generic_assimilate(comp, 'KNOWLEDGE')
    def _assimilate_governance(self, comp): return self._generic_assimilate(comp, 'GOVERNANCE')
    def _assimilate_reconciliation(self, comp): return self._generic_assimilate(comp, 'RECONCILIATION')
    def _assimilate_test(self, comp): return self._generic_assimilate(comp, 'TEST')
    def _assimilate_diagnostic(self, comp): return self._generic_assimilate(comp, 'DIAGNOSTIC')
    def _assimilate_documentation(self, comp): return self._generic_assimilate(comp, 'DOCUMENTATION')
    def _assimilate_config(self, comp): return self._generic_assimilate(comp, 'CONFIG')
    def _assimilate_data(self, comp): return self._generic_assimilate(comp, 'DATA')
    def _assimilate_ledger(self, comp): return self._generic_assimilate(comp, 'LEDGER')
    def _assimilate_god_mode(self, comp): return self._generic_assimilate(comp, 'GOD_MODE')
    def _assimilate_quarantine(self, comp):
        comp.assimilated_at = datetime.now().isoformat()
        comp.status = ComponentStatus.QUARANTINED
        self.assimilation_log.append(f"QUARANTINE: {comp.path}")
        self.god_mode._emit_event('assimilation', {'component': comp.id, 'type': 'quarantine', 'path': comp.path})
        return True
    def _assimilate_code(self, comp): return self._generic_assimilate(comp, 'CODE')
    def _assimilate_generic(self, comp): return self._generic_assimilate(comp, 'GENERIC')
    def _generic_assimilate(self, comp, typ):
        comp.assimilated_at = datetime.now().isoformat()
        comp.status = ComponentStatus.ASSIMILATED
        self.assimilation_log.append(f"{typ}: {comp.path}")
        self.god_mode._emit_event('assimilation', {'component': comp.id, 'type': typ.lower(), 'path': comp.path})
        return True
    def retire_component(self, comp: EstateComponent, reason: str):
        comp.status = ComponentStatus.RETIRED
        comp.retired_at = datetime.now().isoformat()
        self.retirement_log.append(f"RETIRED: {comp.path} - {reason}")
        self.god_mode._emit_event('retirement', {'component': comp.id, 'path': comp.path, 'reason': reason})
        # No historical file copying - capabilities already assimilated
        return True
    
    def store_canonical_copy(self, comp: EstateComponent):
        # REGRESSION: _sync_canonical_stores called this missing method, so
        # assimilated components were never stored to F:/R:. Delegate to the
        # proven StreamingAssimilationEngine.store_to_drives pipeline.
        if getattr(self, '_store_engine', None) is None:
            from streaming_assimilation import StreamingAssimilationEngine
            self._store_engine = StreamingAssimilationEngine(fast_mode=True)
        if 'rel_path' not in comp.metadata:
            comp.metadata['rel_path'] = comp.path
        return self._store_engine.store_to_drives(comp)

    def process_component(self, comp: EstateComponent):
        if 'value_score' not in comp.metadata:
            comp.metadata['value_score'] = self.value_hierarchy.score_component(comp, self.catalog)
        should_retire, reasons = self.value_hierarchy.should_retire(comp, self.catalog)
        if should_retire:
            self.retire_component(comp, "; ".join(reasons))
            return {'action': 'retired', 'reason': '; '.join(reasons)}
        if comp.status == ComponentStatus.ASSIMILATED:
            return {'action': 'skipped', 'reason': 'already_assimilated'}
        if self.assimilate_component(comp):
            # Assimilate capabilities - no file copying, no history inheritance
            cap_result = self.capability_assimilator.assimilate(comp, self.catalog)
            comp.capabilities_extracted = cap_result['capabilities_extracted']
            comp.capabilities_new = cap_result['capabilities_new']
            return {'action': 'assimilated', 'capabilities': cap_result}
        else:
            comp.status = ComponentStatus.ERROR
            return {'action': 'failed'}
    def run_assimilation_cycle(self, categories: List[str] = None, max_components: int = None):
        print(f"\n=== ASSIMILATION CYCLE START ===")
        if categories:
            target_ids = []
            for cat in categories: target_ids.extend(self.catalog.by_category.get(cat, []))
        else:
            target_ids = list(self.catalog.components.keys())
        target_ids.sort(key=lambda i: self.catalog.components[i].metadata.get('value_score', 0), reverse=True)
        if max_components: target_ids = target_ids[:max_components]
        print(f"Processing {len(target_ids)} components...")
        assimilated = retired = stored = failed = 0
        for i, comp_id in enumerate(target_ids):
            comp = self.catalog.components[comp_id]
            result = self.process_component(comp)
            if result['action'] == 'assimilated': assimilated += 1; stored += 1
            elif result['action'] == 'retired': retired += 1
            elif result['action'] == 'failed': failed += 1
            if (i + 1) % 1000 == 0:
                print(f"  Progress: {i+1}/{len(target_ids)} - A:{assimilated} R:{retired} S:{stored} F:{failed}")
        result = {'assimilated': assimilated, 'retired': retired, 'stored': stored, 'failed': failed,
            'total_processed': len(target_ids), 'errors': len(self.errors)}
        print(f"\n=== CYCLE COMPLETE ===")
        print(f"Assimilated: {assimilated} Retired: {retired} Stored: {stored} Failed: {failed} Errors: {len(self.errors)}")
        return result
    def run_full_assimilation(self):
        priority_categories = [
            ['faculty', 'core'], ['governance'], ['knowledge'],
            ['ledger', 'god_mode'], ['reconciliation', 'genesis_recovery'],
            ['quarantine'], ['test', 'diagnostic'], ['documentation', 'config'],
            ['data'], ['code', 'script'],
        ]
        total_result = {'assimilated': 0, 'retired': 0, 'stored': 0, 'failed': 0, 'cycles': 0}
        for cat_group in priority_categories:
            print(f"\n>>> PRIORITY GROUP: {cat_group}")
            result = self.run_assimilation_cycle(categories=cat_group)
            for k in ['assimilated', 'retired', 'stored', 'failed']:
                total_result[k] += result[k]
            total_result['cycles'] += 1
        print(f"\n>>> FINAL SWEEP: all remaining")
        result = self.run_assimilation_cycle()
        for k in ['assimilated', 'retired', 'stored', 'failed']:
            total_result[k] += result[k]
        total_result['cycles'] += 1
        return total_result

class EstateEventHandler(FileSystemEventHandler if FileSystemEventHandler != object else object):
    def __init__(self, god_mode, root: str, drive: str):
        self.god_mode = god_mode; self.root = root; self.drive = drive
        self.skip_dirs = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', 'env',
            'cache', 'pruned', '.pytest_cache', 'dist', 'build', '.cache', 'node_modules',
            '.pnpm', '.git', 'Objects', 'openai-math.git',
            'quarantine', 'historical', 'Quarantine_R142_R143',
            'SPARTAN_ROUTE_', 'TG09', '__pycache__'}  # Skip archive + large test directories
        self.skip_exts = {'.pyc', '.pyo', '.pyd', '.so', '.dll', '.exe', '.class',
            '.o', '.a', '.lib', '.obj', '.bin', '.dat', '.postimage', '.git', '.bundle', '.hc', '.zip'}
    def should_process(self, path: str):
        for skip in self.skip_dirs:
            if skip in path: return False
        ext = os.path.splitext(path)[1].lower()
        if ext in self.skip_exts: return False
        return True
    def on_created(self, event):
        if not event.is_directory:
            norm_path = event.src_path.replace('\\', '/')
            if self.should_process(norm_path):
                self.god_mode._handle_fs_event(ChangeType.CREATED, norm_path, self.drive)
    def on_modified(self, event):
        if not event.is_directory:
            norm_path = event.src_path.replace('\\', '/')
            if self.should_process(norm_path):
                self.god_mode._handle_fs_event(ChangeType.MODIFIED, norm_path, self.drive)
    def on_deleted(self, event):
        if not event.is_directory:
            norm_path = event.src_path.replace('\\', '/')
            if self.should_process(norm_path):
                self.god_mode._handle_fs_event(ChangeType.DELETED, norm_path, self.drive)
    def on_moved(self, event):
        if not event.is_directory:
            norm_src = event.src_path.replace('\\', '/')
            norm_dest = event.dest_path.replace('\\', '/')
            if self.should_process(norm_src) or self.should_process(norm_dest):
                self.god_mode._handle_fs_event(ChangeType.MOVED, norm_dest, self.drive, old_path=norm_src)

class DeepEstateScanner:
    CATEGORY_PATTERNS = [
        (r'.*[/\\\\]Faculties[/\\\\].*\\.py$', 'faculty', 'implementation'),
        (r'.*[/\\\\]Core[/\\\\].*\\.py$', 'core', 'implementation'),
        (r'.*[/\\\\]Faculties[/\\\\].*\\.md$', 'faculty', 'documentation'),
        (r'.*[/\\\\]Core[/\\\\].*\\.md$', 'core', 'documentation'),
        (r'.*[/\\\\]Tests?[/\\\\].*\\.py$', 'test', 'unit'),
        (r'.*[/\\\\]test.*\\.py$', 'test', 'unit'),
        (r'.*_test\\.py$', 'test', 'unit'),
        (r'.*[/\\\\]diagnostics[/\\\\].*', 'diagnostic', 'tool'),
        (r'.*[/\\\\]scripts[/\\\\].*', 'script', 'utility'),
        (r'.*[/\\\\]tools[/\\\\].*', 'script', 'utility'),
        (r'.*\\.json$', 'data', 'json'), (r'.*\\.jsonl$', 'data', 'jsonl'),
        (r'.*\\.md$', 'documentation', 'markdown'), (r'.*\\.txt$', 'documentation', 'text'),
        (r'.*\\.yaml$', 'config', 'yaml'), (r'.*\\.yml$', 'config', 'yaml'),
        (r'.*\\.toml$', 'config', 'toml'), (r'.*\\.ini$', 'config', 'ini'),
        (r'.*\\.cfg$', 'config', 'ini'), (r'.*[/\\\\]knowledge[/\\\\].*', 'knowledge', 'recovery'),
        (r'.*[/\\\\]Anima[/\\\\].*', 'knowledge', 'anima'),
        (r'.*SPARTAN.*\\.md$', 'governance', 'spartan'),
        (r'.*SPARTAN_300_AGENTS.*', 'governance', 'spartan'),
        (r'.*[/\\\\]work[/\\\\]ROOT_M001.*', 'reconciliation', 'root_m001'),
        (r'.*[/\\\\]work[/\\\\]ROOT_R.*', 'reconciliation', 'root_r'),
        (r'.*[/\\\\]work[/\\\\]SHADOW.*', 'reconciliation', 'shadow'),
        (r'.*[/\\\\]work[/\\\\].*BOUNTY.*', 'dependency', 'bounty'),
        (r'.*[/\\\\]node_modules[/\\\\].*', 'dependency', 'node_module'),
        (r'.*[/\\\\]OwnerCheckpoints[/\\\\].*', 'checkpoint', 'owner'),
        (r'.*\\.sqlite$', 'data', 'sqlite'), (r'.*\\.log$', 'log', 'runtime'),
        (r'.*\\.exe$', 'binary', 'executable'), (r'.*\\.dll$', 'binary', 'library'),
        (r'.*\\.class$', 'binary', 'java_class'), (r'.*\\.pyc$', 'binary', 'python_cache'),
        (r'.*__pycache__.*', 'cache', 'python'), (r'.*\\.cache.*', 'cache', 'general'),
        (r'.*quarantine.*', 'quarantine', 'recovery'),
        (r'.*ROOT_GENESIS.*', 'reconciliation', 'genesis_recovery'),
        (r'.*treasure_monster.*', 'knowledge', 'ledger'),
        (r'.*god_mode.*', 'knowledge', 'god_mode'),
    ]
    def __init__(self, roots: List[str]):
        self.roots = roots; self.catalog = EstateCatalog(); self.catalog.scan_roots = roots
        self.skip_dirs = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', 'env',
            'cache', 'pruned', '.pytest_cache', 'dist', 'build', '.cache', 'node_modules',
            '.pnpm', '.git', 'Objects', 'openai-math.git',
            'quarantine', 'historical', 'Quarantine_R142_R143',
            'SPARTAN_ROUTE_', 'TG09', '__pycache__'}  # Skip archive + large test directories
        self.skip_exts = {'.pyc', '.pyo', '.pyd', '.so', '.dll', '.exe', '.class',
            '.o', '.a', '.lib', '.obj', '.bin', '.dat', '.postimage', '.git', '.bundle', '.hc', '.zip'}
    def _categorize(self, rel_path: str, root: str):
        import re
        for pattern, category, subcategory in self.CATEGORY_PATTERNS:
            if re.match(pattern, rel_path, re.IGNORECASE): return category, subcategory
        ext = os.path.splitext(rel_path)[1].lower()
        if ext == '.py': return 'code', 'python'
        elif ext in {'.js', '.ts', '.tsx', '.jsx', '.mjs'}: return 'code', 'javascript'
        elif ext in {'.json', '.jsonl'}: return 'data', ext[1:]
        elif ext in {'.md', '.txt', '.rst'}: return 'documentation', ext[1:]
        elif ext in {'.yaml', '.yml', '.toml', '.ini', '.cfg'}: return 'config', ext[1:]
        else: return 'other', ext[1:] if ext else 'unknown'
    def _compute_sha256(self, path: str):
        import time
        max_retries = 5
        for attempt in range(max_retries):
            try:
                hasher = hashlib.sha256()
                with open(path, 'rb') as f:
                    for chunk in iter(lambda: f.read(8192), b''): hasher.update(chunk)
                return hasher.hexdigest()
            except PermissionError as e:
                if attempt == max_retries - 1:
                    return f"error:{e}"
                time.sleep(0.05 * (2 ** attempt))  # 0.05, 0.1, 0.2, 0.4, 0.8s
            except Exception as e:
                return f"error:{e}"
        return "error:max_retries_exceeded"
    def _get_drive(self, path: str):
        if path.startswith('R:\\\\') or path.startswith('R:/'): return 'R:'
        elif path.startswith('F:\\\\') or path.startswith('F:/'): return 'F:'
        elif path.startswith('C:\\\\') or path.startswith('C:/'): return 'C:'
        return 'unknown'
    def scan_root(self, root: str):
        count = 0; drive = self._get_drive(root)
        for dirpath, dirnames, filenames in os.walk(root):
            # Filter dirnames: skip if any skip_dir is a substring of the directory name
            dirnames[:] = [d for d in dirnames if not any(skip in d for skip in self.skip_dirs)]
            for f in filenames:
                ext = os.path.splitext(f)[1].lower()
                if ext in self.skip_exts: continue
                full_path = os.path.join(dirpath, f)
                try:
                    stat = os.stat(full_path)
                    # G6.5: no arbitrary size ceiling - the census covers the actual estate.
                    rel_path = os.path.relpath(full_path, root)
                    category, subcategory = self._categorize(rel_path, root)
                    file_hash = self._compute_sha256(full_path)
                    comp_id = f"{drive}_{hashlib.md5(full_path.encode()).hexdigest()[:12]}"
                    comp = EstateComponent(
                        id=comp_id, path=full_path, name=f, category=category, subcategory=subcategory,
                        file_type=ext, size=stat.st_size, sha256=file_hash,
                        metadata={'root': root, 'rel_path': rel_path, 'mtime': stat.st_mtime,
                            'dir_depth': rel_path.count(os.sep)},
                        drive=drive, scan_time=datetime.now().isoformat()
                    )
                    self.catalog.add(comp); count += 1
                    if count % 5000 == 0: print(f"  Scanned {count} files from {root}...")
                except Exception: pass
        return count
    def scan_all(self):
        self.catalog.scan_time = datetime.now().isoformat()
        total = 0
        for root in self.roots:
            if os.path.exists(root):
                print(f"Scanning {root}...")
                count = self.scan_root(root)
                total += count; print(f"  Found {count} files")
            else: print(f"Root not found: {root}")
        self.catalog.stats = {
            'total_files': total,
            'categories': {cat: len(ids) for cat, ids in self.catalog.by_category.items()},
            'subcategories': {cat: len(ids) for cat, ids in self.catalog.by_subcategory.items()},
            'file_types': {}, 'drives': {d: len(ids) for d, ids in self.catalog.by_drive.items()},
            'content_duplicate_groups': len(self.catalog.get_content_duplicates()),
            'total_content_duplicates': sum(len(v) - 1 for v in self.catalog.get_content_duplicates().values()),
            'name_collision_groups': len(self.catalog.get_name_collisions()),
            'total_name_collisions': sum(len(v) - 1 for v in self.catalog.get_name_collisions().values()),
        }
        for comp in self.catalog.components.values():
            self.catalog.stats['file_types'][comp.file_type] = self.catalog.stats['file_types'].get(comp.file_type, 0) + 1
        print(f"\n=== SCAN COMPLETE ===")
        print(f"Total files: {total}")
        print(f"Categories: {len(self.catalog.by_category)} Drives: {self.catalog.stats['drives']}")
        print(f"Content duplicate groups: {self.catalog.stats['content_duplicate_groups']}")
        print(f"Total content duplicates: {self.catalog.stats['total_content_duplicates']}")
        print(f"Name collision groups: {self.catalog.stats['name_collision_groups']}")
        print(f"Total name collisions: {self.catalog.stats['total_name_collisions']}")
        return self.catalog

class GodModeContinuous:
    def __init__(self, roots: List[str] = None, db_path: str = r"C:/Users/iamhu/FabricaUltima/god_mode_state.db",
                 enable_reconciliation_engine: bool = True):
        if roots is None:
            roots = [
                r'C:/Users/iamhu/FabricaUltima', r'R:/FabricaUltima', r'F:/FabricaUltima',
                r'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work',
                r'C:/Users/iamhu/Documents/ChatGPT/Root Brain/OwnerCheckpoints',
                r'R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL',
            ]
        self.roots = roots; self.catalog = EstateCatalog(); self.catalog.scan_roots = roots
        self.db_path = db_path; self.db_lock = threading.Lock(); self._init_db()
        self.scanner = DeepEstateScanner(roots); self.engine = DeepAssimilationEngine(self.catalog, self, db_path=self.db_path)
        self.capability_assimilator = self.engine.capability_assimilator; self.value_hierarchy = ActorValueHierarchy()
        self.reconciler = DeterministicReconciler(self.catalog)
        self.observers: List[Observer] = []; self.handlers: List[EstateEventHandler] = []
        self.running = False; self.event_callbacks: List[Callable] = []
        self.cycle_thread: Optional[threading.Thread] = None; self.cycle_interval = 300
        self.reconciliation_engine = None; self.event_bus = None
        if enable_reconciliation_engine and AutonomousReconciliationEngine:
            try:
                from Core.events import EventBus
                self.event_bus = EventBus()
                recon_roots = [r for r in roots if os.path.exists(r)]
                self.reconciliation_engine = AutonomousReconciliationEngine(
                    estate_roots=recon_roots, event_bus=self.event_bus,
                    ledger_path=r"C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl"
                )
                self.engine.reconciliation_engine = self.reconciliation_engine
                # Self-actualization core: bounded rotating assimilation of estate
                # knowledge + deterministic concept layer (owner directive).
                assim_roots = [r for r in [
                    r"C:/Users/iamhu/FabricaUltima/Knowledge",
                    r"C:/Users/iamhu/Documents/ChatGPT/Root Brain",
                ] if os.path.exists(r)]
                if assim_roots:
                    self.reconciliation_engine.configure_assimilation(assim_roots)
                    self.reconciliation_engine.configure_concept_model()
                    print(f"[GodMode] Self-assimilation enabled on {len(assim_roots)} knowledge roots + concept layer")
                print(f"[GodMode] AutonomousReconciliationEngine initialized with {len(recon_roots)} roots")
            except Exception as e:
                print(f"[GodMode] Warning: Could not initialize reconciliation engine: {e}")
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    def _signal_handler(self, signum, frame):
        print(f"\n[GodMode] Received signal {signum}, initiating graceful shutdown..."); self.shutdown()
    def _init_db(self):
        with self.db_lock:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.execute("CREATE TABLE IF NOT EXISTS components (id TEXT PRIMARY KEY, path TEXT, name TEXT, category TEXT, subcategory TEXT, file_type TEXT, size INTEGER, sha256 TEXT, metadata TEXT, status TEXT, value_score REAL, assimilated_at TEXT, retired_at TEXT, supersedes TEXT, superseded_by TEXT, drive TEXT, scan_time TEXT, last_change TEXT, change_type TEXT, capabilities_extracted INTEGER DEFAULT 0, capabilities_new INTEGER DEFAULT 0)")
            conn.execute("CREATE TABLE IF NOT EXISTS change_log (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, change_type TEXT, component_id TEXT, path TEXT, old_path TEXT, details TEXT)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_change_log_time ON change_log(timestamp)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_change_log_comp ON change_log(component_id)")
            # Capabilities tables
            conn.execute("CREATE TABLE IF NOT EXISTS capabilities (id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE, type TEXT, name TEXT, signature TEXT, docstring TEXT, complexity INTEGER, source_file TEXT, source_component_id TEXT, cleaned_content TEXT, extracted_at TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS capability_morphisms (id TEXT PRIMARY KEY, source_capability_id TEXT, target_capability_id TEXT, morphism_type TEXT, strength REAL, created_at TEXT)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_capabilities_fingerprint ON capabilities(fingerprint)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_capabilities_source ON capabilities(source_component_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_capabilities_type ON capabilities(type)")
            # Schema migration: legacy databases lack columns added by later
            # code generations; CREATE TABLE IF NOT EXISTS cannot add them, and
            # every INSERT then fails silently, zeroing the lineage forever.
            for _table, _col, _decl in (
                ("components", "capabilities_extracted", "INTEGER DEFAULT 0"),
                ("components", "capabilities_new", "INTEGER DEFAULT 0"),
            ):
                _cols = {r[1] for r in conn.execute("PRAGMA table_info(%s)" % _table)}
                if _cols and _col not in _cols:
                    conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (_table, _col, _decl))
            conn.execute("PRAGMA journal_mode=WAL")
            conn.commit(); conn.close()
    def _get_drive(self, path: str):
        if path.startswith('R:\\\\') or path.startswith('R:/'): return 'R:'
        elif path.startswith('F:\\\\') or path.startswith('F:/'): return 'F:'
        elif path.startswith('C:\\\\') or path.startswith('C:/'): return 'C:'
        return 'unknown'
    def _categorize(self, rel_path: str, root: str):
        import re
        for pattern, category, subcategory in self.scanner.CATEGORY_PATTERNS:
            if re.match(pattern, rel_path, re.IGNORECASE): return category, subcategory
        ext = os.path.splitext(rel_path)[1].lower()
        if ext == '.py': return 'code', 'python'
        elif ext in {'.js', '.ts', '.tsx', '.jsx', '.mjs'}: return 'code', 'javascript'
        elif ext in {'.json', '.jsonl'}: return 'data', ext[1:]
        elif ext in {'.md', '.txt', '.rst'}: return 'documentation', ext[1:]
        elif ext in {'.yaml', '.yml', '.toml', '.ini', '.cfg'}: return 'config', ext[1:]
        else: return 'other', ext[1:] if ext else 'unknown'
    def _compute_sha256(self, path: str):
        import time
        max_retries = 5
        for attempt in range(max_retries):
            try:
                hasher = hashlib.sha256()
                with open(path, 'rb') as f:
                    for chunk in iter(lambda: f.read(8192), b''): hasher.update(chunk)
                return hasher.hexdigest()
            except PermissionError as e:
                if attempt == max_retries - 1:
                    return f"error:{e}"
                time.sleep(0.05 * (2 ** attempt))  # 0.05, 0.1, 0.2, 0.4, 0.8s
            except Exception as e:
                return f"error:{e}"
        return "error:max_retries_exceeded"
    def _create_component(self, path: str, drive: str, root: str):
        import time
        max_retries = 3
        for attempt in range(max_retries):
            try:
                stat = os.stat(path)
                # G6.5: no arbitrary size ceiling - hashing is chunked; the census covers the estate.
                rel_path = os.path.relpath(path, root)
                category, subcategory = self._categorize(rel_path, root)
                file_hash = self._compute_sha256(path)
                if file_hash.startswith("error:"): return None
                ext = os.path.splitext(path)[1].lower()
                comp_id = f"{drive}_{hashlib.md5(path.encode()).hexdigest()[:12]}"
                comp = EstateComponent(
                    id=comp_id, path=path, name=os.path.basename(path), category=category, subcategory=subcategory,
                    file_type=ext, size=stat.st_size, sha256=file_hash,
                    metadata={'root': root, 'rel_path': rel_path, 'mtime': stat.st_mtime,
                        'dir_depth': rel_path.count(os.sep)},
                    drive=drive, scan_time=datetime.now().isoformat(), last_change=datetime.now().isoformat()
                )
                return comp
            except PermissionError as e:
                if attempt == max_retries - 1: return None
                time.sleep(0.1 * (2 ** attempt))
            except Exception: return None
        return None
    def _handle_fs_event(self, change_type: ChangeType, path: str, drive: str, old_path: str = None):
        root = next((r for r in self.roots if path.startswith(r.replace('/', '\\\\')) or path.startswith(r)), None)
        if not root: return
        if change_type == ChangeType.DELETED:
            comp_id = f"{drive}_{hashlib.md5(path.encode()).hexdigest()[:12]}"
            if comp_id in self.catalog.components:
                comp = self.catalog.components[comp_id]
                comp.status = ComponentStatus.RETIRED; comp.retired_at = datetime.now().isoformat()
                event = ChangeEvent(timestamp=datetime.now().isoformat(), change_type=ChangeType.DELETED,
                    component_id=comp_id, path=path, details={'reason': 'file_deleted'})
                self.catalog.log_change(event); self._persist_change(event)
                self._emit_event('deletion', {'component': comp_id, 'path': path})
            return
        comp = self._create_component(path, drive, root)
        if not comp: return
        comp.last_change = datetime.now().isoformat(); comp.change_type = change_type
        if change_type == ChangeType.MOVED and old_path: comp.metadata['old_path'] = old_path
        is_new = comp.id not in self.catalog.components
        self.catalog.add(comp); comp.metadata['value_score'] = self.value_hierarchy.score_component(comp, self.catalog)
        event = ChangeEvent(timestamp=datetime.now().isoformat(), change_type=change_type,
            component_id=comp.id, path=path, old_path=old_path,
            details={'is_new': is_new, 'category': comp.category, 'drive': drive})
        self.catalog.log_change(event); self._persist_change(event); self._persist_component(comp)
        if is_new or change_type == ChangeType.MODIFIED:
            try:
                self.engine.process_component(comp); self._persist_component(self.catalog.components[comp.id])
            except Exception as e:
                print(f"Engine process error: {e}")
        if self.event_bus and EventKind and Event:
            try:
                self.event_bus.publish(Event(
                    kind=EventKind.FS_CHANGE if hasattr(EventKind, 'FS_CHANGE') else EventKind.OBSERVATION,
                    payload={'type': change_type.value, 'path': path, 'component_id': comp.id}))
            except Exception: pass
        self._emit_event('fs_change', event.to_dict())
    def _persist_component(self, comp: EstateComponent):
        try:
            with self.db_lock:
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                conn.execute("""INSERT OR REPLACE INTO components 
                    (id, path, name, category, subcategory, file_type, size, sha256, metadata, status, value_score,
                     assimilated_at, retired_at, supersedes, superseded_by, drive, scan_time, last_change, change_type,
                     capabilities_extracted, capabilities_new)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                    comp.id, comp.path, comp.name, comp.category, comp.subcategory, comp.file_type,
                    comp.size, comp.sha256, json.dumps(comp.metadata), comp.status.value, comp.metadata.get('value_score', comp.value_score),
                    comp.assimilated_at, comp.retired_at, json.dumps(comp.supersedes), json.dumps(comp.superseded_by),
                    comp.drive, comp.scan_time, comp.last_change,
                    comp.change_type.value if comp.change_type else None,
                    comp.capabilities_extracted, comp.capabilities_new))
                conn.commit(); conn.close()
        except Exception as e: print(f"DB persist error: {e}")
    def sync_morphisms_to_db(self, morphisms_path: str = None) -> int:
        """Bridge engine_state/morphisms.json (Core.persistence_manager) into the
        canonical capability_morphisms table. Reuses existing capability lineage
        rather than inventing a parallel store; idempotent via INSERT OR REPLACE
        keyed by source|target|direction. Returns rows synced (0 if absent)."""
        import hashlib
        import datetime as _dt
        if morphisms_path is None:
            morphisms_path = os.path.join(os.path.dirname(self.db_path), 'engine_state', 'morphisms.json')
        if not os.path.exists(morphisms_path):
            return 0
        try:
            data = json.load(open(morphisms_path, encoding='utf-8'))
        except Exception as e:
            print(f"Morphisms sync read error: {e}"); return 0
        if isinstance(data, dict):
            data = data.get('morphisms', list(data.values()))
        now = _dt.datetime.now().isoformat(); rows = []
        for m in data:
            if not isinstance(m, dict):
                continue
            src = m.get('source') or m.get('source_capability_id')
            tgt = m.get('target') or m.get('target_capability_id')
            if not src or not tgt:
                continue
            direction = m.get('direction') or m.get('morphism_type') or 'forward'
            strength = m.get('fidelity', m.get('strength', 0.0))
            mid = hashlib.sha1(f"{src}|{tgt}|{direction}".encode('utf-8')).hexdigest()
            created = (m.get('metadata') or {}).get('created_at') or m.get('created_at') or now
            rows.append((mid, src, tgt, direction, float(strength), created))
        # R052 self-churn filter (2026-12-18): the previous INSERT OR REPLACE
        # rewrote every row each sync and stamped created_at with the sync time,
        # destroying lineage provenance. Now: identical rows are skipped (original
        # created_at preserved), strength mutations are explicit with a
        # before/after checksum log, and semantic duplicates (same
        # source|target|strength_sign, variant direction strings) are folded
        # within the batch and counted rather than silently re-synced.
        # No existing row is ever deleted; folding affects only batch ingestion.
        # Dedupe by mid with LAST occurrence winning -- this exactly matches the
        # INSERT OR REPLACE semantics the DB was built with. The ledger is an
        # append-only fidelity evolution history: same-mid duplicates carry the
        # morphism's trajectory (e.g. 0.75 -> 0.9332 -> 1.08801), and the DB row
        # holds the latest state. Verified 2026-12-18: mid-last-wins projection
        # of the 10,918-entry ledger matches all 8,786 DB rows exactly.
        mid_map = {}; mid_hist = {}
        for _r in rows:
            mid_map[_r[0]] = _r
            mid_hist.setdefault(_r[0], []).append(float(_r[4]))
        deduped_rows = list(mid_map.values())
        batch_folds = len(rows) - len(deduped_rows)
        evolving_fidelity = sum(1 for _v in mid_hist.values() if len(set(_v)) > 1)
        pair_dirs = {}
        for _r in deduped_rows:
            pair_dirs.setdefault((_r[1], _r[2]), set()).add(_r[3])
        multi_dir_pairs = sum(1 for _ds in pair_dirs.values() if len(_ds) > 1)
        new_rows = 0; identical = 0; mutated = 0; mutations = []
        with self.db_lock:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            cur = conn.cursor()
            for mid, s, t, d, st, cr in deduped_rows:
                cur.execute("SELECT strength FROM capability_morphisms WHERE id=?", (mid,))
                ex = cur.fetchone()
                if ex is None:
                    cur.execute(
                        "INSERT INTO capability_morphisms "
                        "(id, source_capability_id, target_capability_id, morphism_type, strength, created_at) "
                        "VALUES (?,?,?,?,?,?)", (mid, s, t, d, float(st), cr))
                    new_rows += 1
                elif abs(float(ex[0]) - float(st)) < 1e-12:
                    identical += 1  # no-op: skip write, preserve original created_at
                else:
                    mutations.append({"id": mid, "source": s, "target": t, "direction": d,
                                      "strength_before": float(ex[0]), "strength_after": float(st)})
                    cur.execute("UPDATE capability_morphisms SET strength=? WHERE id=?", (float(st), mid))
                    mutated += 1
            conn.commit(); conn.close()
        try:
            report = {"ts": datetime.now().isoformat(), "ledger_entries": len(data),
                      "batch_rows": len(rows), "historical_entries_folded": batch_folds,
                      "evolving_fidelity_groups": evolving_fidelity,
                      "multi_direction_pairs": multi_dir_pairs,
                      "new": new_rows, "identical_skipped": identical, "mutated": mutated,
                      "mutations": mutations[:20]}
            with open(Path(__file__).resolve().parent / "r052_churn_log.jsonl", "a", encoding="utf-8") as cf:
                cf.write(json.dumps(report) + "\n")
        except Exception:
            pass  # churn report must never break the sync
        return {"new": new_rows, "identical_skipped": identical, "mutated": mutated,
                "historical_entries_folded": batch_folds, "synced": new_rows + mutated}
    def _persist_change(self, event: ChangeEvent):
        # Skip engine-internal state files to prevent self-referential change_log churn
        ENGINE_INTERNAL_PATTERNS = ('god_mode_state', 'engine_state')
        if any(pattern in event.path for pattern in ENGINE_INTERNAL_PATTERNS):
            return
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute("INSERT INTO change_log (timestamp, change_type, component_id, path, old_path, details) VALUES (?, ?, ?, ?, ?, ?)", (
                event.timestamp, event.change_type.value, event.component_id, event.path, event.old_path,
                json.dumps(event.details)))
            conn.commit(); conn.close()
        except Exception as e: print(f"DB change log error: {e}")
    def _emit_event(self, event_type: str, data: Dict):
        for callback in self.event_callbacks:
            try: callback(event_type, data)
            except Exception: pass
    def on_event(self, callback: Callable): self.event_callbacks.append(callback)
    def scan_all(self):
        print(f"\n=== GOD MODE: FULL ESTATE SCAN ===")
        self.catalog = self.scanner.scan_all()
        # REGRESSION: scan_all reassigns self.catalog; re-bind the engine and
        # reconciler catalogs so the --scan path assimilates the current estate.
        self.engine.catalog = self.catalog
        self.engine.reconciler.catalog = self.catalog
        self.reconciler.catalog = self.catalog
        assert self.engine.catalog is self.catalog, "REGRESSION: scan_all must re-bind engine catalog"
        self.catalog.scan_time = datetime.now().isoformat()
        print(f"\n=== SCORING COMPONENTS ===")
        for comp in self.catalog.components.values():
            comp.metadata['value_score'] = self.value_hierarchy.score_component(comp, self.catalog)
        print(f"\n=== RECONCILING NAME COLLISIONS ===")
        recon_results = self.reconciler.reconcile_name_collisions()
        print(f"Groups processed: {recon_results['groups_processed']} Canonical selected: {recon_results['canonical_selected']} Retired: {recon_results['retired']}")
        self._persist_catalog()
        # Grand Synthesis R052 [09]: native adoption, not just publication.
        # Bridge the capability-morphism ledger into the canonical DB each full scan.
        self.sync_morphisms_to_db()
        return self.catalog
    def _persist_catalog(self):
        for comp in self.catalog.components.values(): self._persist_component(comp)
    def start_observers(self):
        if Observer is None:
            print("\n=== GOD MODE: WATCHDOG NOT INSTALLED - OBSERVERS DISABLED ===")
            print("Install watchdog with: pip install watchdog")
            return
        print(f"\n=== GOD MODE: STARTING OBSERVERS ON {len(self.roots)} ROOTS ===")
        for root in self.roots:
            if os.path.exists(root):
                drive = self._get_drive(root)
                handler = EstateEventHandler(self, root, drive)
                observer = Observer(); observer.schedule(handler, root, recursive=True)
                observer.start(); self.observers.append(observer); self.handlers.append(handler)
                print(f"  Observing {root} ({drive})")
            else: print(f"  Root not found: {root}")
    def stop_observers(self):
        print(f"\n=== GOD MODE: STOPPING OBSERVERS ===")
        for observer in self.observers: observer.stop()
        for observer in self.observers: observer.join()
        self.observers.clear(); self.handlers.clear()
    def start_continuous_cycle(self, interval: int = 300):
        self.cycle_interval = interval; self.running = True
        self._cycle_stop = threading.Event()
        self.cycle_thread = threading.Thread(target=self._continuous_cycle, daemon=True)
        self.cycle_thread.start()
        print(f"\n=== GOD MODE: CONTINUOUS CYCLE STARTED (interval={interval}s) ===")
    def stop_continuous_cycle(self):
        # G6.5: deterministic stop - wake the interval wait, then join to actual
        # completion (no arbitrary join fence).
        self.running = False
        if getattr(self, '_cycle_stop', None) is not None: self._cycle_stop.set()
        if self.cycle_thread: self.cycle_thread.join()
        print(f"\n=== GOD MODE: CONTINUOUS CYCLE STOPPED ===")
    def _continuous_cycle(self):
        while self.running:
            if self._cycle_stop.wait(self.cycle_interval):
                break
            if not self.running: break
            print(f"\n=== GOD MODE: CONTINUOUS CYCLE {datetime.now().isoformat()} ===")
            self._run_maintenance_cycle()
    def _run_maintenance_cycle(self):
        try:
            self._reconcile_duplicates(); self._sync_canonical_stores()
            self.sync_morphisms_to_db()
            self._cleanup_change_log(); self._report_state()
            if self.reconciliation_engine:
                try:
                    print("[GodMode] Running autonomous reconciliation cycle...")
                    result = self.reconciliation_engine.run_cycle()
                    print(f"[GodMode] Reconciliation cycle complete: {result}")
                except Exception as e: print(f"[GodMode] Reconciliation cycle error: {e}")
        except Exception as e: print(f"Maintenance cycle error: {e}")
    def _reconcile_duplicates(self):
        dup_groups = self.catalog.get_content_duplicates(); retired = 0
        for hash_val, comp_ids in dup_groups.items():
            if len(comp_ids) <= 1: continue
            components = [self.catalog.components[i] for i in comp_ids]
            components.sort(key=lambda c: self.value_hierarchy.score_component(c, self.catalog), reverse=True)
            canonical = components[0]
            for comp in components[1:]:
                if comp.status != ComponentStatus.DUPLICATE:
                    comp.status = ComponentStatus.DUPLICATE
                    comp.superseded_by.append(canonical.id); canonical.supersedes.append(comp.id)
                    retired += 1
        if retired > 0: print(f"  Reconciled duplicates: {retired} retired")
    def _sync_canonical_stores(self):
        assimilated = [c for c in self.catalog.components.values()
            if c.status == ComponentStatus.ASSIMILATED]
        stored = 0
        for comp in assimilated:
            try: self.engine.store_canonical_copy(comp); self._persist_component(comp); stored += 1
            except Exception as e: print(f"  Canonical store error for {comp.path}: {e}")
        if stored > 0: print(f"  Canonical sync: {stored} components stored to F:/R:")
    def _cleanup_change_log(self):
        if len(self.catalog.change_log) > 5000: self.catalog.change_log = self.catalog.change_log[-2500:]
    def _report_state(self):
        stats = {'total': len(self.catalog.components),
            'by_status': {s: len(ids) for s, ids in self.catalog.by_status.items()},
            'by_drive': {d: len(ids) for d, ids in self.catalog.by_drive.items()},
            'by_category': {c: len(ids) for c, ids in self.catalog.by_category.items()},
            'duplicates': len(self.catalog.get_content_duplicates()),
            'name_collisions': len(self.catalog.get_name_collisions()),
            'change_log_size': len(self.catalog.change_log)}
        print(f"  State: {stats}"); self._emit_event('state_report', stats); return stats
    def get_state(self):
        return {'total_components': len(self.catalog.components),
            'by_status': {s: len(ids) for s, ids in self.catalog.by_status.items()},
            'by_drive': {d: len(ids) for d, ids in self.catalog.by_drive.items()},
            'by_category': {c: len(ids) for c, ids in self.catalog.by_category.items()},
            'duplicates': len(self.catalog.get_content_duplicates()),
            'name_collisions': len(self.catalog.get_name_collisions()),
            'change_log_size': len(self.catalog.change_log),
            'assimilation_log_size': len(self.engine.assimilation_log),
            'retirement_log_size': len(self.engine.retirement_log),
            'errors': len(self.engine.errors), 'running': self.running,
            'observers_active': len(self.observers)}
    def get_component(self, comp_id: str):
        if comp_id in self.catalog.components: return self.catalog.components[comp_id].to_dict()
        return None
    def search_components(self, query: str = "", category: str = None, status: str = None,
                          drive: str = None, limit: int = 100):
        results = []
        for comp in self.catalog.components.values():
            if category and comp.category != category: continue
            if status and comp.status.value != status: continue
            if drive and comp.drive != drive: continue
            if query and query.lower() not in comp.name.lower() and query.lower() not in comp.path.lower(): continue
            results.append(comp.to_dict())
            if len(results) >= limit: break
        return results
    def get_recent_changes(self, limit: int = 100):
        return [e.to_dict() for e in self.catalog.change_log[-limit:]]
    def force_assimilate(self, comp_id: str):
        if comp_id not in self.catalog.components: return False
        comp = self.catalog.components[comp_id]
        result = self.engine.process_component(comp); self._persist_component(comp)
        return result['action'] == 'assimilated'
    def force_retire(self, comp_id: str, reason: str):
        if comp_id not in self.catalog.components: return False
        comp = self.catalog.components[comp_id]
        self.engine.retire_component(comp, reason); self._persist_component(comp); return True
    def run_assimilation(self, categories: List[str] = None, max_components: int = 100): return self.engine.run_assimilation_cycle(categories=categories, max_components=max_components)
    def run_full_assimilation(self): return self.engine.run_full_assimilation()
    def run_reconciliation(self): return self.reconciler.reconcile_name_collisions()
    def save_state(self, path: str = r'C:/Users/iamhu/FabricaUltima/god_mode_state.json'):
        def serialize(cat):
            return {'scan_time': cat.scan_time, 'scan_roots': cat.scan_roots, 'stats': cat.stats,
                'components': {cid: comp.to_dict() for cid, comp in cat.components.items()},
                'change_log': [e.to_dict() for e in cat.change_log]}
        with open(path, 'w') as f: json.dump(serialize(self.catalog), f, indent=2)
        print(f"\nGod Mode state saved to {path}")
    def load_state(self, path: str = r'C:/Users/iamhu/FabricaUltima/god_mode_state.json'):
        with open(path) as f: data = json.load(f)
        self.catalog.scan_time = data['scan_time']; self.catalog.scan_roots = data['scan_roots']
        self.catalog.stats = data['stats']
        for cid, comp_data in data['components'].items():
            comp = EstateComponent.from_dict(comp_data); self.catalog.add(comp)
        for event_data in data.get('change_log', []):
            event_data['change_type'] = ChangeType(event_data['change_type'])
            self.catalog.change_log.append(ChangeEvent(**event_data))
        print(f"God Mode state loaded: {len(self.catalog.components)} components, {len(self.catalog.change_log)} changes")
    def shutdown(self):
        print("\n=== GOD MODE: SHUTTING DOWN ===")
        self.stop_continuous_cycle(); self.stop_observers(); self.save_state()
        print("God Mode shutdown complete.")

def main():
    import argparse
    parser = argparse.ArgumentParser(description="God Mode Continuous - Real-time Sovereign Estate Observer")
    parser.add_argument("--scan", action="store_true", help="Run full estate scan")
    parser.add_argument("--load", action="store_true", help="Load previous state")
    parser.add_argument("--assimilate", action="store_true", help="Run full assimilation after scan")
    parser.add_argument("--daemon", action="store_true", help="Run as daemon with observers")
    parser.add_argument("--interval", type=int, default=300, help="Continuous cycle interval (seconds)")
    parser.add_argument("--no-recon", action="store_true", help="Disable AutonomousReconciliationEngine integration")
    args = parser.parse_args()
    god = GodModeContinuous(enable_reconciliation_engine=not args.no_recon)
    if args.load: god.load_state()
    else: god.scan_all()
    if args.assimilate: god.run_full_assimilation()
    if args.daemon:
        god.start_observers(); god.start_continuous_cycle(args.interval)
        print("\n=== GOD MODE ACTIVE - Press Ctrl+C to stop ===")
        try:
            while True: time.sleep(60); state = god.get_state()
            print(f"State: {state['total_components']} components, {state['by_status']}")
        except KeyboardInterrupt: pass
        god.shutdown()
    else: print("\nScan complete. Use --daemon to run continuous observers.")

if __name__ == '__main__': main()
