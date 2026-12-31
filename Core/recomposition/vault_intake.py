"""VAULT_INTAKE_R001 — the core cycle reads Obsidian note content as an input.

The librarian and RAG indexes already carry the vault (Core.knowledge_layer_sync refresh),
but an index the cycle never reads back is a projection, not an input. This module is the
read-back seam: each cycle it

  * digests the vault rows of the librarian index (rel path -> sha256) into one content
    digest and reports which notes changed or disappeared since the previous intake;
  * reads the markdown notes themselves and selects a few deterministic inert-text task
    inputs (``task_evidence_from_vault``) in the same shape the acceptance gate already
    takes from the assimilation store / estate roots (``Core.autonomous_integration``),
    so vault note content reaches the cycle's task evidence;
  * writes ``engine_state/knowledge_intake.json`` atomically (no timestamps inside the
    digest; ``measured_epoch``/``measured_utc`` only date the measurement).

Read-only toward the vault; no execution of note content; no authority. The HUD finding
OBSIDIAN-INDEXED-NOT-CONSUMED and the godmode criterion ``vault_content_consumed`` read
this record. authority_effect: NONE; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import List, Optional

from Core.knowledge_layer_sync import default_vault_root

ENGINE = "VAULT_INTAKE_R001"
SCHEMA = "fu_vault_intake_v1"
INTAKE_NAME = "knowledge_intake.json"
MIN_LINE = 24
MAX_LINE = 140
MAX_NOTE_BYTES = 500_000
FRESH_MAX_AGE_S = 86_400

# Lines that look like credentials are never selected as task input (SPARTAN rule); kept
# local so tests of this module do not import the engine.
_SENSITIVE = ("api_key", "apikey", "password", "passwd", "secret", "private_key",
              "private key", "recovery phrase", "seed phrase", "connection string",
              "access_token", "auth_token", "bearer ")


def _repo(base=None) -> Path:
    return Path(base) if base else Path(__file__).resolve().parents[2]


def _engine_dir(base=None) -> Path:
    return _repo(base) / "engine_state"


def _rel(path: str, root: str) -> str:
    return os.path.relpath(path, root).replace("\\", "/")


def _note_files(vault: str) -> List[str]:
    out = []
    for dp, dn, fn in os.walk(vault):
        dn[:] = sorted(d for d in dn if not d.startswith(".") and d not in ("node_modules", "__pycache__"))
        for f in sorted(fn):
            if f.lower().endswith(".md"):
                out.append(os.path.join(dp, f))
    return sorted(out, key=lambda p: _rel(p, vault).lower())


def _qualifies(line: str) -> bool:
    if len(line) < MIN_LINE or len(line) > MAX_LINE:
        return False
    low = line.lower()
    if any(m in low for m in _SENSITIVE):
        return False
    if line.startswith(("```", "|", "#", "http://", "https://", "> ")) or line.startswith("!["):
        return False
    return True


def task_evidence_from_vault(vault: Optional[str] = None, limit: int = 3) -> List[dict]:
    """Deterministic inert-text task inputs from Obsidian notes (first qualifying line per note).

    Notes are visited in sorted relative-path order, so an unchanged vault yields the same
    evidence; task ids hash the note relative path and the line.
    """
    vault = vault if vault is not None else default_vault_root()
    out: List[dict] = []
    if not vault or not os.path.isdir(vault) or limit <= 0:
        return out
    for p in _note_files(vault):
        try:
            if os.path.getsize(p) > MAX_NOTE_BYTES:
                continue
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        rel = _rel(p, vault)
        for raw in text.splitlines():
            line = raw.strip()
            if not _qualifies(line):
                continue
            tid = "vault-note:" + hashlib.sha256((rel + "\0" + line).encode("utf-8")).hexdigest()[:16]
            out.append({"task_id": tid, "input": line[:120], "source": "vault_note",
                        "contract": "text", "note": rel})
            break
        if len(out) >= limit:
            return out
    return out


def _vault_index_rows(engine_dir: Path) -> List[dict]:
    rows = []
    path = engine_dir / "estate_librarian.jsonl"
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("kind") == "vault":
                    rows.append(row)
    except OSError:
        return []
    return rows


def _marks(rows: List[dict], vault: Optional[str]) -> dict:
    """rel -> sha256 for the vault's markdown rows (relative to the vault root when known)."""
    marks = {}
    for r in rows:
        p = str(r.get("path") or "")
        if not p.lower().endswith(".md"):
            continue
        rel = str(r.get("rel") or "") or (_rel(p, vault) if vault else os.path.basename(p))
        marks[rel.replace("\\", "/")] = r.get("sha256")
    return dict(sorted(marks.items()))


def _digest(marks: dict) -> str:
    return hashlib.sha256(
        "".join(f"{rel}:{sha}\n" for rel, sha in sorted(marks.items())).encode("utf-8")
    ).hexdigest()


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def intake(engine_dir=None, vault_dir=None, cycle=None, limit: int = 3,
           base=None) -> dict:
    """One cycle's vault intake: digest the indexed notes, read note text, record the result."""
    engine = Path(engine_dir) if engine_dir else _engine_dir(base)
    vault = vault_dir if vault_dir is not None else default_vault_root()
    now = datetime.datetime.now(datetime.timezone.utc)
    path = engine / INTAKE_NAME
    prev = {}
    try:
        prev = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = {}
    rows = _vault_index_rows(engine)
    marks = _marks(rows, vault)
    digest = _digest(marks) if marks else ""
    prev_marks = prev.get("marks") if isinstance(prev.get("marks"), dict) else {}
    changed = sorted(rel for rel, sha in marks.items() if prev_marks.get(rel) != sha)
    removed = sorted(rel for rel in prev_marks if rel not in marks)
    if not marks:
        report = {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "index",
                  "error": "no vault markdown rows in the librarian index",
                  "measured_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "measured_epoch": now.timestamp()}
        return report
    selected = task_evidence_from_vault(vault, limit=limit) if vault and os.path.isdir(vault) else []
    report = {
        "engine": ENGINE,
        "schema": SCHEMA,
        "ok": True,
        "measured_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "measured_epoch": now.timestamp(),
        "cycle": cycle,
        "vault": vault,
        "notes_markdown": len(marks),
        "digest": digest,
        "marks": marks,
        "changed": changed[:60],
        "changed_count": len(changed),
        "removed_count": len(removed),
        "selected": selected,
        "selected_count": len(selected),
        "consumed": bool(selected),
        "authority_effect": "NONE",
    }
    _atomic_write(path, json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    return report


def status(base=None) -> dict:
    """Read-only: is the last intake present, adopted, consumed and still the current digest?"""
    engine = _engine_dir(base)
    path = engine / INTAKE_NAME
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False,
                "consumed": False, "current": False, "fresh": False, "age_s": None,
                "note": "no vault intake yet; the engine writes it after a cycle with knowledge sync enabled"}
    marks = _marks(_vault_index_rows(engine), rec.get("vault"))
    current = bool(marks) and _digest(marks) == rec.get("digest")
    measured = rec.get("measured_epoch")
    age = round(max(0.0, datetime.datetime.now(datetime.timezone.utc).timestamp() - float(measured)), 1) \
        if isinstance(measured, (int, float)) else None
    fresh = isinstance(age, (int, float)) and age <= FRESH_MAX_AGE_S
    consumed = bool(rec.get("consumed")) and int(rec.get("selected_count") or 0) >= 1
    ok = bool(rec.get("ok")) and int(rec.get("notes_markdown") or 0) > 0 and consumed and current and fresh
    return {"engine": ENGINE, "schema": SCHEMA, "present": True, "ok": ok,
            "consumed": consumed, "current": current, "fresh": fresh, "age_s": age,
            "notes_markdown": rec.get("notes_markdown"), "digest": rec.get("digest"),
            "cycle": rec.get("cycle"), "measured_utc": rec.get("measured_utc"),
            "changed_count": rec.get("changed_count"), "removed_count": rec.get("removed_count"),
            "selected_count": rec.get("selected_count"),
            "selected": [{k: e.get(k) for k in ("task_id", "note", "source")}
                         for e in (rec.get("selected") or [])],
            "authority_effect": "NONE"}
