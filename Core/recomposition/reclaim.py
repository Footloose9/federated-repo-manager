"""Reclamation: terminate a redundant lineage point and record exactly what was deleted.

The owner authorized deletion of things that have no further purpose, provided the
system can "terminate at a certain lineage point" and document what was deleted.
This module does that with three separate steps:

  1. ``plan(root)``   READ-ONLY. Lists occurrences stored under ``root`` whose
                      bytes are also recorded under another root in the
                      archaeology ledger. Each candidate records path, sha256,
                      size, the custody roots that hold the same bytes, and the
                      ledger lineage point (highest event id) the decision rests
                      on. Files whose bytes changed since they were recorded are
                      never candidates. Writes ``engine_state/reclaim_plan.json``.
  2. ``record_owner_grant(plan, note)``
                      The HUMAN act. Run by the owner; records an
                      ``owner_grant_approved`` decision in the ledger scoped to
                      this exact plan fingerprint and effect ``delete.any``.
                      Nothing is deleted by this step.
  3. ``execute(plan, grant_id)``
                      Deletes only the files listed in that approved plan whose
                      bytes still match the recorded sha256, and appends one
                      JSON line per file to ``engine_state/deletion_record.jsonl``
                      plus one ledger event. Directories, other files, ledger
                      rows and history are never touched.

No step runs automatically; nothing here executes or imports the deleted bytes.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from Core.archaeology.ledger import Ledger
from Core import effect_guard

REPO = Path(__file__).resolve().parents[2]
LEDGER = Path(os.environ.get("FABRICA_ARCHAEOLOGY_LEDGER") or REPO / "engine_state" / "archaeology_ledger.db")
PLAN = REPO / "engine_state" / "reclaim_plan.json"
RECORD = REPO / "engine_state" / "deletion_record.jsonl"
EFFECT = "delete.any"


def _norm(p: str) -> str:
    return str(p).replace("\\", "/")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fingerprint(plan: dict) -> str:
    body = {k: v for k, v in plan.items() if k != "plan_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def plan(root: str, ledger_path=None, *, out=None, max_items: int = 200) -> dict:
    """Read-only candidate plan for terminating redundant copies under ``root``."""
    root = _norm(root).rstrip("/")
    led = Ledger(ledger_path or LEDGER, readonly=True)
    gone = set()
    if RECORD.is_file():
        for line in RECORD.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("outcome") == "deleted":
                gone.add(_norm(r.get("path", "")))
    try:
        rows = led._conn.execute(  # noqa: SLF001
            "SELECT content_sha256 AS h, path, size FROM occurrence WHERE root=? ORDER BY path",
            (root,)).fetchall()
        candidates, skipped = [], []
        for r in rows:
            h, path = str(r["h"]), _norm(r["path"])
            if path in gone:
                continue
            others = sorted({str(x["root"]).rstrip("/") for x in led._conn.execute(  # noqa: SLF001
                "SELECT DISTINCT root FROM occurrence WHERE content_sha256=? AND root<>?", (h, root))})
            if not others:
                skipped.append({"path": path, "sha256": h, "reason": "no_other_recorded_custody"})
                continue
            p = Path(path)
            if p.is_file():
                try:
                    size = p.stat().st_size
                    if _sha(p) != h:
                        skipped.append({"path": path, "sha256": h, "reason": "content_changed_since_record"})
                        continue
                except OSError:
                    size = int(r["size"] or 0)
            else:
                size = int(r["size"] or 0)
            candidates.append({"path": path, "sha256": h, "size": size, "exists": p.is_file(),
                               "custody_roots": others, "reason": "redundant_with_custody"})
        lineage = int(led._conn.execute(  # noqa: SLF001
            "SELECT COALESCE(MAX(id), 0) AS m FROM event").fetchone()["m"])
        eligible_bytes = sum(c["size"] for c in candidates)
        candidates.sort(key=lambda c: (-c["size"], c["path"]))
        chosen = candidates[:max_items]
        body = {
            "kind": "reclamation_plan",
            "root": root,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "lineage_point": {"event_max_id": lineage},
            "effect": EFFECT,
            "occurrences_under_root": len(rows),
            "eligible": len(candidates),
            "eligible_bytes": eligible_bytes,
            "candidates_in_plan": len(chosen),
            "plan_bytes": sum(c["size"] for c in chosen),
            "truncated": len(candidates) > len(chosen),
            "candidates": chosen,
            "skipped_counts": {
                "no_other_recorded_custody": sum(1 for s in skipped if s["reason"] == "no_other_recorded_custody"),
                "content_changed_since_record": sum(1 for s in skipped if s["reason"] == "content_changed_since_record"),
            },
            "authority_effect": EFFECT,
            "needs_owner_grant": True,
        }
        body["plan_sha256"] = _fingerprint(body)
        dest = Path(out) if out else PLAN
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(body, indent=2, sort_keys=True), encoding="utf-8")
        body["plan_path"] = _norm(dest)
        return body
    finally:
        led._conn.close()  # noqa: SLF001


def load_plan(path=None) -> tuple[dict, str]:
    p = Path(path) if path else PLAN
    plan_obj = json.loads(p.read_text(encoding="utf-8"))
    actual = _fingerprint(plan_obj)
    if plan_obj.get("plan_sha256") != actual:
        raise ValueError("plan file fingerprint mismatch; refusing")
    return plan_obj, actual


def record_owner_grant(plan_path=None, note: str = "", ledger_path=None) -> dict:
    """The owner's explicit approval of one plan. Does not delete anything."""
    plan_obj, sha = load_plan(plan_path)
    led = Ledger(ledger_path or LEDGER)
    try:
        basis = {
            "kind": "owner_grant_approved",
            "effect": EFFECT,
            "plan_sha256": sha,
            "plan_path": _norm(plan_path or PLAN),
            "root": plan_obj["root"],
            "candidates_in_plan": plan_obj["candidates_in_plan"],
            "plan_bytes": plan_obj["plan_bytes"],
            "lineage_point": plan_obj["lineage_point"],
            "note": note,
            "authority_origin": "human_principal_explicit_approval",
        }
        did = led.add_decision(sha, "owner_grant_approved", basis=basis, actor="human_principal")
        return {"ok": True, "grant_decision_id": did, "plan_sha256": sha,
                "candidates_in_plan": plan_obj["candidates_in_plan"]}
    finally:
        led._conn.close()  # noqa: SLF001


def _approved_grant(led: Ledger, grant_id: int, sha: str) -> dict:
    row = led._conn.execute(  # noqa: SLF001
        "SELECT id, subject, disposition, basis, actor, ts FROM decision WHERE id=?",
        (int(grant_id),)).fetchone()
    if row is None:
        raise PermissionError(f"grant decision {grant_id} not found")
    basis = json.loads(row["basis"] or "{}")
    if (row["actor"] != "human_principal" or row["disposition"] != "owner_grant_approved"
            or basis.get("effect") != EFFECT or basis.get("plan_sha256") != sha):
        raise PermissionError(
            f"decision {grant_id} is not an owner grant for effect {EFFECT!r} on plan {sha[:12]}")
    return {"decision_id": int(row["id"]), "ts": float(row["ts"]), "basis": basis}


def execute(plan_path=None, grant_id: int = 0, *, record_path=None, ledger_path=None) -> dict:
    """Delete only the files of an owner-approved plan whose bytes still match."""
    plan_obj, sha = load_plan(plan_path)
    led = Ledger(ledger_path or LEDGER)
    try:
        grant = _approved_grant(led, grant_id, sha)
        if plan_obj["candidates"]:
            # The owner grant decides *what* may be deleted; the witness quorum
            # attests the live machine state that performs the deletion.  Both
            # are required for this protected effect, and denial fails closed.
            effect_guard.require_witness(EFFECT, plan_obj["root"], params_digest=sha)
        rec = Path(record_path) if record_path else RECORD
        rec.parent.mkdir(parents=True, exist_ok=True)
        deleted = already = changed = failed = 0
        freed = 0
        with open(rec, "a", encoding="utf-8") as fh:
            for c in plan_obj["candidates"]:
                p = Path(c["path"])
                row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "path": _norm(c["path"]), "sha256": c["sha256"], "size": c["size"],
                       "root": plan_obj["root"], "lineage_point": plan_obj["lineage_point"],
                       "grant_decision_id": grant["decision_id"], "plan_sha256": sha,
                       "reason": c["reason"], "custody_roots": c["custody_roots"]}
                custody_ok = False
                for x in led._conn.execute(  # noqa: SLF001
                        "SELECT DISTINCT path FROM occurrence WHERE content_sha256=? AND root<>?",
                        (c["sha256"], plan_obj["root"])).fetchall():
                    cp = Path(str(x["path"]))
                    try:
                        if cp.is_file() and _sha(cp) == c["sha256"]:
                            row["custody_verified_path"] = _norm(str(cp))
                            custody_ok = True
                            break
                    except OSError:
                        continue
                try:
                    if not p.is_file():
                        row["outcome"] = "already_absent"
                        already += 1
                    elif _sha(p) != c["sha256"]:
                        row["outcome"] = "skipped_changed"
                        changed += 1
                    elif not custody_ok:
                        row["outcome"] = "skipped_no_live_custody"
                        changed += 1
                    else:
                        p.unlink()
                        row["outcome"] = "deleted"
                        deleted += 1
                        freed += c["size"]
                except OSError as exc:
                    row["outcome"] = "failed"
                    row["error"] = str(exc)[:200]
                    failed += 1
                fh.write(json.dumps(row, sort_keys=True) + "\n")
        ev = led.add_event("reclamation.execute", sha, actor="recomposition.owner_grant",
                           detail={"grant_decision_id": grant["decision_id"], "root": plan_obj["root"],
                                   "deleted": deleted, "already_absent": already,
                                   "skipped_changed": changed, "failed": failed, "freed_bytes": freed})
        return {"ok": failed == 0, "plan_sha256": sha, "grant_decision_id": grant["decision_id"],
                "deleted": deleted, "already_absent": already, "skipped_changed": changed,
                "failed": failed, "freed_bytes": freed, "record": _norm(rec), "ledger_event": int(ev)}
    finally:
        led._conn.close()  # noqa: SLF001


def status(record_path=None) -> dict:
    rec = Path(record_path) if record_path else RECORD
    rows = []
    if rec.is_file():
        rows = [json.loads(x) for x in rec.read_text(encoding="utf-8").splitlines() if x.strip()]
    return {"record": _norm(rec), "rows": len(rows),
            "deleted": sum(1 for r in rows if r.get("outcome") == "deleted"),
            "freed_bytes": sum(r.get("size", 0) for r in rows if r.get("outcome") == "deleted"),
            "roots": sorted({r.get("root", "") for r in rows})}
