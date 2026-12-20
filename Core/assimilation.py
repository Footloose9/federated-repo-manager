"""
Fabrica Ultima Assimilation — bounded ingestion of past-work knowledge.

Owner directive: consume the past work, keep the meat and potatoes,
inherit NO defects. Therefore this module:
  - NEVER executes, imports, or evals legacy code (quarantine by construction)
  - reads only declarative knowledge artifacts: .md / .json / .jsonl / .txt
  - skips vendored junk by extension and by path (node_modules, .git, venvs)
  - dedupes by content hash (idempotent: re-running adds nothing)
  - registers each distilled artifact as a Capability in the 'Assimilation'
    faculty with full provenance metadata, so the standard synthesis /
    exercise / consolidation machinery treats it as first-class evidence
"""
import os, json, hashlib, re
import bisect

KNOWLEDGE_EXTS = {'.md', '.json', '.jsonl', '.txt'}
SKIP_DIR_PAT = re.compile(
    r'(node_modules|\.git|__pycache__|\.venv|venv|site-packages|'
    r'\.pytest_cache|dist|build|\.codex-remote-attachments)', re.I)
MAX_FILE_BYTES = 2_000_000        # skip monster dumps; ledgers distill separately
MAX_CHARS_PER_DOC = 4000          # head distillation window
EMPTY_DOC_INDEX_HASH = ''          # sentinel: blank document already examined


def assimilation_roots_key(roots, max_depth=None):
    """Stable key for the configured assimilation root set.

    The persisted candidate list is only reusable while this key matches the
    active configuration; changing roots or depth invalidates the cache.
    """
    norm = sorted({os.path.normcase(os.path.abspath(r)) for r in (roots or [])})
    return json.dumps({'roots': norm, 'depth': max_depth}, sort_keys=True,
                      separators=(',', ':'))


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
    out = _SECRET_TEXT_PATTERNS[1].sub('Bearer [REDACTED]', out)
    for pat in _SECRET_TEXT_PATTERNS[2:]:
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


def distill(path):
    """Extract a clean knowledge record from a raw artifact. Pure read.

    Redaction is applied before persistence (R235): sensitive keys are dropped
    recursively and credential-shaped strings are replaced in bodies, titles,
    and paths. Returns DISTILL_UNREADABLE on read failure, None for blank.
    """
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            raw = f.read(MAX_CHARS_PER_DOC * 4)
    except OSError:
        return DISTILL_UNREADABLE
    if not raw.strip():
        return None
    h = hashlib.sha256(raw.encode('utf-8', errors='replace')).hexdigest()[:16]
    ext = os.path.splitext(path)[1].lower()
    title = redact_text(os.path.splitext(os.path.basename(path))[0])
    if ext in ('.json', '.jsonl'):
        # keep only semantic scalar keys; drop machine noise and secrets
        try:
            obj = json.loads(raw.splitlines()[0] if ext == '.jsonl' else raw)
            obj = redact_structure(obj)
            if isinstance(obj, dict):
                keep = {k: v for k, v in obj.items()
                        if isinstance(v, (str, int, float, bool))
                        and not _is_sensitive_key(k)}
                body = json.dumps(keep, ensure_ascii=False)[:MAX_CHARS_PER_DOC]
            else:
                body = json.dumps(obj, ensure_ascii=False)[:MAX_CHARS_PER_DOC]
        except Exception:
            body = redact_text(raw)[:MAX_CHARS_PER_DOC]
        # fences inside JSON string values (e.g. provider docs) get elided too
        body = re.sub(r'```.*?```', '[code elided]', body, flags=re.S)
        body = re.sub(r'```.*', '[code elided]', body, flags=re.S)  # unterminated
    else:
        # markdown/txt: redact, strip code fences and heavy markup, keep prose+headers
        raw = redact_text(raw)
        body = re.sub(r'```.*?```', '[code elided]', raw, flags=re.S)
        body = re.sub(r'```.*', '[code elided]', body, flags=re.S)  # unterminated
        body = re.sub(r'[ \t]+', ' ', body)[:MAX_CHARS_PER_DOC]
    body = redact_text(body)
    return {'hash': h, 'title': title, 'source_path': redact_text(path), 'body': body}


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
        files = iter_knowledge_files(roots, max_files, max_depth)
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
            if use_index:
                remember(path, st, rec['hash'])
            continue
        name = f"assimilated.{rec['title'][:80]}.{rec['hash'][:8]}"
        if name in idx:
            stats['dup_name'] += 1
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
    if verbose:
        print(f"[ASSIMILATE] {stats}")
    return stats
