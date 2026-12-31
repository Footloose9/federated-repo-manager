"""Refresh the vault side of the estate knowledge layer (librarian + RAG).

The librarian index and the lexical RAG index are fingerprinted over the whole estate+vault
tree by ``engine_state/estate_knowledge_layer.py``. Re-running the full ``index`` / ``rag``
commands re-hashes every estate file just to pick up a handful of edited Obsidian notes. This
module keeps the same record schemas but rebuilds ONLY the vault rows and vault chunks, leaving
every estate row/chunk exactly as written, and only rewrites files when the vault side actually
changed: identical inputs yield ``changed: False`` and no write, so the refresh is idempotent
and the vault coverage of both indexes follows the notes deterministically.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import List, Optional

TEXT_SUFFIXES = (".md", ".py", ".json", ".txt", ".svelte", ".ts", ".js", ".yml", ".yaml", ".c", ".h", ".cs")
NOISE = ("node_modules", "quarantine", "build", "dist", ".r221", "canonical_encrypted",
         "\\.git\\", "__pycache__", ".next", "\\out\\", "intermediate", "\\.pytest_cache")
CHUNK_CHARS = 2000
CHUNK_MIN = 200
MAX_FILE_BYTES = 2_000_000


def default_vault_root() -> Optional[str]:
    """Return the configured vault root when it exists, else ``None``."""
    root = os.environ.get("FABRICA_OBSIDIAN_VAULT") or r"C:\Users\iamhu\Obsidian"
    return root if os.path.isdir(root) else None


def _walk(root: str) -> List[str]:
    out: List[str] = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in (".git", "node_modules", "__pycache__", ".venv") and not d.startswith(".r221")]
        for f in fn:
            out.append(os.path.join(dp, f))
    return sorted(out)


def _role_of(path: str) -> str:
    n = path.lower()
    if n.endswith(".md"):
        return "doc"
    if n.endswith(".py"):
        return "code"
    if n.endswith(".json"):
        return "data"
    if n.endswith(".txt"):
        return "text"
    if n.endswith((".svelte", ".ts", ".js")):
        return "code"
    if n.endswith((".db", ".sqlite", ".pkl", ".log")):
        return "artifact"
    if n.endswith((".csv", ".jsonl")):
        return "data"
    return "other"


def _sha256_file(p: str, chunk: int = 1 << 20) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            while True:
                b = f.read(chunk)
                if not b:
                    break
                h.update(b)
        return h.hexdigest()
    except Exception:
        return None


def _vault_rows(vault: str) -> List[dict]:
    rows = []
    for p in _walk(vault):
        try:
            st = os.stat(p)
            rows.append({
                "path": p,
                "rel": os.path.relpath(p, vault),
                "kind": "vault",
                "role": _role_of(p),
                "size": st.st_size,
                "mtime": datetime.datetime.fromtimestamp(st.st_mtime, datetime.timezone.utc).isoformat(),
                "sha256": _sha256_file(p),
            })
        except Exception:
            rows.append({"path": p, "rel": "", "kind": "vault", "role": "error",
                         "size": 0, "mtime": "", "sha256": None})
    return rows


def _rag_vault_chunks(vault: str) -> List[dict]:
    chunks = []
    for p in _walk(vault):
        low = p.lower()
        if any(n.lower() in low for n in NOISE):
            continue
        try:
            if not p.lower().endswith(TEXT_SUFFIXES) or os.path.getsize(p) >= MAX_FILE_BYTES:
                continue
            with open(p, encoding="utf-8", errors="replace") as fh:
                s = fh.read()
        except Exception:
            continue
        for i in range(0, len(s), CHUNK_CHARS):
            c = s[i:i + CHUNK_CHARS].strip()
            if len(c) > CHUNK_MIN:
                chunks.append({"path": p, "idx": i // CHUNK_CHARS, "text": c})
    return chunks


def _norm(p: str) -> str:
    return os.path.normcase(p).replace("\\", "/")


def _load_jsonl(path: str) -> List[dict]:
    if not os.path.isfile(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


def _atomic_write(path: str, text: str) -> None:
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        # Windows: os.replace can fail transiently when a reader or scanner holds the
        # destination open (sharing violation / access denied). Retry briefly, then give up.
        last = None
        for i in range(10):
            try:
                os.replace(tmp, path)
                return
            except OSError as exc:
                last = exc
                time.sleep(0.05 * (i + 1))
        raise last
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _dump_jsonl(rows: List[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def _tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def sync_vault(engine_dir: Optional[str] = None, vault_dir: Optional[str] = None,
               now: Optional[str] = None) -> dict:
    """Rebuild the vault rows/chunks of the librarian and RAG indexes in place.

    ``engine_dir`` defaults to ``<repo>/engine_state``; ``vault_dir`` defaults to the
    configured Obsidian vault. Returns a per-index report; ``changed`` is True only when the
    vault side differed from what is already on disk (in which case that file was rewritten).
    """
    engine = str(Path(engine_dir) if engine_dir else Path(__file__).resolve().parents[1] / "engine_state")
    vault = vault_dir if vault_dir is not None else default_vault_root()
    if not vault or not os.path.isdir(vault):
        return {"ok": False, "stage": "vault", "error": f"vault root not found: {vault!r}"}
    stamp = now or datetime.datetime.now(datetime.timezone.utc).isoformat()
    report = {"ok": True, "vault": vault, "engine_dir": engine, "changed": False}

    # ---- librarian: estate rows untouched, vault rows rebuilt
    lib_path = os.path.join(engine, "estate_librarian.jsonl")
    rows = _load_jsonl(lib_path)
    estate_rows = [r for r in rows if r.get("kind") != "vault"]
    old_vault = [r for r in rows if r.get("kind") == "vault"]
    new_vault = _vault_rows(vault)
    lib_changed = new_vault != old_vault
    if lib_changed:
        _atomic_write(lib_path, _dump_jsonl(estate_rows + new_vault))
        all_rows = estate_rows + new_vault
        by_kind, by_role = {}, {}
        for r in all_rows:
            by_kind[r.get("kind", "other")] = by_kind.get(r.get("kind", "other"), 0) + 1
            by_role[r.get("role", "other")] = by_role.get(r.get("role", "other"), 0) + 1
        sum_path = os.path.join(engine, "estate_librarian_summary.json")
        summary = {}
        if os.path.isfile(sum_path):
            try:
                with open(sum_path, encoding="utf-8") as fh:
                    summary = json.load(fh)
            except Exception:
                summary = {}
        summary.update({
            "generated": stamp, "file_count": len(all_rows), "by_kind": by_kind, "by_role": by_role,
            "total_bytes": sum(r.get("size", 0) for r in all_rows if r.get("size")),
            "hashed": sum(1 for r in all_rows if r.get("sha256")),
            "unhashed": sum(1 for r in all_rows if not r.get("sha256")),
            "librarian_jsonl": lib_path,
        })
        _atomic_write(sum_path, json.dumps(summary, indent=2, ensure_ascii=False))
    report["librarian"] = {"changed": lib_changed, "vault_rows": len(new_vault),
                           "vault_markdown": sum(1 for r in new_vault if str(r.get("path", "")).lower().endswith(".md")),
                           "estate_rows": len(estate_rows)}

    # ---- rag: estate chunks untouched, vault chunks rebuilt
    rag_path = os.path.join(engine, "estate_rag.jsonl")
    vprefix = _norm(vault).rstrip("/") + "/"
    chunks = _load_jsonl(rag_path)
    estate_chunks = [c for c in chunks if not _norm(str(c.get("path", ""))).startswith(vprefix)]
    old_vchunks = [c for c in chunks if _norm(str(c.get("path", ""))).startswith(vprefix)]
    new_vchunks = _rag_vault_chunks(vault)
    rag_changed = new_vchunks != old_vchunks
    if rag_changed:
        all_chunks = new_vchunks + estate_chunks
        _atomic_write(rag_path, _dump_jsonl(all_chunks))
        df = {}
        for c in all_chunks:
            for w in set(_tokens(str(c.get("text", "")))):
                df[w] = df.get(w, 0) + 1
        meta = {"N": len(all_chunks), "vocab": len(df),
                "files": len({_norm(str(c.get("path", ""))) for c in all_chunks}),
                "noise_excluded": True, "scope": "estate+vault", "mode": "lexical"}
        _atomic_write(rag_path + ".meta.json", json.dumps(meta, ensure_ascii=False))
    report["rag"] = {"changed": rag_changed, "vault_chunks": len(new_vchunks),
                     "vault_markdown": len({_norm(str(c.get("path", ""))) for c in new_vchunks if str(c.get("path", "")).lower().endswith(".md")}),
                     "estate_chunks": len(estate_chunks)}
    report["changed"] = bool(lib_changed or rag_changed)
    return report


if __name__ == "__main__":
    print(json.dumps(sync_vault(), ensure_ascii=False))
