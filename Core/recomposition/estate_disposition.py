"""ESTATE_DISPOSITION_R001 — one recorded disposition for every estate census item.

The estate census enumerates the whole estate as top-level items (files, bytes, ext_top,
default disposition "candidate"): 3.5M files / ~586 GB across 974 items on 2026-12-31.
"Assimilate the estate" cannot mean brute-forcing 3.5M files — most of the estate is a
custody mirror of this repository, caches and model stores. This module reads the newest
``engine_state/estate_census*.json`` and records, for every item, what it is:

  live_estate     — the canonical repository tree itself
  custody_mirror  — another copy of this estate (F:/R: mirrors, EstateArchive, GitHub_Estate)
  archive_backup  — backups / retired mirrors / archives of other work
  cache_model     — caches, package stores, model weights (never assimilation input)
  knowledge       — a code/documentation corpus (= assimilation candidate)
  other           — anything the rules do not place (stays visible, counted)

It writes ``engine_state/estate_disposition.json``: per-item records (path, files, bytes,
ext_top, disposition, reason, assimilable), totals per disposition, the knowledge-only
assimilation candidate list, and one digest over the records. It is a record, not an
action — nothing is deleted, moved or rewritten. HUD finding ESTATE-UNDISPOSITIONED,
godmode criterion ``estate_disposition_mapped`` and trace-gap G13 read this record.
authority_effect: NONE; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

ENGINE = "ESTATE_DISPOSITION_R001"
SCHEMA = "fu_estate_disposition_v1"
OUT_NAME = "estate_disposition.json"
FRESH_MAX_AGE_S = 86_400
CANONICAL_NAME = "fabricaultima"
DISPOSITIONS = ("live_estate", "custody_mirror", "archive_backup", "cache_model", "knowledge",
                "restricted", "other")

# Repository-like names that are copies of this estate rather than new knowledge.
MIRROR_NAMES = {CANONICAL_NAME, "blueprintgenesis", "estatearchive", "github_estate",
                "github_estate_main"}
BACKUP_MARKERS = ("backup", "archive", "_retired", "retired_mirrors", "snapshot", "preupgrade")
CACHE_SEGMENTS = ("cache", "caches", "model", "models", "localmodels", "ollama", "weights",
                  "huggingface", "package_cache", "venvs", "site-packages", "node_modules")
# Key / credential custody trees are never assimilation input (SPARTAN: secrets are not proof).
RESTRICTED_MARKERS = ("key_custody", "founder_key", "private_founder", "recovery-keys",
                      "recovery_keys", "laptop-recovery-keys", "founder-key")
RESTRICTED_EXT = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}
KNOWLEDGE_DOC_SHARE = 0.5      # code+doc share that alone qualifies a tree as knowledge
KNOWLEDGE_ALL_SHARE = 0.6      # code+doc+data share needed when data dominates
KNOWLEDGE_MIN_FILES = 25       # small corners of the profile (Music, Saved Games, ...) stay other

CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".svelte", ".c", ".h", ".cs", ".go", ".rs",
            ".java", ".rb", ".php", ".sh", ".ps1", ".bat", ".cmd", ".sql", ".swift", ".kt"}
DOC_EXT = {".md", ".txt", ".rst", ".org", ".tex", ".pdf", ".docx", ".pptx", ".xlsx", ".csv"}
DATA_EXT = {".json", ".jsonl", ".yaml", ".yml", ".toml", ".xml", ".ini", ".cfg", ".html",
            ".css", ".ipynb"}
KNOWLEDGE_EXT = CODE_EXT | DOC_EXT | DATA_EXT


def _repo(base=None) -> Path:
    return Path(base) if base else Path(__file__).resolve().parents[2]


def _state(base=None) -> Path:
    return _repo(base) / "engine_state"


def _norm(p) -> str:
    return str(p or "").replace("\\", "/").lower()


def _read_json(path, attempts: int = 4, delay: float = 0.05):
    """Read a JSON file, retrying briefly on a transient error (Windows sharing violations
    seen when a large census file is scanned or rewritten while it is being read)."""
    last = None
    for i in range(attempts):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            last = exc
            time.sleep(delay * (i + 1))
    raise last


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def newest_census(base=None):
    """The newest estate_census*.json that actually carries census ``items``, or None.

    Some census-named files are small addenda (reconciliation notes) without an item list;
    they are skipped so the disposition map is always built over a real census enumeration.
    """
    es = _state(base)
    try:
        cands = [p for p in es.glob("estate_census*.json") if p.is_file()]
    except OSError:
        return None
    for p in sorted(cands, key=lambda q: (q.stat().st_mtime, q.name), reverse=True):
        try:
            doc = _read_json(p)
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("items"), list) and doc.get("items"):
            return p
    return None


def _shares(item: dict) -> tuple:
    """(code+doc share, code+doc+data share) of the item's top-extension counts."""
    files = int(item.get("files") or 0)
    if files <= 0:
        return 0.0, 0.0
    doc_hits = 0
    all_hits = 0
    for entry in item.get("ext_top") or []:
        try:
            ext, count = entry[0], int(entry[1])
        except (TypeError, ValueError, IndexError):
            continue
        if ext in CODE_EXT or ext in DOC_EXT:
            doc_hits += count
        if ext in KNOWLEDGE_EXT:
            all_hits += count
    return doc_hits / files, all_hits / files


def classify(item: dict, repo: Path) -> tuple:
    """Return (disposition, reason) for one census item."""
    path = _norm(item.get("path"))
    name = str(item.get("name") or Path(str(item.get("path") or "")).name).lower()
    repo_root = _norm(repo).rstrip("/") + "/"
    under_repo = path.startswith(repo_root)
    if "retired_mirrors" in path or "/_retired" in path:
        return "archive_backup", "retired mirror kept inside the canonical repository"
    if under_repo:
        return "live_estate", "inside the canonical repository tree"
    if any(mark in name or mark in path for mark in RESTRICTED_MARKERS) or any(
            isinstance(entry, (list, tuple)) and entry and entry[0] in RESTRICTED_EXT
            for entry in (item.get("ext_top") or [])):
        return "restricted", "key/credential custody tree — never assimilation input"
    if name in MIRROR_NAMES or name.startswith("github_estate"):
        return "custody_mirror", "another copy of the estate (mirror/archive of a known repository)"
    if any(mark in name or mark in path for mark in BACKUP_MARKERS):
        return "archive_backup", "backup or archive tree"
    segments = [s for s in path.split("/") if s]
    if any(seg.strip(".") in CACHE_SEGMENTS or "cache" in seg for seg in segments):
        return "cache_model", "cache / model / package store segment in the path"
    doc_share, all_share = _shares(item)
    files = int(item.get("files") or 0)
    if files >= KNOWLEDGE_MIN_FILES and (doc_share >= KNOWLEDGE_DOC_SHARE
                                         or all_share >= KNOWLEDGE_ALL_SHARE):
        return "knowledge", (f"code/doc share {doc_share:.0%}, code/doc/data share {all_share:.0%} "
                             f"— assimilation candidate")
    return "other", (f"not a code/doc corpus (code/doc share {doc_share:.0%}, "
                     f"code/doc/data share {all_share:.0%}, files {files})")


def run(base=None, census=None, write: bool = True) -> dict:
    """Classify every item of the newest census and record the disposition map."""
    repo = _repo(base)
    es = _state(base)
    cpath = Path(census) if census else newest_census(base)
    now = datetime.datetime.now(datetime.timezone.utc)
    if cpath is None or not cpath.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "census",
                "error": "no estate_census*.json in engine_state"}
    census_doc = _read_json(cpath)
    items = census_doc.get("items") or []
    records = []
    for item in items:
        disp, reason = classify(item, repo)
        records.append({
            "path": item.get("path"), "name": item.get("name"), "parent": item.get("parent"),
            "files": int(item.get("files") or 0), "bytes": int(item.get("bytes") or 0),
            "ext_top": item.get("ext_top") or [], "disposition": disp, "reason": reason,
            "assimilable": disp == "knowledge",
        })
    records.sort(key=lambda r: (-r["bytes"], _norm(r["path"])))
    totals = {d: {"items": 0, "files": 0, "bytes": 0} for d in DISPOSITIONS}
    for r in records:
        t = totals[r["disposition"]]
        t["items"] += 1
        t["files"] += r["files"]
        t["bytes"] += r["bytes"]
    total_files = sum(t["files"] for t in totals.values())
    total_bytes = sum(t["bytes"] for t in totals.values())
    assimilated = int((census_doc.get("totals") or {}).get("assimilated_records") or 0)
    knowledge_files = totals["knowledge"]["files"]
    doc = {
        "engine": ENGINE,
        "schema": SCHEMA,
        "ok": True,
        "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_epoch": now.timestamp(),
        "census": {"path": str(cpath), "name": cpath.name,
                   "generated_utc": census_doc.get("generated_utc"),
                   "sha256": _sha_file(cpath), "mtime": cpath.stat().st_mtime},
        "totals": {"items": len(records), "files": total_files, "bytes": total_bytes,
                   "assimilated_records": assimilated},
        "counts": totals,
        "bytes_by_disposition": {d: totals[d]["bytes"] for d in DISPOSITIONS},
        "files_by_disposition": {d: totals[d]["files"] for d in DISPOSITIONS},
        "assimilable_items": [{"path": r["path"], "name": r["name"], "files": r["files"],
                               "bytes": r["bytes"], "ext_top": r["ext_top"]}
                              for r in records if r["assimilable"]],
        "mirrors": [r["path"] for r in records if r["disposition"] == "custody_mirror"],
        "caches": [r["path"] for r in records if r["disposition"] == "cache_model"],
        "coverage": {
            "assimilated_records": assimilated,
            "of_total_files_pct": round(100.0 * assimilated / total_files, 3) if total_files else None,
            "of_knowledge_files_pct": round(100.0 * assimilated / knowledge_files, 2) if knowledge_files else None,
            "note": ("assimilated_records counts the engine's assimilation store records; knowledge "
                     "is the disposition=knowledge census extent (code/doc/data corpus), mirrors and "
                     "caches are never assimilation input"),
        },
        "digest": hashlib.sha256(json.dumps(records, sort_keys=True, ensure_ascii=False)
                                  .encode("utf-8")).hexdigest(),
        "records": records,
        "authority_effect": "NONE",
    }
    if write:
        es.mkdir(parents=True, exist_ok=True)
        out = es / OUT_NAME
        fd, tmp = tempfile.mkstemp(prefix=out.name + ".", suffix=".tmp", dir=str(es))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(doc, fh, indent=1, ensure_ascii=False)
                fh.write("\n")
            os.replace(tmp, out)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return doc


def status(base=None) -> dict:
    """Read-only: is the disposition map present, complete and still matching its census?"""
    es = _state(base)
    path = es / OUT_NAME
    try:
        doc = _read_json(path)
    except (OSError, ValueError):
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False,
                "note": "no disposition map yet; run `python -B -m Core.recomposition estate-disposition --action run`"}
    records = doc.get("records") or []
    dispositions_ok = bool(records) and all(r.get("disposition") in DISPOSITIONS for r in records)
    recorded_sha = (doc.get("census") or {}).get("sha256")
    cpath = Path((doc.get("census") or {}).get("path") or "")
    current = cpath.is_file() and _sha_file(cpath) == recorded_sha
    measured = doc.get("generated_epoch")
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    age = round(max(0.0, now - float(measured)), 1) if isinstance(measured, (int, float)) else None
    fresh = isinstance(age, (int, float)) and age <= FRESH_MAX_AGE_S
    totals = doc.get("totals") or {}
    ok = bool(doc.get("ok")) and dispositions_ok and bool(current) and bool(fresh) \
        and int(totals.get("items") or 0) > 0
    counts = {}
    for d in DISPOSITIONS:
        c = (doc.get("counts") or {}).get(d) or {}
        counts[d] = {"items": c.get("items", 0), "files": c.get("files", 0), "bytes": c.get("bytes", 0)}
    return {
        "engine": ENGINE, "schema": SCHEMA, "present": True, "ok": ok,
        "current": bool(current), "fresh": bool(fresh), "age_s": age,
        "items": int(totals.get("items") or 0),
        "files": totals.get("files"), "bytes": totals.get("bytes"),
        "dispositions_ok": dispositions_ok,
        "counts": counts,
        "assimilable_items": len(doc.get("assimilable_items") or []),
        "assimilable_files": counts["knowledge"]["files"],
        "assimilable_bytes": counts["knowledge"]["bytes"],
        "mirrors": len(doc.get("mirrors") or []),
        "caches": len(doc.get("caches") or []),
        "coverage": doc.get("coverage"),
        "digest": (doc.get("digest") or "")[:16] or None,
        "generated_utc": doc.get("generated_utc"),
        "census": {"name": (doc.get("census") or {}).get("name"),
                   "generated_utc": (doc.get("census") or {}).get("generated_utc")},
        "authority_effect": "NONE",
    }
