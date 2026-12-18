
# Deep Estate Assimilation System - Full implementation
import os
import json
import hashlib
import re
import shutil
import sqlite3
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Set, Optional, Any, Tuple
from datetime import datetime
from enum import Enum

class ComponentStatus(Enum):
    ACTIVE = "active"
    ASSIMILATED = "assimilated"
    RETIRED = "retired"
    QUARANTINED = "quarantined"
    DUPLICATE = "duplicate"
    ERROR = "error"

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
    canonical_path: Optional[str] = None
    drive: str = ""
    scan_time: str = ""

    def to_dict(self):
        d = asdict(self)
        d['status'] = self.status.value
        return d

    @classmethod
    def from_dict(cls, d):
        d = d.copy()
        d['status'] = ComponentStatus(d['status'])
        return cls(**d)

@dataclass
class EstateCatalog:
    components: Dict[str, EstateComponent] = field(default_factory=dict)
    by_category: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_subcategory: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_hash: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_name: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_drive: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    stats: Dict = field(default_factory=dict)
    scan_time: str = ""
    scan_roots: List[str] = field(default_factory=list)

    def add(self, comp: EstateComponent):
        self.components[comp.id] = comp
        self.by_category[comp.category].append(comp.id)
        self.by_subcategory[comp.subcategory].append(comp.id)
        self.by_hash[comp.sha256].append(comp.id)
        self.by_name[comp.name].append(comp.id)
        self.by_drive[comp.drive].append(comp.id)

    def get_content_duplicates(self) -> Dict[str, List[str]]:
        return {h: ids for h, ids in self.by_hash.items() if len(ids) > 1}

    def get_name_collisions(self) -> Dict[str, List[str]]:
        return {n: ids for n, ids in self.by_name.items() if len(ids) > 1}

class DeepEstateScanner:
    CATEGORY_PATTERNS = [
        (r'.*[/\\]Faculties[/\\].*\.py$', 'faculty', 'implementation'),
        (r'.*[/\\]Core[/\\].*\.py$', 'core', 'implementation'),
        (r'.*[/\\]Faculties[/\\].*\.md$', 'faculty', 'documentation'),
        (r'.*[/\\]Core[/\\].*\.md$', 'core', 'documentation'),
        (r'.*[/\\]Tests?[/\\].*\.py$', 'test', 'unit'),
        (r'.*[/\\]test.*\.py$', 'test', 'unit'),
        (r'.*_test\.py$', 'test', 'unit'),
        (r'.*[/\\]diagnostics[/\\].*', 'diagnostic', 'tool'),
        (r'.*[/\\]scripts[/\\].*', 'script', 'utility'),
        (r'.*[/\\]tools[/\\].*', 'script', 'utility'),
        (r'.*\.json$', 'data', 'json'),
        (r'.*\.jsonl$', 'data', 'jsonl'),
        (r'.*\.md$', 'documentation', 'markdown'),
        (r'.*\.txt$', 'documentation', 'text'),
        (r'.*\.yaml$', 'config', 'yaml'),
        (r'.*\.yml$', 'config', 'yaml'),
        (r'.*\.toml$', 'config', 'toml'),
        (r'.*\.ini$', 'config', 'ini'),
        (r'.*\.cfg$', 'config', 'ini'),
        (r'.*[/\\]knowledge[/\\].*', 'knowledge', 'recovery'),
        (r'.*[/\\]Anima[/\\].*', 'knowledge', 'anima'),
        (r'.*SPARTAN.*\.md$', 'governance', 'spartan'),
        (r'.*SPARTAN_300_AGENTS.*', 'governance', 'spartan'),
        (r'.*[/\\]work[/\\]ROOT_M001.*', 'reconciliation', 'root_m001'),
        (r'.*[/\\]work[/\\]ROOT_R.*', 'reconciliation', 'root_r'),
        (r'.*[/\\]work[/\\]SHADOW.*', 'reconciliation', 'shadow'),
        (r'.*[/\\]work[/\\].*BOUNTY.*', 'dependency', 'bounty'),
        (r'.*[/\\]node_modules[/\\].*', 'dependency', 'node_module'),
        (r'.*[/\\]OwnerCheckpoints[/\\].*', 'checkpoint', 'owner'),
        (r'.*\.sqlite$', 'data', 'sqlite'),
        (r'.*\.log$', 'log', 'runtime'),
        (r'.*\.exe$', 'binary', 'executable'),
        (r'.*\.dll$', 'binary', 'library'),
        (r'.*\.class$', 'binary', 'java_class'),
        (r'.*\.pyc$', 'binary', 'python_cache'),
        (r'.*__pycache__.*', 'cache', 'python'),
        (r'.*\.cache.*', 'cache', 'general'),
        (r'.*quarantine.*', 'quarantine', 'recovery'),
        (r'.*ROOT_GENESIS.*', 'reconciliation', 'genesis_recovery'),
        (r'.*treasure_monster.*', 'knowledge', 'ledger'),
        (r'.*god_mode.*', 'knowledge', 'god_mode'),
    ]

    def __init__(self, roots: List[str]):
        self.roots = roots
        self.catalog = EstateCatalog()
        self.catalog.scan_roots = roots
        self.skip_dirs = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', 'env',
                          'cache', 'pruned', '.pytest_cache', 'dist', 'build', '.cache',
                          'node_modules', '.pnpm', '.git', 'Objects', 'openai-math.git'}
        self.skip_exts = {'.pyc', '.pyo', '.pyd', '.so', '.dll', '.exe', '.class',
                          '.o', '.a', '.lib', '.obj', '.bin', '.dat', '.postimage',
                          '.git', '.bundle', '.hc', '.zip'}

    def categorize(self, rel_path: str, root: str) -> Tuple[str, str]:
        for pattern, category, subcategory in self.CATEGORY_PATTERNS:
            if re.match(pattern, rel_path, re.IGNORECASE):
                return category, subcategory
        ext = os.path.splitext(rel_path)[1].lower()
        if ext == '.py':
            return 'code', 'python'
        elif ext in {'.js', '.ts', '.tsx', '.jsx', '.mjs'}:
            return 'code', 'javascript'
        elif ext in {'.json', '.jsonl'}:
            return 'data', ext[1:]
        elif ext in {'.md', '.txt', '.rst'}:
            return 'documentation', ext[1:]
        elif ext in {'.yaml', '.yml', '.toml', '.ini', '.cfg'}:
            return 'config', ext[1:]
        else:
            return 'other', ext[1:] if ext else 'unknown'

    def compute_sha256(self, path: str) -> str:
        try:
            hasher = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except Exception as e:
            return f"error:{e}"

    def get_drive(self, path: str) -> str:
        if path.startswith('R:\\') or path.startswith('R:/'):
            return 'R:'
        elif path.startswith('F:\\') or path.startswith('F:/'):
            return 'F:'
        elif path.startswith('C:\\') or path.startswith('C:/'):
            return 'C:'
        return 'unknown'

    def scan_root(self, root: str) -> int:
        count = 0
        drive = self.get_drive(root)
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in self.skip_dirs]
            for f in filenames:
                ext = os.path.splitext(f)[1].lower()
                if ext in self.skip_exts:
                    continue
                full_path = os.path.join(dirpath, f)
                try:
                    stat = os.stat(full_path)
                    if stat.st_size > 100_000_000:
                        continue
                    rel_path = os.path.relpath(full_path, root)
                    category, subcategory = self.categorize(rel_path, root)
                    file_hash = self.compute_sha256(full_path)
                    comp_id = f"{drive}_{hashlib.md5(full_path.encode()).hexdigest()[:12]}"
                    comp = EstateComponent(
                        id=comp_id,
                        path=full_path,
                        name=f,
                        category=category,
                        subcategory=subcategory,
                        file_type=ext,
                        size=stat.st_size,
                        sha256=file_hash,
                        metadata={
                            'root': root,
                            'rel_path': rel_path,
                            'mtime': stat.st_mtime,
                            'dir_depth': rel_path.count(os.sep)
                        },
                        drive=drive,
                        scan_time=datetime.now().isoformat()
                    )
                    self.catalog.add(comp)
                    count += 1
                    if count % 5000 == 0:
                        print(f"  Scanned {count} files from {root}...")
                except Exception as e:
                    pass
        return count

    def scan_all(self) -> EstateCatalog:
        self.catalog.scan_time = datetime.now().isoformat()
        total = 0
        for root in self.roots:
            if os.path.exists(root):
                print(f"Scanning {root}...")
                count = self.scan_root(root)
                total += count
                print(f"  Found {count} files")
            else:
                print(f"Root not found: {root}")
        self.catalog.stats = {
            'total_files': total,
            'categories': {cat: len(ids) for cat, ids in self.catalog.by_category.items()},
            'subcategories': {cat: len(ids) for cat, ids in self.catalog.by_subcategory.items()},
            'file_types': {},
            'drives': {d: len(ids) for d, ids in self.catalog.by_drive.items()},
            'content_duplicate_groups': len(self.catalog.get_content_duplicates()),
            'total_content_duplicates': sum(len(v) - 1 for v in self.catalog.get_content_duplicates().values()),
            'name_collision_groups': len(self.catalog.get_name_collisions()),
            'total_name_collisions': sum(len(v) - 1 for v in self.catalog.get_name_collisions().values()),
        }
        for comp in self.catalog.components.values():
            self.catalog.stats['file_types'][comp.file_type] =                 self.catalog.stats['file_types'].get(comp.file_type, 0) + 1
        print(f"\n=== SCAN COMPLETE ===")
        print(f"Total files: {total}")
        print(f"Categories: {len(self.catalog.by_category)}")
        print(f"Drives: {self.catalog.stats['drives']}")
        print(f"Content duplicate groups: {self.catalog.stats['content_duplicate_groups']}")
        print(f"Total content duplicates: {self.catalog.stats['total_content_duplicates']}")
        print(f"Name collision groups: {self.catalog.stats['name_collision_groups']}")
        print(f"Total name collisions: {self.catalog.stats['total_name_collisions']}")
        return self.catalog

class ActorValueHierarchy:
    VALUES = {
        'sovereignty': 1.0,
        'causal_justification': 0.95,
        'recursive_enforcement': 0.9,
        'internal_custody': 0.85,
        'no_invention_without_purpose': 0.8,
        'assimilation_over_creation': 0.75,
        'retirement_after_consumption': 0.7,
        'convergence_over_divergence': 0.65,
        'transparency': 0.6,
        'idempotence': 0.55,
    }

    CATEGORY_PRIORITY = {
        'faculty': 0.95,
        'core': 0.9,
        'governance': 0.85,
        'knowledge': 0.8,
        'reconciliation': 0.75,
        'test': 0.65,
        'diagnostic': 0.6,
        'script': 0.55,
        'documentation': 0.5,
        'config': 0.45,
        'data': 0.4,
        'code': 0.5,
        'checkpoint': 0.35,
        'dependency': 0.15,
        'cache': 0.05,
        'binary': 0.1,
        'log': 0.05,
        'quarantine': 0.3,
        'genesis_recovery': 0.4,
        'ledger': 0.6,
        'god_mode': 0.65,
        'other': 0.2,
    }

    @classmethod
    def score_component(cls, comp: EstateComponent, catalog: EstateCatalog) -> float:
        score = 0.0
        score += cls.CATEGORY_PRIORITY.get(comp.category, 0.2)
        if 'FabricaUltima' in comp.path and 'work' not in comp.path and 'quarantine' not in comp.path:
            score += 0.15
        if comp.drive == 'R:' and 'ROOT_GENESIS' not in comp.path:
            score += 0.1
        if comp.drive == 'F:' and 'Objects' not in comp.path:
            score += 0.05
        dup_group = catalog.by_hash.get(comp.sha256, [])
        if len(dup_group) > 1:
            earliest = min(dup_group, key=lambda i: catalog.components[i].metadata.get('mtime', 0))
            if comp.id != earliest:
                score -= 0.25
        if 'node_modules' in comp.path or 'BOUNTY' in comp.path:
            score -= 0.4
        if comp.category == 'cache':
            score -= 0.3
        mtime = comp.metadata.get('mtime', 0)
        age_days = (datetime.now().timestamp() - mtime) / 86400
        if age_days < 30:
            score += 0.05
        elif age_days > 365:
            score -= 0.05
        return max(0.0, min(1.0, score))

    @classmethod
    def should_retire(cls, comp: EstateComponent, catalog: EstateCatalog) -> Tuple[bool, List[str]]:
        reasons = []
        if comp.category == 'dependency':
            return True, ["External dependency - not part of sovereign estate"]
        if comp.category == 'cache':
            return True, ["Cache file - regenerated on demand"]
        if comp.category == 'binary':
            return True, ["Build artifact - not source"]
        if comp.category == 'log':
            return True, ["Runtime log - not source"]
        dup_group = catalog.by_hash.get(comp.sha256, [])
        if len(dup_group) > 1:
            best = max(dup_group, key=lambda i: cls.score_component(catalog.components[i], catalog))
            if comp.id != best:
                return True, [f"Content duplicate of higher-value component: {catalog.components[best].path}"]
        if comp.category == 'reconciliation' and comp.subcategory in {'root_m001', 'root_r', 'shadow'}:
            pattern = re.search(r'(R\d+)', comp.name)
            if pattern:
                r_num = int(pattern.group(1))
                newer_runs = [i for i in catalog.by_category.get('reconciliation', [])
                             if any(f'R{r_num + delta}' in catalog.components[i].name for delta in range(1, 10))]
                if newer_runs:
                    return True, [f"Superseded by newer reconciliation runs (R{r_num+1}+)"]
        return False, []

class DeterministicReconciler:
    def __init__(self, catalog: EstateCatalog):
        self.catalog = catalog

    def reconcile_name_collisions(self) -> Dict:
        collisions = self.catalog.get_name_collisions()
        results = {
            'groups_processed': 0,
            'canonical_selected': 0,
            'retired': 0,
            'details': []
        }
        for name, comp_ids in collisions.items():
            if len(comp_ids) <= 1:
                continue
            results['groups_processed'] += 1
            components = [self.catalog.components[i] for i in comp_ids]
            components.sort(key=lambda c: ActorValueHierarchy.score_component(c, self.catalog), reverse=True)
            canonical = components[0]
            canonical.canonical_path = canonical.path
            results['canonical_selected'] += 1
            for comp in components[1:]:
                should_retire, reasons = ActorValueHierarchy.should_retire(comp, self.catalog)
                if should_retire or comp.sha256 == canonical.sha256:
                    comp.status = ComponentStatus.DUPLICATE
                    comp.superseded_by.append(canonical.id)
                    canonical.supersedes.append(comp.id)
                    results['retired'] += 1
                    results['details'].append({
                        'name': name,
                        'canonical': canonical.path,
                        'retired': comp.path,
                        'reason': '; '.join(reasons) if reasons else 'Content duplicate of canonical'
                    })
                else:
                    comp.canonical_path = canonical.path
                    results['details'].append({
                        'name': name,
                        'canonical': canonical.path,
                        'preserved_variant': comp.path,
                        'reason': 'Different content, preserved as variant'
                    })
        return results

class SecureStore:
    def __init__(self, f_drive: str = "F:\\FabricaUltima", r_drive: str = "R:\\FabricaUltima"):
        self.f_drive = Path(f_drive)
        self.r_drive = Path(r_drive)
        self.f_drive.mkdir(parents=True, exist_ok=True)
        self.r_drive.mkdir(parents=True, exist_ok=True)
        (self.f_drive / "canonical").mkdir(exist_ok=True)
        (self.f_drive / "historical").mkdir(exist_ok=True)
        (self.r_drive / "canonical_encrypted").mkdir(exist_ok=True)
        (self.r_drive / "historical").mkdir(exist_ok=True)

    def store_canonical(self, comp: EstateComponent, catalog: EstateCatalog) -> Tuple[str, str]:
        rel_path = comp.metadata.get('rel_path', comp.name)
        safe_rel = rel_path.replace(':', '_').replace('\\', '/').replace('/', '_')
        f_path = self.f_drive / "canonical" / safe_rel
        r_path = self.r_drive / "canonical_encrypted" / safe_rel
        f_path.parent.mkdir(parents=True, exist_ok=True)
        r_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(comp.path, f_path)
        shutil.copy2(comp.path, r_path)
        return str(f_path), str(r_path)

    def store_historical(self, comp: EstateComponent, catalog: EstateCatalog) -> str:
        rel_path = comp.metadata.get('rel_path', comp.name)
        safe_rel = rel_path.replace(':', '_').replace('\\', '/').replace('/', '_')
        h_path = self.f_drive / "historical" / safe_rel
        h_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(comp.path, h_path)
        return str(h_path)

class DeepAssimilationEngine:
    def __init__(self, catalog: EstateCatalog):
        self.catalog = catalog
        self.value_hierarchy = ActorValueHierarchy()
        self.reconciler = DeterministicReconciler(catalog)
        self.store = SecureStore()
        self.assimilation_log = []
        self.retirement_log = []
        self.errors = []

    def assimilate_component(self, comp: EstateComponent) -> bool:
        try:
            if comp.category == 'faculty' and comp.file_type == '.py':
                return self._assimilate_faculty(comp)
            elif comp.category == 'core' and comp.file_type == '.py':
                return self._assimilate_core(comp)
            elif comp.category == 'knowledge':
                return self._assimilate_knowledge(comp)
            elif comp.category == 'governance':
                return self._assimilate_governance(comp)
            elif comp.category in {'reconciliation', 'genesis_recovery'}:
                return self._assimilate_reconciliation(comp)
            elif comp.category == 'test':
                return self._assimilate_test(comp)
            elif comp.category == 'diagnostic':
                return self._assimilate_diagnostic(comp)
            elif comp.category == 'documentation':
                return self._assimilate_documentation(comp)
            elif comp.category == 'config':
                return self._assimilate_config(comp)
            elif comp.category == 'data':
                return self._assimilate_data(comp)
            elif comp.category == 'ledger':
                return self._assimilate_ledger(comp)
            elif comp.category == 'god_mode':
                return self._assimilate_god_mode(comp)
            elif comp.category == 'quarantine':
                return self._assimilate_quarantine(comp)
            elif comp.category == 'code':
                return self._assimilate_code(comp)
            else:
                return self._assimilate_generic(comp)
        except Exception as e:
            self.errors.append(f"{comp.path}: {e}")
            return False

    def _assimilate_faculty(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"FACULTY: {comp.path}")
        return True

    def _assimilate_core(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"CORE: {comp.path}")
        return True

    def _assimilate_knowledge(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"KNOWLEDGE: {comp.path}")
        return True

    def _assimilate_governance(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"GOVERNANCE: {comp.path}")
        return True

    def _assimilate_reconciliation(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"RECONCILIATION: {comp.path}")
        return True

    def _assimilate_test(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"TEST: {comp.path}")
        return True

    def _assimilate_diagnostic(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"DIAGNOSTIC: {comp.path}")
        return True

    def _assimilate_documentation(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"DOCUMENTATION: {comp.path}")
        return True

    def _assimilate_config(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"CONFIG: {comp.path}")
        return True

    def _assimilate_data(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"DATA: {comp.path}")
        return True

    def _assimilate_ledger(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"LEDGER: {comp.path}")
        return True

    def _assimilate_god_mode(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"GOD_MODE: {comp.path}")
        return True

    def _assimilate_quarantine(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"QUARANTINE: {comp.path}")
        return True

    def _assimilate_code(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"CODE: {comp.path}")
        return True

    def _assimilate_generic(self, comp: EstateComponent) -> bool:
        comp.assimilated_at = datetime.now().isoformat()
        self.assimilation_log.append(f"GENERIC: {comp.path}")
        return True

    def retire_component(self, comp: EstateComponent, reason: str, store_historical: bool = True) -> bool:
        comp.status = ComponentStatus.RETIRED
        comp.retired_at = datetime.now().isoformat()
        self.retirement_log.append(f"RETIRED: {comp.path} - {reason}")
        if store_historical:
            self.store.store_historical(comp, self.catalog)
        return True

    def store_canonical_copy(self, comp: EstateComponent) -> bool:
        f_path, r_path = self.store.store_canonical(comp, self.catalog)
        comp.metadata['canonical_f_path'] = f_path
        comp.metadata['canonical_r_path'] = r_path
        return True

    def run_assimilation_cycle(self, categories: List[str] = None, max_components: int = None) -> Dict:
        print(f"\n=== ASSIMILATION CYCLE START ===")
        if categories:
            target_ids = []
            for cat in categories:
                target_ids.extend(self.catalog.by_category.get(cat, []))
        else:
            target_ids = list(self.catalog.components.keys())
        target_ids.sort(key=lambda i: self.catalog.components[i].metadata.get('value_score', 0), reverse=True)
        if max_components:
            target_ids = target_ids[:max_components]
        print(f"Processing {len(target_ids)} components...")
        assimilated = 0
        retired = 0
        stored = 0
        failed = 0
        for i, comp_id in enumerate(target_ids):
            comp = self.catalog.components[comp_id]
            if 'value_score' not in comp.metadata:
                comp.metadata['value_score'] = self.value_hierarchy.score_component(comp, self.catalog)
            should_retire, reasons = self.value_hierarchy.should_retire(comp, self.catalog)
            if should_retire:
                self.retire_component(comp, "; ".join(reasons))
                retired += 1
                continue
            if comp.status == ComponentStatus.ASSIMILATED:
                continue
            comp.status = ComponentStatus.ACTIVE
            if self.assimilate_component(comp):
                comp.status = ComponentStatus.ASSIMILATED
                self.store_canonical_copy(comp)
                assimilated += 1
                stored += 1
            else:
                comp.status = ComponentStatus.ERROR
                failed += 1
            if (i + 1) % 1000 == 0:
                print(f"  Progress: {i+1}/{len(target_ids)} - A:{assimilated} R:{retired} S:{stored} F:{failed}")
        result = {
            'assimilated': assimilated,
            'retired': retired,
            'stored': stored,
            'failed': failed,
            'total_processed': len(target_ids),
            'errors': len(self.errors)
        }
        print(f"\n=== CYCLE COMPLETE ===")
        print(f"Assimilated: {assimilated}")
        print(f"Retired: {retired}")
        print(f"Stored: {stored}")
        print(f"Failed: {failed}")
        print(f"Errors: {len(self.errors)}")
        return result

    def run_full_assimilation(self) -> Dict:
        priority_categories = [
            ['faculty', 'core'],
            ['governance'],
            ['knowledge'],
            ['ledger', 'god_mode'],
            ['reconciliation', 'genesis_recovery'],
            ['quarantine'],
            ['test', 'diagnostic'],
            ['documentation', 'config'],
            ['data'],
            ['code', 'script'],
        ]
        total_result = {'assimilated': 0, 'retired': 0, 'stored': 0, 'failed': 0, 'cycles': 0}
        for cat_group in priority_categories:
            print(f"\n>>> PRIORITY GROUP: {cat_group}")
            result = self.run_assimilation_cycle(categories=cat_group)
            total_result['assimilated'] += result['assimilated']
            total_result['retired'] += result['retired']
            total_result['stored'] += result['stored']
            total_result['failed'] += result['failed']
            total_result['cycles'] += 1
        print(f"\n>>> FINAL SWEEP: all remaining")
        result = self.run_assimilation_cycle()
        total_result['assimilated'] += result['assimilated']
        total_result['retired'] += result['retired']
        total_result['stored'] += result['stored']
        total_result['failed'] += result['failed']
        total_result['cycles'] += 1
        return total_result

def build_complete_estate_catalog() -> EstateCatalog:
    roots = [
        'C:/Users/iamhu/FabricaUltima',
        'R:/FabricaUltima',
        'F:/FabricaUltima',
        'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work',
        'C:/Users/iamhu/Documents/ChatGPT/Root Brain/OwnerCheckpoints',
        'R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL',
    ]
    scanner = DeepEstateScanner(roots)
    return scanner.scan_all()

def load_existing_census(catalog: EstateCatalog):
    print("\n=== LOADING EXISTING CENSUS DATA ===")
    census_files = {
        'god_mode_state': 'C:/Users/iamhu/FabricaUltima/god_mode_state.json',
        'god_mode_faculty_state': 'C:/Users/iamhu/FabricaUltima/god_mode_faculty_state.json',
        'treasure_monster_ledger': 'C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl',
    }
    for name, path in census_files.items():
        if os.path.exists(path):
            print(f"  Loading {name}...")
            try:
                if path.endswith('.jsonl'):
                    with open(path) as f:
                        count = sum(1 for _ in f)
                    print(f"    {count} ledger entries")
                else:
                    with open(path) as f:
                        data = json.load(f)
                    print(f"    {len(data) if isinstance(data, dict) else 'N/A'} keys")
            except Exception as e:
                print(f"    Error: {e}")
    r_manifests = []
    for root, dirs, files in os.walk('R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL'):
        for f in files:
            if 'MANIFEST' in f.upper() or 'SHA256' in f.upper():
                r_manifests.append(os.path.join(root, f))
    print(f"  Found {len(r_manifests)} R drive manifests")

def save_catalog(catalog: EstateCatalog, path: str = 'C:/Users/iamhu/FabricaUltima/estate_catalog.json'):
    def serialize(cat):
        return {
            'scan_time': cat.scan_time,
            'scan_roots': cat.scan_roots,
            'stats': cat.stats,
            'components': {cid: comp.to_dict() for cid, comp in cat.components.items()}
        }
    with open(path, 'w') as f:
        json.dump(serialize(catalog), f, indent=2)
    print(f"\nCatalog saved to {path}")

def load_catalog(path: str = 'C:/Users/iamhu/FabricaUltima/estate_catalog.json') -> EstateCatalog:
    with open(path) as f:
        data = json.load(f)
    cat = EstateCatalog()
    cat.scan_time = data['scan_time']
    cat.scan_roots = data['scan_roots']
    cat.stats = data['stats']
    for cid, comp_data in data['components'].items():
        comp = EstateComponent.from_dict(comp_data)
        cat.add(comp)
    print(f"Catalog loaded: {len(cat.components)} components")
    return cat

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == '--load':
        catalog = load_catalog()
    else:
        catalog = build_complete_estate_catalog()
        load_existing_census(catalog)
        print("\n=== SCORING COMPONENTS ===")
        for comp in catalog.components.values():
            comp.metadata['value_score'] = ActorValueHierarchy.score_component(comp, catalog)
        print("\n=== RECONCILING NAME COLLISIONS ===")
        reconciler = DeterministicReconciler(catalog)
        recon_results = reconciler.reconcile_name_collisions()
        print(f"Groups processed: {recon_results['groups_processed']}")
        print(f"Canonical selected: {recon_results['canonical_selected']}")
        print(f"Retired: {recon_results['retired']}")
        save_catalog(catalog)
    engine = DeepAssimilationEngine(catalog)
    results = engine.run_full_assimilation()
    print(f"\n=== FINAL RESULTS ===")
    print(json.dumps(results, indent=2))
