# Deep Estate Assimilation - Streaming/Fluid Version
import os, json, hashlib, re, shutil
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Tuple, Optional
from datetime import datetime
from enum import Enum

CHECKPOINT_DIR = Path('C:/Users/iamhu/FabricaUltima/checkpoints')
CHECKPOINT_DIR.mkdir(exist_ok=True)
# === R002 RESEARCH INTEGRATION ===
import sys
sys.path.insert(0, r'C:\\Users\\iamhu\\FabricaUltima\\Core')
try:
    from scm_faculty import SCMFctl
    from vicreg_monitor import VICRegMonitor
    from gadfly_counterexamples import GadflyCounterexampleSuite
    R002_AVAILABLE = True
except ImportError:
    R002_AVAILABLE = False
    SCMFctl = None
    VICRegMonitor = None
    GadflyCounterexampleSuite = None


MEM_LIMIT_BYTES = 3 * 1024 * 1024 * 1024  # 3GB chunk limit (guard fires promptly)  # 5GB chunk memory limit for restart (bounded per chunk; reduces restart frequency)


class MemoryLimitRestart(Exception):
    """Raised when process memory exceeds the chunk limit; caller should restart with resume=True."""
    pass


class ComponentStatus(Enum):
    ACTIVE = 'active'
    ASSIMILATED = 'assimilated'
    RETIRED = 'retired'
    QUARANTINED = 'quarantined'
    DUPLICATE = 'duplicate'
    ERROR = 'error'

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
    drive: str = ''
    scan_time: str = ''

    def to_dict(self):
        d = asdict(self)
        d['status'] = self.status.value
        return d

    @classmethod
    def from_dict(cls, d):
        d = d.copy()
        d['status'] = ComponentStatus(d['status'])
        return cls(**d)

class StreamingAssimilationEngine:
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
    CATEGORY_PRIORITY = {
        'faculty': 0.95, 'core': 0.9, 'governance': 0.85, 'knowledge': 0.8,
        'reconciliation': 0.75, 'test': 0.65, 'diagnostic': 0.6, 'script': 0.55,
        'documentation': 0.5, 'config': 0.45, 'data': 0.4, 'code': 0.5,
        'checkpoint': 0.35, 'dependency': 0.15, 'cache': 0.05, 'binary': 0.1,
        'log': 0.05, 'quarantine': 0.3, 'genesis_recovery': 0.4,
        'ledger': 0.6, 'god_mode': 0.65, 'other': 0.2,
    }

    def __init__(self, f_drive='F:\\FabricaUltima', r_drive='R:\\FabricaUltima', fast_mode=False):
        self.f_drive = Path(f_drive)
        self.r_drive = Path(r_drive)
        self.fast_mode = fast_mode
        self.f_drive.mkdir(parents=True, exist_ok=True)
        self.r_drive.mkdir(parents=True, exist_ok=True)
        (self.f_drive / 'canonical').mkdir(exist_ok=True)
        (self.f_drive / 'historical').mkdir(exist_ok=True)
        (self.r_drive / 'canonical_encrypted').mkdir(exist_ok=True)
        (self.r_drive / 'historical').mkdir(exist_ok=True)
        self.seen_hashes: Dict[str, str] = {}
        self.seen_names: Dict[str, List[str]] = defaultdict(list)
        self._processed_rels: set = set()  # scan cursor: rel_paths already processed (for efficient resume)
        self.components: Dict[str, EstateComponent] = {}
        self.stats = {
            'scanned': 0, 'stored_f': 0, 'stored_r': 0, 'deduped': 0,
            'retired': 0, 'errors': 0,
            'by_category': defaultdict(int),
            'by_drive': defaultdict(int)
        }
        self.census_priors = self._load_census_priors()
        self.checkpoint_interval = 100  # tight checkpoint interval to bound memory accumulation window (was 1000)

        # R002 Research Integration
        self._r002_available = R002_AVAILABLE
        self._scm = SCMFctl() if R002_AVAILABLE else None
        self._vicreg = VICRegMonitor(self._scm) if R002_AVAILABLE else None
        self._gadfly = GadflyCounterexampleSuite() if R002_AVAILABLE else None
        self._vector_cache = {}  # path -> vectors

    def _load_census_priors(self) -> Dict:
        priors = {}
        for name, path in [
            ('god_mode_state', 'C:/Users/iamhu/FabricaUltima/god_mode_state.json'),
            ('god_mode_faculty_state', 'C:/Users/iamhu/FabricaUltima/god_mode_faculty_state.json')
        ]:
            if os.path.exists(path):
                try:
                    with open(path) as f:
                        priors[name] = json.load(f)
                except:
                    pass
        ledger_path = 'C:/Users/iamhu/FabricaUltima/treasure_monster_ledger.jsonl'
        if os.path.exists(ledger_path):
            priors['treasure_monster_ledger'] = []
            with open(ledger_path) as f:
                for line in f:
                    try:
                        priors['treasure_monster_ledger'].append(json.loads(line))
                    except:
                        pass
        print(f'Loaded census priors: {list(priors.keys())}')
        return priors

    def categorize(self, rel_path: str, root: str) -> Tuple[str, str]:
        for pattern, cat, sub in self.CATEGORY_PATTERNS:
            if re.match(pattern, rel_path, re.IGNORECASE):
                return cat, sub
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
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    h.update(chunk)
            return h.hexdigest()
        except Exception as e:
            return f'error:{e}'

    def get_drive(self, path: str) -> str:
        if path.startswith('R:\\') or path.startswith('R:/'):
            return 'R:'
        elif path.startswith('F:\\') or path.startswith('F:/'):
            return 'F:'
        elif path.startswith('C:\\') or path.startswith('C:/'):
            return 'C:'
        return 'unknown'

    def score_component(self, comp: EstateComponent) -> float:
        score = self.CATEGORY_PRIORITY.get(comp.category, 0.2)
        if 'FabricaUltima' in comp.path and 'work' not in comp.path and 'quarantine' not in comp.path:
            score += 0.15
        if comp.drive == 'R:' and 'ROOT_GENESIS' not in comp.path:
            score += 0.1
        if comp.drive == 'F:' and 'Objects' not in comp.path:
            score += 0.05
        if comp.sha256 in self.seen_hashes:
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
        if comp.category in ('faculty', 'core') and 'god_mode_faculty_state' in self.census_priors:
            score += 0.1
        if comp.category in ('knowledge', 'ledger', 'god_mode') and 'god_mode_state' in self.census_priors:
            score += 0.1
        return max(0.0, min(1.0, score))

    def should_retire(self, comp: EstateComponent) -> Tuple[bool, List[str]]:
        reasons = []
        if comp.category == 'dependency':
            return True, ['External dependency - not part of sovereign estate']
        if comp.category == 'cache':
            return True, ['Cache file - regenerated on demand']
        if comp.category == 'binary':
            return True, ['Build artifact - not source']
        if comp.category == 'log':
            return True, ['Runtime log - not source']
        if comp.sha256 in self.seen_hashes:
            canonical = self.components[self.seen_hashes[comp.sha256]]
            if self.score_component(canonical) > self.score_component(comp):
                return True, [f'Content duplicate of higher-value component: {canonical.path}']
        if comp.category == 'reconciliation' and comp.subcategory in {'root_m001', 'root_r', 'shadow'}:
            if re.search(r'(R\d+)', comp.name):
                return True, ['Legacy reconciliation run - superseded']
        return False, []

    def store_to_drives(self, comp: EstateComponent) -> Tuple[str, str]:
        rel = comp.metadata.get('rel_path', comp.name)
        safe = rel.replace(':', '_').replace('\\', '/').replace('/', '_')
        f_path = self.f_drive / 'canonical' / safe
        r_path = self.r_drive / 'canonical_encrypted' / safe
        f_path.parent.mkdir(parents=True, exist_ok=True)
        r_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(comp.path, f_path)
        shutil.copy2(comp.path, r_path)
        self.stats['stored_f'] += 1
        self.stats['stored_r'] += 1
        return str(f_path), str(r_path)

    def store_historical(self, comp: EstateComponent) -> str:
        rel = comp.metadata.get('rel_path', comp.name)
        safe = rel.replace(':', '_').replace('\\', '/').replace('/', '_')
        h_path = self.f_drive / 'historical' / safe
        h_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(comp.path, h_path)
        return str(h_path)

    def process_file(self, full_path: str, root: str, rel_path: str) -> Optional[EstateComponent]:
        try:
            stat = os.stat(full_path)
            if stat.st_size > 100_000_000:
                return None
            ext = os.path.splitext(full_path)[1].lower()
            if ext in {'.pyc', '.pyo', '.pyd', '.so', '.dll', '.exe', '.class',
                       '.o', '.a', '.lib', '.obj', '.bin', '.dat', '.postimage',
                       '.git', '.bundle', '.hc', '.zip'}:
                return None
            cat, sub = self.categorize(rel_path, root)
            fhash = self.compute_sha256(full_path)
            if fhash.startswith('error:'):
                self.stats['errors'] += 1
                print(f"  [DEBUG] hash error")
                return None
            drive = self.get_drive(full_path)
            cid = f'{drive}_{hashlib.md5(full_path.encode()).hexdigest()[:12]}'
            comp = EstateComponent(
                id=cid, path=full_path, name=os.path.basename(full_path),
                category=cat, subcategory=sub, file_type=ext, size=stat.st_size,
                sha256=fhash,
                metadata={'root': root, 'rel_path': rel_path,
                          'mtime': stat.st_mtime, 'dir_depth': rel_path.count(os.sep)},
                drive=drive, scan_time=datetime.now().isoformat()
            )
            comp.metadata['value_score'] = self.score_component(comp)
            self.stats['scanned'] += 1
            self.stats['by_category'][cat] += 1
            self.stats['by_drive'][drive] += 1

            # CONTENT DEDUP - QUALIFIED (R002 Research Integration)
            qualified = True
            dedup_reason = "exact_hash"
            canon_id = None
            canon = None
            match_type = "exact_hash"  # "exact_hash" or "structural"
            
            # Check 1: Exact hash match (fast path)
            if fhash in self.seen_hashes:
                canon_id = self.seen_hashes[fhash]
                canon = self.components[canon_id]
                match_type = "exact_hash"
            
            # Check 2: Structural equivalence across different hashes (qualified path)
            elif not self.fast_mode and self._r002_available and self._can_extract_vectors(comp, None):
                vec_comp = self._extract_vectors(comp, full_path)
                if vec_comp:
                    # Pre-filter: same category, very similar size (within 10%)
                    candidates = []
                    for existing_id, existing_comp in self.components.items():
                        if existing_comp.status.name in ('ASSIMILATED', 'CANONICAL'):
                            if existing_comp.category == comp.category:
                                size_ratio = max(comp.size, existing_comp.size) / max(1, min(comp.size, existing_comp.size))
                                if size_ratio <= 1.1:  # Very strict size filter
                                    candidates.append((existing_id, existing_comp))
                    
                    # Limit to top 3 candidates max
                    candidates = candidates[:3]
                    
                    for existing_id, existing_comp in candidates:
                        if self._can_extract_vectors(comp, existing_comp):
                            vec_existing = self._extract_vectors(existing_comp, existing_comp.path)
                            if vec_existing:
                                # Quick vector similarity check before expensive SCM
                                try:
                                    import numpy as np
                                    v1 = np.array(vec_comp, dtype=np.float32).flatten()
                                    v2 = np.array(vec_existing, dtype=np.float32).flatten()
                                    if v1.shape == v2.shape and v1.size > 0:
                                        # Cosine similarity quick check
                                        dot = np.dot(v1, v2)
                                        norm1 = np.linalg.norm(v1)
                                        norm2 = np.linalg.norm(v2)
                                        if norm1 > 0 and norm2 > 0:
                                            cos_sim = dot / (norm1 * norm2)
                                            if cos_sim < 0.95:  # Must be very similar
                                                continue
                                except:
                                    pass  # Fall through to SCM
                                
                                scm_result = self._scm.verify_challenge_a(vec_comp, vec_existing)
                                if scm_result.equivalent and scm_result.distinction_preserved:
                                    # VICReg collapse check
                                    vicreg_comp = self._scm.vicreg_stats(vec_comp)
                                    vicreg_existing = self._scm.vicreg_stats(vec_existing)
                                    if not vicreg_comp['collapsed'] and not vicreg_existing['collapsed']:
                                        # Gadfly qualification
                                        gadfly_result = self._run_gadfly_qualification(vec_comp, vec_existing)
                                        if gadfly_result['qualified']:
                                            canon_id = existing_id
                                            canon = existing_comp
                                            qualified = True
                                            dedup_reason = "qualified_structural_equivalence"
                                            match_type = "structural"
                                            break
            
            if canon_id and qualified:
                if comp.metadata['value_score'] > canon.metadata['value_score']:
                    # New component is better - swap canonical
                    if match_type == "exact_hash":
                        self.seen_hashes[fhash] = cid
                    self.components[cid] = comp
                    canon.status = ComponentStatus.DUPLICATE
                    canon.superseded_by.append(cid)
                    comp.supersedes.append(canon_id)
                    self.store_historical(canon)
                    self.stats['deduped'] += 1
                    self.stats['retired'] += 1
                    print(f'  [QUALIFIED DEDUP] Swapped canonical: {comp.path} > {canon.path} ({dedup_reason})')
                    f_path, r_path = self.store_to_drives(comp)
                    comp.metadata['canonical_f_path'] = f_path
                    comp.metadata['canonical_r_path'] = r_path
                    comp.status = ComponentStatus.ASSIMILATED
                else:
                    # Existing canonical is better - retire new component
                    comp.status = ComponentStatus.DUPLICATE
                    comp.superseded_by.append(canon_id)
                    canon.supersedes.append(cid)
                    self.store_historical(comp)
                    self.stats['deduped'] += 1
                    self.stats['retired'] += 1
                    print(f'  [QUALIFIED DEDUP] Duplicate retired: {comp.path} == {canon.path} ({dedup_reason})')
                return comp
            
            # No qualified match - new canonical
            self.seen_hashes[fhash] = cid
            self.components[cid] = comp
            self.seen_names[comp.name].append(cid)

            should_retire, reasons = self.should_retire(comp)
            if should_retire:
                comp.status = ComponentStatus.RETIRED
                comp.retired_at = datetime.now().isoformat()
                self.store_historical(comp)
                self.stats['retired'] += 1
                print(f'  [RETIRED] {comp.path} - {"; ".join(reasons)}')
                return comp

            comp.status = ComponentStatus.ASSIMILATED
            comp.assimilated_at = datetime.now().isoformat()
            f_path, r_path = self.store_to_drives(comp)
            comp.metadata['canonical_f_path'] = f_path
            comp.metadata['canonical_r_path'] = r_path
            return comp
        except Exception as e:
            self.stats['errors'] += 1
            return None

    def scan_root_streaming(self, root: str) -> int:
        count = 0
        skip = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', 'env',
                'cache', 'pruned', '.pytest_cache', 'dist', 'build', '.cache', 'Objects', 'openai-math.git'}
        store_roots = {str(self.f_drive / 'canonical'), str(self.f_drive / 'historical'),
                       str(self.r_drive / 'canonical_encrypted')}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip
                           and os.path.join(dirpath, d) not in store_roots]
            for f in filenames:
                full = os.path.join(dirpath, f)
                rel = os.path.relpath(full, root)
                if rel in self._processed_rels:
                    continue  # scan cursor: skip already-processed (resumed) files - no re-process/re-dedup/re-log
                self.process_file(full, root, rel)
                count += 1
                if count % 1000 == 0:
                    print(f'  [{root}] Scanned: {count} | F: {self.stats["stored_f"]} R: {self.stats["stored_r"]} Dedup: {self.stats["deduped"]} Ret: {self.stats["retired"]} Err: {self.stats["errors"]}')
                if count % 25 == 0:  # FREQUENT memory guard (every 25 new files) - bounds memory promptly (was firing every 100, overshooting to 7.5GB)
                    try:
                        import psutil
                        _rss = psutil.Process().memory_info().rss
                        if _rss > MEM_LIMIT_BYTES:
                            raise MemoryLimitRestart(f'RSS {_rss} > {MEM_LIMIT_BYTES} (frequent 25-file check) at count {count}')
                    except ImportError:
                        pass
                if count % self.checkpoint_interval == 0:
                    self._vector_cache.clear()  # bound memory: clear per-file vector cache at each checkpoint
                    import gc as _gc; _gc.collect()  # release accumulated garbage
                    self.save_checkpoint(f'scan_{root.replace(":", "").replace("/", "_").replace("\\", "_")}')
                    # Memory guard: if RSS exceeds limit, stop this chunk and signal caller to restart with resume=True
                    try:
                        import psutil
                        _rss = psutil.Process().memory_info().rss
                        if _rss > MEM_LIMIT_BYTES:
                            raise MemoryLimitRestart(f'RSS {_rss} > {MEM_LIMIT_BYTES} at count {count}')
                    except ImportError:
                        pass  # psutil not available; rely on checkpoint_interval only
        return count

    def resolve_name_collisions_streaming(self):
        print('\n=== RESOLVING NAME COLLISIONS (streaming) ===')
        resolved = 0
        for name, ids in self.seen_names.items():
            if len(ids) <= 1:
                continue
            comps = [self.components[i] for i in ids if i in self.components
                     and self.components[i].status in (ComponentStatus.ACTIVE, ComponentStatus.ASSIMILATED)]
            if len(comps) <= 1:
                continue
            comps.sort(key=lambda c: c.metadata.get('value_score', 0), reverse=True)
            canon = comps[0]
            canon.canonical_path = canon.path
            for comp in comps[1:]:
                if comp.sha256 == canon.sha256:
                    comp.status = ComponentStatus.DUPLICATE
                    comp.superseded_by.append(canon.id)
                    canon.supersedes.append(comp.id)
                    self.store_historical(comp)
                    self.stats['deduped'] += 1
                    self.stats['retired'] += 1
                else:
                    comp.canonical_path = canon.path
                    print(f'  [NAME COLLISION] {name}: canon={canon.path}, variant={comp.path}')
            resolved += 1
            if resolved % 500 == 0:
                print(f'  Resolved {resolved} name collision groups...')
        print(f'Name collisions resolved: {resolved}')

    def save_checkpoint(self, phase: str):
        data = {
            'phase': phase,
            'timestamp': datetime.now().isoformat(),
            'stats': dict(self.stats),
            'seen_hashes': dict(self.seen_hashes),
            'seen_names': dict(self.seen_names),
            'components': {cid: c.to_dict() for cid, c in self.components.items()}
        }
        path = CHECKPOINT_DIR / f'checkpoint_{phase}_latest.json'
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
        print(f'  [CHECKPOINT] {phase} saved')

    def load_checkpoint(self, phase: str) -> bool:
        path = CHECKPOINT_DIR / f'checkpoint_{phase}_latest.json'
        if not path.exists():
            return False
        with open(path) as f:
            data = json.load(f)
        self.stats = data.get('stats', self.stats)
        self.seen_hashes = data.get('seen_hashes', {})
        self.seen_names = defaultdict(list, data.get('seen_names', {}))
        for cid, cd in data.get('components', {}).items():
            self.components[cid] = EstateComponent.from_dict(cd)
        print(f'  [RESUME] Loaded {phase}: {len(self.components)} components, {len(self.seen_hashes)} hashes')
        self._processed_rels = {c.metadata.get('rel_path', '') for c in self.components.values()}  # scan cursor for efficient resume
        return True

    
    # === R002 Helper Methods ===
    
    def _can_extract_vectors(self, comp1, comp2) -> bool:
        """Check if both components have extractable vector representations."""
        if not self._r002_available:
            return False
        ext1 = os.path.splitext(comp1.path)[1].lower()
        if comp2 is None:
            return ext1 in {'.json', '.py', '.txt', '.md', '.yaml', '.yml', '.toml', '.csv'}
        ext2 = os.path.splitext(comp2.path)[1].lower()
        vector_exts = {'.py', '.json', '.yaml', '.yml', '.toml', '.md', '.txt', '.csv'}
        return ext1 in vector_exts and ext2 in vector_exts
    
    def _extract_vectors(self, comp, file_path) -> list[list[int]] | None:
        """Extract vector representation from a file."""
        cache_key = comp.id
        if cache_key in self._vector_cache:
            return self._vector_cache[cache_key]
        
        try:
            # Try to load as JSON with embedding/vectors
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read(10000)  # Limit read
            
            import json
            data = json.loads(content)
            if isinstance(data, dict):
                vecs = data.get('vectors') or data.get('embedding') or data.get('embeddings')
                if vecs and isinstance(vecs, list) and all(isinstance(v, list) for v in vecs):
                    # Convert to integers if possible
                    int_vecs = []
                    for v in vecs:
                        int_vecs.append([int(x) if isinstance(x, (int, float)) else hash(str(x)) % 1000 for x in v])
                    self._vector_cache[cache_key] = int_vecs
                    if len(self._vector_cache) > 400:  # bound cache size to prevent memory growth
                        self._vector_cache.clear()
                    return int_vecs
        except Exception:
            pass
        
        # Fallback: simple text-based vectors (hash trigrams)
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read(5000)
            vecs = self._text_to_vectors(text)
            self._vector_cache[cache_key] = vecs
            if len(self._vector_cache) > 400:  # bound cache size to prevent memory growth
                self._vector_cache.clear()
            return vecs
        except Exception:
            return None
    
    def _text_to_vectors(self, text: str) -> list[list[int]]:
        """Convert text to simple integer vectors for structural comparison."""
        # Create overlapping trigram vectors
        trigrams = [text[i:i+3] for i in range(len(text)-2)]
        # Hash trigrams to integers, group into vectors of dim 4
        dim = 4
        vectors = []
        for i in range(0, len(trigrams), dim):
            chunk = trigrams[i:i+dim]
            if len(chunk) == dim:
                vec = [hash(t) % 10000 for t in chunk]
                vectors.append(vec)
        return vectors if vectors else [[0,0,0,0]]
    
    def _run_gadfly_qualification(self, vec_a: list, vec_b: list) -> dict:
        """Run Gadfly counterexample suite to test if representations are truly indistinguishable."""
        # Test Challenge 1: Equivalent geometry ≠ identical coordinates
        scm_result = self._scm.verify_challenge_a(vec_a, vec_b)
        
        # Test Challenge 2: Positive-pair agreement (collapse)
        vicreg_a = self._scm.vicreg_stats(vec_a)
        vicreg_b = self._scm.vicreg_stats(vec_b)
        
        # Test Challenge 3: Geometry ≠ canonical identity (cyclic permutation)
        if len(vec_a) >= 4:
            perm = list(range(1, len(vec_a))) + [0]
            scm_perm = self._scm.verify_challenge_c(vec_a, perm)
            perm_equiv = scm_perm.equivalent
        else:
            perm_equiv = False
        
        # Qualification: indistinguishable if ALL challenges fail to distinguish
        # i.e., they pass as equivalent AND no counterexample distinguishes them
        # Actually: we QUALIFY dedup if they are genuinely the SAME
        # Counterexamples OPPOSE the claim "these are different"
        
        if scm_result.equivalent and scm_result.distinction_preserved:
            # Same structure, distinctions preserved - they're genuinely equivalent representations
            return {'qualified': True, 'reason': 'structurally_equivalent_distinctions_preserved'}
        
        if vicreg_a['collapsed'] or vicreg_b['collapsed']:
            # One is collapsed - cannot distinguish meaningfully
            return {'qualified': False, 'reason': 'vicreg_collapse_cannot_distinguish'}
        
        # Default: not qualified for deduplication beyond exact hash
        return {'qualified': False, 'reason': 'gadfly_insufficient_evidence'}


def run_streaming(self, roots: List[str], resume: bool = False):
        if resume:
            for root in roots:
                phase = f'scan_{root.replace(":", "").replace("/", "_").replace("\\", "_")}'
                if self.load_checkpoint(phase):
                    break
        for root in roots:
            if os.path.exists(root):
                print(f'\n>>> SCANNING {root} (streaming)')
                count = self.scan_root_streaming(root)
                print(f'  Completed {root}: {count} files')
            else:
                print(f'  Root not found: {root}')
        self.resolve_name_collisions_streaming()
        self.save_checkpoint('complete')
        print(f'\n=== STREAMING ASSIMILATION COMPLETE ===')
        print(f'Scanned: {self.stats["scanned"]} | F: {self.stats["stored_f"]} | R: {self.stats["stored_r"]} | Dedup: {self.stats["deduped"]} | Retired: {self.stats["retired"]} | Err: {self.stats["errors"]}')
        print(f'Categories: {dict(self.stats["by_category"])} | Drives: {dict(self.stats["by_drive"])}')
        return self.stats

if __name__ == '__main__':
    roots = [
        'C:/Users/iamhu/FabricaUltima',
        'R:/FabricaUltima',
        'F:/FabricaUltima',
        'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work',
        'C:/Users/iamhu/Documents/ChatGPT/Root Brain/OwnerCheckpoints',
        'R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL',
    ]
    engine = StreamingAssimilationEngine()
    run_streaming(engine, roots, resume=True)
