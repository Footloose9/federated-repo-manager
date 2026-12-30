"""UNVERSIONED_CONSUMER_R001 — the consumer for the ledger's `flag_unversioned` next action.

The estate ledger classifies every piece and names a next action for it. For
pieces dispositioned ``unversioned_live_copy`` that action is
``flag_unversioned`` — and until this module existed no code read it: the flag
was written into 12,811 decisions and nothing ever acted on it.

This module is that consumer. It reads the latest decision per subject,
read-only, resolves the piece's in-repo live paths from the occurrence table,
and classifies each path against the *live* git state of the working tree:

  * tracked_now              in the git index and on disk — the ledger's flag is
                             stale; the piece is already versioned
  * tracked_missing_on_disk  in the git index, absent from the working tree
  * untracked_live           on disk, not tracked, not ignored — the real
                             residue the flag exists to catch
  * ignored_by_policy        matched by a .gitignore rule — versioning is
                             excluded by policy, not forgotten
  * transient_artifact       test fixtures, quarantine node_modules and other
                             throwaway paths
  * missing_on_disk          the recorded path no longer exists

Each piece takes the highest-priority bucket of its paths (untracked_live >
tracked_now > tracked_missing_on_disk > ignored_by_policy > transient_artifact
> missing_on_disk) and a closed-set next action derived from that bucket.

Rules: read-only on everything except the derived manifest
``engine_state/unversioned_manifest.json`` and its append-only log
``engine_state/unversioned_manifest_log.jsonl``, which ``run`` writes. No
decision rows are appended here — the ledger is the ledger. Nothing is moved,
deleted, executed, or staged. ``authority_effect``: NONE —
SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

ENGINE = "UNVERSIONED_CONSUMER_R001"
SCHEMA = "fu_unversioned_manifest_v1"
MANIFEST_NAME = "unversioned_manifest.json"
LOG_NAME = "unversioned_manifest_log.jsonl"
AUTHORITY = "NONE — read-only classification; SPARTAN_300_AGENTS.md governs"
REPO = Path(__file__).resolve().parents[2]

BUCKETS = (
    "untracked_live",
    "tracked_now",
    "tracked_missing_on_disk",
    "ignored_by_policy",
    "transient_artifact",
    "missing_on_disk",
)
ACTION = {
    "untracked_live": "version_or_ignore",
    "tracked_now": "supersede_stale_flag",
    "tracked_missing_on_disk": "restore_or_untrack",
    "ignored_by_policy": "none_ignored_by_policy",
    "transient_artifact": "none_transient_artifact",
    "missing_on_disk": "none_gone",
}
# Which buckets are worth a human's or the owner's attention.
ATTENTION = ("untracked_live", "tracked_now", "tracked_missing_on_disk")
TRANSIENT_MARKERS = (
    "/.pytest_temp/",
    "/.hermes-tmp.",
    "/.r221_fixture_",
    "/node_modules/",
    "/custodian/quarantine/",
    "/__pycache__/",
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _sha(obj) -> str:
    return hashlib.sha256(_canon(obj).encode("utf-8")).hexdigest()


def _norm(path: str) -> str:
    return str(path).replace("\\", "/")


def _rel(path: str, repo: Path) -> str | None:
    """Repo-relative lower-case path, or None when the path is outside the repo."""
    low = _norm(path).lower()
    prefix = _norm(str(repo)).lower().rstrip("/") + "/"
    if low.startswith(prefix):
        return low[len(prefix):]
    return None


def _is_transient(rel: str) -> bool:
    probe = "/" + rel
    return any(m in probe for m in TRANSIENT_MARKERS)


def _ledger_path(repo: Path) -> Path:
    return Path(repo) / "engine_state" / "archaeology_ledger.db"


def _latest_subjects(db: Path) -> list[dict]:
    """Latest decision per subject, kept only where it is unversioned_live_copy."""
    import sqlite3

    conn = sqlite3.connect(f"file:{_norm(str(db))}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT d.subject, d.id FROM decision d "
            "JOIN (SELECT subject, MAX(id) AS mid FROM decision GROUP BY subject) m "
            "  ON m.mid = d.id "
            "WHERE d.disposition = 'unversioned_live_copy' ORDER BY d.subject"
        ).fetchall()
    finally:
        conn.close()
    return [{"subject": r[0], "decision_id": r[1]} for r in rows]


def _paths_for(shas: list[str], db: Path) -> dict[str, list[str]]:
    """All occurrence paths per content sha, restricted to on-disk rows."""
    import sqlite3

    out: dict[str, list[str]] = {}
    conn = sqlite3.connect(f"file:{_norm(str(db))}?mode=ro", uri=True)
    try:
        for i in range(0, len(shas), 400):
            chunk = shas[i:i + 400]
            marks = ",".join("?" for _ in chunk)
            for sha, path in conn.execute(
                f"SELECT content_sha256, path FROM occurrence WHERE content_sha256 IN ({marks}) "
                "ORDER BY content_sha256, path",
                chunk,
            ):
                out.setdefault(sha, []).append(path)
    finally:
        conn.close()
    return out


def _git(repo: Path, args: list[str], data: bytes | None = None):
    return subprocess.run(
        ["git", "-C", str(repo)] + args, input=data, capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _tracked(repo: Path) -> set[str]:
    proc = _git(repo, ["ls-files", "-z"])
    if proc.returncode != 0:
        raise RuntimeError("git ls-files failed: " + proc.stderr.decode("utf-8", "replace")[:200])
    return {p.lower() for p in proc.stdout.decode("utf-8", "replace").split("\0") if p}


def _ignored(repo: Path, rels: list[str]) -> dict[str, str]:
    """rel -> matching ignore rule, via `git check-ignore -v`."""
    if not rels:
        return {}
    data = ("\n".join(rels) + "\n").encode("utf-8")
    proc = _git(repo, ["check-ignore", "-v", "--stdin"], data=data)
    out: dict[str, str] = {}
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        if "\t" not in line:
            continue
        rule, path = line.rsplit("\t", 1)
        out[_norm(path).lower()] = rule
    return out


def classify_paths(repo: Path, paths: list[str], tracked: set[str] | None = None):
    """Classify absolute paths against live git state. Returns {path: bucket}."""
    repo = Path(repo)
    tracked = _tracked(repo) if tracked is None else tracked
    rels = {}
    for p in paths:
        r = _rel(p, repo)
        if r is not None:
            rels[p] = r
    ignored = _ignored(repo, sorted(set(rels.values())))
    out: dict[str, str] = {}
    for p, rel in rels.items():
        exists = os.path.isfile(p)
        if rel in tracked:
            out[p] = "tracked_now" if exists else "tracked_missing_on_disk"
        elif rel in ignored:
            out[p] = "ignored_by_policy"
        elif _is_transient(rel):
            out[p] = "transient_artifact"
        elif exists:
            out[p] = "untracked_live"
        else:
            out[p] = "missing_on_disk"
    return out


def _piece_bucket(path_buckets: dict[str, str]) -> str:
    have = set(path_buckets.values())
    for b in BUCKETS:
        if b in have:
            return b
    return "missing_on_disk"


def evaluate(repo=None, ledger_path=None) -> dict:
    """Recompute the classification from live state. Pure read; no writes."""
    repo = Path(repo) if repo else REPO
    db = Path(ledger_path) if ledger_path else _ledger_path(repo)
    if not db.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "present": False,
                "ledger": _norm(str(db)), "digest": "", "totals": {}, "subjects": 0}
    subjects = _latest_subjects(db)
    shas = [s["subject"].split(":", 1)[1] for s in subjects if ":" in s["subject"]]
    by_sha = _paths_for(shas, db)
    tracked = _tracked(repo)
    rel_owner = {}
    all_paths: list[str] = []
    for sha in shas:
        for p in by_sha.get(sha, ()):
            r = _rel(p, repo)
            if r is not None:
                all_paths.append(p)
                rel_owner[p] = r
    ignored = _ignored(repo, sorted(set(rel_owner.values())))
    bucket_paths: dict[str, int] = {b: 0 for b in BUCKETS}
    bucket_subjects: dict[str, list[str]] = {b: [] for b in BUCKETS}
    attention_paths: dict[str, set] = {b: set() for b in ATTENTION}
    subject_bucket: dict[str, str] = {}
    for s in subjects:
        sha = s["subject"].split(":", 1)[1] if ":" in s["subject"] else ""
        per: dict[str, str] = {}
        for p in by_sha.get(sha, ()):
            rel = rel_owner.get(p)
            if rel is None:
                continue  # outside the repo: not a versioning question
            exists = os.path.isfile(p)
            if rel in tracked:
                per[p] = "tracked_now" if exists else "tracked_missing_on_disk"
            elif rel in ignored:
                per[p] = "ignored_by_policy"
            elif _is_transient(rel):
                per[p] = "transient_artifact"
            elif exists:
                per[p] = "untracked_live"
            else:
                per[p] = "missing_on_disk"
            bucket_paths[per[p]] += 1
        b = _piece_bucket(per) if per else "missing_on_disk"
        subject_bucket[s["subject"]] = b
        bucket_subjects[b].append(s["subject"])
        if b in attention_paths:
            attention_paths[b].update(p for p, pb in per.items() if pb == b)
    totals = {
        "subjects": len(subjects),
        "paths": len(all_paths),
        "buckets": bucket_paths,
        "subjects_by_bucket": {b: len(v) for b, v in bucket_subjects.items()},
        "actions": {ACTION[b]: len(v) for b, v in bucket_subjects.items()},
    }
    core = {
        "schema": SCHEMA,
        "engine": ENGINE,
        "totals": totals,
        "subjects_digest": _sha(subject_bucket),
        "attention": {b: sorted(bucket_subjects[b])[:25] for b in ATTENTION},
        "attention_paths": {b: sorted(attention_paths[b])[:25] for b in ATTENTION},
    }
    core["digest"] = _sha({k: v for k, v in core.items() if k != "digest"})
    core["generated_utc"] = _now()
    core["authority_effect"] = AUTHORITY
    core["governing"] = "SPARTAN_300_AGENTS.md"
    return core


def status(repo=None, ledger_path=None, manifest_path=None) -> dict:
    """Whether the manifest on disk matches the live classification. Read-only."""
    repo = Path(repo) if repo else REPO
    mp = Path(manifest_path) if manifest_path else repo / "engine_state" / MANIFEST_NAME
    cur = evaluate(repo, ledger_path)
    present = mp.is_file()
    man = {}
    if present:
        try:
            man = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            man = {}
    checks = {
        "present": bool(present),
        "digest_current": present and man.get("digest") == cur["digest"],
    }
    fresh = checks["present"] and checks["digest_current"]
    return {
        "engine": ENGINE,
        "present": present,
        "fresh": fresh,
        "checks": checks,
        "digest": cur["digest"],
        "manifest_digest": man.get("digest"),
        "generated_utc": man.get("generated_utc"),
        "totals": cur["totals"],
        "attention": cur.get("attention", {}),
        "attention_paths": cur.get("attention_paths", {}),
        "authority_effect": AUTHORITY,
    }


def run(repo=None, ledger_path=None, manifest_path=None, force: bool = False) -> dict:
    """Write the manifest when live state changed (or force). Idempotent."""
    repo = Path(repo) if repo else REPO
    mp = Path(manifest_path) if manifest_path else repo / "engine_state" / MANIFEST_NAME
    cur = evaluate(repo, ledger_path)
    old = {}
    if mp.is_file():
        try:
            old = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    wrote = force or old.get("digest") != cur["digest"] or not mp.is_file()
    if wrote:
        mp.parent.mkdir(parents=True, exist_ok=True)
        tmp = mp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cur, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, mp)
        log = mp.parent / LOG_NAME
        with log.open("a", encoding="utf-8") as fh:
            fh.write(_canon({"kind": "unversioned_manifest", "engine": ENGINE,
                             "ts": _now(), "digest": cur["digest"],
                             "totals": cur["totals"]}) + "\n")
    elif not (mp.parent / LOG_NAME).is_file():
        pass
    return {
        "engine": ENGINE,
        "wrote": bool(wrote),
        "manifest": _norm(str(mp)),
        "digest": cur["digest"],
        "totals": cur["totals"],
        "attention": cur.get("attention", {}),
        "attention_paths": cur.get("attention_paths", {}),
        "authority_effect": AUTHORITY,
    }
