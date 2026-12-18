
import os
import json
import hashlib
import re
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Set, Optional, Any
from datetime import datetime


@dataclass
class EstateComponent:
    path: str
    name: str
    category: str
    subcategory: str
    file_type: str
    size: int
    hash: str
    metadata: Dict = field(default_factory=dict)
    assimilated: bool = False
    retired: bool = False
    supersedes: List[str] = field(default_factory=list)
    superseded_by: List[str] = field(default_factory=list)
    value_score: float = 0.0


@dataclass
class EstateCatalog:
    components: Dict[str, EstateComponent] = field(default_factory=dict)
    by_category: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_subcategory: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    by_hash: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    stats: Dict = field(default_factory=dict)
    scan_time: str = ""

    def add(self, comp: EstateComponent):
        self.components[comp.path] = comp
        self.by_category[comp.category].append(comp.path)
        self.by_subcategory[comp.subcategory].append(comp.path)
        self.by_hash[comp.hash].append(comp.path)

    def get_duplicates(self) -> Dict[str, List[str]]:
        return {h: paths for h, paths in self.by_hash.items() if len(paths) > 1}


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
    ]

    def __init__(self, roots: List[str]):
        self.roots = roots
        self.catalog = EstateCatalog()
        self.skip_dirs = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', 'env',
                          'cache', 'pruned', '.pytest_cache', 'dist', 'build', '.cache',
                          'node_modules', '.pnpm'}
        self.skip_exts = {'.pyc', '.pyo', '.pyd', '.so', '.dll', '.exe', '.class',
                          '.o', '.a', '.lib', '.obj', '.bin', '.dat', '.postimage'}

    def categorize(self, rel_path: str, root: str) -> tuple:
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

    def compute_hash(self, path: str) -> str:
        try:
            hasher = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    hasher.update(chunk)
            return hasher.hexdigest()[:16]
        except:
            return "error"

    def scan_root(self, root: str) -> int:
        count = 0
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in self.skip_dirs]
            for f in filenames:
                ext = os.path.splitext(f)[1].lower()
                if ext in self.skip_exts:
                    continue
                full_path = os.path.join(dirpath, f)
                try:
                    stat = os.stat(full_path)
                    if stat.st_size > 50_000_000:
                        continue
                    rel_path = os.path.relpath(full_path, root)
                    category, subcategory = self.categorize(rel_path, root)
                    file_hash = self.compute_hash(full_path)
                    comp = EstateComponent(
                        path=full_path,
                        name=f,
                        category=category,
                        subcategory=subcategory,
                        file_type=ext,
                        size=stat.st_size,
                        hash=file_hash,
                        metadata={
                            'root': root,
                            'rel_path': rel_path,
                            'mtime': stat.st_mtime,
                            'dir_depth': rel_path.count(os.sep)
                        }
                    )
                    self.catalog.add(comp)
                    count += 1
                    if count % 10000 == 0:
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
            'categories': {cat: len(paths) for cat, paths in self.catalog.by_category.items()},
            'subcategories': {cat: len(paths) for cat, paths in self.catalog.by_subcategory.items()},
            'file_types': {},
            'duplicate_groups': len(self.catalog.get_duplicates()),
            'total_duplicates': sum(len(p) - 1 for p in self.catalog.get_duplicates().values())
        }
        for comp in self.catalog.components.values():
            self.catalog.stats['file_types'][comp.file_type] =                 self.catalog.stats['file_types'].get(comp.file_type, 0) + 1
        print(f"\n=== SCAN COMPLETE ===")
        print(f"Total files: {total}")
        print(f"Categories: {len(self.catalog.by_category)}")
        print(f"Duplicate groups: {self.catalog.stats['duplicate_groups']}")
        print(f"Total duplicate files: {self.catalog.stats['total_duplicates']}")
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

    @classmethod
    def score_component(cls, comp: EstateComponent, catalog: EstateCatalog) -> float:
        score = 0.0
        category_scores = {
            'faculty': 0.9,
            'core': 0.85,
            'knowledge': 0.8,
            'governance': 0.75,
            'reconciliation': 0.7,
            'test': 0.6,
            'diagnostic': 0.55,
            'script': 0.5,
            'documentation': 0.45,
            'config': 0.4,
            'data': 0.35,
            'checkpoint': 0.3,
            'dependency': 0.1,
            'cache': 0.05,
            'binary': 0.1,
            'log': 0.05,
            'other': 0.2,
            'code': 0.5,
        }
        score += category_scores.get(comp.category, 0.2)
        if 'FabricaUltima' in comp.path and 'work' not in comp.path:
            score += 0.2
        dup_group = catalog.by_hash.get(comp.hash, [])
        if len(dup_group) > 1:
            earliest = min(dup_group, key=lambda p: catalog.components[p].metadata.get('mtime', 0))
            if comp.path != earliest:
                score -= 0.3
        if 'node_modules' in comp.path or 'BOUNTY' in comp.path:
            score -= 0.5
        mtime = comp.metadata.get('mtime', 0)
        age_days = (datetime.now().timestamp() - mtime) / 86400
        if age_days < 30:
            score += 0.1
        elif age_days > 365:
            score -= 0.1
        return max(0.0, min(1.0, score))

    @classmethod
    def should_retire(cls, comp: EstateComponent, catalog: EstateCatalog) -> tuple:
        reasons = []
        if comp.category == 'dependency':
            return True, ["External dependency - not part of sovereign estate"]
        if comp.category == 'cache':
            return True, ["Cache file - regenerated on demand"]
        dup_group = catalog.by_hash.get(comp.hash, [])
        if len(dup_group) > 1:
            best = max(dup_group, key=lambda p: cls.score_component(catalog.components[p], catalog))
            if comp.path != best:
                return True, [f"Duplicate of higher-value component: {best}"]
        if comp.category == 'reconciliation' and comp.subcategory in {'root_m001', 'root_r', 'shadow'}:
            pattern = re.search(r'(R\d+)', comp.name)
            if pattern:
                r_num = int(pattern.group(1))
                newer_runs = [p for p in catalog.by_category.get('reconciliation', [])
                             if any(f'R{r_num + i}' in catalog.components[p].name for i in range(1, 5))]
                if newer_runs:
                    return True, [f"Superseded by newer reconciliation runs"]
        if comp.category == 'binary':
            return True, ["Build artifact - not source"]
        if comp.category == 'log':
            return True, ["Runtime log - not source"]
        return False, []


class DeepAssimilationEngine:
    def __init__(self, catalog: EstateCatalog, god_mode, system):
        self.catalog = catalog
        self.god_mode = god_mode
        self.system = system
        self.value_hierarchy = ActorValueHierarchy()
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
            elif comp.category == 'reconciliation':
                return self._assimilate_reconciliation(comp)
            elif comp.category == 'test':
                return self._assimilate_test(comp)
            elif comp.category == 'documentation':
                return self._assimilate_documentation(comp)
            elif comp.category == 'config':
                return self._assimilate_config(comp)
            elif comp.category == 'data':
                return self._assimilate_data(comp)
            elif comp.category == 'code':
                return self._assimilate_code(comp)
            else:
                return self._assimilate_generic(comp)
        except Exception as e:
            self.errors.append(f"{comp.path}: {e}")
            return False

    def _assimilate_faculty(self, comp: EstateComponent) -> bool:
        try:
            from Core.autonomous_integration import CapabilitySpec, CapabilityType
            cap_name = comp.name.replace('.py', '').replace('_', '-')
            spec = CapabilitySpec(
                name=f"faculty.{cap_name}",
                type=CapabilityType.FACULTY,
                description=f"Faculty implementation from {comp.path}",
                input_types=["any"],
                output_types=["any"],
                metadata={'source_path': comp.path, 'hash': comp.hash}
            )
            self.system.bus.emit('capability.discovered', {
                'spec': spec.__dict__,
                'source': 'deep_assimilation'
            })
        except:
            pass
        comp.assimilated = True
        self.assimilation_log.append(f"Faculty: {comp.path}")
        return True

    def _assimilate_core(self, comp: EstateComponent) -> bool:
        try:
            from Core.autonomous_integration import CapabilitySpec, CapabilityType
            cap_name = comp.name.replace('.py', '').replace('_', '-')
            spec = CapabilitySpec(
                name=f"core.{cap_name}",
                type=CapabilityType.CORE,
                description=f"Core component from {comp.path}",
                input_types=["any"],
                output_types=["any"],
                metadata={'source_path': comp.path, 'hash': comp.hash}
            )
            self.system.bus.emit('capability.discovered', {
                'spec': spec.__dict__,
                'source': 'deep_assimilation'
            })
        except:
            pass
        comp.assimilated = True
        self.assimilation_log.append(f"Core: {comp.path}")
        return True

    def _assimilate_knowledge(self, comp: EstateComponent) -> bool:
        try:
            with open(comp.path, 'r', encoding='utf-8') as f:
                if comp.file_type == '.json':
                    data = json.load(f)
                elif comp.file_type == '.jsonl':
                    data = [json.loads(line) for line in f if line.strip()]
                else:
                    data = f.read()
            from Core.semantics import Observation
            from Core.content_store import ContentKey
            import hashlib
            subject = comp.name.replace(comp.file_type, '')
            if isinstance(data, dict):
                material = data
            elif isinstance(data, list):
                material = {'entries': data}
            else:
                material = {'content': data}
            material_json = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
            sha256 = hashlib.sha256(material_json).hexdigest()
            key = ContentKey(sha256, len(material_json))
            obs = Observation(
                subject=subject,
                material=material,
                source="deep_assimilation",
                reporting={"auto_assimilated": "true", "category": comp.subcategory}
            )
            if hasattr(self.system, 'librarian') and self.system.librarian:
                self.system.librarian.index_observation(obs, key)
            comp.assimilated = True
            self.assimilation_log.append(f"Knowledge: {comp.path}")
            return True
        except Exception as e:
            self.errors.append(f"Knowledge assimilate {comp.path}: {e}")
            return False

    def _assimilate_governance(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Governance: {comp.path}")
        return True

    def _assimilate_reconciliation(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Reconciliation: {comp.path}")
        return True

    def _assimilate_test(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Test: {comp.path}")
        return True

    def _assimilate_documentation(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Documentation: {comp.path}")
        return True

    def _assimilate_config(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Config: {comp.path}")
        return True

    def _assimilate_data(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Data: {comp.path}")
        return True

    def _assimilate_code(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Code: {comp.path}")
        return True

    def _assimilate_generic(self, comp: EstateComponent) -> bool:
        comp.assimilated = True
        self.assimilation_log.append(f"Generic: {comp.path}")
        return True

    def retire_component(self, comp: EstateComponent, reason: str) -> bool:
        comp.retired = True
        self.retirement_log.append(f"RETIRED: {comp.path} - {reason}")
        return True

    def run_assimilation_cycle(self, categories: List[str] = None, max_components: int = None) -> Dict:
        print(f"\n=== ASSIMILATION CYCLE START ===")
        if categories:
            target_paths = []
            for cat in categories:
                target_paths.extend(self.catalog.by_category.get(cat, []))
        else:
            target_paths = list(self.catalog.components.keys())
        target_paths.sort(key=lambda p: self.catalog.components[p].metadata.get('value_score', 0), reverse=True)
        if max_components:
            target_paths = target_paths[:max_components]
        print(f"Processing {len(target_paths)} components...")
        assimilated = 0
        retired = 0
        failed = 0
        for i, path in enumerate(target_paths):
            comp = self.catalog.components[path]
            if 'value_score' not in comp.metadata:
                comp.metadata['value_score'] = self.value_hierarchy.score_component(comp, self.catalog)
            should_retire, reasons = self.value_hierarchy.should_retire(comp, self.catalog)
            if should_retire:
                self.retire_component(comp, "; ".join(reasons))
                retired += 1
                continue
            if comp.assimilated:
                continue
            if self.assimilate_component(comp):
                assimilated += 1
            else:
                failed += 1
            if (i + 1) % 1000 == 0:
                print(f"  Progress: {i+1}/{len(target_paths)} - A:{assimilated} R:{retired} F:{failed}")
        result = {
            'assimilated': assimilated,
            'retired': retired,
            'failed': failed,
            'total_processed': len(target_paths),
            'errors': len(self.errors)
        }
        print(f"\n=== CYCLE COMPLETE ===")
        print(f"Assimilated: {assimilated}")
        print(f"Retired: {retired}")
        print(f"Failed: {failed}")
        print(f"Errors: {len(self.errors)}")
        return result

    def run_full_assimilation(self) -> Dict:
        priority_categories = [
            ['faculty', 'core'],
            ['knowledge'],
            ['governance'],
            ['test', 'diagnostic'],
            ['documentation', 'config'],
            ['data'],
            ['code', 'script'],
            ['reconciliation'],
        ]
        total_result = {'assimilated': 0, 'retired': 0, 'failed': 0, 'cycles': 0}
        for cat_group in priority_categories:
            print(f"\n>>> PRIORITY GROUP: {cat_group}")
            result = self.run_assimilation_cycle(categories=cat_group)
            total_result['assimilated'] += result['assimilated']
            total_result['retired'] += result['retired']
            total_result['failed'] += result['failed']
            total_result['cycles'] += 1
        print(f"\n>>> FINAL SWEEP: all remaining")
        result = self.run_assimilation_cycle()
        total_result['assimilated'] += result['assimilated']
        total_result['retired'] += result['retired']
        total_result['failed'] += result['failed']
        total_result['cycles'] += 1
        return total_result
