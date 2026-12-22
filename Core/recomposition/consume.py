"""Deterministic self-consumption: one piece at a time, own capabilities first.

The owner's direction (2026-12-22): the estate is a box of pieces that must be
cleaned, stored away, or reused and assimilated until everything is consumed —
and then the system consumes its own capabilities too, cross-transferring what
it knows across all of itself, under its own direction.

This module is the self-consumption arm of Core.recomposition. It walks the
live capability surface (tracked Python modules under Core/ and Faculties/)
deterministically in path order, one piece per step, and appends one record per
piece to an append-only store, engine_state/consumption.jsonl:

  * identity   — path, sha256, bytes, lines
  * shape      — top-level functions, classes, and their public names
  * test       — whether any Tests/test_*.py refers to the module stem
  * cross-transfer — which anchored lexicon terms this module names
  * disposition — closed set, derived by rule, never guessed:
        cross_transferred_verified  names anchored terms and is test-referred
        cross_transferred           names anchored terms, no test reference
        retain_active               no anchored terms, test-referred (in use)
        orphan_candidate            neither — flagged for a later chain of custody

Rules: read-only on everything except the consumption store, which is append
only. A changed module appends a superseding record (basis names the old
sha256); an unchanged one appends nothing, so the run is idempotent and
resumable across process restarts. Nothing is executed, moved, or deleted.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path

from Core.recomposition import lexicon

REPO = Path(__file__).resolve().parents[2]
STORE = REPO / "engine_state" / "consumption.jsonl"
ROOTS = ("Core", "Faculties")
DISPOSITIONS = (
    "cross_transferred_verified",
    "cross_transferred",
    "retain_active",
    "orphan_candidate",
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


class Store:
    """Append-only JSONL consumption records."""

    def __init__(self, path: Path, create: bool = False):
        self.path = Path(path)
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.touch(exist_ok=True)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.rows = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    self.rows.append(json.loads(line))

    @property
    def latest(self) -> dict:
        out = {}
        for r in self.rows:
            out[r["path"]] = r
        return out

    def append(self, record: dict) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        self.rows.append(record)


def live_modules(repo: Path = REPO) -> list[str]:
    repo = Path(repo)
    """Tracked .py modules under the capability roots, sorted (deterministic)."""
    r = subprocess.run(["git", "ls-files", "-z", "--", *ROOTS], cwd=str(repo),
                       capture_output=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[:200])
    out = []
    for raw in r.stdout.decode("utf-8", "replace").split("\0"):
        if raw.endswith(".py") and "_retired_mirrors" not in raw:
            out.append(raw)
    return sorted(out)


def _test_texts(repo: Path) -> list[str]:
    d = repo / "Tests"
    return [p.read_text(encoding="utf-8", errors="replace") for p in sorted(d.glob("test_*.py"))]


def _shape(text: str) -> dict:
    """Top-level defs/classes without executing the module; syntax errors tolerated."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {"functions": [], "classes": [], "parse_error": True}
    funcs = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    classes = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
    return {"functions": funcs, "classes": classes, "parse_error": False}


def _terms_in(text: str, terms: list[str]) -> list[str]:
    found = []
    for t in terms:
        spaced = re.escape(t.replace("_", " "))
        if re.search(r"\b" + spaced + r"\b", text, re.IGNORECASE) or re.search(r"\b" + re.escape(t) + r"\b", text):
            found.append(t)
    return found


def facts(repo: Path, rel: str, terms: list[str], tests: list[str]) -> dict:
    p = repo / rel
    text = p.read_text(encoding="utf-8", errors="replace")
    stem = Path(rel).stem
    has_test = any(re.search(r"\b" + re.escape(stem) + r"\b", t) for t in tests) if stem != "__init__" else any(
        re.search(r"\b" + re.escape(Path(rel).parent.name) + r"\b", t) for t in tests)
    shape = _shape(text)
    named = _terms_in(text, terms)
    if named and has_test:
        disp = "cross_transferred_verified"
    elif named:
        disp = "cross_transferred"
    elif has_test:
        disp = "retain_active"
    else:
        disp = "orphan_candidate"
    return {
        "ts": _now(), "kind": "capability", "path": rel, "sha256": _sha(p),
        "bytes": p.stat().st_size, "lines": text.count("\n") + 1,
        "functions": len(shape["functions"]), "classes": len(shape["classes"]),
        "public_names": sorted(set(shape["functions"] + shape["classes"]))[:40],
        "parse_error": shape["parse_error"], "has_test_reference": bool(has_test),
        "terms": named, "disposition": disp, "actor": "recomposition:consume",
    }


def _terms(repo: Path) -> list[str]:
    lex = repo / "engine_state" / "lexicon.jsonl"
    if not lex.is_file():
        return []
    st = lexicon.Store(lex, create=False)
    return sorted(st.definitions)


def pending(repo: Path, store: Store) -> list[str]:
    repo = Path(repo)
    latest = store.latest
    out = []
    for rel in live_modules(repo):
        rec = latest.get(rel)
        if rec is None or rec.get("sha256") != _sha(repo / rel):
            out.append(rel)
    return out


def step(repo: Path, store: Store, terms: list[str] | None = None, tests: list[str] | None = None) -> dict | None:
    repo = Path(repo)
    """Consume exactly one pending piece; return its record, or None if caught up."""
    todo = pending(repo, store)
    if not todo:
        return None
    rel = todo[0]
    if terms is None:
        terms = _terms(repo)
    if tests is None:
        tests = _test_texts(repo)
    rec = facts(repo, rel, terms, tests)
    old = store.latest.get(rel)
    if old is not None:
        rec["basis"] = f"supersedes sha256:{old['sha256']}; content changed"
    elif not rec.get("basis"):
        rec["basis"] = "initial consumption of a live capability module"
    store.append(rec)
    return rec


def run(repo: Path, store: Store, max_steps: int = 1000) -> dict:
    repo = Path(repo)
    terms = _terms(repo)
    tests = _test_texts(repo)
    done = []
    for _ in range(max_steps):
        rec = step(repo, store, terms, tests)
        if rec is None:
            break
        done.append(rec)
    return {"processed": len(done), "pending_after": len(pending(repo, store)),
            "last": done[-1] if done else None}


def status(repo: Path, store: Store) -> dict:
    repo = Path(repo)
    latest = store.latest
    mods = live_modules(repo)
    tally = {d: 0 for d in DISPOSITIONS}
    for rel in mods:
        rec = latest.get(rel)
        if rec:
            tally[rec["disposition"]] = tally.get(rec["disposition"], 0) + 1
    term_cov = {}
    terms = _terms(repo)
    for t in terms:
        term_cov[t] = sorted(rel for rel in mods if latest.get(rel) and t in latest[rel].get("terms", []))
    return {
        "store": str(store.path.relative_to(repo)) if store.path.is_relative_to(repo) else str(store.path),
        "rows": len(store.rows), "live_modules": len(mods),
        "consumed": sum(1 for rel in mods if rel in latest),
        "pending": len(pending(repo, store)), "tally": tally,
        "terms": len(terms),
        "terms_with_capability": sum(1 for v in term_cov.values() if v),
        "terms_without_capability": sorted(t for t, v in term_cov.items() if not v),
        "missing_since_record": sorted(p for p in latest if p not in mods)[:20],
    }
