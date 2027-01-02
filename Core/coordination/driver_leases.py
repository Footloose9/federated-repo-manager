"""DRIVER_LEASES — the Fabrica Ultima runtime driver bindings of the lease kernel.

The estate's drivers (weave refresh, suite run, steward run, protocol cycle) have always
mutually excluded each other with small pid-stamped lock files.  Those files are an
immediate gate but carry no lease semantics: no expiry, no heartbeat, no visible holder
lease, no recorded conflict, no fencing state.  This module keeps the pid lock as the
instant gate and adds a *lease ledger* beside it:

  ``engine_state/coordination_lease_state.json`` — schema
  ``HF_COORDINATOR_LEASE_STATE_V1`` (see ``coordinator_leases``);
  ``engine_state/coordination_lease_state.lock`` — short-held mutation lock (same pid-stamped
  recipe as ``weave._RefreshLock``) so read-modify-write is atomic across processes.

Every driver lease is a WORK_ITEM lease on the scope ``<lock file name>`` with
``holder_instance_id = "pid:<n>"``.  A live pid is a live holder; a dead pid (or an
expired TTL) is reconciled only by an explicit RECOVER_STALE acquire
(``dead_holder=True`` / expired), which records the predecessor STALE on the ledger —
``STALE_LEASE != FREE_WORK_UNTIL_RECONCILED``.

TTL is sized to the driver's wall-clock ceiling (the drivers hold their lock for a whole
run and do not heartbeat mid-run yet; a manual ``heartbeat`` is available for long work).
authority_effect: NONE — coordination only; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import coordinator_leases as cl
from . import lease_liveness as ll

ENGINE = "DRIVER_LEASES_R001"
STATE_NAME = "coordination_lease_state.json"
LOCK_NAME = "coordination_lease_state.lock"
HEAD = "FU_ESTATE"
DEFAULT_TTL_S = 900.0
# pid lock files of the runtime writers whose scopes must be lease-bound
LOCK_SCOPES = ("weave_refresh.lock", "suite_run.lock", "steward_run.lock")


def _state_dir(es_or_repo) -> Path:
    p = Path(es_or_repo)
    if p.name != "engine_state" and (p / "engine_state").is_dir():
        p = p / "engine_state"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _state_path(es_or_repo) -> Path:
    return _state_dir(es_or_repo) / STATE_NAME


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil  # noqa: PLC0415
        return psutil.pid_exists(pid)
    except ImportError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def pid_alive(pid: int) -> bool:
    return _pid_alive(pid)


def _holder_pid(lease: dict) -> int:
    raw = str(lease.get("holder_instance_id") or "")
    if raw.startswith("pid:"):
        try:
            return int(raw[4:])
        except ValueError:
            return 0
    return 0


def _holder_dead(lease: dict) -> bool:
    pid = _holder_pid(lease)
    return bool(pid and not _pid_alive(pid))


class _LedgerLock:
    """Pid-stamped mutation lock (same recipe as weave._RefreshLock, held for microseconds)."""

    def __init__(self, es: Path, wait_s: float = 5.0, name: str = LOCK_NAME):
        self.path = es / name
        self.wait_s = wait_s
        self.held = False

    def __enter__(self):
        deadline = time.time() + self.wait_s
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, f"{os.getpid()}\n".encode())
                finally:
                    os.close(fd)
                self.held = True
                return self
            except FileExistsError:
                try:
                    holder = int(self.path.read_text(encoding="utf-8").strip() or 0)
                except (OSError, ValueError):
                    holder = 0
                if not _pid_alive(holder):
                    try:
                        self.path.unlink()
                    except OSError:
                        pass
                    continue
                if time.time() >= deadline:
                    raise cl.LeaseError("lease ledger busy")
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.held:
            self.held = False
            try:
                self.path.unlink()
            except OSError:
                pass
        return False


def load_state(es_or_repo) -> dict:
    path = _state_path(es_or_repo)
    if not path.is_file():
        return cl.new_state()
    state = json.loads(path.read_text(encoding="utf-8"))
    cl.validate_state(state)
    return state


def save_state(es_or_repo, state: dict) -> None:
    path = _state_path(es_or_repo)
    cl.validate_state(state)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _request(state: dict, *, lease_class: str, scope_id: str, holder_role: str,
             holder_instance_id: str, ttl_s: float, now_text: str,
             lease_id: str | None, head: str, predecessor_lease_id: str | None = None) -> dict:
    return cl.build_request(
        lease_class=lease_class, scope_id=scope_id, holder_role=holder_role,
        holder_instance_id=holder_instance_id, ttl_s=ttl_s, lease_id=lease_id,
        now=now_text, expected_state_version=state["state_version"], head=head,
        predecessor_lease_id=predecessor_lease_id)


def acquire(es_or_repo, *, scope_id: str, holder_role: str,
            lease_class: str = "WORK_ITEM", holder_instance_id: str | None = None,
            ttl_s: float = DEFAULT_TTL_S, lease_id: str | None = None,
            now: str | None = None, head: str = HEAD) -> dict:
    """Acquire a driver lease; recovers a stale predecessor (expired or dead holder) once."""
    es = _state_dir(es_or_repo)
    holder = holder_instance_id or f"pid:{os.getpid()}"
    now_text = now or cl.now_utc()
    try:
        with _LedgerLock(es):
            state = load_state(es)
            req = _request(state, lease_class=lease_class, scope_id=scope_id,
                           holder_role=holder_role, holder_instance_id=holder,
                           ttl_s=ttl_s, now_text=now_text, lease_id=lease_id, head=head)
            res = cl.acquire(state, req, head)
            if res["status"] == cl.ACTIVE:
                save_state(es, res["state"])
                return {"status": cl.ACTIVE, "lease_id": req["lease_id"],
                        "lease": res["result"], "state_version": res["state_version"]}
            conflicts = list(res["result"].get("conflicting_lease_ids") or [])
            state_after = res["state"]
            # A scope can carry several crashed ACTIVE/STALE leases at once (more than one
            # driver died before releasing). A STALE lease keeps blocking its scope until it
            # is superseded, so the whole stale set must be superseded in ONE recover step;
            # recovering one by one would just alternate conflicts.
            tried = set()
            while conflicts:
                reconcilable = []
                for cid in conflicts:
                    old = cl.find_lease(state_after, cid)
                    if old.get("state") not in (cl.ACTIVE, "STALE"):
                        continue
                    expired = cl.parse_time(now_text) >= cl.parse_time(old["expires_at_utc"])
                    dead = _holder_dead(old)
                    if old.get("state") == "STALE" or expired or dead:
                        reconcilable.append((cid, old, dead, expired))
                key = tuple(sorted(c[0] for c in reconcilable))
                if not reconcilable or key in tried:
                    break
                tried.add(key)
                dead_holder = any(o.get("state") == cl.ACTIVE and d and not e
                                  for _, o, d, e in reconcilable)
                first = reconcilable[0][0]
                others = [c[0] for c in reconcilable[1:]]
                req2 = _request(state_after, lease_class=lease_class, scope_id=scope_id,
                                holder_role=holder_role, holder_instance_id=holder,
                                ttl_s=ttl_s, now_text=now_text,
                                lease_id=lease_id, head=head, predecessor_lease_id=first)
                try:
                    rec = cl.recover(state_after, req2, head, dead_holder=dead_holder, supersede=others)
                except cl.LeaseError:
                    break
                state_after = rec["state"]
                if rec["status"] == cl.ACTIVE:
                    save_state(es, rec["state"])
                    return {"status": cl.ACTIVE, "lease_id": req2["lease_id"],
                            "lease": rec["result"], "state_version": rec["state_version"],
                            "recovered_from": first,
                            "recovered_reason": "HOLDER_DEAD" if dead_holder else "LEASE_EXPIRED"}
                conflicts = list(rec["result"].get("conflicting_lease_ids") or [])
            return {"status": res["status"], "conflicting_lease_ids": conflicts,
                    "state_version": state_after["state_version"], "lease_id": req["lease_id"]}
    except cl.LeaseError as exc:
        return {"status": "FAIL_CLOSED", "reason": exc.reason}


def heartbeat(es_or_repo, *, lease_id: str, holder_instance_id: str,
              ttl_s: float = DEFAULT_TTL_S, now: str | None = None,
              head: str = HEAD) -> dict:
    es = _state_dir(es_or_repo)
    now_text = now or cl.now_utc()
    try:
        with _LedgerLock(es):
            state = load_state(es)
            req = {"expected_state_version": state["state_version"], "lease_id": lease_id,
                   "holder_instance_id": holder_instance_id, "baseline_exchange_head": head,
                   "heartbeat_at_utc": now_text,
                   "expires_at_utc": ll.iso_after(now_text, ttl_s)}
            res = cl.heartbeat(state, req, head)
            save_state(es, res["state"])
            return {"status": res["status"], "lease_id": lease_id,
                    "expires_at_utc": req["expires_at_utc"], "state_version": res["state_version"]}
    except cl.LeaseError as exc:
        return {"status": "FAIL_CLOSED", "reason": exc.reason}


def release(es_or_repo, *, lease_id: str, holder_instance_id: str,
            now: str | None = None, head: str = HEAD) -> dict:
    es = _state_dir(es_or_repo)
    now_text = now or cl.now_utc()
    try:
        with _LedgerLock(es):
            state = load_state(es)
            req = {"expected_state_version": state["state_version"], "lease_id": lease_id,
                   "holder_instance_id": holder_instance_id, "baseline_exchange_head": head,
                   "released_at_utc": now_text}
            res = cl.release(state, req, head)
            save_state(es, res["state"])
            return {"status": res["status"], "lease_id": lease_id, "state_version": res["state_version"]}
    except cl.LeaseError as exc:
        return {"status": "FAIL_CLOSED", "reason": exc.reason}


def release_by_scope(es_or_repo, *, scope_id: str, holder_role: str,
                     holder_instance_id: str | None = None, now: str | None = None,
                     head: str = HEAD) -> dict:
    """Release the ACTIVE lease of this process on ``scope_id`` (used by the lock bindings)."""
    es = _state_dir(es_or_repo)
    holder = holder_instance_id or f"pid:{os.getpid()}"
    try:
        with _LedgerLock(es):
            state = load_state(es)
            mine = [x for x in state["leases"]
                    if x.get("state") == cl.ACTIVE and x.get("scope_id") == scope_id
                    and x.get("holder_role") == holder_role
                    and x.get("holder_instance_id") == holder]
            if not mine:
                return {"status": "NO_LEASE", "scope_id": scope_id}
            res = None
            for lease in mine:
                req = {"expected_state_version": state["state_version"],
                       "lease_id": lease["lease_id"], "holder_instance_id": holder,
                       "baseline_exchange_head": head, "released_at_utc": now or cl.now_utc()}
                res = cl.release(state, req, head)
                state = res["state"]
            save_state(es, state)
            return {"status": "RELEASED", "released": [x["lease_id"] for x in mine],
                    "state_version": state["state_version"]}
    except cl.LeaseError as exc:
        return {"status": "FAIL_CLOSED", "reason": exc.reason}


def status(es_or_repo, now: str | None = None) -> dict:
    es = _state_dir(es_or_repo)
    state = load_state(es)
    now_text = now or cl.now_utc()
    evals = ll.evaluate_state(state, now_text)
    return {
        "engine": ENGINE, "schema": state["schema"], "state_version": state["state_version"],
        "updated_at_utc": state.get("updated_at_utc"),
        "active": [e for e in evals if e.get("status") == "HEALTHY"],
        "stale": [e for e in evals if e.get("status") == "STALE_RECOVERY_CANDIDATE"],
        "inactive": [e for e in evals if e.get("status") == "INACTIVE"],
        "leases": state["leases"], "authority_effect": "NONE",
    }


# --------------------------------------------------------------------- lock-bound helpers

def acquire_for_lock(es_or_repo, *, scope_id: str, holder_role: str,
                     ttl_s: float = DEFAULT_TTL_S) -> bool | None:
    """Bind an already-held pid lock to a WORK_ITEM lease.

    True — lease acquired (or stale predecessor recovered);
    False — a live lease holder exists for this scope (caller should give the pid lock
            back and treat the driver as busy);
    None — the lease ledger is unavailable (degraded: the pid lock alone still gates).
    """
    try:
        res = acquire(es_or_repo, scope_id=scope_id, holder_role=holder_role,
                      lease_class="WORK_ITEM", ttl_s=ttl_s)
    except Exception:
        return None
    if res.get("status") == cl.ACTIVE:
        return True
    if res.get("status") in ("CONFLICT", "READ_RECONCILE_ONLY"):
        return False
    return None  # FAIL_CLOSED / unexpected → degrade to pid lock


def release_for_lock(es_or_repo, *, scope_id: str, holder_role: str) -> None:
    try:
        release_by_scope(es_or_repo, scope_id=scope_id, holder_role=holder_role)
    except Exception:
        pass


def writers_report(es_or_repo, now: str | None = None) -> dict:
    """One shared report: is every live runtime writer lease-bound, any stale lease?

    Used by the HUD projection, the godmode criterion ``writers_lease_bound`` and the
    trace-gap rule G14, so the three cannot disagree.  A live holder of one of the
    driver pid lock files (``LOCK_SCOPES``) must own an ACTIVE lease on that scope with
    ``holder_instance_id == "pid:<pid>"``; any lease whose liveness is
    STALE_RECOVERY_CANDIDATE is an unreconciled gap (never silently free).
    """
    es = _state_dir(es_or_repo)
    path = es / STATE_NAME
    out = {"engine": ENGINE, "ledger": str(path.name), "present": path.is_file(),
           "state_version": None, "active": [], "stale_ids": [], "live_locks": {},
           "unbonded": [], "ok": False, "authority_effect": "NONE"}
    if not out["present"]:
        out["note"] = "no coordination lease ledger yet; run a driver (weave/suite/cycle)"
        return out
    try:
        state = load_state(es)
    except Exception as exc:
        out["error"] = str(exc)[:160]
        return out
    now_text = now or cl.now_utc()
    evals = ll.evaluate_state(state, now_text)
    out["state_version"] = state["state_version"]
    out["active"] = [
        {"lease_id": e.get("lease_id"), "scope_id": e.get("scope_id"),
         "holder_role": e.get("holder_role"), "holder_instance_id": e.get("holder_instance_id"),
         "expires_at_utc": e.get("expires_at_utc")}
        for e in evals if e.get("status") == "HEALTHY"]
    out["stale_ids"] = [e.get("lease_id") for e in evals
                        if e.get("status") == "STALE_RECOVERY_CANDIDATE"]
    active_by_scope = {}
    for lease in state["leases"]:
        if lease.get("state") == cl.ACTIVE:
            active_by_scope.setdefault(lease.get("scope_id"), set()).add(
                lease.get("holder_instance_id"))
    live = {}
    for lock_name in LOCK_SCOPES:
        lp = es / lock_name
        if not lp.is_file():
            continue
        try:
            pid = int((lp.read_text(encoding="utf-8").strip().splitlines() or ["0"])[0] or 0)
        except Exception:
            pid = 0
        if pid and _pid_alive(pid):
            live[lock_name] = pid
            if f"pid:{pid}" not in active_by_scope.get(lock_name, set()):
                out["unbonded"].append({"scope": lock_name, "pid": pid})
    out["live_locks"] = live
    out["ok"] = bool(out["present"] and not out["stale_ids"] and not out["unbonded"])
    return out


class Heartbeat(threading.Thread):
    """Daemon renewal for a held driver lease (TTL stays short; the lease stays live).

    ``stop()`` is called on release; the next wait returns immediately without a final
    write, so a released lease is never re-extended.
    """

    def __init__(self, es_or_repo, lease_id: str, holder_instance_id: str,
                 ttl_s: float = DEFAULT_TTL_S, interval_s: float | None = None):
        super().__init__(daemon=True, name=f"lease-heartbeat:{lease_id}")
        self.es = _state_dir(es_or_repo)
        self.lease_id = lease_id
        self.holder_instance_id = holder_instance_id
        self.ttl_s = float(ttl_s)
        self.interval_s = float(interval_s if interval_s is not None else max(5.0, self.ttl_s / 3.0))
        self._stop_event = threading.Event()
        self.renewals = 0
        self.last_result = None

    def run(self) -> None:
        while not self._stop_event.wait(self.interval_s):
            res = heartbeat(self.es, lease_id=self.lease_id,
                            holder_instance_id=self.holder_instance_id, ttl_s=self.ttl_s)
            self.last_result = res
            if res.get("status") == "ACTIVE":
                self.renewals += 1
            elif res.get("status") == "FAIL_CLOSED":
                break  # lease gone/expired: stop renewing, owner releases

    def stop(self) -> None:
        self._stop_event.set()


def start_heartbeat(es_or_repo, lease_id: str, holder_instance_id: str,
                    ttl_s: float = DEFAULT_TTL_S, interval_s: float | None = None) -> Heartbeat:
    hb = Heartbeat(es_or_repo, lease_id, holder_instance_id, ttl_s=ttl_s, interval_s=interval_s)
    hb.start()
    return hb
