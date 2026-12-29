"""
Fabrica Ultima Assimilation — bounded ingestion of past-work knowledge.

Owner directive: consume the past work, keep the meat and potatoes,
inherit NO defects. Therefore this module:
  - NEVER executes, imports, or evals legacy code (quarantine by construction)
  - reads declarative artifacts (.md/.json/.jsonl/.txt) plus Python source as
    inert text (ast.parse only — never imported or executed); R236 extracts
    modules, symbols, imports, tests, sections, chunks, and citations
  - skips vendored junk by extension and by path (node_modules, .git, venvs)
  - dedupes by content hash (idempotent: re-running adds nothing)
  - registers each distilled artifact as a Capability in the 'Assimilation'
    faculty with full provenance metadata, so the standard synthesis /
    exercise / consolidation machinery treats it as first-class evidence
"""
import os, json, hashlib, re, ast, math
import bisect

KNOWLEDGE_EXTS = {'.md', '.json', '.jsonl', '.txt', '.py'}
SKIP_DIR_PAT = re.compile(
    r'(node_modules|\.git|__pycache__|\.venv|venv|site-packages|'
    r'\.pytest_cache|\.gradle|\.m2|\.npm|\.idea|dist|build|'
    r'\.codex-remote-attachments|\.obsidian|\.fabrica)', re.I)
# Core -> vault projection outputs are generated runtime views, not source
# knowledge. They rewrite every cycle; ingesting them would create unbounded
# self-referential store growth (content hash changes each write).
_GENERATED_PROJECTION_FILES = {
    'progress_tracker.md', 'operating_hud.md', 'core_integration.md',
}
_GENERATED_PROJECTION_MARKER = b'<!-- fabrica-ultima:generated-projection v1 -->'


def is_generated_projection_file(path):
    """True for the three EXCELSIOR notes owned by Core.vault_projection.

    The filename alone is insufficient: a human note with the same name must
    still be assimilated normally.  Only files carrying the projection's own
    marker are runtime views and therefore ineligible as source knowledge.
    """
    norm = os.path.normcase(os.path.abspath(path))
    parts = norm.replace('/', '\\').split('\\')
    if len(parts) < 2 or parts[-2] != 'excelsior' or parts[-1] not in _GENERATED_PROJECTION_FILES:
        return False
    try:
        with open(path, 'rb') as fh:
            return _GENERATED_PROJECTION_MARKER in fh.read(512)
    except OSError:
        return False
MAX_FILE_BYTES = 2_000_000        # skip monster dumps; ledgers distill separately
MAX_CHARS_PER_DOC = 4000          # head distillation window
EMPTY_DOC_INDEX_HASH = ''          # sentinel: blank document already examined
MAX_CHUNK_CHARS = 4000             # R236: source chunk size
MAX_STORED_CHUNKS = 4              # R236: stored chunk budget (full count reported)
MAX_EXTRACT_ITEMS = 200            # R236: bound extracted symbols/sections/claims


def assimilation_roots_key(roots, max_depth=None):
    """Stable key for the configured assimilation root set.

    The persisted candidate list is only reusable while this key matches the
    active configuration; changing roots or depth invalidates the cache.
    """
    norm = sorted({os.path.normcase(os.path.abspath(r)) for r in (roots or [])})
    return json.dumps({'roots': norm, 'depth': max_depth}, sort_keys=True,
                      separators=(',', ':'))



# --- Research-Informed Qualified Deduplication (R002) ---

def has_meaningful_distinction(comp, canonical) -> bool:
    """Check if two representations with identical SHA256 preserve meaningful distinctions.
    
    Uses SCM Gram matrix verification (Challenge A) and collapse detection (Challenge B).
    Returns True if distinctions are preserved, False if assimilation would destroy information.
    """
    from Core.scm_faculty import SCMFctl
    scm = SCMFctl()
    
    # 1. Structural equivalence via Gram matrix (Challenge A)
    #    Two representations can have identical SHA256 (same content) but different
    #    structural relationships — Gram matrix verifies the equivalence preserves
    #    meaningful distinctions rather than collapsing to identical coordinates.
    try:
        repr_a = comp.representation if hasattr(comp, 'representation') else comp.get('representation', [])
        repr_b = canonical.representation if hasattr(canonical, 'representation') else canonical.get('representation', [])
    except Exception as e:
        repr_a = comp.get('sha256', '') if isinstance(comp, dict) else comp
        repr_b = canonical.get('sha256', '') if isinstance(canonical, dict) else canonical
    
    if isinstance(repr_a, list) and isinstance(repr_b, list) and len(repr_a) > 0 and len(repr_b) > 0:
        gram_a = scm.compute_gram_matrix(repr_a)
        gram_b = scm.compute_gram_matrix(repr_b)
        
        # Challenge A: equivalent Gram matrices with preserved distinctions
        equivalent = gram_a.matrix == gram_b.matrix and gram_a.dimension == gram_b.dimension
        
        if not equivalent:
            # Different Gram matrices = meaningful distinction preserved
            return True
        
        # equivalent Gram matrices — check for collapse (Challenge B)
        # Mode 1: All off-diagonal entries zero = representation collapse
        n = gram_a.dimension
        all_off_diag_zero = True
        total_off_diag = n * (n - 1)
        non_zero_off_diag = 0
        for i in range(n):
            for j in range(n):
                if i != j:
                    if gram_a.matrix[i][j] != 0:
                        non_zero_off_diag += 1
                    if gram_b.matrix[i][j] != 0:
                        non_zero_off_diag += 1
        
        if total_off_diag > 0 and non_zero_off_diag == 0:
            # All off-diagonal zero = collapse to independent dimensions
            return False
        
        # Mode 2: All vectors identical (rank-1 Gram) = excessive assimilation
        first_diag = gram_a.matrix[0][0]
        all_equal = True
        for i in range(n):
            for j in range(n):
                if gram_a.matrix[i][j] != first_diag:
                    all_equal = False
                    break
            if not all_equal:
                break
        
        if all_equal and first_diag > 0:
            # All vectors identical = excessive assimilation destroys distinctions
            return False
        
        # Equivalent Gram matrices with some distinctions preserved
        return True


def qualified_deduplication(comp, canonical) -> str:
    """Research-informed qualified deduplication per R002 Integration Plan.
    
    Returns one of:
      - 'PRESERVE_BOTH_AS_VARIANTS': Both are meaningful distinctions
      - 'RETIRE_DUPLICATE': Duplicate with no meaningful distinction
      - 'ASSIMILATE': Safe to integrate into the one root
    """
    # 1. Exact hash match → structural equivalence (SCM verified)
    comp_hash = comp.sha256 if hasattr(comp, 'sha256') else comp.get('sha256', '') if isinstance(comp, dict) else str(comp)
    canonical_hash = canonical.sha256 if hasattr(canonical, 'sha256') else canonical.get('sha256', '') if isinstance(canonical, dict) else str(canonical)
    
    if comp_hash == canonical_hash:
        # 2. But check: meaningful distinction preserved? (Challenge B)
        if has_meaningful_distinction(comp, canonical):
            return 'PRESERVE_BOTH_AS_VARIANTS'
        return 'RETIRE_DUPLICATE'
    
    # 3. Different hash, same name → name collision resolution
    #    Use value_score + provenance + causal lineage
    comp_name = comp.name if hasattr(comp, 'name') else comp.get('name', '') if isinstance(comp, dict) else ''
    canonical_name = canonical.name if hasattr(canonical, 'name') else canonical.get('name', '') if isinstance(canonical, dict) else ''
    
    same_name = comp_name == canonical_name and comp_name != ''
    
    if same_name:
        # Name collision — resolve with value_score + provenance + causal lineage
        comp_vs = comp.value_score if hasattr(comp, 'value_score') else comp.get('value_score', 0) if isinstance(comp, dict) else 0
        can_vs = canonical.value_score if hasattr(canonical, 'value_score') else canonical.get('value_score', 0) if isinstance(canonical, dict) else 0
        
        # Value score envelope check [0.407, 0.45]
        vs_ok = 0.407 <= comp_vs <= 0.45 and 0.407 <= can_vs <= 0.45
        
        # Provenance check: Ariadne causal lineage
        comp_provenance = comp.provenance if hasattr(comp, 'provenance') else comp.get('provenance', '') if isinstance(comp, dict) else ''
        can_provenance = canonical.provenance if hasattr(canonical, 'provenance') else canonical.get('provenance', '') if isinstance(canonical, dict) else ''
        
        # Causal lineage match
        provenance_match = comp_provenance == can_provenance or (
            comp_provenance != '' and can_provenance != '' and 
            comp_provenance[:20] == can_provenance[:20]
        )
        
        if vs_ok and provenance_match:
            return 'ASSIMILATE'
        else:
            return 'RETIRE_DUPLICATE'
    
    # 4. Different hash, different name → structural equivalence test
    #    Compute Gram matrices (SCM) → if equal, qualified assimilation
    
    # Get representations for Gram matrix computation
    try:
        repr_a = comp.representation if hasattr(comp, 'representation') else comp.get('representation', [])
        repr_b = canonical.representation if hasattr(canonical, 'representation') else canonical.get('representation', [])
    except Exception as e:
        repr_a = comp.get('vectors', comp.get('repr', [])) if isinstance(comp, dict) else []
        repr_b = canonical.get('vectors', canonical.get('repr', [])) if isinstance(canonical, dict) else []
    
    if isinstance(repr_a, list) and isinstance(repr_b, list) and len(repr_a) > 0 and len(repr_b) > 0:
        # Compute Gram matrices
        gram_a = scm.compute_gram_matrix(repr_a)
        gram_b = scm.compute_gram_matrix(repr_b)
        
        # Check structural equivalence
        equivalent = (gram_a.matrix == gram_b.matrix and 
                      gram_a.dimension == gram_b.dimension)
        
        if equivalent:
            # Qualified assimilation: same structure, different coordinates
            # This is the key insight from Challenge A: equivalent geometry ≠ identical coordinates
            return 'ASSIMILATE'
        
        # Different structure — meaningful distinction
        return 'PRESERVE_BOTH_AS_VARIANTS'
    
    # 5. Collapse detection: monitor variance of stored representations
    #    If variance → 0, trigger VICReg-style regularization
    
    # VICReg-style: check variance and covariance
    try:
        vectors = repr_a if isinstance(repr_a, list) else []
        if len(vectors) > 0:
            # Variance check: zero variance = collapse
            diagonals = [gram_a.matrix[i][i] for i in range(min(len(gram_a.matrix), len(gram_a)))] if 'gram_a' in dir() else []
            if diagonals:
                avg_variance = sum(diagonals) / len(diagonals)
                if avg_variance == 0:
                    return 'RETIRE_DUPLICATE'  # Zero variance = collapse
    except Exception as e:
        pass
    
    # Default: preserve both as variants until further evaluation
    return 'PRESERVE_BOTH_AS_VARIANTS'

def iter_knowledge_files(roots, max_files=None, max_depth=None):
    """scandir-based walk (os.walk is pathologically slow on this corpus's
    network-backed drive — 290s vs 2s for the same tree)."""
    seen = 0
    stack = [(r.rstrip('\\/'), 0) for r in roots]
    while stack:
        dirpath, depth = stack.pop()
        if max_depth is not None and depth > max_depth:
            continue
        try:
            with os.scandir(dirpath) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if not SKIP_DIR_PAT.search(entry.name):
                                stack.append((entry.path, depth + 1))
                        elif entry.is_file(follow_symlinks=False):
                            if os.path.splitext(entry.name)[1].lower() not in KNOWLEDGE_EXTS:
                                continue
                            if is_generated_projection_file(entry.path):
                                continue
                            if entry.stat(follow_symlinks=False).st_size > MAX_FILE_BYTES:
                                continue
                            yield entry.path
                            seen += 1
                            if max_files and seen >= max_files:
                                return
                    except OSError:
                        continue
        except OSError:
            continue


def _enumerate_candidates(roots, max_depth=None):
    """Deterministically enumerate ALL eligible knowledge paths (sorted), so
    sweep windows are stable across passes. Uses the same scandir fast path as
    iter_knowledge_files (no os.walk on network-backed trees)."""
    paths = list(iter_knowledge_files(roots, None, max_depth))
    paths.sort()
    return paths


def _scan_directory_direct(dirpath):
    """Scan one directory level into (eligible file paths, non-skipped subdirs)."""
    files = []
    subdirs = []
    with os.scandir(dirpath) as it:
        for entry in it:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if not SKIP_DIR_PAT.search(entry.name):
                        subdirs.append(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    if os.path.splitext(entry.name)[1].lower() not in KNOWLEDGE_EXTS:
                        continue
                    if is_generated_projection_file(entry.path):
                        continue
                    if entry.stat(follow_symlinks=False).st_size > MAX_FILE_BYTES:
                        continue
                    files.append(entry.path)
            except OSError:
                continue
    files.sort()
    subdirs.sort()
    return files, subdirs


def enumerate_candidates_with_cache(roots, max_depth=None, dir_cache=None):
    """R234: directory-mtime cache for estate enumeration.

    Returns (sorted_candidates, new_cache). Each cache entry records the
    directory's own mtime_ns plus the eligible files and non-skipped subdirs
    found directly inside it. On refresh every directory is stat'ed (one call
    per directory instead of scandir + per-file stat for ~230k files); an
    unchanged directory reuses its cached files/subdirs, while any entry
    add/remove/rename in a directory (or in any cached child) changes that
    directory's mtime and rescans only that directory.
    """
    old = dir_cache if isinstance(dir_cache, dict) else {}
    new_cache = {}
    collected = []
    stack = [(r.rstrip('\\/'), 0) for r in roots]
    while stack:
        dirpath, depth = stack.pop()
        if max_depth is not None and depth > max_depth:
            continue
        key = os.path.normcase(os.path.abspath(dirpath))
        try:
            mtime_ns = os.stat(dirpath, follow_symlinks=False).st_mtime_ns
        except (OSError, TypeError):
            continue
        entry = old.get(key)
        if (isinstance(entry, dict)
                and entry.get('mtime_ns') == mtime_ns
                and isinstance(entry.get('files'), list)
                and isinstance(entry.get('subdirs'), list)):
            files = entry['files']
            subdirs = entry['subdirs']
        else:
            try:
                files, subdirs = _scan_directory_direct(dirpath)
            except OSError:
                continue
        new_cache[key] = {'mtime_ns': mtime_ns, 'files': files, 'subdirs': subdirs}
        collected.extend(files)
        if max_depth is None or depth < max_depth:
            for sub in subdirs:
                stack.append((sub, depth + 1))
    collected.sort()
    return collected, new_cache


def newly_discovered_paths(previous, current):
    """Return current candidates not present in the previous enumeration.

    Preserves sorted order. A missing previous enumeration yields no priority
    list: the first sweep starts at cursor zero and covers the estate normally."""
    if not previous or not current:
        return []
    seen = set(previous)
    return [p for p in current if p not in seen]


DISTILL_UNREADABLE = object()

_SECRET_KEY_RE = re.compile(
    r'(pass(?:word|wd|phrase)?|secret|token|api[_-]?key|apikey|authorization|'
    r'credential|private[_-]?key|access[_-]?key|client[_-]?secret|cookie|session)',
    re.I,
)
_SECRET_TEXT_PATTERNS = (
    re.compile(r'(?i)\b(api[_-]?key|apikey|password|passwd|passphrase|secret|token|'
               r'authorization|credential|private[_-]?key|access[_-]?key|client[_-]?secret)'
               r'(\s*[:=]\s*)(["\']?)([^\s"\',;]{3,})(\3)'),
    re.compile(r'(?i)(["\'])((?:[a-z0-9]+[_-])*(?:api[_-]?key|apikey|password|passwd|passphrase|secret|token|authorization|credential|private[_-]?key|access[_-]?key|client[_-]?secret)[a-z0-9_-]*)\1(\s*:\s*)(["\'])([^"\']*)(\4)'),
    re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}'),
    re.compile(r'\bsk-[A-Za-z0-9_\-]{8,}\b'),
    re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{12,}\b'),
    re.compile(r'\bAKIA[0-9A-Z]{16}\b'),
    re.compile(r'\bxox[baprs]-[A-Za-z0-9\-]{10,}\b'),
    re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----', re.S),
)


def _is_sensitive_key(key):
    return isinstance(key, str) and (key.startswith('_') or bool(_SECRET_KEY_RE.search(key)))


def redact_text(value):
    """Redact credential-shaped substrings in free text or strings."""
    if not isinstance(value, str):
        return value
    out = _SECRET_TEXT_PATTERNS[0].sub(
        lambda m: m.group(1) + m.group(2) + m.group(3) + '[REDACTED]' + m.group(5), value)
    out = _SECRET_TEXT_PATTERNS[1].sub(
        lambda m: m.group(1) + m.group(2) + m.group(1) + m.group(3) + m.group(4) + '[REDACTED]' + m.group(6), out)
    out = _SECRET_TEXT_PATTERNS[2].sub('Bearer [REDACTED]', out)
    for pat in _SECRET_TEXT_PATTERNS[3:]:
        if pat.pattern.startswith('-----BEGIN'):
            out = pat.sub(lambda m: '[REDACTED]' + ('\n' * m.group(0).count('\n')), out)
        else:
            out = pat.sub('[REDACTED]', out)
    return out


def redact_structure(value):
    """Recursively redact sensitive keys and credential-shaped strings."""
    if isinstance(value, dict):
        return {k: ('[REDACTED]' if _is_sensitive_key(k) else redact_structure(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [redact_structure(v) for v in value]
    if isinstance(value, tuple):
        return tuple(redact_structure(v) for v in value)
    if isinstance(value, str):
        return redact_text(value)
    return value


def resolve_sweep_start(candidates, sweep_after):
    """Position at the first candidate after a stable path anchor; wrap around."""
    if not candidates:
        return 0
    return bisect.bisect_right(candidates, sweep_after) % len(candidates)


def reconcile_assimilation(engine):
    """Read-only reconciliation of the four assimilation bookkeeping stores.

    Returns exact counts of drift; never mutates stores. Source of truth:
    store bodies/hashes and path-index entries, candidates on disk list,
    and capabilities tagged faculty='Assimilation'.
    """
    store = getattr(engine, '_assimilation_store', None) or {}
    index = getattr(engine, '_assimilation_path_index', None) or {}
    candidates = getattr(engine, '_assimilation_candidates', None) or []
    caps = getattr(getattr(engine, 'transfer_engine', None), 'capability_index', None) or {}
    store_hashes = {str(v.get('hash')) for v in store.values()
                    if isinstance(v, dict) and v.get('hash')}
    index_rows = [ent for ent in index.values() if isinstance(ent, (list, tuple)) and len(ent) >= 3]
    index_nonempty = [ent for ent in index_rows if ent[2] and ent[2] != EMPTY_DOC_INDEX_HASH]
    index_hashes = {str(ent[2]) for ent in index_nonempty}
    empty_rows = sum(1 for ent in index_rows if ent[2] == EMPTY_DOC_INDEX_HASH)
    assimil_caps = {name for name, cap in caps.items()
                    if getattr(cap, 'faculty', None) == 'Assimilation'}
    return {
        'store_records': len(store),
        'store_distinct_hashes': len(store_hashes),
        'path_index_paths': len(index),
        'index_distinct_hashes': len(index_hashes),
        'index_rows': len(index_rows),
        'empty_index_rows': empty_rows,
        'unindexed_candidates': sum(1 for p in candidates if p not in index),
        'store_hashes_missing_index': len(store_hashes - index_hashes),
        'index_hashes_missing_store': len(index_hashes - store_hashes),
        'capabilities_tagged_assimilation': len(assimil_caps),
        'capabilities_without_store': len(assimil_caps - set(store)),
        'store_without_capability': len(set(store) - assimil_caps),
    }


DEFAULT_OBSIDIAN_VAULT = r"C:\Users\iamhu\Obsidian"


def obsidian_vault_root():
    """Return the owner Obsidian vault when present (override: FABRICA_OBSIDIAN_VAULT)."""
    vault = os.environ.get("FABRICA_OBSIDIAN_VAULT") or DEFAULT_OBSIDIAN_VAULT
    return os.path.abspath(vault) if vault and os.path.isdir(vault) else None


def assimilation_roots_for_estate(repo_root, knowledge_dir=None, extra_roots=None):
    """R236: default read-only assimilation roots.

    Repository source directories are included so the OS consumes its own
    code as inert text. Only existing directories are returned; order is
    deterministic: Core, Scripts, Tests, Docs, Knowledge, then extra_roots.
    """
    repo_root = os.path.abspath(repo_root)
    candidates = [os.path.join(repo_root, name) for name in ('Core', 'Scripts', 'Tests', 'Docs')]
    candidates.append(knowledge_dir or os.path.join(repo_root, 'Knowledge'))
    candidates.extend(extra_roots or [])
    out, seen = [], set()
    for root in candidates:
        norm = os.path.normcase(os.path.abspath(root))
        if norm not in seen and os.path.exists(root):
            seen.add(norm)
            out.append(root)
    return out


def _line_bounds(text):
    starts = [0]
    for m in re.finditer('\n', text):
        starts.append(m.end())
    return starts


def _line_at(starts, offset):
    return bisect.bisect_right(starts, offset)


def _chunks_for(text, total_chunks):
    starts = _line_bounds(text)
    n = len(text)
    chunks = []
    for i in range(min(total_chunks, MAX_STORED_CHUNKS)):
        a, b = i * MAX_CHUNK_CHARS, min(n, (i + 1) * MAX_CHUNK_CHARS)
        if a >= b:
            break
        line_s = _line_at(starts, a)
        line_e = _line_at(starts, max(a, b - 1))
        chunks.append({'index': i, 'char_start': a, 'char_end': b,
                       'line_start': line_s, 'line_end': line_e,
                       'text': redact_text(text[a:b])})
    return chunks


def _python_structure(raw):
    """Parse Python as data only (ast.parse, no import/exec)."""
    info = {'docstring': '', 'symbols': [], 'imports': [], 'tests': [], 'parse_error': None}
    try:
        tree = ast.parse(raw)
    except Exception as exc:
        info['parse_error'] = type(exc).__name__
        return info
    info['docstring'] = redact_text((ast.get_docstring(tree, clean=False) or '')[:2000])
    for node in tree.body:
        if isinstance(node, ast.Import):
            info['imports'].append(redact_text(ast.unparse(node)))
        elif isinstance(node, ast.ImportFrom):
            info['imports'].append(redact_text(ast.unparse(node)))
    def walk(body, prefix=''):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = prefix + node.name
                doc = redact_text((ast.get_docstring(node, clean=False) or '')[:600])
                info['symbols'].append({'kind': 'function', 'name': q,
                                        'line': node.lineno, 'end_line': getattr(node, 'end_lineno', node.lineno),
                                        'doc': doc})
                if node.name.startswith('test_') and len(info['tests']) < MAX_EXTRACT_ITEMS:
                    info['tests'].append(q)
            elif isinstance(node, ast.ClassDef):
                q = prefix + node.name
                doc = redact_text((ast.get_docstring(node, clean=False) or '')[:600])
                info['symbols'].append({'kind': 'class', 'name': q,
                                        'line': node.lineno, 'end_line': getattr(node, 'end_lineno', node.lineno),
                                        'doc': doc})
                if node.name.startswith('Test') and len(info['tests']) < MAX_EXTRACT_ITEMS:
                    info['tests'].append(q)
                walk(node.body, q + '.')
    walk(tree.body)
    info['symbols'] = info['symbols'][:MAX_EXTRACT_ITEMS]
    info['imports'] = info['imports'][:MAX_EXTRACT_ITEMS]
    info['tests'] = info['tests'][:MAX_EXTRACT_ITEMS]
    return info


def _markdown_structure(text):
    lines = text.splitlines()
    sections = []
    in_fence = False
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith('```'):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r'^(#{1,6})\s+(.+?)\s*#*\s*$', line)
        if m:
            sections.append({'level': len(m.group(1)),
                             'title': redact_text(m.group(2))[:240], 'line': i})
    sections = sections[:MAX_EXTRACT_ITEMS]
    claims = []
    for j, sec in enumerate(sections):
        end = (sections[j + 1]['line'] - 1) if j + 1 < len(sections) else len(lines)
        body_line = None
        for ln in range(sec['line'] + 1, end + 1):
            if lines[ln - 1].strip():
                body_line = ln
                break
        if body_line is not None:
            text_line = redact_text(lines[body_line - 1].strip())[:300]
            claims.append({'text': text_line,
                           'citation': f"#L{sec['line']}-L{body_line}"})
    if not sections:
        for i, line in enumerate(lines, 1):
            if line.strip():
                claims.append({'text': redact_text(line.strip())[:300],
                               'citation': f'#L{i}-L{i}'})
                break
    return sections, claims[:MAX_EXTRACT_ITEMS]


def distill(path):
    """Extract a structured knowledge record from a raw artifact. Pure read.

    R236: reads the whole file (bounded by MAX_FILE_BYTES at enumeration),
    hashes the complete raw bytes, and extracts structure with source
    citations: Python symbols/imports/docstrings/tests via ast.parse (never
    imports or executes), markdown sections, JSON keys and JSONL record
    counts, plus line/character offset chunks. Redaction (R235) is applied to
    every stored string before persistence. Returns DISTILL_UNREADABLE on read
    failure and None for genuinely blank files.
    """
    try:
        with open(path, 'rb') as f:
            raw_bytes = f.read()
    except OSError:
        return DISTILL_UNREADABLE
    try:
        raw = raw_bytes.decode('utf-8', errors='replace')
    except Exception as e:
        return DISTILL_UNREADABLE
    if not raw.strip():
        return None
    ext = os.path.splitext(path)[1].lower()
    doc_type = {'.py': 'python', '.md': 'markdown', '.json': 'json', '.jsonl': 'jsonl'}.get(ext, 'text')
    content_hash = hashlib.sha256(raw_bytes).hexdigest()
    title = redact_text(os.path.splitext(os.path.basename(path))[0])
    safe_path = redact_text(path)
    rec = {'schema': 'assimilation_record_v2', 'hash': content_hash,
           'content_sha256': content_hash, 'size_bytes': len(raw_bytes),
           'line_count': len(raw.splitlines()), 'doc_type': doc_type,
           'title': title, 'source_path': safe_path}
    total_chunks = (len(raw) + MAX_CHUNK_CHARS - 1) // MAX_CHUNK_CHARS if raw else 0
    rec['chunk_count'] = total_chunks
    rec['chunks_truncated'] = total_chunks > MAX_STORED_CHUNKS
    rec['chunks'] = _chunks_for(raw, total_chunks)
    rec['symbols'], rec['imports'], rec['tests'] = [], [], []
    rec['sections'], rec['claims'], rec['json_keys'], rec['jsonl_records'] = [], [], [], None
    redacted = redact_text(raw)

    if doc_type == 'python':
        info = _python_structure(raw)
        rec.update(info)
        for s in rec['symbols']:
            if s['doc']:
                rec['claims'].append({'text': s['doc'][:300],
                                      'citation': f"{safe_path}#L{s['line']}-L{s['end_line']}"})
        if rec['docstring']:
            rec['claims'].insert(0, {'text': rec['docstring'][:300], 'citation': f'{safe_path}#L1'})
        rec['claims'] = rec['claims'][:MAX_EXTRACT_ITEMS]
        body = redacted[:MAX_CHARS_PER_DOC]
    elif doc_type in ('.json', '.jsonl', 'json', 'jsonl'):
        if doc_type == 'json':
            try:
                obj = redact_structure(json.loads(raw))
                if isinstance(obj, dict):
                    rec['json_keys'] = sorted(str(k) for k in obj.keys() if not _is_sensitive_key(str(k)))[:MAX_EXTRACT_ITEMS]
                    keep = {k: v for k, v in obj.items()
                            if isinstance(v, (str, int, float, bool)) and not _is_sensitive_key(k)}
                    body = json.dumps(keep, ensure_ascii=False)[:MAX_CHARS_PER_DOC]
                else:
                    body = json.dumps(obj, ensure_ascii=False)[:MAX_CHARS_PER_DOC]
            except Exception as e:
                body = redacted[:MAX_CHARS_PER_DOC]
        else:
            count, first = 0, None
            for line in raw.splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    count += 1
                    if first is None:
                        first = obj
                except Exception as e:
                    continue
            rec['jsonl_records'] = count
            if isinstance(first, dict):
                rec['json_keys'] = sorted(str(k) for k in redact_structure(first).keys())[:MAX_EXTRACT_ITEMS]
                keep = {k: v for k, v in redact_structure(first).items()
                        if isinstance(v, (str, int, float, bool)) and not _is_sensitive_key(str(k))}
                body = json.dumps(keep, ensure_ascii=False)[:MAX_CHARS_PER_DOC]
            elif first is not None:
                body = json.dumps(redact_structure(first), ensure_ascii=False)[:MAX_CHARS_PER_DOC]
            else:
                body = redacted[:MAX_CHARS_PER_DOC]
        for k in rec['json_keys']:
            rec['claims'].append({'text': str(k), 'citation': f'{safe_path}#L1'})
        body = re.sub(r'```.*?```', '[code elided]', body, flags=re.S)
        body = re.sub(r'```.*', '[code elided]', body, flags=re.S)
    else:
        if doc_type == 'markdown':
            rec['sections'], rec['claims'] = _markdown_structure(raw)
            rec['claims'] = [dict(c, citation=safe_path + c['citation']) for c in rec['claims']]
        else:
            for i, line in enumerate(raw.splitlines(), 1):
                if line.strip():
                    rec['claims'].append({'text': redact_text(line.strip())[:300],
                                          'citation': f'{safe_path}#L{i}-L{i}'})
                    break
        body = re.sub(r'```.*?```', '[code elided]', redacted, flags=re.S)
        body = re.sub(r'```.*', '[code elided]', body, flags=re.S)
        body = re.sub(r'[ \t]+', ' ', body)[:MAX_CHARS_PER_DOC]
    rec['body'] = redact_text(body)
    return redact_structure(rec)


def assimilate(engine, roots, max_files=None, max_depth=None, verbose=True,
               sweep=False, sweep_offset=0, sweep_after=None, candidates=None, max_scan=None):
    """Register distilled past-work knowledge as Assimilation-faculty
    capabilities. Idempotent via content hash. Distilled bodies live in
    engine._assimilation_store keyed by capability name (Capability is
    frozen and has no metadata field). Returns stats.

    sweep=True enables the estate-wide rotating cursor: candidates are
    enumerated once (sorted, deterministic) and a wraparound window starting
    at sweep_offset is processed. R235: when sweep_after (last processed
    path) is supplied, the start is resolved by path anchor so insertions or
    deletions before the cursor neither skip nor repeat work. max_files bounds
    files that need distillation; max_scan independently bounds total
    candidates examined. stats reports next_offset and sweep_after.

    candidates, when given, is processed instead of the root walk (R282
    batch slicing); max_files still bounds the slice when candidates is None.
    """
    from Core.events import Capability
    idx = engine.transfer_engine.capability_index
    store = getattr(engine, '_assimilation_store', None)
    if store is None:
        store = engine._assimilation_store = {}
    stats = {'scanned': 0, 'registered': 0, 'dup_hash': 0, 'dup_name': 0,
             'empty': 0, 'unchanged': 0, 'vanished': 0, 'unreadable': 0,
             'sweep_after': sweep_after if isinstance(sweep_after, str) else ''}
    path_index = getattr(engine, '_assimilation_path_index', None)
    use_index = isinstance(path_index, dict)
    # Archaeology fabric hook (R245): observe copies and registrations in the
    # occurrence ledger. Absent on engines without the fabric; never fatal.
    _arch = getattr(engine, '_archaeology_observer', None)
    if _arch is not None and not getattr(_arch, 'roots', None):
        try:
            _arch.set_roots(roots)
        except Exception as e:
            _arch = None

    def _arch_note(path, sha, st, outcome):
        if _arch is None:
            return
        try:
            _arch.note(path, sha, size=getattr(st, 'st_size', None),
                       mtime_ns=getattr(st, 'st_mtime_ns', None), outcome=outcome)
        except Exception as e:
            pass

    def remember(path, st, content_hash):
        # Path index is an acceleration hint only; the store remains authoritative.
        if st is None:
            try:
                st = os.stat(path)
            except OSError:
                return
        entry = [st.st_size, st.st_mtime_ns, content_hash]
        if path_index.get(path) != entry:
            path_index[path] = entry
            dirty = getattr(engine, '_assimilation_index_dirty', None)
            if dirty is not None:
                dirty.append(path)
    processed = 0
    if sweep:
        if candidates is None:
            candidates = _enumerate_candidates(roots, max_depth)
        n = len(candidates)
        if max_files is None:
            max_files = 500
        if sweep_after:
            start = resolve_sweep_start(candidates, sweep_after)
        else:
            start = sweep_offset % max(1, n)

        def _sweep_iter():
            pos = start
            remaining = n
            last_anchor = stats['sweep_after']
            while (remaining > 0 and processed < max_files
                   and (max_scan is None or stats['scanned'] < max_scan)):
                remaining -= 1
                p = candidates[pos]
                pos = (pos + 1) % n
                last_anchor = p
                yield p
            stats['next_offset'] = pos if n else 0
            stats['sweep_after'] = last_anchor
        files = _sweep_iter()
        stats['total_candidates'] = n
    else:
        files = candidates if candidates is not None else iter_knowledge_files(roots, max_files, max_depth)
    known_hashes = {v['hash'] for v in store.values()}
    for path in files:
        stats['scanned'] += 1
        if verbose and stats['scanned'] % 2000 == 0:
            print(f"[ASSIMILATE] scanned {stats['scanned']}, registered {stats['registered']}", flush=True)
        try:
            st = os.stat(path)
        except OSError:
            stats['vanished'] += 1
            processed += 1
            continue
        if use_index:
            ent = path_index.get(path)
            if (ent and len(ent) >= 3 and ent[0] == st.st_size
                    and ent[1] == st.st_mtime_ns
                    and (ent[2] in known_hashes
                         or ent[2] == EMPTY_DOC_INDEX_HASH)):
                if ent[2] == EMPTY_DOC_INDEX_HASH:
                    stats['empty'] += 1
                else:
                    stats['dup_hash'] += 1
                stats['unchanged'] += 1
                continue
        processed += 1
        rec = distill(path)
        if rec is DISTILL_UNREADABLE:
            stats['unreadable'] += 1
            continue
        if rec is None:
            stats['empty'] += 1
            if use_index:
                remember(path, st, EMPTY_DOC_INDEX_HASH)
            continue
        if rec['hash'] in known_hashes:
            stats['dup_hash'] += 1
            _arch_note(path, rec.get('content_sha256') or rec['hash'], st, 'dup_hash')
            if use_index:
                remember(path, st, rec['hash'])
            continue
        name = f"assimilated.{rec['title'][:80]}.{rec['hash'][:8]}"
        if name in idx:
            # The capability index can outlive the distilled-body store (older
            # runs registered names before the store format changed).  The
            # store is authoritative for bodies: re-attach the record instead
            # of dropping the knowledge forever as a duplicate name.
            if name in store:
                stats['dup_name'] += 1
                _arch_note(path, rec.get('content_sha256') or rec['hash'], st, 'dup_name')
                continue
            store[name] = rec
            known_hashes.add(rec['hash'])
            if use_index:
                remember(path, st, rec['hash'])
            stats['repaired_store'] = stats.get('repaired_store', 0) + 1
            _arch_note(path, rec.get('content_sha256') or rec['hash'], st, 'repaired_store')
            continue
        cap = Capability(
            name=name,
            faculty='Assimilation',
            input_contract='research.raw',
            output_contract='research.distilled',
            description=rec['body'][:500].replace('\n', ' '),
            version='1.0',
            provides=('assimilation.distilled_knowledge',))
        engine.transfer_engine.register_capability(cap)
        store[name] = rec
        known_hashes.add(rec['hash'])
        if use_index:
            remember(path, st, rec['hash'])
        stats['registered'] += 1
        _arch_note(path, rec.get('content_sha256') or rec['hash'], st, 'registered')
    if _arch is not None:
        try:
            engine._archaeology_last_flush = _arch.flush()
        except Exception as e:
            pass
    if verbose:
        print(f"[ASSIMILATE] {stats}")
    return stats

# ---------------------------------------------------------------------------
# Retrieval from the distilled knowledge store
# ---------------------------------------------------------------------------
# Natural-language lookup needs to match what a document says, not what its
# filename happens to be.  Paths and capability names deliberately stay out of
# the ranking text: only titles and distilled chunk bodies contribute.  BM25
# gives rare topical terms more weight and normalises for document length, so
# a short note can outrank a huge generic log when it actually answers the
# question.  Deterministic, read-only, no model download or network call.
_SEARCH_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SEARCH_STOPWORDS = frozenset("""
a an and are as at be by for from has have how in is it its of on or that the
this to was were what when where which who why will with without into over
under across through between after before each every all any some no not but
if then than so can could may might must should would do does did done being
been i you we they he she them their our your my me us also more most only
other such same own too very just now here there about
""".split())


def _search_stem(token):
    """Light, deterministic stemming shared by index and query terms."""
    if len(token) > 4 and token.endswith('ies'):
        return token[:-3] + 'y'
    for suffix in ('ingly', 'edly', 'ing', 'ed', 'es', 's'):
        if len(token) > len(suffix) + 2 and token.endswith(suffix):
            if suffix == 's' and token.endswith(('ss', 'us', 'is')):
                continue
            return token[:-len(suffix)]
    return token


def _search_terms(text):
    return [_search_stem(t) for t in _SEARCH_TOKEN_RE.findall((text or '').lower())
            if len(t) >= 3 and t not in _SEARCH_STOPWORDS]


def retrieve(store, query, limit=10):
    """Return assimilation records ranked against a natural-language query.

    Scoring uses BM25 over each record's title and distilled chunk text.  File
    paths and generated capability names are intentionally excluded so a hit
    demonstrates that the stored knowledge answers the query, not that the
    caller guessed a filename.  Returns dictionaries with name, title,
    source_path, score, and a short excerpt; never mutates ``store``.
    """
    query_terms = _search_terms(query)
    if not store or not query_terms:
        return []
    try:
        limit = max(1, int(limit))
    except (TypeError, ValueError):
        limit = 10
    docs = []
    total_len = 0
    for name, rec in store.items():
        if not isinstance(rec, dict):
            continue
        chunks = rec.get('chunks') or []
        chunk_text = '\n'.join(
            c.get('text', '') for c in chunks if isinstance(c, dict))
        body = chunk_text or rec.get('body', '') or ''
        title = rec.get('title', '') or ''
        toks = _search_terms(title + '\n' + body)
        if not toks:
            continue
        counts = {}
        for term in toks:
            counts[term] = counts.get(term, 0) + 1
        docs.append((name, rec, title, body, toks, counts))
        total_len += len(toks)
    if not docs:
        return []
    q_counts = {}
    for term in query_terms:
        q_counts[term] = q_counts.get(term, 0) + 1
    wanted = set(q_counts)
    doc_freq = {}
    for _, _, _, _, _, counts in docs:
        for term in wanted:
            if term in counts:
                doc_freq[term] = doc_freq.get(term, 0) + 1
    n_docs = len(docs)
    avg_len = total_len / n_docs
    scored = []
    for name, rec, title, body, toks, counts in docs:
        score = 0.0
        dl = len(toks)
        for term, q_weight in q_counts.items():
            freq = counts.get(term, 0)
            if not freq:
                continue
            dfreq = doc_freq.get(term, 0)
            idf = math.log(
                1.0 + (n_docs - dfreq + 0.5) / (dfreq + 0.5))
            denom = freq + 1.2 * (1.0 - 0.75 + 0.75 * dl / avg_len)
            score += q_weight * idf * freq * (1.2 + 1.0) / denom
        if score > 0.0:
            scored.append((score, name, rec, title, body))
    scored.sort(key=lambda item: (-item[0], item[1]))
    hits = []
    for score, name, rec, title, body in scored[:limit]:
        excerpt = re.sub(r'\s+', ' ', body).strip()[:280]
        hits.append({
            'name': name,
            'title': title,
            'source_path': rec.get('source_path', ''),
            'score': round(score, 4),
            'excerpt': excerpt,
        })
    return hits

