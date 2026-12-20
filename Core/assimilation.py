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

KNOWLEDGE_EXTS = {'.md', '.json', '.jsonl', '.txt'}
SKIP_DIR_PAT = re.compile(
    r'(node_modules|\.git|__pycache__|\.venv|venv|site-packages|'
    r'\.pytest_cache|dist|build|\.codex-remote-attachments)', re.I)
MAX_FILE_BYTES = 2_000_000        # skip monster dumps; ledgers distill separately
MAX_CHARS_PER_DOC = 4000          # head distillation window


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


def distill(path):
    """Extract a clean knowledge record from a raw artifact. Pure read."""
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            raw = f.read(MAX_CHARS_PER_DOC * 4)
    except OSError:
        return None
    if not raw.strip():
        return None
    h = hashlib.sha256(raw.encode('utf-8', errors='replace')).hexdigest()[:16]
    ext = os.path.splitext(path)[1].lower()
    title = os.path.splitext(os.path.basename(path))[0]
    if ext in ('.json', '.jsonl'):
        # keep only semantic keys; drop machine noise
        try:
            obj = json.loads(raw.splitlines()[0] if ext == '.jsonl' else raw)
            if isinstance(obj, dict):
                keep = {k: v for k, v in obj.items()
                        if isinstance(v, (str, int, float, bool))
                        and not k.startswith(('_', 'password', 'secret', 'token'))}
                body = json.dumps(keep, ensure_ascii=False)[:MAX_CHARS_PER_DOC]
            else:
                body = raw[:MAX_CHARS_PER_DOC]
        except Exception:
            body = raw[:MAX_CHARS_PER_DOC]
        # fences inside JSON string values (e.g. provider docs) get elided too
        body = re.sub(r'```.*?```', '[code elided]', body, flags=re.S)
        body = re.sub(r'```.*', '[code elided]', body, flags=re.S)  # unterminated
    else:
        # markdown/txt: strip code fences and heavy markup, keep prose+headers
        body = re.sub(r'```.*?```', '[code elided]', raw, flags=re.S)
        body = re.sub(r'```.*', '[code elided]', body, flags=re.S)  # unterminated
        body = re.sub(r'[ \t]+', ' ', body)[:MAX_CHARS_PER_DOC]
    return {'hash': h, 'title': title, 'source_path': path, 'body': body}


def assimilate(engine, roots, max_files=None, max_depth=None, verbose=True,
               sweep=False, sweep_offset=0, candidates=None):
    """Register distilled past-work knowledge as Assimilation-faculty
    capabilities. Idempotent via content hash. Distilled bodies live in
    engine._assimilation_store keyed by capability name (Capability is
    frozen and has no metadata field). Returns stats.

    sweep=True enables the estate-wide rotating cursor: candidates are
    enumerated once (sorted, deterministic) and a wraparound window of
    max_files starting at sweep_offset is processed. stats gains
    'next_offset' and 'total_candidates' so repeated passes converge over the
    whole estate instead of re-scanning the same head files forever."""
    from Core.events import Capability
    idx = engine.transfer_engine.capability_index
    store = getattr(engine, '_assimilation_store', None)
    if store is None:
        store = engine._assimilation_store = {}
    stats = {'scanned': 0, 'registered': 0, 'dup_hash': 0, 'dup_name': 0, 'empty': 0}
    if sweep:
        if candidates is None:
            candidates = _enumerate_candidates(roots, max_depth)
        n = len(candidates)
        if max_files is None:
            max_files = 500
        start = sweep_offset % max(1, n)
        files = iter([candidates[(start + i) % n]
                      for i in range(min(max_files, n))]) if n else iter([])
        stats['next_offset'] = (start + max_files) % max(1, n)
        stats['total_candidates'] = n
    else:
        files = iter_knowledge_files(roots, max_files, max_depth)
    known_hashes = {v['hash'] for v in store.values()}
    for path in files:
        stats['scanned'] += 1
        if verbose and stats['scanned'] % 2000 == 0:
            print(f"[ASSIMILATE] scanned {stats['scanned']}, registered {stats['registered']}", flush=True)
        rec = distill(path)
        if rec is None:
            stats['empty'] += 1
            continue
        if rec['hash'] in known_hashes:
            stats['dup_hash'] += 1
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
        stats['registered'] += 1
    if verbose:
        print(f"[ASSIMILATE] {stats}")
    return stats
