"""Identity and lineage resolver over the archaeology ledger.

Answers, for one content hash or one path: where else does this content occur,
did this path change, what is missing from a later generation, and does
anything still living refer to it. Read-only.
"""
from __future__ import annotations

import ast
import io
import os
import re
import tokenize
from typing import Iterable, Optional

from Core.archaeology.ledger import Ledger
from Core.archaeology.cohort import iter_files, DEFAULT_EXCLUDES

TEXT_EXT = {".py", ".md", ".json", ".jsonl", ".txt", ".xml", ".ps1", ".sh",
            ".cfg", ".ini", ".toml", ".yaml", ".yml", ".csv", ".html", ".js"}

# A live *referrer* for restoration purposes is a dangling use by living
# code/config. Narrative mentions in reports and docs, and anything inside a
# record of the past, are not uses.
CODE_EXT = {".py", ".ps1", ".sh", ".js", ".toml", ".cfg", ".ini", ".yaml", ".yml"}
RECORD_SURFACE_DIRS = frozenset({"_retired_mirrors", "checkpoints", "engine_state",
                                 "_restoration_staging", "_optimization_reports"})
RECORD_SURFACE_PREFIXES = ("checkpoint_scan_",)
MIN_REFERRER_NAME = 6
NAME_RUN = re.compile(r"[a-z0-9_.\-]+")


def code_only_python(text: str) -> str:
    """Python source with comments and docstrings removed.

    A narrative mention inside a docstring or comment is documentation, not a
    use by living code.
    """
    try:
        tree = ast.parse(text)
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (SyntaxError, ValueError, tokenize.TokenError):
        return text
    doc_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", None) or []
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                expr = body[0]
                doc_lines.update(range(expr.lineno - 1, (expr.end_lineno or expr.lineno)))
    comments: dict[int, list[tuple[int, int]]] = {}
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            comments.setdefault(tok.start[0] - 1, []).append((tok.start[1], tok.end[1]))
    out: list[str] = []
    for i, line in enumerate(text.splitlines(keepends=True)):
        if i in doc_lines:
            out.append("\n" if line.endswith("\n") else "")
            continue
        if i in comments:
            chars = list(line)
            for a, b in comments[i]:
                for j in range(a, min(b, len(chars))):
                    if chars[j] not in "\r\n":
                        chars[j] = " "
            line = "".join(chars)
        out.append(line)
    return "".join(out)


def basename_owner_counts(ledger: Ledger) -> dict[str, int]:
    """How many distinct recorded paths share each basename (lower-case).

    A basename with more than one owner cannot identify a lost file from a
    bare mention, so it is not referrer evidence.
    """
    counts: dict[str, int] = {}
    rows = ledger._conn.execute("SELECT DISTINCT path FROM occurrence").fetchall()
    for (path,) in rows:
        base = os.path.basename(str(path).replace("\\", "/")).lower()
        if base:
            counts[base] = counts.get(base, 0) + 1
    return counts


def is_record_surface(path: str) -> bool:
    """True for paths that record the past rather than live in the present."""
    norm = str(path).replace("\\", "/").lower()
    parts = [p for p in norm.split("/") if p]
    if any(d in RECORD_SURFACE_DIRS for d in parts[:-1]):
        return True
    base = parts[-1] if parts else ""
    return any(base.startswith(pref) for pref in RECORD_SURFACE_PREFIXES)


class LiveReferenceIndex:
    """Live code/config mentions of a filename, under discriminating rules.

    A referrer counts only when all of these hold:
      - the file mentioning it is live code/config (not a doc, report or record),
        and for Python the mention is executable text, not a docstring or comment;
      - the mentioned basename does not already exist among live files (a
        mention of ``README.md`` says nothing about which README is meant);
      - the mention stands on token boundaries (not inside a longer name);
      - the basename is long enough to be a name rather than a fixture stub.
    Read-only; one pass over the live roots.
    """

    def __init__(self, roots: Iterable[str], *, max_files: int = 20000,
                 max_bytes: int = 64_000_000):
        self.roots = list(roots)
        self.basenames: set[str] = set()
        self.files: list[tuple[str, str]] = []
        self.scanned = 0
        total = 0
        for p, _st in iter_files(self.roots, excludes=DEFAULT_EXCLUDES):
            if is_record_surface(p):
                continue
            base = os.path.basename(p).lower()
            self.basenames.add(base)
            if len(self.files) >= max_files or total >= max_bytes:
                continue
            if os.path.splitext(base)[1] not in CODE_EXT:
                continue
            try:
                if os.path.getsize(p) > 4_000_000:
                    continue
                with open(p, "r", encoding="utf-8", errors="ignore") as fh:
                    text = fh.read()
            except OSError:
                continue
            if os.path.splitext(base)[1] == ".py":
                text = code_only_python(text)
            self.scanned += 1
            total += len(text)
            self.files.append((p.replace("\\", "/"), text.lower()))
        self._patterns: dict[str, re.Pattern] = {}
        self._token_index: Optional[dict[str, list[int]]] = None
        self._hits: dict[str, list[str]] = {}

    def _pattern(self, name: str) -> re.Pattern:
        pat = self._patterns.get(name)
        if pat is None:
            pat = re.compile(r"(?<![a-z0-9_.\-])" + re.escape(name) + r"(?![a-z0-9_.\-])")
            self._patterns[name] = pat
        return pat

    def is_discriminating(self, name: str) -> bool:
        low = (name or "").lower()
        return len(low) >= MIN_REFERRER_NAME and low not in self.basenames

    def _build_token_index(self) -> None:
        """name -> [file index], from the maximal ``[a-z0-9_.-]`` run per file.

        For a name made only of those characters the boundary pattern below
        matches exactly when the name is one such maximal run, so this index
        answers with the same files as the regex scan, in file order.
        """
        index: dict[str, list[int]] = {}
        for i, (_p, t) in enumerate(self.files):
            for tok in set(NAME_RUN.findall(t)):
                index.setdefault(tok, []).append(i)
        self._token_index = index

    def _matching_files(self, name: str) -> list[str]:
        low = name.lower()
        hits = self._hits.get(low)
        if hits is None:
            if NAME_RUN.fullmatch(low):
                if self._token_index is None:
                    self._build_token_index()
                hits = [self.files[i][0] for i in (self._token_index.get(low) or ())]
            else:
                pat = self._pattern(low)
                hits = [p for p, t in self.files if pat.search(t)]
            self._hits[low] = hits
        return hits

    def referrers(self, name: str, limit: int = 5) -> list[str]:
        if not self.is_discriminating(name):
            return []
        return self._matching_files(name)[:limit]

    def refers(self, name: str) -> bool:
        return bool(self.referrers(name, limit=1))


def multiplicity_distribution(ledger: Ledger) -> dict[int, int]:
    """{occurrence_count: number_of_hashes}. 1 means unique, >1 means copies."""
    rows = ledger._conn.execute(  # noqa: SLF001 - ledger-owned read
        "SELECT n, COUNT(*) FROM (SELECT content_sha256 AS h, COUNT(*) AS n "
        "FROM occurrence GROUP BY content_sha256) GROUP BY n ORDER BY n"
    ).fetchall()
    return {int(r[0]): int(r[1]) for r in rows}


def duplicate_groups(ledger: Ledger, limit: int = 20, min_occ: int = 2) -> list[dict]:
    rows = ledger._conn.execute(  # noqa: SLF001
        "SELECT content_sha256 AS h, COUNT(*) AS n FROM occurrence GROUP BY h "
        "HAVING n >= ? ORDER BY n DESC, h LIMIT ?", (int(min_occ), int(limit))).fetchall()
    out = []
    for r in rows:
        occ = ledger.occurrence_rows(sha=r[0], limit=500)
        out.append({"sha256": r[0], "occurrences": int(r[1]),
                    "roots": sorted({o["root"] or "?" for o in occ}),
                    "paths": [o["path"] for o in occ[:8]]})
    return out


def path_lineage(ledger: Ledger, path: str) -> list[dict]:
    rows = ledger._conn.execute(  # noqa: SLF001
        "SELECT * FROM occurrence WHERE path=? ORDER BY id", (path,)).fetchall()
    return [dict(r) for r in rows]


def identity_report(ledger: Ledger, sha: str) -> dict:
    occ = ledger.occurrence_rows(sha=sha, limit=2000)
    roots = sorted({o["root"] for o in occ})
    gens = sorted({o["generation"] for o in occ if o["generation"]})
    return {"sha256": sha, "occurrences": len(occ), "roots": roots, "generations": gens,
            "paths": [o["path"] for o in occ],
            "first_seen": min((o["first_seen"] for o in occ), default=None),
            "last_seen": max((o["last_seen"] for o in occ), default=None)}


def loss_candidates(ledger: Ledger, *, earlier_root: str, later_root: str,
                    limit: int = 500) -> list[dict]:
    """Hashes recorded under earlier_root with no occurrence under later_root.

    This is a *candidate* set only: absent from the later observation is not a
    verdict of loss (the later observation may be partial). Classification is
    the disposition planner's job.
    """
    conn = ledger._conn  # noqa: SLF001
    # The anti-join is done here rather than as a correlated NOT EXISTS: SQLite
    # resolves the subquery through idx_occ_root, re-reading every later-root
    # row for each earlier-root row (quadratic; measured >7 min on the estate
    # ledger). Two indexed reads plus a set difference is linear instead.
    later = {r[0] for r in conn.execute(
        "SELECT DISTINCT content_sha256 FROM occurrence WHERE root=?",
        (later_root,))}
    rows = [r for r in conn.execute(
        "SELECT content_sha256, MIN(path), MIN(id) FROM occurrence "
        "WHERE root=? GROUP BY content_sha256", (earlier_root,))
        if r[0] not in later]
    rows.sort(key=lambda r: r[2])
    out = []
    for h, p, _first_id in rows[:int(limit)]:
        elsewhere = conn.execute(
            "SELECT COUNT(*) FROM occurrence WHERE content_sha256=? AND root<>?",
            (h, earlier_root)).fetchone()[0]
        out.append({"sha256": h, "earlier_path": p,
                    "occurrences_anywhere": int(elsewhere)})
    return out


def live_text_corpus(roots: Iterable[str], *, max_files: int = 20000,
                     max_bytes: int = 64_000_000) -> str:
    """One pass over live text files; lowercased blob for reference checks."""
    parts: list[str] = []
    seen = total = 0
    for p, _st in iter_files(roots, excludes=DEFAULT_EXCLUDES):
        if seen >= max_files or total >= max_bytes:
            break
        if os.path.splitext(p)[1].lower() not in TEXT_EXT:
            continue
        try:
            if os.path.getsize(p) > 4_000_000:
                continue
            with open(p, "r", encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        seen += 1
        total += len(text)
        parts.append(text.lower())
    return "\n".join(parts)


def referenced_in(token: str, corpus: str) -> bool:
    if not token or len(token) < 4:
        raise ValueError("token too short to be evidence of reference")
    return token.lower() in corpus


def find_referrers(token: str, roots: Iterable[str], *, limit: int = 20,
                   max_files: int = 20000) -> list[str]:
    """Find live text files that mention ``token`` (e.g. a filename or symbol)."""
    if not token or len(token) < 4:
        raise ValueError("token too short to be evidence of reference")
    needle = token.lower()
    hits: list[str] = []
    seen = 0
    for p, _st in iter_files(roots, excludes=DEFAULT_EXCLUDES):
        if seen >= max_files:
            break
        ext = os.path.splitext(p)[1].lower()
        if ext not in TEXT_EXT:
            continue
        try:
            if os.path.getsize(p) > 4_000_000:
                continue
            with open(p, "r", encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        seen += 1
        if needle in text.lower():
            hits.append(p.replace("\\", "/"))
            if len(hits) >= limit:
                break
    return hits
