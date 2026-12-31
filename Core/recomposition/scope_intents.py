"""SCOPE_INTENTS_R001 — advisory scope intents: claim a path scope before editing, release after.

Concurrent workers (Hermes sessions, Codex workers, scheduled drivers) all edit the same one
tree. A Hermes turn lease identifies a conversation turn, never files, so two writers cannot
see each other's file scope (HUD finding WORKER-ATTRIBUTION-GAP). This module is the shared
file-level ledger the operating HUD already reads:

  * an intent names an actor, a repo-relative scope (one path or a list: a file or a folder
    prefix) and an expiry; ``claim`` records it and reports overlap with live intents of other
    actors — fail-closed reporting: overlap is returned, it never blocks a write;
  * ``release`` closes an intent with its release token;
  * ``status`` / ``check`` list live intents, expired ones and overlaps.

The ledger file and record schema are the HUD's advisory intent contract
(``engine_state/estate_operating_hud_intents.json``, schema
``fabrica.estate_operating_hud_intents.v1``) so ``estate_operating_hud render`` shows these
intents under ``workers.scope_intents`` with no translation. Advisory only: unsigned, no
authority, not a lease — it complements the turn lease, never replaces it.
authority_effect: NONE; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from pathlib import Path

ENGINE = "SCOPE_INTENTS_R001"
SCHEMA = "fabrica.estate_operating_hud_intents.v1"
INTENTS_NAME = "estate_operating_hud_intents.json"
LOCK_NAME = "estate_operating_hud_intents.lock"
AUTHORITY = "ADVISORY ONLY — unsigned, not a lease, not an authorization; SPARTAN_300_AGENTS.md governs"
REPO = Path(__file__).resolve().parents[2]

MAX_TTL_MINUTES = 24 * 60
MIN_TTL_MINUTES = 1


def _now_iso(epoch: float | None = None) -> str:
    epoch = time.time() if epoch is None else epoch
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + "Z"


def _paths(base=None):
    root = Path(base) if base else REPO
    es = root / "engine_state"
    return es / INTENTS_NAME, es / LOCK_NAME


@contextlib.contextmanager
def _lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            if fh.read(1) == b"":
                fh.seek(0)
                fh.write(b"0")
                fh.flush()
            fh.seek(0)
            deadline = time.time() + 5.0
            while True:
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.time() > deadline:
                        raise TimeoutError("advisory scope-intent lock busy")
                    time.sleep(0.05)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        fh.close()


def norm_scope(scope: str, base=None) -> str:
    """Repo-relative, forward-slash, lower-case scope (same normalisation the HUD uses)."""
    root = (Path(base) if base else REPO).resolve().as_posix().rstrip("/") + "/"
    s = str(scope).replace("\\", "/").strip()
    if s.lower().startswith(root.lower()):
        s = s[len(root):]
    while s.startswith("./"):
        s = s[2:]
    return s.strip("/").lower()


def scopes_overlap(a: str, b: str) -> bool:
    """Two scopes overlap when they are equal or one lies inside the other's path prefix."""
    a_n, b_n = norm_scope(a), norm_scope(b)
    if not a_n or not b_n:
        return False
    return a_n == b_n or a_n.startswith(b_n + "/") or b_n.startswith(a_n + "/")


def _load_raw(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {"schema": SCHEMA, "warning": AUTHORITY, "intents": []}
    data.setdefault("schema", SCHEMA)
    data.setdefault("warning", AUTHORITY)
    data.setdefault("intents", [])
    return data


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _purge(data: dict, now: float) -> None:
    for item in data.get("intents", []):
        if item.get("state") == "active" and float(item.get("expires_epoch", 0) or 0) <= now:
            item["state"] = "expired"
            item["expired_seen_at"] = _now_iso(now)


def _conflicts(data: dict, scopes, actor: str, now: float) -> list:
    out = []
    for item in data.get("intents", []):
        if item.get("state") != "active":
            continue
        if actor and str(item.get("actor")) == str(actor):
            continue
        scope = str(item.get("scope", ""))
        if any(scopes_overlap(s, scope) for s in scopes):
            out.append({k: item.get(k) for k in ("id", "actor", "scope", "purpose", "expires_at")})
    return out


def _split(scopes) -> list:
    if isinstance(scopes, str):
        scopes = scopes.split(",")
    out = []
    for s in scopes or []:
        for part in str(s).split(","):
            part = part.strip()
            if part:
                out.append(part)
    return out


def _scope_leases():
    """S2 lease kernel for path scopes (best effort: advisory ledger works without it)."""
    try:
        from Core.coordination import scope_leases
        return scope_leases
    except Exception:
        return None


def _bind_leases(root: Path, actor: str, parts, ttl_s: float) -> dict:
    """Mirror each claimed path as a WORK_ITEM scope lease on the S1 lease kernel."""
    sl = _scope_leases()
    out = {"ledger": "engine_state/scope_lease_state.json", "granted": [], "conflicted": [],
           "lease_backed": False, "status": "UNAVAILABLE"}
    if sl is None:
        return out
    es = root / "engine_state"
    try:
        for part in parts:
            norm = norm_scope(part, root)
            if not norm:
                continue
            res = sl.acquire(es, actor=actor, path=norm, ttl_s=ttl_s)
            if res.get("status") == "ACTIVE":
                out["granted"].append({"path": norm, "lease_id": res.get("lease_id"),
                                       "recovered_from": res.get("recovered_from")})
            elif res.get("status") == "CONFLICT":
                out["conflicted"].append({"path": norm,
                                          "conflicting_lease_ids": res.get("conflicting_lease_ids") or []})
            else:
                out["conflicted"].append({"path": norm, "status": res.get("status"),
                                          "reason": res.get("reason")})
    except Exception as exc:
        out["status"] = f"error:{type(exc).__name__}"
    out["lease_backed"] = bool(out["granted"])
    out["status"] = "OK" if not out["conflicted"] else ("PARTIAL" if out["granted"] else "CONFLICT")
    return out


def _release_leases(root: Path, item: dict) -> None:
    sl = _scope_leases()
    if sl is None:
        return
    es = root / "engine_state"
    for g in (item.get("lease") or {}).get("granted") or []:
        try:
            sl.release(es, actor=str(item.get("actor")), path=g.get("path"),
                       lease_id=g.get("lease_id"))
        except Exception:
            pass


def _projection(data: dict) -> dict:
    """PB_SESSION_CLERICAL_PROJECTION_V1 view of the live intent ledger."""
    from Core.coordination import dispatch_coordination as dc
    active, terminal = [], []
    for item in data.get("intents", []):
        state = item.get("state")
        scopes = [s.strip() for s in str(item.get("scope_norm") or item.get("scope") or "").split(",")
                  if s.strip()]
        if state == "active":
            active.append({"session_id": str(item.get("actor") or ""),
                           "work_id": str(item.get("id") or ""),
                           "event_id": item.get("created_at"),
                           "collision_scopes": scopes})
        elif state in ("released", "expired"):
            terminal.append({"work_id": str(item.get("id") or ""), "state": state})
    return {"schema": dc.PROJECTION_SCHEMA, "status": "PASS",
            "feed_revision": data.get("updated_at"), "active_work_intents": active,
            "terminal_work": terminal, "collision_warnings": []}


def claim(actor: str, scopes, purpose: str = "", ttl_minutes: int = 60, base=None) -> dict:
    """Record an advisory scope intent; return it with any overlap against live intents."""
    root = Path(base) if base else REPO
    path, lock = _paths(root)
    actor = str(actor or "").strip()
    parts = _split(scopes)
    if not actor or not parts:
        return {"ok": False, "error": "actor and at least one scope are required", "authority": AUTHORITY}
    ttl = max(MIN_TTL_MINUTES, min(int(ttl_minutes), MAX_TTL_MINUTES))
    now = time.time()
    with _lock(lock):
        data = _load_raw(path)
        _purge(data, now)
        conflicts = _conflicts(data, parts, actor, now)
        seed = f"{actor}|{','.join(norm_scope(p, root) for p in parts)}|{time.time_ns()}".encode("utf-8")
        token = hashlib.sha1(seed).hexdigest()[:24]
        item = {
            "id": "adv-" + token[:12],
            "actor": actor,
            "scope": ", ".join(parts),
            "scope_norm": ", ".join(norm_scope(p, root) for p in parts),
            "purpose": str(purpose or "")[:400],
            "state": "active",
            "authority": "advisory_only_unsigned",
            "created_at": _now_iso(now),
            "created_epoch": now,
            "expires_at": _now_iso(now + ttl * 60),
            "expires_epoch": now + ttl * 60,
            "release_token": token,
        }
        # S2: lease-backed claim — each path becomes a WORK_ITEM scope lease on the S1 kernel
        item["lease"] = _bind_leases(root, actor, parts, ttl * 60.0)
        data["intents"].append(item)
        data["updated_at"] = _now_iso(now)
        _write(path, data)
    return {"ok": True, "created": True, "intent": {k: item[k] for k in
            ("id", "actor", "scope", "purpose", "state", "authority", "created_at", "expires_at")},
            "release_token": token, "overlap": bool(conflicts), "conflicts": conflicts,
            "lease": item["lease"], "lease_backed": bool(item["lease"].get("lease_backed")),
            "authority": AUTHORITY}


def release(intent_id: str, token: str, base=None) -> dict:
    """Close an active intent (its id and release token are required)."""
    root = Path(base) if base else REPO
    path, lock = _paths(root)
    now = time.time()
    with _lock(lock):
        data = _load_raw(path)
        _purge(data, now)
        for item in data.get("intents", []):
            if (item.get("id") == intent_id and item.get("release_token") == token
                    and item.get("state") == "active"):
                item["state"] = "released"
                item["released_at"] = _now_iso(now)
                _release_leases(root, item)
                data["updated_at"] = _now_iso(now)
                _write(path, data)
                return {"ok": True, "status": "released", "id": intent_id, "scope": item.get("scope"),
                        "authority": AUTHORITY}
    return {"ok": False, "status": "not_released", "id": intent_id,
            "note": "unknown, expired, released or bad token", "authority": AUTHORITY}


def check(scopes, actor: str = "", base=None) -> dict:
    """Overlaps a proposed scope would have with live intents (read-only)."""
    root = Path(base) if base else REPO
    path, lock = _paths(root)
    parts = _split(scopes)
    now = time.time()
    with _lock(lock):
        data = _load_raw(path)
        _purge(data, now)
        conflicts = _conflicts(data, parts, actor, now)
    return {"ok": True, "scopes": [norm_scope(p, root) for p in parts],
            "overlap": bool(conflicts), "conflicts": conflicts, "authority": AUTHORITY}


def status(base=None) -> dict:
    """Read-only: live intents, expired/released counts and pair-wise overlaps."""
    root = Path(base) if base else REPO
    path, lock = _paths(root)
    now = time.time()
    if not path.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False,
                "adopted": False,
                "counts": {"total": 0, "active": 0, "expired": 0, "released": 0, "overlaps": 0},
                "active": [], "overlaps": [], "authority": AUTHORITY,
                "note": "no scope-intent ledger yet; claim with `python -B -m Core.recomposition scope --action claim --actor <who> --scope <path>`"}
    with _lock(lock):
        data = _load_raw(path)
        _purge(data, now)
    intents = data.get("intents", [])
    active = [i for i in intents if i.get("state") == "active"]
    counts = {"total": len(intents), "active": len(active),
              "expired": sum(1 for i in intents if i.get("state") == "expired"),
              "released": sum(1 for i in intents if i.get("state") == "released")}
    overlaps = []
    for idx, a in enumerate(active):
        for b in active[idx + 1:]:
            if str(a.get("actor")) == str(b.get("actor")):
                continue
            a_scopes = [s for s in str(a.get("scope", "")).split(",") if s.strip()]
            b_scopes = [s for s in str(b.get("scope", "")).split(",") if s.strip()]
            if any(scopes_overlap(x, y) for x in a_scopes for y in b_scopes):
                overlaps.append({"a": a.get("id"), "b": b.get("id"),
                                 "actors": [a.get("actor"), b.get("actor")],
                                 "scopes": [a.get("scope"), b.get("scope")]})
    counts["overlaps"] = len(overlaps)
    shaped = [i for i in intents if i.get("state") == "active"]
    well_formed = all(i.get("id") and i.get("actor") and i.get("scope")
                      and i.get("expires_epoch") for i in shaped)
    # Adopted means used at least once: a ledger with history (claims recorded) and every
    # live intent carrying an actor, a scope and an expiry.
    ok = bool(intents) and well_formed
    lease_ledger = {"present": False}
    sl = _scope_leases()
    if sl is not None:
        try:
            lst = sl.status(root / "engine_state")
            lease_ledger = {"present": lst.get("present"), "state_version": lst.get("state_version"),
                            "active": len(lst.get("active") or []), "stale": len(lst.get("stale") or [])}
        except Exception as exc:
            lease_ledger = {"present": False, "error": str(exc)[:120]}
    return {"engine": ENGINE, "schema": SCHEMA, "present": True, "ok": ok,
            "adopted": bool(intents), "counts": counts,
            "active": [{k: i.get(k) for k in ("id", "actor", "scope", "purpose", "created_at", "expires_at")}
                       for i in active],
            "overlaps": overlaps, "updated_at": data.get("updated_at"),
            "lease_ledger": lease_ledger, "authority": AUTHORITY,
            "note": "" if ok else "no scope intent has been recorded yet"}


def constraints(actor: str, base=None) -> dict:
    """S2: dispatch collision constraints for ``actor`` derived from other actors' live claims.

    Builds the PB_SESSION_CLERICAL_PROJECTION_V1 view of this ledger and runs the ported
    ``dispatch_coordination.derive_dispatch_collision_constraints`` — the returned
    ``denied_collision_scopes`` are the paths another worker must not touch while these
    claims are live.  Read-only; never grants authority, never creates a claim or lease.
    """
    root = Path(base) if base else REPO
    path, lock = _paths(root)
    now = time.time()
    with _lock(lock):
        data = _load_raw(path)
        _purge(data, now)
        proj = _projection(data)
    from Core.coordination import dispatch_coordination as dc
    out = dc.derive_dispatch_collision_constraints(proj, session_id=str(actor or ""))
    out["authority"] = AUTHORITY
    return out


def projection(base=None) -> dict:
    """The live intent ledger as PB_SESSION_CLERICAL_PROJECTION_V1 (dispatch / hive input)."""
    root = Path(base) if base else REPO
    path, lock = _paths(root)
    now = time.time()
    with _lock(lock):
        data = _load_raw(path)
        _purge(data, now)
        return _projection(data)
