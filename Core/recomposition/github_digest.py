"""Decide every GitHub mirror file against the core vocabulary (read-only).

``github_intake`` recorded what the twelve mirrored repositories contain.  This
module is the next, separate step: it reads each recorded blob once more from
the bare mirror (never checked out, never executed) and attaches a decision to
it:

  * ``known_in_estate``      exact bytes already in the archaeology ledger;
  * ``cross_repo_duplicate`` same bytes appear in more than one repository
                              (``same_bytes_as`` names the first repo/path);
  * ``raw_material_<class>`` new bytes, kept as raw material classified as
                              code / test / docs / config / data / binary / other.

For every text file it also records which *core lexicon terms* (the terms of
``engine_state/lexicon_scm_dictionary.json``, matched literally, with space,
hyphen or underscore between words) occur in the path or content.  A match is
a routing hint only: it does not make the repository text authority, and no
definition is imported from it.

Outputs:
  ``engine_state/github_digest.jsonl``  one decision line per intake file.
  ``engine_state/github_digest.json``   snapshot with totals, per disposition,
      per class, per-term file/repo counts, and a digest of the rows.

Nothing is deleted, moved, overwritten, imported as authority, or executed.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STATE = REPO / "engine_state"
MIRROR_ROOT = Path("R:/GitHub_Estate")
INTAKE_FILES = STATE / "github_intake_files.jsonl"
LEXICON = STATE / "lexicon_scm_dictionary.json"
ROWS = STATE / "github_digest.jsonl"
SUMMARY = STATE / "github_digest.json"
BINARY_CLASSES = ("binary", "archive", "image", "pdf", "other")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_terms(terms_path=None) -> list[str]:
    p = Path(terms_path) if terms_path else LEXICON
    if not p.is_file():
        return []
    d = json.loads(p.read_text(encoding="utf-8"))
    entries = ((d.get("dictionary") or {}).get("entries")) or d.get("terms") or {}
    if isinstance(entries, dict):
        terms = list(entries.keys())
    else:
        terms = [str(x) for x in entries]
    return sorted({str(t).strip().lower() for t in terms if str(t).strip()})


def term_regex(term: str) -> re.Pattern:
    words = [re.escape(w) for w in term.split()]
    return re.compile(r"(?<![a-z0-9])" + r"[ _\-]+".join(words) + r"(?![a-z0-9])", re.IGNORECASE)


def match_terms(path: str, content: bytes | None, terms, patterns) -> list[str]:
    hay_path = path.lower().replace("_", " ").replace("-", " ")
    text = ""
    if content is not None:
        try:
            text = content.decode("utf-8", "ignore").lower()
        except Exception:
            text = ""
    hits = []
    for term in terms:
        pat = patterns[term]
        if pat.search(hay_path) or (text and pat.search(text)):
            hits.append(term)
    return sorted(hits)


def _blob_chunks(gitdir: Path, entries, chunk_bytes: int = 8_000_000):
    """Yield (blob_id, content_bytes) streams via one ``git cat-file --batch`` per chunk."""
    by_sha = {e["blob"]: e["size"] for e in entries}
    chunk, acc, chunks = [], 0, []
    for blob, size in by_sha.items():
        if chunk and acc + size > chunk_bytes:
            chunks.append(chunk); chunk, acc = [], 0
        chunk.append((blob, size)); acc += size
    if chunk:
        chunks.append(chunk)
    for chunk in chunks:
        inp = ("\n".join(b for b, _ in chunk) + "\n").encode("ascii")
        r = subprocess.run(["git", "--git-dir", str(gitdir), "cat-file", "--batch"],
                           input=inp, capture_output=True, timeout=600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise RuntimeError("git cat-file failed: " + r.stderr.decode("utf-8", "replace")[:200])
        data, pos = r.stdout, 0
        for blob, _size in chunk:
            nl = data.find(b"\n", pos)
            if nl < 0:
                raise RuntimeError("cat-file stream ended early")
            header = data[pos:nl].split()
            pos = nl + 1
            if len(header) < 3 or header[1] != b"blob":
                raise RuntimeError("unexpected cat-file header")
            size = int(header[2])
            yield blob, data[pos:pos + size]
            pos += size + 1


def _load_intake(files_path=None) -> list[dict]:
    p = Path(files_path) if files_path else INTAKE_FILES
    rows = []
    with p.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _repo_entries(rows: list[dict]) -> dict:
    out = {}
    for r in rows:
        out.setdefault(r["repo"], {})[r["git_blob"]] = r
    return out


def run(mirror_root=None, files_path=None, rows_path=None, summary_path=None,
        terms_path=None, only=None) -> dict:
    root = Path(mirror_root) if mirror_root else MIRROR_ROOT
    rows_path = Path(rows_path) if rows_path else ROWS
    summary_path = Path(summary_path) if summary_path else SUMMARY
    terms = load_terms(terms_path)
    patterns = {t: term_regex(t) for t in terms}
    intake = _load_intake(files_path)
    if only:
        wanted = set(only)
        intake = [r for r in intake if r["repo"] in wanted]

    sha_repos: dict[str, set] = {}
    first_seen: dict[str, str] = {}
    for r in intake:
        sha_repos.setdefault(r["sha256"], set()).add(r["repo"])
        ref = f'{r["repo"]}:{r["path"]}'
        if r["sha256"] not in first_seen or ref < first_seen[r["sha256"]]:
            first_seen[r["sha256"]] = ref

    content_by_key = {}
    by_repo = _repo_entries(intake)
    for name, entries in sorted(by_repo.items()):
        gitdir = root / (name + ".git")
        if not gitdir.is_dir():
            continue
        meta = [{"blob": b, "size": r["size"]} for b, r in entries.items()]
        for blob, content in _blob_chunks(gitdir, meta):
            rec = entries.get(blob)
            if rec is None:
                continue
            content_by_key[(name, blob)] = content

    out_rows = []
    for r in sorted(intake, key=lambda x: (x["repo"], x["path"])):
        key = (r["repo"], r["git_blob"])
        content = content_by_key.get(key)
        cls = r.get("class") or "other"
        if r.get("already_in_ledger"):
            disposition = "known_in_estate"
        elif len(sha_repos.get(r["sha256"], ())) > 1:
            disposition = "cross_repo_duplicate"
        else:
            disposition = "raw_material_" + (cls if cls in ("code", "test", "docs", "config", "data", "binary", "other") else "other")
        hits = [] if cls in BINARY_CLASSES else match_terms(r["path"], content, terms, patterns)
        row = {"repo": r["repo"], "commit": r["commit"], "path": r["path"],
               "git_blob": r["git_blob"], "sha256": r["sha256"], "size": r["size"],
               "class": cls, "language": r.get("language"),
               "disposition": disposition, "terms": hits,
               "authority_effect": "NONE"}
        if disposition == "cross_repo_duplicate":
            row["same_bytes_as"] = first_seen[r["sha256"]]
        out_rows.append(row)

    rows_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = rows_path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        for row in out_rows:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    tmp.replace(rows_path)

    by_disp: dict[str, int] = {}
    by_class: dict[str, int] = {}
    term_files: dict[str, int] = {}
    term_repos: dict[str, set] = {}
    for row in out_rows:
        by_disp[row["disposition"]] = by_disp.get(row["disposition"], 0) + 1
        by_class[row["class"]] = by_class.get(row["class"], 0) + 1
        for t in row["terms"]:
            term_files[t] = term_files.get(t, 0) + 1
            term_repos.setdefault(t, set()).add(row["repo"])
    digest = hashlib.sha256("\n".join(json.dumps(r, sort_keys=True) for r in out_rows).encode("utf-8")).hexdigest()
    summary = {"kind": "github_digest", "ts": _now(), "authority_effect": "NONE",
               "files": len(out_rows), "intake_files": len(intake),
               "terms_source": terms, "dispositions": dict(sorted(by_disp.items())),
               "classes": dict(sorted(by_class.items())),
               "term_files": dict(sorted(term_files.items(), key=lambda kv: (-kv[1], kv[0]))),
               "term_repos": {k: len(v) for k, v in sorted(term_repos.items())},
               "files_with_any_term": sum(1 for r in out_rows if r["terms"]),
               "digest": digest, "rows_path": str(rows_path)}
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=1, sort_keys=True), encoding="utf-8")
    return summary


def status(summary_path=None, rows_path=None, *, repo=None) -> dict:
    base = Path(repo) / "engine_state" if repo else STATE
    sp = Path(summary_path) if summary_path else base / "github_digest.json"
    rp = Path(rows_path) if rows_path else base / "github_digest.jsonl"
    if not sp.is_file():
        return {"present": False, "files": 0, "note": "no digest yet; run github-digest --action run"}
    s = json.loads(sp.read_text(encoding="utf-8"))
    s["present"] = True
    s["rows_present"] = rp.is_file()
    try:
        intake = json.loads((base / "github_intake.json").read_text(encoding="utf-8"))
        s["intake_total"] = (intake.get("totals") or {}).get("files")
    except Exception:
        s["intake_total"] = None
    return s
