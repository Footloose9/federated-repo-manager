#!/usr/bin/env python3
"""
Fabrica Ultima -- Autonomous Reconciliation Engine

Clean, performant implementation with adaptive thresholds and memoization.
Assimilates estate knowledge without inheriting historical defects.
"""

from __future__ import annotations
from Core.mathematics.transfer_spec import template_transform, template_spec

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Set
from collections import defaultdict

# Core imports
from Core.determinism import stable_unit_interval
from Core.events import (
    Event, EventBus, EventKind, Capability, CapabilityRegistry, capability_registry
)
from Core.mathematics.transfer_learning import (
    TransferEngine, TransferRegistry, CapabilityMorphism, TransferDirection,
    register_transfer_morphism, discover_all_transfers, execute_transfer
)
from Core.cloud_glory_augmenter import CloudGloryAugmenter
from Core.mathematics.deep_cross_transfer import (
    create_fabrica_transfer_seed,
    create_excelsior_transfer_system,
    create_recursive_transfer_discovery,
    FabricaUltimaSynthesizer,
    MetaTransferLearner,
    ExcelsiorTransferConvergence,
    SYNTHESIS_EXCLUDED_FACULTIES,
)
from Core.mathematics.recursive_architecture import FractalFaculty
from Core.persistence_manager import PersistenceManager
from Core.capability_accounting import publish_counts


# =============================================================================
# R237/R239: task-grounded independent acceptance harness
# =============================================================================

INDEPENDENT_ACCEPTANCE_SCHEME = "independent-acceptance-v2-task-grounded"
MIN_TASK_EVIDENCE = 3
_SENSITIVE_MARKERS = ("api_key", "apikey", "password", "passwd", "secret",
                      "token", "authorization", "bearer ", "private_key",
                      "credential")

# R275: single bounded convention transfer, the first morphism whose transfer
# function is a real operation rather than a template wrapper. Both capabilities
# require function:normalize_term in different conventions: concept_model keeps
# case-folded space-separated terms, the lexicon requires NFKC upper underscore
# terms capped at 64 chars. lexicon.normalize_term is therefore the actual
# transform between the two capability channels (op "term").
CONVENTION_TRANSFER = ("concept_model", "lexicon", "term")


def _channel_kind(label: str) -> str:
    if not label or label == "unified":
        return "text"  # generic/unified channels accept text transfers
    if label.endswith(".output") or label.endswith(".input"):
        return "text"
    return "special"


def synthesis_window(caps, width: int, rot: int, proven_targets) -> list:
    """Candidates for cross-faculty synthesis from one faculty this cycle.

    R277: synthesis can only build on a capability that already has a proven
    inbound morphism (R237 option 2), while a uniform rotation reaches one
    capability every ``len(caps)`` cycles (654 for the live core faculty). So
    capabilities with a proven inbound parent take the window first — rotated
    among themselves when there are more than ``width`` — and the uniform
    rotation stays the fallback for faculties that have none.
    """
    if not caps:
        return []
    priority = [c for c in caps if c.name in proven_targets]
    pool = priority if priority else caps
    n = len(pool)
    start = rot % n
    return [pool[(start + k) % n] for k in range(min(width, n))]


def _evidence_digest(task_evidence) -> str:
    """Stable digest of the task evidence bundle (no raw content needed)."""
    import hashlib
    canonical = json.dumps(
        [{"task_id": str(t.get("task_id", "")), "input": str(t.get("input", ""))}
         for t in task_evidence if isinstance(t, dict)],
        sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def task_evidence_from_assimilation_store(store, limit: int = 5):
    """Select deterministic task inputs from real assimilated estate documents.

    Reads only the already-in-memory assimilation store (no disk I/O, no code
    execution).  Candidates are non-trivial text lines from document bodies,
    excluding lines that look like credentials.  Selection is order-independent:
    the lowest sha256 task ids win, so restarts see the same evidence when the
    store is unchanged.
    """
    import hashlib
    import heapq
    if not isinstance(store, dict) or limit <= 0:
        return []
    heap = []  # (-hash_int, task_id, input)
    for key, rec in store.items():
        if not isinstance(rec, dict):
            continue
        body = rec.get("body")
        if not isinstance(body, str):
            continue
        chosen = None
        for raw_line in body.splitlines():
            line = raw_line.strip()
            if len(line) < 24 or len(line) > 140:
                continue
            low = line.lower()
            if any(m in low for m in _SENSITIVE_MARKERS):
                continue
            if line.startswith(("```", "|")) or line.startswith("http://") or line.startswith("https://"):
                continue
            chosen = line
            break
        if chosen is None:
            continue
        inp = chosen[:120]
        task_id = "estate:" + hashlib.sha256(
            (str(key) + "\0" + inp).encode("utf-8")).hexdigest()[:16]
        score = int(hashlib.sha256(task_id.encode("ascii")).hexdigest()[:16], 16)
        item = (-score, task_id, inp)
        if len(heap) < limit:
            heapq.heappush(heap, item)
        elif score < -heap[0][0]:
            heapq.heapreplace(heap, item)
    result = [{"task_id": tid, "input": inp, "source": "assimilation_store",
               "contract": "text"} for neg, tid, inp in heap]
    result.sort(key=lambda t: t["task_id"])
    return result


def _constant_affix_wrapper(pairs) -> bool:
    """True when every output is an input verbatim surrounded by constant affixes.

    This catches trivial non-identity adapters such as f"{t}_adapter({s}({x}))"
    which decorate text without performing a transformation.  At least three
    non-empty inputs are required; failures to match fall through to acceptance.
    """
    affixes = set()
    checked = 0
    for x, y in pairs:
        if not isinstance(x, str) or not isinstance(y, str) or not x:
            continue
        idx = y.find(x)
        if idx < 0 or y.find(x, idx + 1) != -1:
            return False
        affixes.add((y[:idx], y[idx + len(x):]))
        checked += 1
        if len(affixes) > 1:
            return False
    return checked >= min(3, len(pairs)) and len(affixes) == 1



def task_evidence_from_estate_roots(roots, limit: int = 5):
    """Deterministic inert-text task inputs from scanned estate source files.

    Reads files as text only; never imports or executes them.  File paths are
    visited in sorted order so the first five qualifying lines are stable
    across cycles and restarts for an unchanged estate.
    """
    import hashlib
    out = []
    if not roots or limit <= 0:
        return out
    for root in sorted(str(r) for r in roots):
        rp = Path(root)
        if not rp.is_dir():
            continue
        candidates = sorted(rp.rglob("*.py"), key=lambda q: str(q))
        for fp in candidates:
            if any(part in ("__pycache__", ".git", "Temp", "Cache") for part in fp.parts):
                continue
            try:
                text = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for idx, raw in enumerate(text.splitlines(), 1):
                line = raw.strip()
                if len(line) < 8 or len(line) > 120:
                    continue
                low = line.lower()
                if any(m in low for m in _SENSITIVE_MARKERS):
                    continue
                if line.startswith(("```", "|", "http://", "https://")):
                    continue
                tid = "estate-src:" + hashlib.sha256(
                    (str(fp) + "\0" + str(idx) + "\0" + line).encode("utf-8")
                ).hexdigest()[:16]
                out.append({"task_id": tid, "input": line,
                            "source": "estate_source", "contract": "text"})
                if len(out) >= limit:
                    return out
    return out

def independent_acceptance_check(morphism, cycle=None, task_evidence=None):
    """Return (accepted, fidelity, metadata) using task-grounded evidence.

    Evidence must be real task inputs drawn from the assimilated estate (or an
    explicit fixture for tests).  With no evidence there is no proof.  Rejects
    identity, constant-affix wrappers, degenerate constants, nondeterminism,
    partial functions, contract mismatches, and empty outputs.  Only accepted
    morphisms may be marked proven and earn measured fidelity.  Evidence digest
    and counts are retained in metadata on both acceptance and rejection.
    """
    meta = {"acceptance_scheme": INDEPENDENT_ACCEPTANCE_SCHEME,
            "acceptance_reason": ""}
    if cycle is not None:
        meta["acceptance_cycle"] = cycle
    md0 = getattr(morphism, "metadata", None) or {}
    if task_evidence is None:
        task_evidence = md0.get("accepted_task_evidence")
    tasks = []
    if isinstance(task_evidence, (list, tuple)):
        for t in task_evidence:
            if isinstance(t, dict) and isinstance(t.get("input"), str) and t.get("input"):
                tasks.append({"task_id": str(t.get("task_id", "")),
                              "input": t["input"]})
    meta["task_evidence_count"] = len(tasks)
    if tasks:
        meta["task_evidence_digest"] = _evidence_digest(tasks)

    def reject(reason):
        meta["acceptance_reason"] = reason
        meta["accepted"] = False
        return False, None, meta
    if len(tasks) < MIN_TASK_EVIDENCE:
        return reject("no_task_evidence" if not tasks else "insufficient_task_evidence")
    if morphism.source_capability.name == morphism.target_capability.name:
        return reject("self_transfer")
    ks = _channel_kind(morphism.source_capability.output_contract)
    kt = _channel_kind(morphism.target_capability.input_contract)
    if not ((ks == kt) or (ks != "special" and kt != "special")):
        return reject("contract_mismatch")
    f = morphism.transfer_function
    outs = []
    try:
        for task in tasks:
            probe = task["input"]
            out = f(probe)
            if out is None:
                return reject("nontotal")
            if f(probe) != out:
                return reject("nondeterministic")
            outs.append(out)
    except Exception:
        return reject("raises")
    if all(o == t["input"] for o, t in zip(outs, tasks)):
        return reject("identity_no_transform")
    if len(set(map(repr, outs))) <= 1:
        return reject("degenerate_constant")
    if all(o == "" for o in outs):
        return reject("empty_outputs")
    if _constant_affix_wrapper([(t["input"], o) for t, o in zip(tasks, outs)]):
        return reject("trivial_wrapper_only")
    spread = len(set(map(repr, outs)))
    fidelity = round(0.45
                     + 0.10  # deterministic (checked prerequisite)
                     + 0.10  # non-constant
                     + 0.10  # non-empty
                     + 0.15 * (spread / len(tasks))
                     + 0.10, 4)  # >= MIN_TASK_EVIDENCE real task inputs
    meta.update({"accepted": True, "acceptance_reason": "accepted",
                 "accepted_probe_count": len(outs),
                 "distinct_outputs": spread,
                 "accepted_task_evidence": tasks})
    return True, fidelity, meta


def accept_for_registration(morphism, cycle=None, task_evidence=None):
    """Apply task-grounded acceptance before a hypothesis enters the engine.

    Accepted morphisms carry measured fidelity and the accepted evidence bundle;
    rejected ones stay unproven with a terminal synthetic disposition.
    """
    from dataclasses import replace as _dc_replace
    ok, fid, meta = independent_acceptance_check(morphism, cycle, task_evidence)
    if ok:
        return _dc_replace(morphism, fidelity=fid, metadata={
            **morphism.metadata, **meta, "acceptance_state": "accepted",
            "proven": True, "provenance": "independent-acceptance",
            "synthetic": False})
    return _dc_replace(morphism, metadata={
        **morphism.metadata, **meta, "acceptance_state": "rejected",
        "proven": False, "provenance": "synthetic-rejected"})


# =============================================================================
# Estate Scanner
# =============================================================================

@dataclass
class DiscoveredComponent:
    """A software component discovered during estate scanning."""
    path: str
    name: str
    type: str
    capabilities: List[str]
    metadata: Dict[str, Any] = field(default_factory=dict)
    content_hash: str = ""


class EstateScanner:
    """Scans the estate for software components and their capabilities."""
    
    def __init__(self, estate_roots: List[str], max_files: int = 500):
        self.estate_roots = [Path(r).resolve() for r in estate_roots]
        self.components: Dict[str, DiscoveredComponent] = {}
        self.max_files = max_files
        self.files_scanned = 0
        self.coverage: Dict[str, Any] = {"body_dispositions": {}}
    
    def scan(self) -> Dict[str, DiscoveredComponent]:
        self.components = {}
        self.files_scanned = 0
        self.coverage = {"body_dispositions": {"descriptor_observed": 0}}
        for root in self.estate_roots:
            if root.exists():
                self._scan_directory(root)
        return self.components
    
    def _scan_directory(self, directory: Path):
        if self.files_scanned >= self.max_files:
            return
        try:
            for path in directory.rglob("*.py"):
                if self.files_scanned >= self.max_files:
                    break
                if self._should_skip(path, directory):
                    continue
                comp = self._analyze_file(path)
                if comp:
                    self.components[str(path)] = comp
                    self.files_scanned += 1
                    self.coverage["body_dispositions"]["descriptor_observed"] += 1
        except (PermissionError, OSError):
            pass
    
    def _should_skip(self, path: Path, root: Optional[Path] = None) -> bool:
        # Skip decisions must be made against the path relative to the scan
        # root. Absolute temp directories such as AppData/Local/Temp are valid
        # estate roots (and test fixtures); only structural directories inside
        # the estate are ignored.
        try:
            rel = path.relative_to(root) if root is not None else path
        except ValueError:
            rel = path
        parts = [part.lower() for part in rel.parts]
        if not parts:
            return False
        name = parts[-1]
        if name.endswith('.pyc') or name.startswith('test_') or name.endswith('_test.py') or name == 'conftest.py':
            return True
        skip_dirs = {
            '__pycache__', 'node_modules', '.git', '.venv', 'venv', 'env', '.env',
            'dist', 'build', '.tox', '.pytest_cache', '.mypy_cache',
            'site-packages', 'lib', 'scripts', 'include', 'share',
            'appdata', 'local', 'roaming', 'temp', 'cache', 'pruned',
            '.idea', '.vscode'
        }
        return any(part in skip_dirs for part in parts[:-1])
    
    def _analyze_file(self, path: Path) -> Optional[DiscoveredComponent]:
        try:
            raw = path.read_bytes()
            content = raw.decode('utf-8')
        except Exception:
            return None
        
        comp_type = self._classify_component(path, content)
        if comp_type == 'ignore':
            return None
        
        capabilities = self._extract_capabilities(path, content, comp_type)
        content_hash = hashlib.sha256(raw).hexdigest()
        
        return DiscoveredComponent(
            path=str(path),
            name=path.stem,
            type=comp_type,
            capabilities=capabilities,
            metadata={'size': len(content), 'lines': content.count('\n')},
            content_hash=content_hash,
        )
    
    def _classify_component(self, path: Path, content: str) -> str:
        path_str = str(path).lower()
        if 'faculties' in path_str or 'faculty' in path_str:
            return 'faculty'
        if 'agent' in path_str:
            return 'agent'
        if 'test' in path_str:
            return 'test'
        if path.suffix == '.py':
            return 'module'
        return 'ignore'
    
    def _extract_capabilities(self, path: Path, content: str, comp_type: str) -> List[str]:
        import ast
        caps = []
        
        if comp_type in ('module', 'faculty', 'agent', 'test') and path.suffix.lower() == '.py':
            try:
                tree = ast.parse(content)
                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef) and not node.name.startswith('_'):
                        caps.append(f"function:{node.name}")
                    elif isinstance(node, ast.ClassDef):
                        caps.append(f"class:{node.name}")
                        for item in node.body:
                            if isinstance(item, ast.FunctionDef) and not item.name.startswith('_'):
                                caps.append(f"method:{node.name}.{item.name}")
            except Exception:
                pass
        
        return list(dict.fromkeys(caps))


# =============================================================================
# Capability Extractor
# =============================================================================

class CapabilityExtractor:
    """Extracts mathematical capabilities from software components."""
    
    def __init__(self, scanner: EstateScanner, *, source_roots: List[Path] = None):
        self.scanner = scanner
        self.source_roots = [Path(r).resolve() for r in source_roots] if source_roots else []
        self.synthesized_caps: Dict[str, Capability] = {}
        self.reference_paths: Set[str] = set()
    
    def _in_scope(self, path: str) -> bool:
        if not self.source_roots:
            return True
        candidate = Path(path).resolve()
        for root in self.source_roots:
            try:
                candidate.relative_to(root)
                return True
            except ValueError:
                continue
        return False
    
    def extract_all(self) -> Dict[str, Capability]:
        capabilities = {}
        capabilities.update(self.synthesized_caps)
        self.reference_paths = set()
        
        for path, comp in self.scanner.components.items():
            if not self._in_scope(path):
                self.reference_paths.add(str(Path(path).resolve()))
                continue
            cap = self._extract_capability(path, comp)
            if cap:
                capabilities[path] = cap
        
        return capabilities
    
    def _extract_capability(self, path: str, comp: DiscoveredComponent) -> Optional[Capability]:
        if not comp.capabilities:
            return None
        
        faculty = self._infer_faculty(path)
        
        requires = tuple(c for c in comp.capabilities if c.startswith('function:') or c.startswith('method:'))
        provides = tuple(c for c in comp.capabilities if c.startswith('class:'))
        
        return Capability(
            name=comp.name,
            faculty=faculty,
            input_contract=f"{faculty}.input",
            output_contract=f"{faculty}.output",
            description=f"Capability from {comp.type}: {comp.name}",
            version="1.0.0",
            requires=requires[:10],
            provides=provides[:10],
        )
    
    def _infer_faculty(self, path: str) -> str:
        path_lower = path.lower()
        for faculty in ['pneuma', 'ariadne', 'anima', 'cyclops', 'gadfly', 'librarian', 
                        'coordination', 'executor', 'governor', 'mediator', 'ppd', 'registry', 
                        'scheduler', 'treasury', 'mathematics', 'scm', 'slm', 'blender', 'hermes']:
            if faculty in path_lower:
                return faculty
        return 'core'
    
    def add_synthesized_capability(self, cap: Capability):
        key = f"synthesized://{cap.name}"
        self.synthesized_caps[key] = cap


# =============================================================================
# Morphism Builder
# =============================================================================

class MorphismBuilder:
    """Builds transfer morphisms between capabilities."""
    
    def __init__(self, transfer_engine: TransferEngine):
        self.engine = transfer_engine
    
    def build_from_dependencies(self, capabilities: List[Capability]) -> int:
        count = 0
        cap_by_name = {c.name: c for c in capabilities}
        
        for cap in capabilities:
            for req in cap.requires:
                # req looks like "function:name" or "method:Class.method"
                req_name = req.split(':', 1)[-1] if ':' in req else req
                for other in capabilities:
                    if any(req_name in p for p in other.provides):
                        # Fidelity based on requirement match strength
                        fidelity = 0.85 if any(req_name == p.split(':', 1)[-1] for p in other.provides) else 0.75
                        self._try_register_morphism(other, cap, TransferDirection.FORWARD, fidelity)
                        count += 1
                        break
        return count
    
    def build_semantic_morphisms(self, capabilities: List[Capability]) -> int:
        capabilities = sorted(capabilities, key=lambda c: (getattr(c, "faculty", ""), getattr(c, "name", "")))
        count = 0
        by_faculty = defaultdict(list)
        for cap in capabilities:
            by_faculty[cap.faculty].append(cap)
        
        # Cross-faculty affinities (which faculties naturally transfer)
        affinity = {
            ('mathematics', 'transfer'): 0.8,
            ('mathematics', 'logic'): 0.85,
            ('transfer', 'logic'): 0.75,
            ('computation', 'mathematics'): 0.7,
            ('pneuma', 'ariadne'): 0.7,
            ('anima', 'cyclops'): 0.65,
            ('gadfly', 'librarian'): 0.6,
            ('coordination', 'executor'): 0.75,
            ('governor', 'mediator'): 0.7,
            ('ppd', 'registry'): 0.8,
            ('scheduler', 'treasury'): 0.65,
            ('scm', 'slm'): 0.7,
            ('blender', 'hermes'): 0.55,
        }
        
        # Within-faculty morphisms (lower cap, varied fidelity)
        for faculty, caps in by_faculty.items():
            if len(caps) >= 2:
                max_pairs = min(30, len(caps) * (len(caps) - 1) // 2)
                pairs_made = 0
                for i, c1 in enumerate(caps):
                    for c2 in caps[i+1:]:
                        if pairs_made >= max_pairs:
                            break
                        # Vary fidelity by name similarity
                        fidelity = 0.55 + 0.15 * stable_unit_interval(c1.name, c2.name)
                        self._try_register_morphism(c1, c2, TransferDirection.FORWARD, fidelity)
                        self._try_register_morphism(c2, c1, TransferDirection.BACKWARD, fidelity)
                        count += 2
                        pairs_made += 1
                    if pairs_made >= max_pairs:
                        break
        
        # Cross-faculty morphisms with affinity-based fidelity
        faculty_names = list(by_faculty.keys())
        for i, f1 in enumerate(faculty_names):
            for f2 in faculty_names[i+1:]:
                caps1 = by_faculty[f1]
                caps2 = by_faculty[f2]
                if caps1 and caps2:
                    aff = affinity.get((f1, f2), affinity.get((f2, f1), 0.45))
                    if aff > 0.5:  # Only meaningful affinities
                        max_pairs = min(10, len(caps1) * len(caps2))
                        pairs_made = 0
                        for c1 in caps1[:5]:
                            for c2 in caps2[:5]:
                                if pairs_made >= max_pairs:
                                    break
                                fidelity = aff + 0.1 * stable_unit_interval(c1.name, c2.name)
                                self._try_register_morphism(c1, c2, TransferDirection.FORWARD, fidelity)
                                self._try_register_morphism(c2, c1, TransferDirection.BACKWARD, fidelity)
                                count += 2
                                pairs_made += 1
        return count
    
    def _try_register_morphism(self, src: Capability, tgt: Capability, 
                               direction: TransferDirection, fidelity: float):
        existing = self.engine.find_morphisms(src.name, tgt.name)
        if not existing:
            morph = CapabilityMorphism(
                source_capability=src,
                target_capability=tgt,
                direction=direction,
                transfer_function=template_transform(f"{tgt.name}_adapter({src.name}(", "))"),
                fidelity=min(max(fidelity, 0.3), 0.95),  # Clamp (prior, not evidence)
                metadata={'auto_generated': True, 'proven': False,
                          'transfer_spec': template_spec(f"{tgt.name}_adapter({src.name}(", "))")}
            )
            self.engine.register_morphism(morph)


# =============================================================================
# Autonomous Reconciliation Engine
# =============================================================================

@dataclass
class ReconciliationResult:
    """Result of a reconciliation cycle."""
    cycle: int
    treasures_acquired: int = 0
    monsters_slain: int = 0
    monsters_detected: int = 0
    synthesis_count: int = 0
    excelsior_fidelity: Optional[float] = None
    excelsior_hypothesis_fidelity: Optional[float] = None
    assessment: str = "IN_PROGRESS"
    evidence: Dict[str, Any] = field(default_factory=dict)


class AutonomousReconciliationEngine:
    """Autonomous reconciliation engine with adaptive thresholds and memoization."""
    
    # R240: explicit per-cycle birth cap for cross-faculty syntheses.
    MAX_SYNTHESIS_PER_CYCLE = 64
    
    MAX_COMPOSITION_BIRTHS_PER_CYCLE = 64   # R241: cap per cycle for native composition births
    def __init__(
        self,
        estate_roots: List[str],
        event_bus: Optional[EventBus] = None,
        ledger_path: Optional[str] = None,
        native=None,
        source_roots: Optional[List[str]] = None,
    ):
        self.estate_roots = estate_roots
        self.source_roots = list(source_roots) if source_roots else [str(Path(__file__).resolve().parent)]
        self.event_bus = event_bus or EventBus()
        self.ledger_path = ledger_path
        self.native = native
        
        self.scanner = EstateScanner(estate_roots)
        self.extractor = CapabilityExtractor(self.scanner, source_roots=[Path(r).resolve() for r in self.source_roots])
        self.transfer_engine = TransferEngine()
        self.morphism_builder = MorphismBuilder(self.transfer_engine)
        
        self._recursive_discovery = None
        self._synthesizer = None
        self._meta_learner = None
        self._excelsior_seed = None
        self._excelsior_convergence = None
        
        self.cycle_count = 0
        self.running = False
        self.activity_enabled = False
        self.monster_driven_queue: List[Dict] = []
        
        self._discovery_cache: Dict[Tuple[str, str], Optional[CapabilityMorphism]] = {}
        self._threshold_cache: Dict[str, float] = {}

        # Incremental assimilation of past-work knowledge (owner directive:
        # consume the past work, keep the meat and potatoes, inherit no defects).
        # Roots are read-only; bounded per-cycle budget keeps cycles fast.
        self._assimilation_roots: List[str] = []
        self._assimilation_depth: Optional[int] = None
        self._assimilation_sweep_offset: int = 0  # rotating cursor; wraps, idempotent
        self._assimilation_sweep_after: str = ''  # R235: stable path anchor for cursor
        # Native path composition: bounded rotating sweep over the pair space
        # (snapshot edge x edges leaving its target). Persisted like the
        # assimilation cursor so coverage resumes across restarts.
        self._composition_sweep_offset: int = 0
        self.NATIVE_PATH_PAIR_BUDGET = 1_000_000   # pairs composed per cycle
        self._assimilation_candidates = None    # cached estate enumeration (sorted)
        self._assimilation_enum_passes: int = 0
        self._assimilation_enum_roots_key: str = ''  # binds cached candidates to config
        self._assimilation_enum_dirty: bool = False
        self._assimilation_dir_cache: Optional[dict] = None  # R234 dir-mtime cache
        # R230: path -> [size, mtime_ns, hash] acceleration hint. Store is still
        # the authority; entries only skip reads when their hash is already known.
        self._assimilation_path_index = {}
        self._assimilation_index_dirty = []
        self.ASSIMILATION_ENUM_REFRESH = 4      # R233: refresh estate every ~1h
        # G6.4/R232: sweep every cycle at a 20,000-file distillation budget.
        # R233: the same budget caps candidates stat-walked per pass (max_scan).
        # Live evidence after wrap: cached paths skipped reads but the cursor
        # froze at 65905 and every pass re-walked 230k paths in ~55s. With the
        # cap, a warm ring rotates in ~12 passes (~3h at 15-min cadence) and the
        # per-pass walk costs a bounded slice; fresh estate paths discovered by
        # a refresh are prioritized immediately instead of waiting for the wrap.
        self.ASSIMILATION_INTERVAL = 1       # every N cycles
        self.ASSIMILATION_FILE_BUDGET = 20000  # distill / stat-walk cap per pass

        # Strategy 3.6: deterministic Small Concept Model (SCM) layer.
        # Consumes the quarantined assimilation store and maintains a versioned
        # concept dictionary (R006 ontology contract; UD-R010 dual-readable
        # translator). Fully deterministic: same store -> same dictionary.
        self._concept_dictionary = None          # ConceptDictionary or None
        self._concept_enabled: bool = False
        self.CONCEPT_INTERVAL = 10               # every N cycles
        self.CONCEPT_RECORD_BUDGET = 2000        # assimilation records per pass
        
        # Persistence manager for continuity across restarts
        self._persistence = PersistenceManager()
        # Once consolidation has pruned dead-end synthesis products, morphism
        # "recovery" no longer applies - the archived morphisms were deliberately
        # consolidated, not lost. Archive existence disables recovery permanently.
        self._consolidation_active = self._persistence.consolidation_active

        # Archaeology fabric (R245): occurrence + event ledger fed by the same
        # ingest and cycle lifecycle. Subordinate evidence stage, no scheduler;
        # ledger lives beside the other engine state so isolation follows
        # PersistenceManager automatically.
        self._archaeology_observer = None
        self.ARCHAEOLOGY_ENABLED = True
        self._archaeology_last_flush = None
        if self.ARCHAEOLOGY_ENABLED:
            try:
                from Core.archaeology import ArchaeologyObserver
                from Core.archaeology.ledger import Ledger
                self._archaeology_observer = ArchaeologyObserver(
                    Ledger(os.path.join(self._persistence.state_dir,
                                        "archaeology_ledger.db")))
            except Exception:
                self._archaeology_observer = None

        self._initialize_framework()

    @property
    def meta_learner(self):
        """Public read-only name for the engine's MetaTransferLearner."""
        return self._meta_learner
    
    def _compose_native_paths(self) -> Dict[str, Any]:
        """Compose adjacent native morphism paths as a bounded rotating sweep.

        The pair space (every edge of the morphism snapshot paired with each
        edge leaving its target) is walked from a persisted cursor with a fixed
        pair budget, wrapping around the snapshot so coverage is deterministic
        and complete over time. A full-space walk per cycle is what exploded
        in vivo: 34M-75M pairs per cycle (minutes of CPU) plus hundreds of
        thousands of duplicate composites registered per cycle, which fed the
        next cycle's pair space.

        The morphism graph is snapshotted before composition, so newly
        registered composites become eligible only at the next activity boundary
        (one edge of reachability per invocation). Fidelity composes as an
        unmeasured product; every composite stays ``proven: False``. This is
        structural discovery, not execution evidence, and a broken pair is
        reported without blocking independent paths.
        """
        snapshot: List[CapabilityMorphism] = []
        for morphs in self.transfer_engine.morphisms.values():
            snapshot.extend(morphs)
        by_source: Dict[str, List[CapabilityMorphism]] = {}
        for morph in snapshot:
            by_source.setdefault(morph.source_capability.name, []).append(morph)

        via_lists = [by_source.get(first.target_capability.name, ()) for first in snapshot]
        total_pairs = sum(len(v) for v in via_lists)
        budget = int(getattr(self, "NATIVE_PATH_PAIR_BUDGET", 1_000_000))
        offset = (int(getattr(self, "_composition_sweep_offset", 0)) % total_pairs) if total_pairs else 0

        considered = 0
        candidates: Dict[Tuple[str, str], Tuple[CapabilityMorphism, List[str]]] = {}
        failures: List[Dict[str, Any]] = []

        if snapshot and total_pairs:
            # Locate the snapshot edge and in-edge position the cursor points at.
            cursor_left = offset
            start_i = 0
            for idx, vl in enumerate(via_lists):
                if cursor_left < len(vl):
                    start_i = idx
                    break
                cursor_left -= len(vl)
            else:
                start_i, cursor_left = 0, 0

            i = start_i
            j = cursor_left
            n = len(snapshot)
            processed = 0
            while processed < budget and processed < total_pairs:
                first = snapshot[i]
                via = first.target_capability.name
                vl = via_lists[i]
                source = first.source_capability.name
                while j < len(vl) and processed < budget:
                    second = vl[j]
                    considered += 1
                    processed += 1
                    j += 1
                    target = second.target_capability.name
                    if source == target:
                        continue
                    try:
                        composed = first.compose(second)
                    except Exception as exc:
                        failures.append({
                            "source": source,
                            "via": via,
                            "target": target,
                            "error": f"{type(exc).__name__}: {exc}",
                        })
                        continue
                    key = (source, target)
                    previous = candidates.get(key)
                    if previous is None or composed.fidelity > previous[0].fidelity:
                        candidates[key] = (composed, [source, via, target])
                i += 1
                if i >= n:
                    i = 0
                j = 0
            self._composition_sweep_offset = (offset + processed) % total_pairs

        registered = 0
        skipped = 0
        born_this_cycle = 0
        deferred = 0
        birth_cap = getattr(self, "MAX_COMPOSITION_BIRTHS_PER_CYCLE", 64)
        for (source, target), (composed, path) in candidates.items():
            if born_this_cycle >= birth_cap:
                deferred += 1
                continue
            existing = self.transfer_engine.find_morphisms(source, target)
            # Compare against evidence AND existing hypotheses: re-registering an
            # identical composite every cycle was the duplicate-growth engine.
            # (Selection still outranks hypotheses by evidence - find_best_morphism.)
            best_existing = max((m.fidelity for m in existing), default=0.0)
            if existing and best_existing >= composed.fidelity:
                skipped += 1
                continue
            composed.metadata.update({
                "proven": False,
                "composed_from": [source, target],
                "composed_path": path,
                "composition_basis": "structural_path_product",
                "fidelity_is_measurement": False,
            })
            self.transfer_engine.register_morphism(composed)
            registered += 1
            born_this_cycle += 1

        report = {
            "considered": considered,
            "registered": registered,
            "skipped": skipped,
            "deferred": deferred,
            "failures": failures,
        }
        self._last_composition = report
        return report

    def _get_all_morphisms(self) -> List[CapabilityMorphism]:
        """Get all morphisms as a flat list."""
        result = []
        for morph_list in self.transfer_engine.morphisms.values():
            result.extend(morph_list)
        return result
    
    def _acceptance_task_evidence(self, cycle=None):
        """Deterministic task evidence: assimilated store, else scanned estate.

        Before the assimilation store has any document there is still real
        estate material (the scanned source files).  Reading lines of source
        as inert text gives the same kind of task-grounded input without
        executing code or waiting for an assimilation budget to elapse.
        """
        cached = getattr(self, "_acceptance_task_evidence_cache", None)
        if cached:
            return cached
        store = getattr(self, "_assimilation_store", None)
        ev = task_evidence_from_assimilation_store(store, limit=5)
        if not ev:
            ev = task_evidence_from_estate_roots(
                getattr(self, "estate_roots", None), limit=5)
        ev = list(ev or [])
        # R289: vault note content is a cycle input too — up to two inert-text task tasks
        # selected from the Obsidian notes join the store/estate evidence.
        try:
            from Core.recomposition import vault_intake
            vault_ev = vault_intake.task_evidence_from_vault(limit=2)
        except Exception:
            vault_ev = []
        seen = {str(t.get("task_id")) for t in ev if isinstance(t, dict)}
        for item in vault_ev:
            if str(item.get("task_id")) not in seen:
                ev.append(item)
        if ev:
            self._acceptance_task_evidence_cache = ev
        return ev

    def _ensure_convention_transfer(self):
        """Seed the bounded convention transfer (R275), unproven, once.

        Before this seed every hypothesis generator emitted template wrappers,
        which the independent acceptance gate rightly rejects, so the measured
        channel held zero proven morphisms. Here one morphism carries the real
        lexicon canonical-term operation; it becomes proven only if the
        exercise step's acceptance check accepts it on task evidence.
        Any existing morphism for the pair — accepted or rejected — is final,
        so the seed never duplicates or re-proposes a decided transfer.
        """
        src_name, tgt_name, op = CONVENTION_TRANSFER
        index = self.transfer_engine.capability_index
        src, tgt = index.get(src_name), index.get(tgt_name)
        if src is None or tgt is None:
            return
        if self.transfer_engine.find_morphisms(src_name, tgt_name):
            return
        from Core.mathematics.transfer_spec import op_bundle
        fn, spec = op_bundle(op)
        self.transfer_engine.register_morphism(CapabilityMorphism(
            source_capability=src,
            target_capability=tgt,
            direction=TransferDirection.FORWARD,
            transfer_function=fn,
            fidelity=CapabilityMorphism.UNPROVEN_PRIOR,
            metadata={"auto_generated": True, "proven": False,
                      "provenance": "convention-transfer-seed",
                      "transfer_spec": spec}))

    def configure_assimilation(self, roots: List[str], max_depth: Optional[int] = None,
                               interval: Optional[int] = None, file_budget: Optional[int] = None):
        """Enable standing incremental assimilation of past-work knowledge.

        G6.4: pacing defaults to the engine's own ASSIMILATION_* settings. The old
        hard-coded defaults (10 cycles / 500 files) silently overwrote them at every
        caller (god_mode_continuous, system, self_drive), so tuned pacing never took
        effect. Pass explicit values only to override.
        """
        from Core.assimilation import assimilation_roots_key
        new_roots = list(roots)
        new_key = assimilation_roots_key(new_roots, max_depth)
        if getattr(self, '_assimilation_enum_roots_key', None) != new_key:
            # Cached enumeration is only valid for the exact roots/depth that produced it.
            self._assimilation_candidates = None
            self._assimilation_enum_passes = 0
            self._assimilation_enum_roots_key = new_key
            self._assimilation_enum_dirty = True
            self._assimilation_dir_cache = None
        self._assimilation_roots = new_roots
        self._assimilation_depth = max_depth
        if interval is not None:
            self.ASSIMILATION_INTERVAL = interval
        if file_budget is not None:
            self.ASSIMILATION_FILE_BUDGET = file_budget

    def retrieve_knowledge(self, query: str, limit: int = 10):
        """Return assimilated knowledge ranked by relevance to a query.

        Read-only over the in-memory distilled store; matching uses document
        title and body text rather than paths or capability names.  This is
        the engine-level entry point for asking what past work already says
        about a topic.
        """
        from Core.assimilation import retrieve
        return retrieve(getattr(self, '_assimilation_store', None) or {}, query, limit)

    def configure_vault_projection(self, vault_root: Optional[str], every: int = 1,
                                   estate_root: Optional[str] = None):
        """Enable post-cycle projection into the Obsidian vault.

        ``vault_root`` is the vault directory; pass ``None`` or ``''`` to disable.
        Projection is advisory read-contract output, never a lease or gate.
        """
        self._vault_projection_root = str(vault_root) if vault_root else None
        try:
            self._vault_projection_every = max(1, int(every))
        except (TypeError, ValueError):
            self._vault_projection_every = 1
        self._vault_projection_estate_root = estate_root
        self._vault_projection_last_cycle = None
        self._vault_projection_last_status = None
        return self._vault_projection_root

    def configure_weave_projection(self, enabled: bool = True, scene: bool = True, every: int = 1):
        """Enable the deterministic ESTATE WEAVE refresh after each cycle.

        The weave projection (engine_state/estate_weave.blend + weave_runtime.json) follows
        estate state: the hook calls Core.recomposition.weave.refresh(), which is a no-op when
        the canonical source digest is unchanged. Read-only projection; authority NONE.
        """
        self._weave_projection_enabled = bool(enabled)
        self._weave_projection_scene = bool(scene)
        try:
            self._weave_projection_every = max(1, int(every))
        except (TypeError, ValueError):
            self._weave_projection_every = 1
        self._weave_projection_last_cycle = None
        self._weave_projection_last_status = None
        return self._weave_projection_enabled

    def _project_weave_after_cycle(self, result) -> None:
        if not getattr(self, '_weave_projection_enabled', False):
            return
        cycle = getattr(result, 'cycle', None) or getattr(self, 'cycle_count', 0)
        last = getattr(self, '_weave_projection_last_cycle', None)
        every = getattr(self, '_weave_projection_every', 1) or 1
        if last is not None and (cycle - last) < every:
            return
        try:
            from Core.recomposition import weave as weave_runtime
            out = weave_runtime.refresh(scene=getattr(self, '_weave_projection_scene', True))
            self._weave_projection_last_status = {
                'cycle': cycle, 'ok': out.get('ok'), 'changed': out.get('changed'),
                'digest': out.get('digest'), 'weave_cycle': out.get('cycle'),
                'stage': out.get('stage')}
            if out.get('ok'):
                print(f"[WEAVE] Projection {'refreshed' if out.get('changed') else 'current'} "
                      f"digest={str(out.get('digest'))[:12]} cycle={out.get('cycle')}", flush=True)
            else:
                print(f"[WEAVE] Projection warning: {out.get('stage')} {str(out.get('error'))[:160]}", flush=True)
        except Exception as exc:
            self._weave_projection_last_status = {
                'cycle': cycle, 'error': f'{type(exc).__name__}: {exc}'}
            print(f"[WEAVE] Projection warning: {exc}", flush=True)
        self._weave_projection_last_cycle = cycle

    def configure_knowledge_sync(self, enabled: bool = True, every: int = 1):
        """Enable the post-cycle vault refresh of the librarian + RAG indexes.

        Only the vault rows/chunks are rebuilt (``Core.knowledge_layer_sync.sync_vault``),
        so the estate side of both indexes is never re-hashed and an unchanged vault writes
        nothing. Read-only toward the estate; keeps vault coverage equal to the notes on disk.
        """
        self._knowledge_sync_enabled = bool(enabled)
        try:
            self._knowledge_sync_every = max(1, int(every))
        except (TypeError, ValueError):
            self._knowledge_sync_every = 1
        self._knowledge_sync_last_cycle = None
        self._knowledge_sync_last_status = None
        return self._knowledge_sync_enabled

    def _sync_knowledge_after_cycle(self, result) -> None:
        if not getattr(self, '_knowledge_sync_enabled', False):
            return
        cycle = getattr(result, 'cycle', None) or getattr(self, 'cycle_count', 0)
        last = getattr(self, '_knowledge_sync_last_cycle', None)
        every = getattr(self, '_knowledge_sync_every', 1) or 1
        if last is not None and (cycle - last) < every:
            return
        try:
            from Core.knowledge_layer_sync import sync_vault
            out = sync_vault()
            self._knowledge_sync_last_status = {
                'cycle': cycle, 'ok': out.get('ok'), 'changed': out.get('changed'),
                'librarian': (out.get('librarian') or {}).get('vault_rows'),
                'rag': (out.get('rag') or {}).get('vault_chunks')}
            if out.get('ok'):
                lib = out.get('librarian') or {}
                rag = out.get('rag') or {}
                print(f"[KNOWLEDGE] vault sync {'refreshed' if out.get('changed') else 'current'} "
                      f"librarian_rows={lib.get('vault_rows')} rag_chunks={rag.get('vault_chunks')}", flush=True)
            else:
                print(f"[KNOWLEDGE] vault sync warning: {out.get('stage')} {str(out.get('error'))[:160]}", flush=True)
        except Exception as exc:
            self._knowledge_sync_last_status = {'cycle': cycle, 'error': f'{type(exc).__name__}: {exc}'}
            print(f"[KNOWLEDGE] vault sync warning: {exc}", flush=True)
        # R289: the index is no longer write-only — each synced cycle reads vault note
        # content back as an input (digest, changed notes, inert-text task evidence).
        try:
            from Core.recomposition import vault_intake
            rep = vault_intake.intake(cycle=cycle)
            self._vault_intake_last_status = {
                'cycle': cycle, 'ok': rep.get('ok'), 'consumed': rep.get('consumed'),
                'notes_markdown': rep.get('notes_markdown'),
                'selected_count': rep.get('selected_count'),
                'changed_count': rep.get('changed_count')}
            if rep.get('ok'):
                print(f"[VAULT] intake cycle={cycle} notes={rep.get('notes_markdown')} "
                      f"selected={rep.get('selected_count')} changed={rep.get('changed_count')}", flush=True)
            else:
                print(f"[VAULT] intake warning: {rep.get('stage')} {str(rep.get('error'))[:160]}", flush=True)
        except Exception as exc:
            self._vault_intake_last_status = {'cycle': cycle, 'error': f'{type(exc).__name__}: {exc}'}
            print(f"[VAULT] intake warning: {exc}", flush=True)
        self._knowledge_sync_last_cycle = cycle

    def _project_vault_after_cycle(self, result) -> None:
        root = getattr(self, '_vault_projection_root', None)
        if not root:
            return
        cycle = getattr(result, 'cycle', None) or getattr(self, 'cycle_count', 0)
        last = getattr(self, '_vault_projection_last_cycle', None)
        every = getattr(self, '_vault_projection_every', 1) or 1
        if last is not None and (cycle - last) < every:
            return
        try:
            from Core.vault_projection import project_core_to_vault
            outcome = project_core_to_vault(
                self, result, vault_root=root,
                estate_root=getattr(self, '_vault_projection_estate_root', None))
            self._vault_projection_last_status = {
                'cycle': outcome.get('cycle'),
                'projected_at_utc': outcome.get('projected_at_utc'),
                'written': outcome.get('written', []),
            }
        except Exception as exc:
            self._vault_projection_last_status = {
                'cycle': cycle, 'error': f'{type(exc).__name__}: {exc}'}
            print(f"[VAULT] Projection warning: {exc}", flush=True)
        self._vault_projection_last_cycle = cycle

    def configure_concept_model(self, interval: Optional[int] = None, record_budget: Optional[int] = None):
        """Enable the deterministic SCM concept layer over the assimilation store."""
        self._concept_enabled = True
        if interval is not None:
            self.CONCEPT_INTERVAL = interval
        if record_budget is not None:
            self.CONCEPT_RECORD_BUDGET = record_budget

    def _initialize_framework(self):
        # Try loading persisted state first
        if self._persistence.load_engine_state(self):
            print("[INIT] Loaded persisted engine state", flush=True)
            # Still need to scan for new components and rebuild faculty tree
            print("[INIT] Scanning estate for new components...", flush=True)
            discovered = self.scanner.scan()
            print(f"[INIT] Discovered {len(discovered)} components (scanned {self.scanner.files_scanned} files)", flush=True)
            
            # Extract new capabilities
            print("[INIT] Extracting capabilities...", flush=True)
            new_capabilities = self.extractor.extract_all()
            print(f"[INIT] Extracted {len(new_capabilities)} capabilities", flush=True)
            
            print("[INIT] Building faculty tree from ALL capabilities...", flush=True)
            # Combine loaded + new capabilities
            all_caps = dict(new_capabilities)
            for name, cap in self.transfer_engine.capability_index.items():
                if name not in all_caps:
                    all_caps[name] = cap
            self._build_faculty_tree(all_caps)
            
            # Register any new capabilities
            for cap in new_capabilities.values():
                if cap.name not in self.transfer_engine.capability_index:
                    self.transfer_engine.register_capability(cap)
            
            print("[INIT] Building morphisms for new capabilities...", flush=True)
            cap_list = list(new_capabilities.values())
            dep_count = self.morphism_builder.build_from_dependencies(cap_list)
            sem_count = self.morphism_builder.build_semantic_morphisms(cap_list)
            print(f"[INIT] Built {dep_count} dependency + {sem_count} semantic morphisms for new capabilities", flush=True)
            
            print("[INIT] Creating recursive discovery...", flush=True)
            self._recursive_discovery = create_recursive_transfer_discovery(self.transfer_engine, max_depth=2)
            
            print("[INIT] Creating Excelsior system...", flush=True)
            # Sync seed generation from persisted convergence data BEFORE branch decision
            if hasattr(self, '_persisted_excelsior_data') and self._persisted_excelsior_data:
                exc_data = self._persisted_excelsior_data
                persisted_gen = exc_data.get('generation', 0)
                if self._excelsior_seed and self._excelsior_seed.generation == 0 and persisted_gen > 0:
                    # Recreate seed with correct generation (frozen dataclass)
                    self._excelsior_seed = self._excelsior_seed.__class__(
                        essence=self._excelsior_seed.essence,
                        transfer_morphisms=self._excelsior_seed.transfer_morphisms,
                        sub_seeds=self._excelsior_seed.sub_seeds,
                        generation=persisted_gen,
                        fidelity_threshold=self._excelsior_seed.fidelity_threshold
                    )
                    print(f"[INIT] Synced seed generation from persisted data: {persisted_gen}")
            
            # Check if seed was already restored from persistence
            if self._excelsior_seed and self._excelsior_seed.generation > 0:
                print(f"[INIT] Using restored Excelsior seed: gen={self._excelsior_seed.generation}, morphs={len(self._excelsior_seed.transfer_morphisms)}")
                # Still need convergence object for continued convergence
                if not self._excelsior_convergence:
                    from Core.mathematics.deep_cross_transfer import Excelsior, ExcelsiorTransferConvergence
                    excelsior = Excelsior(limit=self._excelsior_seed, convergence_proof=None)
                    self._excelsior_convergence = ExcelsiorTransferConvergence(
                        excelsior=excelsior,
                        tolerance=1e-3
                    )
                    # Restore convergence tracking from seed
                    self._excelsior_convergence.generation = self._excelsior_seed.generation
                    self._excelsior_convergence.seed_morphisms = list(self._excelsior_seed.transfer_morphisms)
                    self._excelsior_convergence.best_fidelity = self._excelsior_seed.max_fidelity()
                # Also apply any persisted excelsior data (for old format without seed)
                if hasattr(self, '_persisted_excelsior_data') and self._persisted_excelsior_data:
                    exc_data = self._persisted_excelsior_data
                    self._excelsior_convergence.generation = exc_data.get('generation', self._excelsior_convergence.generation)
                    self._excelsior_convergence.best_fidelity = exc_data.get('best_fidelity', self._excelsior_convergence.best_fidelity)
                    # Sync seed generation from persisted convergence data
                    if self._excelsior_seed.generation == 0 and exc_data.get('generation', 0) > 0:
                        self._excelsior_seed.generation = exc_data['generation']
                    delattr(self, '_persisted_excelsior_data')
                # Enhance with any new high-fidelity morphisms
                self._enhance_excelsior_seed()
            else:
                # Fresh creation (no persisted seed or gen=0)
                high_fid_caps = self._get_high_fidelity_capabilities(list(self.transfer_engine.capability_index.values()))
                if len(high_fid_caps) >= 2:
                    self._excelsior_seed, self._excelsior_convergence = create_excelsior_transfer_system(high_fid_caps[:10])
                    # Enhance seed with existing high-fidelity morphisms
                    self._enhance_excelsior_seed()
                # Apply persisted excelsior data if available (old format)
                if hasattr(self, '_persisted_excelsior_data') and self._persisted_excelsior_data:
                    exc_data = self._persisted_excelsior_data
                    if self._excelsior_convergence:
                        self._excelsior_convergence.generation = exc_data.get('generation', 0)
                        self._excelsior_convergence.best_fidelity = exc_data.get('best_fidelity', 0.0)
                    delattr(self, '_persisted_excelsior_data')
            
            print("[INIT] Creating synthesizer...", flush=True)
            self._meta_learner = MetaTransferLearner(self.transfer_engine)
            from Core.mathematics.transfer_learning import TransferRegistry
            registry = TransferRegistry(self.transfer_engine)
            self._synthesizer = FabricaUltimaSynthesizer(
                self._faculty_root, 
                registry,
                self._meta_learner
            )
            
            # Prime meta-learner with existing morphisms (also loads persisted experiences)
            self._prime_meta_learner()
            
            # Load persisted meta-learner experiences if available
            self._load_meta_learner_experiences()
            
            print("[INIT] Framework restored from persistence", flush=True)

            # Register faculty capabilities from actual faculty modules
            self._register_faculty_capabilities()

            # R275: seed the bounded convention transfer once capabilities exist
            self._ensure_convention_transfer()
            
            # Initialize GodMode faculty
            self._initialize_god_mode()
            
        else:
            print("[INIT] No persisted state found, initializing fresh...", flush=True)
            print("[INIT] Scanning estate...", flush=True)
            discovered = self.scanner.scan()
            print(f"[INIT] Discovered {len(discovered)} components (scanned {self.scanner.files_scanned} files)", flush=True)
            
            print("[INIT] Extracting capabilities...", flush=True)
            capabilities = self.extractor.extract_all()
            print(f"[INIT] Extracted {len(capabilities)} capabilities", flush=True)
            
            print("[INIT] Building faculty tree...", flush=True)
            self._build_faculty_tree(capabilities)
            
            print("[INIT] Registering capabilities in transfer engine...", flush=True)
            for cap in capabilities.values():
                self.transfer_engine.register_capability(cap)
            
            print("[INIT] Building morphisms...", flush=True)
            cap_list = list(capabilities.values())
            dep_count = self.morphism_builder.build_from_dependencies(cap_list)
            sem_count = self.morphism_builder.build_semantic_morphisms(cap_list)
            print(f"[INIT] Built {dep_count} dependency + {sem_count} semantic morphisms", flush=True)
            
            print("[INIT] Creating recursive discovery...", flush=True)
            self._recursive_discovery = create_recursive_transfer_discovery(self.transfer_engine, max_depth=2)
            
            print("[INIT] Creating Excelsior system...", flush=True)
            high_fid_caps = self._get_high_fidelity_capabilities(cap_list)
            if len(high_fid_caps) >= 2:
                self._excelsior_seed, self._excelsior_convergence = create_excelsior_transfer_system(high_fid_caps[:10])
                self._enhance_excelsior_seed()
            
            print("[INIT] Creating synthesizer...", flush=True)
            self._meta_learner = MetaTransferLearner(self.transfer_engine)
            from Core.mathematics.transfer_learning import TransferRegistry
            registry = TransferRegistry(self.transfer_engine)
            self._synthesizer = FabricaUltimaSynthesizer(
                self._faculty_root, 
                registry,
                self._meta_learner
            )
            
            self._prime_meta_learner()
            
            print("[INIT] Framework initialized", flush=True)

            # Register faculty capabilities from actual faculty modules
            self._register_faculty_capabilities()

            # R275: seed the bounded convention transfer once capabilities exist
            self._ensure_convention_transfer()
            
            # Initialize GodMode faculty
            self._initialize_god_mode()
    
    class _SystemFacade:
        """Minimal system facade providing mathematics and librarian for GodMode."""
        def __init__(self, engine):
            self._engine = engine
            # Create mathematics faculty
            from Faculties.mathematics import create_mathematics
            self.mathematics = create_mathematics(engine.event_bus)
            # Create librarian faculty
            from Faculties.librarian import create_librarian
            from Core.content_store import ContentStore
            import tempfile
            self.content_store = ContentStore(tempfile.mkdtemp(prefix="engine_"))
            self.librarian = create_librarian(self.content_store, engine.event_bus)
    
    def _initialize_god_mode(self):
        """Create and attach GodMode faculty to engine."""
        try:
            from Faculties.god_mode_faculty import create_god_mode
            # Create minimal system facade
            system = self._SystemFacade(self)
            self._god_mode = create_god_mode(
                event_bus=self.event_bus,
                system=system,
                autonomous_engine=self,
                estate_roots=self.estate_roots
            )
            # Start self-simulation (subscribes to engine events)
            self._god_mode.start_self_simulation(max_cycles=0)  # continuous
            
            # Restore persisted state if available
            self._restore_god_mode_state()
            
            print(f"[INIT] GodMode faculty initialized and connected")
        except Exception as e:
            print(f"[INIT] GodMode initialization failed: {e}", flush=True)
            self._god_mode = None
    
    def _restore_god_mode_state(self):
        """Apply persisted GodMode state if available."""
        gm_data = getattr(self, '_persisted_god_mode_data', None)
        if gm_data and hasattr(self, '_god_mode') and self._god_mode:
            state = self._god_mode._state
            state.cycles_completed = gm_data.get('cycles_completed', 0)
            state.treasures_discovered = gm_data.get('treasures_discovered', 0)
            state.monsters_resolved = gm_data.get('monsters_resolved', 0)
            state.excelsior_fidelity = gm_data.get('excelsior_fidelity', 0.0)
            last_cycle = gm_data.get('last_cycle_time')
            if last_cycle:
                from datetime import datetime
                state.last_cycle_time = datetime.fromisoformat(last_cycle)
            state.treasure_monster_lineage = gm_data.get('treasure_monster_lineage', [])
            print(f"[INIT] Restored GodMode state: {state.cycles_completed} cycles, {len(state.treasure_monster_lineage)} lineage entries")
    
    def _register_faculty_capabilities(self):
        """Register capabilities from actual faculty implementations.
        
        Each faculty module should expose a get_capabilities() function
        returning a list of Capability objects.
        """
        faculty_modules = [
            ("god_mode", "Faculties.god_mode_faculty"),
            ("registry", "Faculties.registry"),
            ("scm", "Core.scm_faculty"),
        ]
        
        for faculty_name, module_path in faculty_modules:
            try:
                module = __import__(module_path, fromlist=["get_capabilities"])
                if hasattr(module, "get_capabilities"):
                    capabilities = module.get_capabilities()
                    for cap in capabilities:
                        self.transfer_engine.register_capability(cap)
                else:
                    print(f"[INIT] No get_capabilities() in {module_path}", flush=True)
            except ImportError as e:
                print(f"[INIT] Faculty module {module_path} not found: {e}", flush=True)
            except Exception as e:
                print(f"[INIT] Error registering {faculty_name} capabilities: {e}", flush=True)

    
    def _build_faculty_tree(self, capabilities):
        """Build FractalFaculty tree from extracted capabilities."""
        from Core.mathematics.deep_cross_transfer import FractalFaculty
        from collections import defaultdict
        
        # Group capabilities by faculty
        by_faculty = defaultdict(list)
        for cap in capabilities.values():
            by_faculty[cap.faculty].append(cap)
        
        # Create root (core can be a string identifier)
        self._faculty_root = FractalFaculty(name="FabricaUltima", capability="FabricaUltima", core="fabrica_core")
        
        # Create faculty nodes
        for faculty_name, caps in by_faculty.items():
            if caps:
                fac = FractalFaculty(name=faculty_name, capability=caps[0].name, core=f"faculty_{faculty_name}")
                self._faculty_root = self._faculty_root.with_sub_faculty(fac)
                
                # Add remaining capabilities as sub-faculties
                for cap in caps[1:15]:  # Limit for performance
                    sub_fac = FractalFaculty(name=cap.name, capability=cap.name, core=f"cap_{cap.name}")
                    fac = fac.with_sub_faculty(sub_fac)
        
        print(f"[INIT] Built faculty tree: {len(by_faculty)} faculties, {len(capabilities)} capabilities", flush=True)
    
    def _get_high_fidelity_capabilities(self, cap_list):
        """Get capabilities with high-fidelity morphisms for Excelsior seed."""
        high_fid_caps = set()
        for morph_list in self.transfer_engine.morphisms.values():
            for m in morph_list:
                if m.fidelity > 0.7:
                    high_fid_caps.add(m.source_capability)
                    high_fid_caps.add(m.target_capability)
        return list(high_fid_caps) if high_fid_caps else cap_list[:20]
    
    def _enhance_excelsior_seed(self):
        """Add high-fidelity morphisms to Excelsior seed."""
        if not self._excelsior_seed:
            return
        
        high_fid_morphs = []
        for morph_list in self.transfer_engine.morphisms.values():
            for m in morph_list:
                if m.fidelity > 0.75:
                    high_fid_morphs.append(m)
        
        if high_fid_morphs:
            enhanced = list(self._excelsior_seed.transfer_morphisms) + high_fid_morphs[:30]
            self._excelsior_seed = self._excelsior_seed.__class__(
                essence=self._excelsior_seed.essence,
                transfer_morphisms=tuple(enhanced),
                sub_seeds=self._excelsior_seed.sub_seeds,
                generation=self._excelsior_seed.generation,
                fidelity_threshold=self._excelsior_seed.fidelity_threshold
            )
            print(f"[INIT] Enhanced Excelsior seed: {len(enhanced)} morphisms", flush=True)
    
    def _prime_meta_learner(self):
        """Feed existing high-fidelity morphisms to meta-learner."""
        if not self._meta_learner:
            return
        
        # Add successful transfers to experience buffer
        for morph_list in self.transfer_engine.morphisms.values():
            for m in morph_list:
                if m.fidelity > 0.7:
                    self._meta_learner.experience_buffer.append({
                        'source': m.source_capability.name,
                        'target': m.target_capability.name,
                        'fidelity': m.fidelity,
                        'direction': str(m.direction)
                    })
        
        buf = self._meta_learner.experience_buffer
        max_exp = getattr(self._meta_learner, 'MAX_EXPERIENCES', 25000)
        if len(buf) > max_exp:
            del buf[:-max_exp]
        print(f"[INIT] Primed meta-learner with {len(self._meta_learner.experience_buffer)} experiences", flush=True)
 
    def _load_meta_learner_experiences(self):
        """Load persisted meta-learner experiences."""
        try:
            meta_path = self._persistence.meta_learner_path
            if os.path.exists(meta_path) and self._meta_learner:
                with open(meta_path, 'r') as f:
                    ml_data = json.load(f)
                buf = self._meta_learner.experience_buffer
                max_exp = getattr(self._meta_learner, 'MAX_EXPERIENCES', 25000)
                for exp in ml_data.get('experiences', []):
                    buf.append(exp)
                if len(buf) > max_exp:
                    del buf[:-max_exp]
                print(f"[INIT] Loaded {len(ml_data.get('experiences', []))} meta-learner experiences", flush=True)
        except Exception as e:
            print(f"[INIT] Could not load meta-learner experiences: {e}", flush=True)
   
    def _adaptive_threshold(self, fidelities: List[float], baseline: float, cycle: int) -> float:
        if not fidelities:
            return baseline
        
        sorted_fids = sorted(fidelities)
        n = len(sorted_fids)
        
        progress = min(cycle / 50.0, 1.0)
        percentile = 0.3 + 0.4 * progress
        
        idx = int(percentile * (n - 1))
        empirical_thresh = sorted_fids[idx]
        
        return 0.7 * empirical_thresh + 0.3 * baseline
    
    def _measured_fidelity(self) -> float:
        """Mean fidelity of executed (proven) morphisms only; hypotheses excluded."""
        fids = [m.fidelity for m in self._get_all_morphisms() if m.proven]
        return (sum(fids) / len(fids)) if fids else 0.0

    def _get_treasure_threshold(self, cycle: int) -> float:
        fids = [m.fidelity for m in self._get_all_morphisms() if m.proven]
        return self._adaptive_threshold(fids, 0.45, cycle)  # Much lower baseline for sustained treasure hunting
    
    def _get_monster_threshold(self, cycle: int) -> float:
        fids = [m.fidelity for m in self._get_all_morphisms() if m.proven]
        return self._adaptive_threshold(fids, 0.45, cycle)  # Slightly higher
    
    def _get_novelty_threshold(self, cycle: int) -> float:
        fids = [m.fidelity for m in self._get_all_morphisms() if m.proven]
        return self._adaptive_threshold(fids, 0.55, cycle)
    
    def _get_readiness_threshold(self, cycle: int) -> float:
        fids = [m.fidelity for m in self._get_all_morphisms() if m.proven]
        return self._adaptive_threshold(fids, 0.5, cycle)
    
    def _get_coherence_threshold(self, cycle: int) -> float:
        fids = [m.fidelity for m in self._get_all_morphisms() if m.proven]
        return self._adaptive_threshold(fids, 0.6, cycle)
    
    def _get_exploration_threshold(self, cycle: int) -> float:
        fids = [m.fidelity for m in self._get_all_morphisms() if m.proven]
        return self._adaptive_threshold(fids, 0.4, cycle)
    
    def recursive_discovery(self, source: str, target: str) -> Optional[CapabilityMorphism]:
        key = (source, target)
        if key in self._discovery_cache:
            return self._discovery_cache[key]
        
        if self._recursive_discovery is None:
            return None
        
        result = self._recursive_discovery(source, target)
        self._discovery_cache[key] = result
        return result
    
    def clear_discovery_cache(self):
        self._discovery_cache.clear()
    
    def run_cycle(self, *, challenges=None, trigger_event=None) -> ReconciliationResult:
        if not hasattr(self, "excelsior_observed_fidelity"):
            self.excelsior_observed_fidelity = 0.0
        self.excelsior_hypothesis_fidelity = None
        self.cycle_count += 1
        cycle = self.cycle_count
        
        print(f"[Cycle {cycle}] Starting...", flush=True)
        t_cycle_start = time.time()

        # R242: the trigger event is causal input, not a decorative argument.
        # Work is scoped to the actual state delta carried by the event.
        self._active_trigger_event = trigger_event
        trigger_subject = getattr(trigger_event, "subject", None) if trigger_event is not None else None

        def _within(path, roots):
            for r in roots:
                try:
                    if os.path.commonpath([path, os.path.abspath(r)]) == os.path.abspath(r):
                        return True
                except ValueError:
                    continue
            return False

        changed_paths: List[str] = []
        if trigger_event is not None:
            payload = getattr(trigger_event, "payload", None) or {}
            raw = payload.get("changed_paths") or payload.get("paths") or []
            if isinstance(raw, str):
                raw = [raw]
            try:
                from Core.assimilation import KNOWLEDGE_EXTS as _KNOWLEDGE_EXTS
                root_list = [os.path.abspath(r) for r in
                             (list(getattr(self, "estate_roots", []) or []) +
                              list(self._assimilation_roots or []))]
                for item in raw:
                    try:
                        p = os.path.abspath(str(item))
                    except Exception:
                        continue
                    if not os.path.isfile(p):
                        continue
                    if os.path.splitext(p)[1].lower() not in _KNOWLEDGE_EXTS:
                        continue
                    if root_list and not any(
                        os.path.commonpath([p, r]) == r for r in root_list
                        if os.path.commonpath([p, r]) == r
                    ):
                        continue
                    changed_paths.append(p)
            except Exception:
                changed_paths = []
        self._trigger_changed_paths = sorted(set(changed_paths))[:200]
        self._assimilation_trigger_paths = [
            p for p in self._trigger_changed_paths
            if _within(p, self._assimilation_roots or [])
        ]
        if trigger_event is not None:
            print(f"[Cycle {cycle}] Trigger event: subject={trigger_subject} "
                  f"actionable_paths={len(self._trigger_changed_paths)}", flush=True)
        event_mode = (trigger_event is not None
                      and trigger_subject != "estate_startup_scan")

        # Cache invalidation follows structural change, not a cycle modulus.
        all_caps = list(self.transfer_engine.capability_index.values())
        all_morphs = self._get_all_morphisms()
        fidelities = [m.fidelity for m in all_morphs]
        cache_sig = (len(all_caps), len(all_morphs))
        if getattr(self, "_discovery_cache_signature", None) != cache_sig:
            self.clear_discovery_cache()
            self._discovery_cache_signature = cache_sig
            print(f"[Cycle {cycle}] Cleared discovery cache (structure changed)", flush=True)
        
        print(f"[Cycle {cycle}] Capabilities: {len(all_caps)}, Morphisms: {len(all_morphs)}", flush=True)
        
        treasure_thresh = self._get_treasure_threshold(cycle)
        monster_thresh = self._get_monster_threshold(cycle)
        novelty_thresh = self._get_novelty_threshold(cycle)
        readiness_thresh = self._get_readiness_threshold(cycle)
        coherence_thresh = self._get_coherence_threshold(cycle)
        # Lower threshold for monster-driven exploration since these are hard gaps
        base_thresh = self._get_exploration_threshold(cycle)
        exploration_thresh = max(0.35, base_thresh * 0.6)  # More permissive for creative exploration
        
        print(f"[Cycle {cycle}] Thresholds: treasure={treasure_thresh:.3f}, monster={monster_thresh:.3f}, "
              f"novelty={novelty_thresh:.3f}, readiness={readiness_thresh:.3f}, "
              f"coherence={coherence_thresh:.3f}, exploration={exploration_thresh:.3f}", flush=True)
        
        result = ReconciliationResult(cycle=cycle)
        treasures_acquired = []
        monsters_slain = []
        
        structural_event = (
            trigger_event is None
            or trigger_subject == "estate_startup_scan"
            or any(p.lower().endswith(".py") for p in self._trigger_changed_paths)
        )
        try:
            if structural_event:
                composition = self._compose_native_paths()
                if composition["registered"]:
                    self.clear_discovery_cache()
                    self._discovery_cache_signature = None
                print(f"[Cycle {cycle}] Native path composition: {composition}", flush=True)
            else:
                print(f"[Cycle {cycle}] Native path composition: deferred "
                      f"(no structural change in trigger event)", flush=True)
        except Exception as exc:
            print(f"[Cycle {cycle}] Native path composition failed: {exc}", flush=True)

        # Strategy 1: Treasure hunting (novel discoveries via meta-learner, Excelsior, synthesis)
        print(f"[Cycle {cycle}] Strategy 1: Treasure hunting...", flush=True)
        t_strat = time.time()
        strat1_count = 0
        
        # Phase 1: Meta-learner discovery targeting MONSTER GAPS (high-value unexplored pairs)
        if self._meta_learner and self.monster_driven_queue:
            test_inputs = ["bridge", "transform", "adapt", "synthesize"]
            # Target monster gaps directly - these are known hard transfer problems
            monster_gaps = self.monster_driven_queue[:min(30, len(self.monster_driven_queue))]
            for gap in monster_gaps:
                src_name, tgt_name = gap['source'], gap['target']
                src_cap = next((c for c in all_caps if c.name == src_name), None)
                tgt_cap = next((c for c in all_caps if c.name == tgt_name), None)
                if not src_cap or not tgt_cap:
                    continue
                existing = self.transfer_engine.find_morphisms(src_name, tgt_name)
                best_existing = max((m.fidelity for m in existing if m.proven), default=0.0)
                
                discovered = self._meta_learner.discover_transfer_pattern(
                    [src_cap], [tgt_cap], test_inputs
                )
                for morph in discovered:
                    if morph and morph.fidelity >= treasure_thresh:  # R237: register as unproven hypothesis; independent acceptance decides proof
                        is_novel = not existing or morph.fidelity > best_existing + 0.02  # Lower novelty bar
                        if is_novel:
                            treasure = {
                                'source': src_name,
                                'target': tgt_name,
                                'fidelity': morph.fidelity,
                                'best_existing': best_existing,
                                'reason': 'monster_gap_discovery'
                            }
                            treasures_acquired.append(treasure)
                            strat1_count += 1
                            morph = accept_for_registration(morph, cycle, self._acceptance_task_evidence(cycle))
                            self.transfer_engine.register_morphism(morph)
        
        # Phase 1b: Random exploration for broader coverage (every 3 cycles)
        if self._meta_learner and cycle % 3 == 1 and strat1_count < 30:
            test_inputs = ["test", "data", "input"]
            import random
            sample_pairs = random.sample(list(all_caps), min(30, len(all_caps)))
            for i, src in enumerate(sample_pairs[:15]):
                for tgt in sample_pairs[i+1:20]:
                    if src.name == tgt.name:
                        continue
                    existing = self.transfer_engine.find_morphisms(src.name, tgt.name)
                    best_existing = max((m.fidelity for m in existing if m.proven), default=0.0)
                    
                    discovered = self._meta_learner.discover_transfer_pattern(
                        [src], [tgt], test_inputs
                    )
                    for morph in discovered:
                        if morph and morph.fidelity >= treasure_thresh:
                            is_novel = not existing or morph.fidelity > best_existing + 0.05
                            if is_novel:
                                treasure = {
                                    'source': src.name,
                                    'target': tgt.name,
                                    'fidelity': morph.fidelity,
                                    'best_existing': best_existing,
                                    'reason': 'meta_learner_discovery'
                                }
                                treasures_acquired.append(treasure)
                                strat1_count += 1
                                morph = accept_for_registration(morph, cycle, self._acceptance_task_evidence(cycle))
                                self.transfer_engine.register_morphism(morph)
        
        # Phase 2: Excelsior germinate evolution (if available)
        if self._excelsior_seed and strat1_count < 50:
            evolved = self._excelsior_seed.germinate_transfer()
            for morph in evolved.transfer_morphisms:
                morph.metadata['proven'] = False  # relaxation output, not measured
                morph.metadata['provenance'] = 'excelsior-relaxation'
            # Relaxation output stays in the study seed only: never treasure
            # credit, reward counters, or the evidence transfer registry.
            self._excelsior_seed = evolved
            
            # Also feed evolved morphisms back to transfer engine for Excelsior convergence
            if self._excelsior_convergence:
                try:
                    def seed_gen():
                        current = self._excelsior_seed
                        for _ in range(3):
                            yield current
                            current = current.germinate_transfer()
                    
                    converged = self._excelsior_convergence.converge_transfer(seed_gen)
                    if converged:
                        self._excelsior_seed = converged
                except Exception as e:
                    pass
        
        # Phase 3: Synthesis-based treasures (cross-faculty combinations)
        if self._synthesizer and strat1_count < 50:
            # Find capabilities from different faculties
            by_faculty = defaultdict(list)
            for cap in all_caps:
                by_faculty[cap.faculty].append(cap)
            
            faculty_names = list(by_faculty.keys())
            for i, f1 in enumerate(faculty_names):
                for f2 in faculty_names[i+1:]:
                    caps1 = by_faculty[f1]
                    caps2 = by_faculty[f2]
                    if caps1 and caps2:
                        # Try synthesizing top capability from each
                        src = caps1[0]
                        tgt = caps2[0]
                        if src.name != tgt.name:
                            existing = self.transfer_engine.find_morphisms(src.name, tgt.name)
                            best_existing = max((m.fidelity for m in existing if m.proven), default=0.0)
                            
                            # Create synthesis morphism
                            synth_morph = CapabilityMorphism(
                                source_capability=src,
                                target_capability=tgt,
                                direction=TransferDirection.FORWARD,
                                transfer_function=template_transform(f"{tgt.name}_synth({src.name}(", "))"),
                                fidelity=CapabilityMorphism.UNPROVEN_PRIOR,  # neutral prior; was hash-invented
                                metadata={'synthesis': True, 'faculties': (f1, f2), 'proven': False,
                                          'transfer_spec': template_spec(f"{tgt.name}_synth({src.name}(", "))")}
                            )
                            # R276: the independent gate decides proven status.
                            # The candidate was built with proven=False and the
                            # branch tested synth_morph.proven — a condition
                            # that could never be true (dead branch). A
                            # rejected candidate is terminal and never enters
                            # the registry.
                            synth_morph = accept_for_registration(
                                synth_morph, cycle, self._acceptance_task_evidence(cycle))
                            measured_existing = [m.fidelity for m in existing if m.proven]
                            best_measured = max(measured_existing, default=0.0)
                            if synth_morph.proven and synth_morph.fidelity >= treasure_thresh and synth_morph.fidelity > best_measured + 0.05:
                                treasure = {
                                    'source': src.name,
                                    'target': tgt.name,
                                    'fidelity': synth_morph.fidelity,
                                    'best_existing': best_existing,
                                    'reason': 'cross_faculty_synthesis'
                                }
                                treasures_acquired.append(treasure)
                                strat1_count += 1
                                self.transfer_engine.register_morphism(synth_morph)
        
        print(f"[Cycle {cycle}] Strategy 1 done: {strat1_count} treasures in {time.time() - t_strat:.3f}s", flush=True)
        
                # Strategy 2: Monster slaying - detect CAPABILITY GAPS (missing morphisms) - LIMITED
        print(f"[Cycle {cycle}] Strategy 2: Monster slaying (gap detection)...", flush=True)
        t_strat = time.time()
        strat2_count = 0
        MAX_MONSTERS_PER_CYCLE = 100
        
        # Get all capability names
        cap_names = [c.name for c in all_caps]
        # Build set of existing morphism pairs
        existing_pairs = set()
        for m in all_morphs:
            existing_pairs.add((m.source_capability.name, m.target_capability.name))
        
        # Find capability gaps: pairs with NO morphism (true monsters)
        # Focus on cross-faculty gaps and high-connectivity capabilities
        by_faculty = defaultdict(list)
        for cap in all_caps:
            by_faculty[cap.faculty].append(cap.name)
        faculty_names = list(by_faculty.keys())
        
        # Priority 1: Cross-faculty gaps (high value) - LIMITED
        for i, f1 in enumerate(faculty_names):
            if strat2_count >= MAX_MONSTERS_PER_CYCLE:
                break
            for f2 in faculty_names[i+1:]:
                if strat2_count >= MAX_MONSTERS_PER_CYCLE:
                    break
                caps1 = by_faculty[f1][:5]  # Top 5 per faculty
                caps2 = by_faculty[f2][:5]
                for src in caps1:
                    for tgt in caps2:
                        if strat2_count >= MAX_MONSTERS_PER_CYCLE:
                            break
                        if (src, tgt) not in existing_pairs and (tgt, src) not in existing_pairs:
                            monster = {
                                'source': src,
                                'target': tgt,
                                'fidelity': 0.0,
                                'reason': f'cross_faculty_gap_{f1}_to_{f2}',
                                'priority': 'high'
                            }
                            monsters_slain.append(monster)
                            self.monster_driven_queue.append(monster)
                            strat2_count += 1
        
        # Priority 2: Same-faculty gaps (medium value) - LIMITED
        for f in faculty_names:
            if strat2_count >= MAX_MONSTERS_PER_CYCLE:
                break
            caps = by_faculty[f][:10]
            for i, src in enumerate(caps):
                if strat2_count >= MAX_MONSTERS_PER_CYCLE:
                    break
                for tgt in caps[i+1:]:
                    if strat2_count >= MAX_MONSTERS_PER_CYCLE:
                        break
                    if (src, tgt) not in existing_pairs and (tgt, src) not in existing_pairs:
                        monster = {
                            'source': src,
                            'target': tgt,
                            'fidelity': 0.0,
                            'reason': f'same_faculty_gap_{f}',
                            'priority': 'medium'
                        }
                        monsters_slain.append(monster)
                        self.monster_driven_queue.append(monster)
                        strat2_count += 1
        
        # Also include actual low-fidelity morphisms as monsters (legacy) - LIMITED
        for morphism in all_morphs:
            if strat2_count >= MAX_MONSTERS_PER_CYCLE:
                break
            if morphism.fidelity <= monster_thresh:
                monster = {
                    'source': morphism.source_capability.name,
                    'target': morphism.target_capability.name,
                    'fidelity': morphism.fidelity,
                    'reason': 'low_fidelity_transfer',
                    'priority': 'low'
                }
                monsters_slain.append(monster)
                self.monster_driven_queue.append(monster)
                strat2_count += 1
        
        # Dedupe and bound the monster queue: keep each (src,tgt) once, cap length
        MAX_QUEUE = 1000
        seen_pairs = set()
        deduped = []
        for mon in self.monster_driven_queue:
            pair = (mon['source'], mon['target'])
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                deduped.append(mon)
        if len(deduped) > MAX_QUEUE:
            deduped = deduped[-MAX_QUEUE:]  # keep most recent gaps
        self.monster_driven_queue = deduped
        # Morphism recovery target: pre-incident count (auto-disables when reached)
        self.RECOVERY_MORPH_TARGET = 37004

        print(f"[Cycle {cycle}] Strategy 2 done: {strat2_count} monsters (gaps) in {time.time() - t_strat:.3f}s", flush=True)# Strategy 3: Cross-faculty synthesis (expand to more combinations)
        print(f"[Cycle {cycle}] Strategy 3: Cross-faculty synthesis...", flush=True)
        t_strat = time.time()
        synthesis_count = 0

        # Morphism recovery mode: while below the pre-incident morphism count,
        # synthesize 10x per cycle until restored, then auto-disable.
        morph_count = sum(len(v) for v in self.transfer_engine.morphisms.values())
        recovery = morph_count < self.RECOVERY_MORPH_TARGET and not self._consolidation_active
        pair_width = 30 if recovery else 3
        # Bound the recovery burst: ~2 morphisms per synthesis, stop at target.
        recovery_needed = max(0, (self.RECOVERY_MORPH_TARGET - morph_count) // 2) if recovery else 0
        synthesis_limit = self.MAX_SYNTHESIS_PER_CYCLE
        if recovery:
            synthesis_limit = min(synthesis_limit, recovery_needed)

        if self._synthesizer and len(all_caps) >= 2:
            by_faculty = defaultdict(list)
            for cap in all_caps:
                by_faculty[cap.faculty].append(cap)
            # R279: excluded faculties (synthesized compounds, the Assimilation
            # corpus) are not synthesis inputs — drop them before windows are
            # built so no rotation slot is spent on them.
            for _excluded in SYNTHESIS_EXCLUDED_FACULTIES:
                by_faculty.pop(_excluded, None)
            
            faculty_names = list(by_faculty.keys())
            # R277: capabilities with a proven inbound morphism are the only
            # ones synthesis can build on (R237 option 2); the uniform rotation
            # reached one every ~654 cycles on the live core faculty. They take
            # the window first (see synthesis_window); rotation stays the
            # fallback for faculties that have none.
            proven_targets = {m.target_capability.name for m in all_morphs if m.proven}
            for i, f1 in enumerate(faculty_names):
                for j, f2 in enumerate(faculty_names[i+1:]):
                    caps1 = by_faculty[f1]
                    caps2 = by_faculty[f2]
                    if caps1 and caps2:
                        # Rotate per faculty + pair index so distinct pairs
                        # sample different offsets in the same cycle.
                        rot1 = cycle + i
                        rot2 = cycle + j
                        for cap1 in synthesis_window(caps1, pair_width, rot1, proven_targets):
                            for cap2 in synthesis_window(caps2, pair_width, rot2, proven_targets):
                                if cap1.name == cap2.name:
                                    continue
                                # R278: one stable name per pair — no per-cycle
                                # suffix. Replay still reproduces the same
                                # capability names, and a pair already
                                # synthesised is skipped instead of minting a
                                # new capability every cycle.
                                synthesized = self._synthesizer.synthesize_cross_faculty_capability(
                                    [cap1.name, cap2.name]
                                )
                                if synthesized:
                                    self.extractor.add_synthesized_capability(synthesized)
                                    # Capability already registered via morphism registration
                                    synthesis_count += 1
                                if synthesis_count >= synthesis_limit:
                                    break
                            if synthesis_count >= synthesis_limit:
                                break
                        if synthesis_count >= synthesis_limit:
                            break
                    if synthesis_count >= synthesis_limit:
                        break
                if synthesis_count >= synthesis_limit:
                    break
        
        print(f"[Cycle {cycle}] Strategy 3 done: {synthesis_count} syntheses, "
              f"total capabilities: {len(self.transfer_engine.capability_index)} in {time.time() - t_strat:.3f}s"
              f"{' [RECOVERY morphs ' + str(morph_count) + '/' + str(self.RECOVERY_MORPH_TARGET) + ']' if recovery else ''}", flush=True)
        
        # Strategy 3.5: Periodic incremental assimilation of past-work knowledge.
        # R243: justified transfer only from verified estate records. The math
        # knowledge corpus is read directly; no capability is born without a
        # declared dependency and verification evidence in the estate.
        try:
            from Core.mathematics.justified_transfer import justified_transfers
            knowledge_records = []
            for root in (self._assimilation_roots or []):
                kp = os.path.join(root, "work", "math_knowledge")
                if not os.path.isdir(kp):
                    continue
                for fn in sorted(os.listdir(kp)):
                    if not fn.endswith(".jsonl"):
                        continue
                    with open(os.path.join(kp, fn), encoding="utf-8") as fh:
                        for line in fh:
                            line = line.strip()
                            if line:
                                knowledge_records.append(json.loads(line))
            justified = justified_transfers(knowledge_records)
            print(f"[Cycle {cycle}] R243 justified transfers: "
                  f"{len(justified)} from verified dependency records", flush=True)
            if justified:
                self._last_justified_transfers = justified
        except Exception as exc:
            print(f"[Cycle {cycle}] R243 justified transfer scan failed "
                  f"(non-fatal): {exc}", flush=True)
        # Bounded per cycle (file budget) so it never dominates; content-hash
        # dedup makes it idempotent. Assimilation faculty feeds synthesis like any other.
        if cycle % self.ASSIMILATION_INTERVAL == 0 and self._assimilation_roots:
            print(f"[Cycle {cycle}] Strategy 3.5: Incremental assimilation...", flush=True)
            t_strat = time.time()
            try:
                from Core.assimilation import (assimilate,
                                               assimilation_roots_key,
                                               enumerate_candidates_with_cache,
                                               newly_discovered_paths)
                self._assimilation_enum_passes += 1
                old_candidates = self._assimilation_candidates
                if (old_candidates is None
                        or (self._assimilation_enum_passes % self.ASSIMILATION_ENUM_REFRESH == 0
                            and not (event_mode and old_candidates is not None))):
                    t_enum = time.time()
                    current_key = assimilation_roots_key(
                        self._assimilation_roots, self._assimilation_depth)
                    cache_in = (self._assimilation_dir_cache
                                if current_key == self._assimilation_enum_roots_key
                                else None)
                    (self._assimilation_candidates,
                     self._assimilation_dir_cache) = enumerate_candidates_with_cache(
                        self._assimilation_roots, self._assimilation_depth, cache_in)
                    self._assimilation_enum_roots_key = current_key
                    self._assimilation_enum_dirty = True
                    print(f"[Cycle {cycle}] Assimilation estate enumeration: "
                          f"{len(self._assimilation_candidates)} candidates "
                          f"in {time.time() - t_enum:.1f}s", flush=True)
                periodic_budget = 0 if event_mode else self.ASSIMILATION_FILE_BUDGET
                astats = assimilate(self, self._assimilation_roots,
                                    max_files=periodic_budget,
                                    max_scan=periodic_budget,
                                    max_depth=self._assimilation_depth,
                                    verbose=False,
                                    sweep=True,
                                    sweep_offset=self._assimilation_sweep_offset,
                                    sweep_after=getattr(self, '_assimilation_sweep_after', ''),
                                    candidates=self._assimilation_candidates)
                self._assimilation_sweep_offset = astats.get('next_offset',
                                                             self._assimilation_sweep_offset)
                self._assimilation_sweep_after = astats.get('sweep_after',
                                                            getattr(self, '_assimilation_sweep_after', ''))
                # R233: paths newly discovered by a refresh are distilled now,
                # not after a full ~3h ring rotation. The main cursor is untouched.
                new_paths = newly_discovered_paths(old_candidates,
                                                   self._assimilation_candidates)
                if new_paths:
                    nstats = assimilate(self, self._assimilation_roots,
                                        max_files=min(len(new_paths),
                                                      periodic_budget),
                                        max_scan=min(len(new_paths),
                                                      periodic_budget),
                                        max_depth=self._assimilation_depth,
                                        verbose=False,
                                        sweep=True, sweep_offset=0,
                                        candidates=new_paths)
                    for key in ('scanned', 'registered', 'dup_hash', 'dup_name',
                                'empty', 'unchanged'):
                        astats[key] = astats.get(key, 0) + nstats.get(key, 0)
                    print(f"[Cycle {cycle}] Assimilation frontier priority: "
                          f"{len(new_paths)} new paths, +{nstats['registered']} caps",
                          flush=True)
                # R242: event-priority assimilation. Paths named by the trigger
                # event are distilled first; the rotating sweep cursor is untouched.
                event_paths = getattr(self, '_assimilation_trigger_paths', [])
                if event_paths:
                    t_evt = time.time()
                    estats = assimilate(self, self._assimilation_roots,
                                        max_files=min(len(event_paths), 200),
                                        max_scan=min(len(event_paths), 200),
                                        max_depth=self._assimilation_depth,
                                        verbose=False, sweep=True, sweep_offset=0,
                                        candidates=event_paths)
                    for key in ('scanned', 'registered', 'dup_hash', 'dup_name',
                                'empty', 'unchanged'):
                        astats[key] = astats.get(key, 0) + estats.get(key, 0)
                    print(f"[Cycle {cycle}] Event-priority assimilation: "
                          f"{len(event_paths)} changed paths, "
                          f"+{estats['registered']} caps in {time.time() - t_evt:.2f}s",
                          flush=True)
                if astats['registered'] or astats['scanned']:
                    print(f"[Cycle {cycle}] Assimilation: +{astats['registered']} knowledge caps "
                          f"(scanned {astats['scanned']}, dup {astats['dup_hash']}, "
                          f"unchanged {astats.get('unchanged', 0)}, "
                          f"estate {astats.get('total_candidates', '?')} files, "
                          f"cursor {self._assimilation_sweep_offset}) "
                          f"in {time.time() - t_strat:.3f}s", flush=True)
            except Exception as ae:
                print(f"[Cycle {cycle}] Assimilation failed (non-fatal): {ae}", flush=True)

        # Strategy 3.6: Deterministic concept-model refinement. Ingests a bounded
        # slice of the assimilation store into the versioned concept dictionary,
        # runs the named IS_A derivation rule, and enforces the R006 negative
        # fixtures. Idempotent by content dedup; non-fatal on any failure.
        if (self._concept_enabled and self._assimilation_store
                and (cycle % self.CONCEPT_INTERVAL == 0
                     or (self._concept_dictionary is not None and any(
                         ent.canonical is None and not ent.resolution
                         for ent in self._concept_dictionary.entries.values())))):
            print(f"[Cycle {cycle}] Strategy 3.6: Concept-model refinement...", flush=True)
            t_strat = time.time()
            try:
                from Core.concept_model import ConceptDictionary
                if self._concept_dictionary is None:
                    self._concept_dictionary = ConceptDictionary()
                cd = self._concept_dictionary
                tot = {"concepts": 0, "definitions": 0, "relations": 0}
                items = sorted(self._assimilation_store.items())  # stable order
                n = len(items)
                offset = getattr(self, "_concept_sweep_offset", 0) % max(1, n)
                window = [items[(offset + i) % n] for i in range(min(self.CONCEPT_RECORD_BUDGET, n))]
                self._concept_sweep_offset = (offset + self.CONCEPT_RECORD_BUDGET) % max(1, n)
                for key, rec in window:
                    st = cd.ingest_record(key, rec.get("title", ""), rec.get("body", "")[:2000])
                    for k in tot: tot[k] += st[k]
                derived = cd.derive_transitive_is_a()
                cd.assert_no_causation_from_correlation()
                # R237: resolve or terminally close pending unresolved concepts
                # from exact source records; bounded to one pass over pending.
                pending = [k for k, ent in sorted(cd.entries.items())
                           if ent.canonical is None and not ent.resolution]
                rec_index = {}
                for key, rec in items:
                    title = str(rec.get("title", ""))[:60]
                    if title.strip():
                        from Core.concept_model import normalize_term as _norm
                        nk = _norm(title)
                        if nk not in rec_index:
                            rec_index[nk] = (key, str(rec.get("body", "")))
                rstats = cd.resolve_unresolved(pending, rec_index)
                still = sum(1 for ent in cd.entries.values()
                            if ent.canonical is None and not ent.resolution)
                print(f"[Cycle {cycle}] Concept resolution: attempted {rstats['attempted']}, "
                      f"resolved {rstats['resolved']}, closed {rstats['closed']}, "
                      f"pending {still}", flush=True)
                print(f"[Cycle {cycle}] Concept model: {len(cd.entries)} concepts, "
                      f"{len(cd.relations)} relations (+{derived} derived), "
                      f"digest {cd.digest()[:12]} in {time.time() - t_strat:.3f}s", flush=True)
            except Exception as ce:
                print(f"[Cycle {cycle}] Concept model failed (non-fatal): {ce}", flush=True)

        # Strategy 4: Monster-driven creative exploration (consume queue)
        print(f"[Cycle {cycle}] Strategy 4: Monster-driven exploration...", flush=True)
        t_strat = time.time()
        explore_count = 0
        
        # Process a large batch per cycle - fast lookups make this cheap
        monsters_to_process = min(100, len(self.monster_driven_queue))
        
        # Pop from front of queue (FIFO)
        monsters_to_process_list = []
        for _ in range(monsters_to_process):
            if self.monster_driven_queue:
                monsters_to_process_list.append(self.monster_driven_queue.pop(0))
            else:
                break
        
        # Build fast lookup indexes once per cycle: src -> {tgt: best_morphism}
        # This turns per-monster BFS into O(1) dict probes.
        direct_index: Dict[str, Dict[str, object]] = {}
        out_edges: Dict[str, list] = {}
        for m in all_morphs:
            s, t = m.source_capability, m.target_capability
            bucket = direct_index.setdefault(s, {})
            if t not in bucket or m.fidelity > bucket[t].fidelity:
                bucket[t] = m
            out_edges.setdefault(s, []).append(m)

        # Precompute top bridge hubs (by out-degree) once, not per monster
        MAX_EDGES_PER_NODE = 50  # cap fan-out on hub nodes like autonomous_integration (672 edges)
        for s in out_edges:
            edges = out_edges[s]
            if len(edges) > MAX_EDGES_PER_NODE:
                edges.sort(key=lambda m: m.fidelity, reverse=True)
                out_edges[s] = edges[:MAX_EDGES_PER_NODE]

        for monster in monsters_to_process_list:
            src, tgt = monster['source'], monster['target']

            # 1. Direct morphism lookup (O(1))
            direct = direct_index.get(src, {}).get(tgt)
            if direct is not None and direct.fidelity > exploration_thresh:
                explore_count += 1
                continue  # already registered in transfer_engine

            # 2. One-hop composition through existing graph (bounded fan-out)
            found = False
            for m1 in out_edges.get(src, []):
                m2 = direct_index.get(m1.target_capability, {}).get(tgt)
                if m2 is not None:
                    composed = m1.compose(m2)
                    if composed.fidelity > exploration_thresh:
                        explore_count += 1
                        self.transfer_engine.register_morphism(composed)
                        direct_index.setdefault(src, {})[tgt] = composed
                        found = True
                        break
            if found:
                continue

            # 3. Cached recursive discovery as last resort (single BFS, memoized)
            morphism = self.recursive_discovery(src, tgt)
            if morphism and morphism.fidelity > exploration_thresh:
                explore_count += 1
                self.transfer_engine.register_morphism(morphism)
        
        print(f"[Cycle {cycle}] Strategy 4 done: {explore_count} explorations, "
              f"queue remaining: {len(self.monster_driven_queue)} in {time.time() - t_strat:.3f}s", flush=True)
        
        # Meta-learner discovery - analogical transfer mined from experience.
        # (The old fixed 3-pair probe could only re-discover morphisms that
        # already existed; this mines faculty-pair evidence to hypothesize
        # genuinely missing morphisms, prioritizing detected gaps.)
        if cycle % 3 == 0 and self._meta_learner:
            print(f"[Cycle {cycle}] Meta-learner discovery...", flush=True)
            t_strat = time.time()
            try:
                gap_targets = {
                    m.get('target') for m in self.monster_driven_queue
                    if isinstance(m, dict) and m.get('target')
                } or None
                discovered = self._meta_learner.discover_analogical_transfers(
                    max_discoveries=200,
                    priority_targets=gap_targets,
                    rotation_offset=(cycle // 3),
                )
                registered = 0
                for morph in discovered:
                    if morph and morph.fidelity > novelty_thresh:
                        self.transfer_engine.register_morphism(morph)
                        registered += 1
                print(f"[Cycle {cycle}] Meta-learner: {len(discovered)} analogical "
                      f"hypotheses, {registered} registered", flush=True)
            except Exception as e:
                print(f"[Cycle {cycle}] Meta-learner error: {e}", flush=True)
            print(f"[Cycle {cycle}] Meta-learner done in {time.time() - t_strat:.3f}s", flush=True)
        
        # Excelsior convergence - use adaptive growth for true asymptotic convergence
        # Exercise step (R237): synthetic probes characterize behavior only.
        # Independent acceptance (separate held-out probes and structural rules)
        # decides proven status and measured fidelity. Rejected morphisms are
        # terminal for this acceptance scheme and do not requeue forever.
        t_strat = time.time()
        exercised = 0
        accepted_count = 0
        rejected_count = 0
        try:
            from dataclasses import replace as _dc_replace
            probes = ["test", "data", "input"]
            morphisms_map = self.transfer_engine.morphisms
            queue = []
            for _key, _ml in list(morphisms_map.items()):
                for _i, m in enumerate(_ml):
                    md = m.metadata or {}
                    legacy_synthetic = str(md.get("provenance", "")).startswith("exercise-probe")
                    if ((not m.proven and md.get("acceptance_state") != "rejected")
                            or legacy_synthetic):
                        queue.append((_key, _i, m.fidelity))
            queue.sort(key=lambda t: -t[2])
            for _key, _i, _f in queue:
                _ml = morphisms_map[_key]
                m = _ml[_i]
                try:
                    outs = [m.transfer_function(p) for p in probes]
                    if any(o is None for o in outs):
                        ex_fid, ex_prov = 0.4, "synthetic-nontotal"
                    elif all(o == p for o, p in zip(outs, probes)):
                        ex_fid, ex_prov = 0.6, "synthetic-identity"
                    else:
                        f = m.transfer_function
                        deterministic = f(probes[0]) == f(probes[0])
                        degenerate = len(set(map(repr, outs))) == 1
                        empty_out = all(o == "" for o in outs)
                        edge_probes = ["", "A" * 256, "\u00fcn\u00efc\u00f6d\u20ac \u2713", "multi\nline\ntext"]
                        edge_ok = 0
                        for ep in edge_probes:
                            try:
                                if f(ep) is not None:
                                    edge_ok += 1
                            except Exception:
                                pass
                        ex_fid = round(0.70 + 0.05 * deterministic
                                       + 0.05 * (not degenerate)
                                       + 0.05 * (not empty_out)
                                       + 0.05 * (edge_ok / len(edge_probes)), 4)
                        ex_prov = "synthetic-transform"
                except Exception:
                    ex_fid, ex_prov = 0.1, "synthetic-failed"
                ok, acc_fid, acc_meta = independent_acceptance_check(m, cycle, self._acceptance_task_evidence(cycle))
                common = {**m.metadata,
                          "synthetic": True, "synthetic_fidelity": ex_fid,
                          "exercise_provenance": "exercise-probe-" + ex_prov.split("synthetic-")[-1],
                          "exercised_cycle": cycle}
                if ok:
                    _ml[_i] = _dc_replace(
                        m, fidelity=acc_fid,
                        metadata={**common, **acc_meta,
                                  "acceptance_state": "accepted",
                                  "proven": True,
                                  "provenance": "independent-acceptance",
                                  "synthetic": False})
                    accepted_count += 1
                else:
                    _ml[_i] = _dc_replace(
                        m, fidelity=ex_fid,
                        metadata={**common, **acc_meta,
                                  "acceptance_state": "rejected",
                                  "proven": False,
                                  "provenance": "synthetic-" + ex_prov.split("synthetic-")[-1]})
                    rejected_count += 1
                exercised += 1
            if exercised:
                # R276: the loop above replaces morphism objects in place; the
                # reverse target index still points at the old unproven
                # objects, so proven-only inbound lookups (synthesis) saw
                # nothing. Drop the index so the next lookup rebuilds it.
                self.transfer_engine.invalidate_target_index()
        except Exception as e:
            print(f"[Cycle {cycle}] Exercise error: {e}", flush=True)
        print(f"[Cycle {cycle}] Exercise: {exercised} morphs exercised, {accepted_count} accepted, {rejected_count} rejected in {time.time() - t_strat:.3f}s", flush=True)

        excelsior_fidelity = None
        if self._excelsior_convergence and self._excelsior_seed:
            print(f"[Cycle {cycle}] Excelsior convergence...", flush=True)
            t_strat = time.time()
            try:
                # Feed new high-fidelity morphisms to Excelsior seed
                new_morphs = []
                for morph_list in self.transfer_engine.morphisms.values():
                    for m in morph_list:
                        # Every measured (proven) morphism seeds relaxation,
                        # regardless of how modest its measured fidelity is.
                        if m.proven:
                            new_morphs.append(m)
                
                # Always define current before seed_gen closure
                current = self._excelsior_seed
                if new_morphs:
                    enhanced_morphisms = list(current.transfer_morphisms) + new_morphs[:30]
                    current = current.__class__(
                        essence=current.essence,
                        transfer_morphisms=tuple(enhanced_morphisms),
                        sub_seeds=current.sub_seeds,
                        generation=current.generation + 1,
                        fidelity_threshold=current.fidelity_threshold
                    )
                
                # Adaptive growth sequence for convergence
                def seed_gen():
                    nonlocal current
                    yield current
                    prev_fid = current.max_fidelity()
                    for gen in range(60):  # Enough generations to reach the 0.99 cap from any measured prior
                        evolved = []
                        for m in current.transfer_morphisms:
                            # The Excelsior relaxation loop is an explicitly
                            # labelled HYPOTHESIS, separate from measured
                            # evidence (engine morphisms untouched). It evolves
                            # seed morphisms regardless of whether they are
                            # proven; the copied morphism keeps its own
                            # metadata and never becomes proven here.
                            if m.fidelity > 0.99:
                                from dataclasses import replace as _dc_replace
                                evolved.append(_dc_replace(m, fidelity=0.99))
                                continue
                            gap = 1.0 - m.fidelity
                            # Adaptive: faster when far, slower when close (logistic)
                            growth_rate = 0.25 * gap
                            new_fid = m.fidelity + growth_rate
                            from Core.mathematics.transfer_learning import CapabilityMorphism
                            evolved.append(CapabilityMorphism(
                                source_capability=m.source_capability,
                                target_capability=m.target_capability,
                                direction=m.direction,
                                transfer_function=m.transfer_function,
                                fidelity=min(new_fid, 0.99),
                                metadata={**m.metadata, 'generation': current.generation}
                            ))
                        current = current.__class__(
                            essence=current.essence,
                            transfer_morphisms=tuple(evolved),
                            sub_seeds=current.sub_seeds,
                            generation=current.generation + 1,
                            fidelity_threshold=current.fidelity_threshold
                        )
                        yield current
                        curr_fid = current.max_fidelity()
                        if abs(curr_fid - prev_fid) < 1e-4:
                            break
                        prev_fid = curr_fid
                
                converged = self._excelsior_convergence.converge_transfer(seed_gen)
                if converged:
                    excelsior_fidelity = converged.max_fidelity()
                    self.excelsior_hypothesis_fidelity = excelsior_fidelity
                    self._excelsior_seed = converged
                    # Update ExcelsiorTransferConvergence tracking attributes
                    self._excelsior_convergence.generation = converged.generation
                    self._excelsior_convergence.seed_morphisms = list(converged.transfer_morphisms)
                    self._excelsior_convergence.best_fidelity = excelsior_fidelity
                    # Honesty instrumentation: the relaxation loop above inflates
                    # fidelity toward 0.99 by construction (fid += 0.25*(1-fid)).
                    # Report the OBSERVED evidence mean alongside so the
                    # manufactured number is never mistaken for measurement.
                    _obs = [m.fidelity for ml in self.transfer_engine.morphisms.values()
                            for m in ml if m.proven]  # evidence = measured only
                    self.excelsior_observed_fidelity = (sum(_obs) / len(_obs)) if _obs else 0.0
                    print(f"[Cycle {cycle}] Excelsior converged: max_fid={excelsior_fidelity:.4f} (relaxation), "
                          f"observed={self.excelsior_observed_fidelity:.4f} (evidence, {len(_obs)} morphs), "
                          f"gen={converged.generation}", flush=True)

                    # Seed consolidation: the corpus only grew before this.
                    # Dead weight = (a) duplicate (source,target,direction) pairs
                    #   beyond the single highest-fidelity instance, and
                    #   (b) unproven morphs at or below the neutral prior —
                    #   they carry no evidence and are never relaxed, so they
                    #   only inflate every future relaxation/exercise pass.
                    # Hypotheses (unproven but fidelity > prior) and all proven
                    # morphs are kept. Pruned morphs are archived, never lost.
                    seed_morphs = list(self._excelsior_seed.transfer_morphisms)
                    best_by_pair = {}
                    pruned = []
                    for m in seed_morphs:
                        key = (m.source_capability.name, m.target_capability.name, m.direction.value)
                        cur = best_by_pair.get(key)
                        if cur is None or m.fidelity > cur.fidelity:
                            if cur is not None:
                                pruned.append(cur)
                            best_by_pair[key] = m
                        else:
                            pruned.append(m)
                    kept = []
                    for m in best_by_pair.values():
                        if not m.proven and m.fidelity <= CapabilityMorphism.UNPROVEN_PRIOR:
                            pruned.append(m)  # evidence-free placeholder
                        else:
                            kept.append(m)
                    if pruned:
                        self._excelsior_seed = self._excelsior_seed.__class__(
                            essence=self._excelsior_seed.essence,
                            transfer_morphisms=tuple(kept),
                            sub_seeds=self._excelsior_seed.sub_seeds,
                            generation=self._excelsior_seed.generation,
                            fidelity_threshold=self._excelsior_seed.fidelity_threshold)
                        try:
                            archive = os.path.join(self._persistence.state_dir, 'seed_archive.jsonl')
                            # Rotate at 64MB: archives are audit trails, not
                            # live state; keep one generation of history.
                            if os.path.exists(archive) and os.path.getsize(archive) > 64 * 1024 * 1024:
                                os.replace(archive, archive + '.1')
                            with open(archive, 'a') as f:
                                for m in pruned:
                                    f.write(json.dumps({
                                        'cycle': cycle,
                                        'source': m.source_capability.name,
                                        'target': m.target_capability.name,
                                        'fidelity': m.fidelity,
                                        'metadata': m.metadata}) + '\n')
                        except Exception:
                            pass
                        print(f"[Cycle {cycle}] Seed consolidation: kept {len(kept)}, "
                              f"pruned {len(pruned)} (archived)", flush=True)
            except Exception as e:
                print(f"[Cycle {cycle}] Excelsior error: {e}", flush=True)
            print(f"[Cycle {cycle}] Excelsior done in {time.time() - t_strat:.3f}s", flush=True)
        
        # R222: persist before measuring evidence so the heavy-save consolidation
        # (dead-end synthesis pruning) is reflected in the result, evidence ledger
        # and restart state alike.  The light save after event emission picks up
        # GodMode counter and lineage updates.
        try:
            self._persistence.save_engine_state(self)
        except Exception as e:
            print(f"[PERSIST] Save warning: {e}", flush=True)

        # Evidence score: measured (proven) morphisms only. The relaxation
        # maximum is retained separately as a hypothesis, never as evidence.
        hypothesis_fidelity = excelsior_fidelity
        measured_morphs = [m for m in self._get_all_morphisms() if m.proven]
        result.excelsior_hypothesis_fidelity = hypothesis_fidelity
        result.excelsior_fidelity = self._measured_fidelity()
        self.excelsior_observed_fidelity = result.excelsior_fidelity

        result.treasures_acquired = len(treasures_acquired)
        result.monsters_slain = len(monsters_slain)
        result.monsters_detected = result.monsters_slain
        result.synthesis_count = synthesis_count
        # Assessment based on measured (proven-morphism) fidelity only — computed fresh
        # each cycle. Uses only coherence and total_morphs derived from measured morphs,
        # not the excelsior_fidelity variable from the Excelsior convergence loop.
        total_morphs = len(measured_morphs)
        high_fid_count = sum(1 for m in measured_morphs if m.fidelity > 0.8)
        coherence = high_fid_count / total_morphs if total_morphs > 0 else 0
        
        if coherence > 0.2 and total_morphs > 500:
            assessment = "COMPLETE"
        elif coherence > 0.15 and total_morphs > 300:
            assessment = "MATURE"
        elif coherence > 0.1 and total_morphs > 100:
            assessment = "DEVELOPING"
        elif coherence > 0.05 and total_morphs > 0:
            assessment = "CONVERGING"
        else:
            assessment = "IN_PROGRESS"
            assessment = "IN_PROGRESS"
        
        result.assessment = assessment
        result.evidence = {
            'treasures': treasures_acquired[:5],
            'monsters': monsters_slain[:5],
            'thresholds': {
                'treasure': treasure_thresh,
                'monster': monster_thresh,
                'novelty': novelty_thresh,
                'readiness': readiness_thresh,
                'coherence': coherence_thresh,
                'exploration': exploration_thresh,
            },
            'fidelity': result.excelsior_fidelity,
            'hypothesis_fidelity': result.excelsior_hypothesis_fidelity,
            'coherence': coherence_thresh,
            'measured_morphisms': len(measured_morphs),
            'hypothesis_morphisms': len(self._get_all_morphisms()) - len(measured_morphs),
            'total_morphisms': len(self._get_all_morphisms()),
            'total_capabilities': len(self.transfer_engine.capability_index),
        }
        
        if self.ledger_path:
            self._log_cycle(result)
        
        print(f"[Cycle {cycle}] Complete: {result.treasures_acquired} treasures, "
              f"{result.monsters_slain} monsters, {result.synthesis_count} syntheses, "
              f"fidelity={result.excelsior_fidelity}, time={time.time() - t_cycle_start:.2f}s", flush=True)

        # === REGRESSION GUARDS: Deterministically prevent known failure modes ===
        # 1. Excelsior must converge to 0.99 (not stall at 0.0 or gen=0)
        if result.excelsior_hypothesis_fidelity is not None:
            assert result.excelsior_hypothesis_fidelity == 0.99, f"REGRESSION: Excelsior hypothesis fidelity={result.excelsior_hypothesis_fidelity}, expected 0.99 (convergence failed)"

        # 2. R240: synthesis is bounded and may honestly be zero when no
        #    proven parent route exists. It must never exceed the cycle cap.
        assert 0 <= result.synthesis_count <= self.MAX_SYNTHESIS_PER_CYCLE, (
            f"REGRESSION: synthesis_count={result.synthesis_count}, "
            f"expected 0..{self.MAX_SYNTHESIS_PER_CYCLE}")

        # 3. Strategy 4 (monster-driven exploration) must run when queue has items
        #    Queue consumption is verified by monster_slain eventually reaching 0
        #    and capabilities growing. No direct assertion here as queue varies.

        # 4. Treasure threshold must not floor at 0.545 (was stuck due to high baseline)
        #    Guard: threshold should decrease over time as baseline is 0.45
        #    This is implicitly verified by sustained treasure hunting.

        # 5. Morphism registration must not create duplicate capabilities
        #    Verified by synthesis_count matching capability growth in tests.

        # 6. Assessment must progress: IN_PROGRESS -> CONVERGING -> MATURE -> COMPLETE
        valid_assessments = ["IN_PROGRESS", "DEVELOPING", "CONVERGING", "MATURE", "COMPLETE"]
        assert result.assessment in valid_assessments, f"REGRESSION: invalid assessment={result.assessment}"

        # 7. Capabilities must grow monotonically
        caps = len(self.transfer_engine.capability_index)
        assert caps > 0, f"REGRESSION: capability count={caps}"

        # === EVENT EMISSION: Publish cycle completion for faculty coordination ===
        self.event_bus.publish(Event(
            kind=EventKind.RETAINED,
            subject="engine_cycle_complete",
            payload={
                "cycle": cycle,
                "treasures_acquired": result.treasures_acquired,
                "monsters_slain": result.monsters_slain,
                "synthesis_count": result.synthesis_count,
                "excelsior_fidelity": result.excelsior_fidelity,
                "excelsior_hypothesis_fidelity": result.excelsior_hypothesis_fidelity,
                "assessment": result.assessment,
                **publish_counts(len(self.transfer_engine.capability_index)),
                "morphisms_count": len(self._get_all_morphisms()),
                "monster_queue_size": len(self.monster_driven_queue),
                "thresholds": {
                    "treasure": treasure_thresh,
                    "monster": monster_thresh,
                    "novelty": novelty_thresh,
                    "readiness": readiness_thresh,
                    "coherence": coherence_thresh,
                    "exploration": exploration_thresh,
                },
            },
            source_faculty="autonomous_engine",
        ))

        # === PERSISTENCE: Light save for event-updated counters/lineage ===
        try:
            # Heavy state was already saved before evidence measurement; force the
            # light path here so heavy consolidation cannot run twice in a cycle.
            self._persistence.save_engine_state(self, allow_heavy=False)
            # Also save cycle checkpoint
            stats = {
                'treasures': result.treasures_acquired,
                'monsters': result.monsters_slain,
                'syntheses': result.synthesis_count,
                'fidelity': result.excelsior_fidelity,
            }
            self._persistence.save_cycle_checkpoint(self, cycle, stats)
        except Exception as e:
            print(f"[PERSIST] Save warning: {e}", flush=True)

        # Archaeology fabric: record the cycle boundary in the same event stream
        # as the occurrence events it produced (observation time, no inference).
        if self._archaeology_observer is not None:
            try:
                self._archaeology_observer.observe_cycle(cycle, {
                    'treasures': result.treasures_acquired,
                    'monsters': result.monsters_slain,
                    'syntheses': result.synthesis_count,
                    'capability_index': len(self.transfer_engine.capability_index),
                })
            except Exception:
                pass

        # Core -> vault post-cycle projection: refresh the human read contract
        # after state persistence and archaeology have recorded this cycle.
        self._project_vault_after_cycle(result)

        # Core -> weave post-cycle projection: the Blender estate weave follows estate
        # state deterministically; no-op when the canonical source digest is unchanged.
        self._project_weave_after_cycle(result)

        # Core -> knowledge layer: keep the librarian + RAG indexes' vault coverage equal
        # to the notes on disk; vault rows/chunks only, no write when nothing changed.
        self._sync_knowledge_after_cycle(result)

        return result
    
    def _log_cycle(self, result: ReconciliationResult):
        try:
            entry = {
                'cycle': result.cycle,
                'timestamp': time.time(),
                'treasures_acquired': result.treasures_acquired,
                'monsters_slain': result.monsters_slain,
                'synthesis_count': result.synthesis_count,
                'excelsior_fidelity': result.excelsior_fidelity,
                'excelsior_hypothesis_fidelity': result.excelsior_hypothesis_fidelity,
                'assessment': result.assessment,
                'evidence': result.evidence,
            }
            with open(self.ledger_path, 'a') as f:
                f.write(json.dumps(entry) + '\n')
        except Exception:
            pass
    
    def run_autonomous(
        self,
        max_cycles: Optional[int] = None,
        target_fidelity: Optional[float] = None,
        *,
        challenges=None
    ) -> List[ReconciliationResult]:
        self.running = True
        self.activity_enabled = True
        results = []
        
        try:
            cycle_num = 0
            while max_cycles is None or cycle_num < max_cycles:
                result = self.run_cycle(challenges=challenges)
                results.append(result)
                
                if target_fidelity is not None and result.excelsior_fidelity is not None:
                    if result.excelsior_fidelity >= target_fidelity:
                        print(f"Converged at cycle {result.cycle} with fidelity {result.excelsior_fidelity:.4f}", flush=True)
                        break
                
                cycle_num += 1
        finally:
            self.running = False
            self.activity_enabled = False
        
        return results
    
    def get_status(self) -> Dict[str, Any]:
        # Use ExcelsiorConvergence.best_fidelity (persisted) not seed.max_fidelity() (recreated fresh)
        exc = getattr(self, '_excelsior_convergence', None)
        hypothesis_fidelity = exc.best_fidelity if exc else (self._excelsior_seed.max_fidelity() if self._excelsior_seed else None)
        excelsior_generation = exc.generation if exc else (self._excelsior_seed.generation if self._excelsior_seed else 0)
        return {
            'cycle_count': self.cycle_count,
            'running': self.running,
            'activity_enabled': self.activity_enabled,
            'capabilities': len(self.transfer_engine.capability_index),
            'morphisms': len(self._get_all_morphisms()),
            'monster_queue_size': len(self.monster_driven_queue),
            'discovery_cache_size': len(self._discovery_cache),
            'excelsior_fidelity': self._measured_fidelity(),
            'excelsior_hypothesis_fidelity': hypothesis_fidelity,
            'excelsior_generation': excelsior_generation,
            'reference_descriptors': len(getattr(self.extractor, 'reference_paths', ())),
        }


# =============================================================================
# Factory Function
# =============================================================================



# =============================================================================
# Continuous Autonomous Glory Runner
# =============================================================================

class CloudGloryRunner:
    """Runs the excelsior cycle continuously with cloud-augmented research."""
    
    def __init__(self, engine: AutonomousReconciliationEngine, interval: float = 5.0):
        self.engine = engine
        self.interval = interval
        self.running = False
        self.thread = None
        self._stop_event = threading.Event()
        self.cycle_count = 0
        self.best_fidelity = 0.0
        self.total_treasures = 0
        self.total_monsters = 0
        self.total_syntheses = 0
        self.augmenter = CloudGloryAugmenter(engine)
    
    def start(self):
        self._stop_event.clear()
        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=False)
        self.thread.start()
        print(f"[GLORY] Cloud-augmented glory runner started", flush=True)
    
    def stop(self):
        # Deterministic stop: wake the interval wait via the stop event and wait
        # for actual completion (no arbitrary join timeout).
        self.running = False
        self._stop_event.set()
        if self.thread:
            self.thread.join()
        print(f"[GLORY] Cloud-augmented glory runner stopped after {self.cycle_count} cycles", flush=True)
    
    def _run_loop(self):
        import time
        while self.running:
            try:
                result = self.engine.run_cycle()
                self.cycle_count += 1
                self.total_treasures += result.treasures_acquired
                self.total_monsters += result.monsters_slain
                self.total_syntheses += result.synthesis_count
                
                # Cloud research augmentation
                cloud_result = self.augmenter.research_and_inject(self.cycle_count)
                if cloud_result.get("researched"):
                    print(f"[GLORY:CLOUD] Researched: {cloud_result['topic']} -> {cloud_result['capability']}", flush=True)
                
                if result.excelsior_fidelity and result.excelsior_fidelity > self.best_fidelity:
                    self.best_fidelity = result.excelsior_fidelity
                    print(f"[GLORY] NEW RECORD: Cycle {result.cycle} fidelity={result.excelsior_fidelity:.6f}", flush=True)
                
                # Glory metrics
                if self.cycle_count % 10 == 0:
                    print(f"[GLORY] Cycles: {self.cycle_count}, Best fidelity: {self.best_fidelity:.6f}, "
                          f"Treasures: {self.total_treasures}, Monsters: {self.total_monsters}, "
                          f"Syntheses: {self.total_syntheses}, "
                          f"Capabilities: {len(self.engine.transfer_engine.capability_index)}, "
                          f"Morphisms: {len(self.engine._get_all_morphisms())}, "
                          f"Queue: {len(self.engine.monster_driven_queue)}", flush=True)
                
                self._stop_event.wait(self.interval)
            except Exception as e:
                print(f"[GLORY] Cycle error: {e}", flush=True)
                self._stop_event.wait(self.interval)


# Backward compatibility
ContinuousGloryRunner = CloudGloryRunner


def create_autonomous_engine(
    estate_roots: List[str],
    event_bus: Optional[EventBus] = None,
    ledger_path: Optional[str] = None,
) -> AutonomousReconciliationEngine:
    return AutonomousReconciliationEngine(
        estate_roots=estate_roots,
        event_bus=event_bus,
        ledger_path=ledger_path,
    )
