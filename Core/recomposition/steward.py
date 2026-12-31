"""Self-drive steward (L5) — the system computes its own next safe work and drives itself green.

The owner asked that the system "start doing this autonomously and
deterministically piece-by-piece", driven by software rather than by a
conversation. The steward is that driver. It never decides what is *good* or
what is *true*; it only notices, from live files on disk, that a derived
snapshot no longer matches its generator, that estate pieces await a
disposition, that a live module has not yet been consumed, or that the recorded
test run has drifted — and it runs the owning module's own deterministic
command to put the estate back in agreement with itself.

Fixed core-outward order (never random, never adaptive):

    proof -> math_bridge -> physics_bridge -> scm_sync -> suite
    -> weave -> one_root -> brains -> trace_gap -> reattest_lexicon -> self_challenge
    -> decide_pending_pieces -> consume -> godmode -> outward -> hud

The last three keep the cycle closed: ``godmode`` re-run the 12-check benchmark
gate when its snapshot ages out, ``outward`` run the core-outward orchestrator
when its ledger record ages out, and ``hud`` regenerate the read-only operating
HUD (machine JSON + human Markdown twins) when stale.

The one lexicon act the steward may take is the back-propagation cycle for a
*derived* term whose recorded source file was regenerated on disk while its
generator stayed byte-identical: append an UNRESOLVED/INVALIDATED record, then
re-attest to the freshly measured source bytes, then relink its outgoing edges.
It never changes a statement, never re-attests when the generator itself changed
(that is a judgment call and is escalated), and never adds or removes a term.

Every attempt is appended to ``engine_state/steward.jsonl``; the last observation
is written to ``engine_state/steward.json``. A snapshot is ``fresh`` only when
the needs it recorded still match the needs recomputed right now. An action is
only ever a module's own regenerate/verify command; nothing here deletes,
moves, overwrites, executes legacy code or edits the lexicon. Problems the
steward cannot repair mechanically (a stale or failed lexicon verification, an
open trace gap, a failing test run) are reported as ``escalations`` — never
hidden and never auto-suppressed.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ENGINE = "SELF_DRIVE_STEWARD_R001"
# SELF_DRIVE_STEWARD — anchored lexicon term this module implements
SNAP_NAME = "steward.json"
LOG_NAME = "steward.jsonl"

# action id -> (CLI argv after `-m Core.recomposition`, timeout seconds)
ACTIONS = [
    ("proof", ["proof-engine", "--action", "run"], 300),
    ("math_bridge", ["math-bridge", "--action", "run"], 300),
    ("physics_bridge", ["physics-bridge", "--action", "run"], 300),
    ("scm_sync", ["scm-sync", "--action", "sync"], 300),
    ("suite", ["suite", "--action", "run"], 1800),
    ("weave", ["weave", "--action", "run"], 900),
    ("one_root", ["one-root", "--action", "run"], 600),
    ("brains", ["brains", "--action", "run"], 600),
    ("trace_gap", ["trace-gap", "--action", "run"], 300),
    ("reattest_lexicon", ["__reattest__"], 120),
    ("self_challenge", ["self-challenge", "--action", "run"], 300),
    ("decide_pending_pieces", ["run"], 300),
    ("consume", ["consume", "--action", "run"], 300),
    ("godmode", ["__godmode__"], 600),
    ("outward", ["__outward__"], 300),
    ("hud", ["__hud__"], 120),
    ("anchor", ["witness", "--action", "anchor"], 120),
]
_ARGV = {a: argv for a, argv, _ in ACTIONS}
_TIMEOUT = {a: t for a, _, t in ACTIONS}
# The outward orchestrator is a slow cycle driver; the HUD is its read-only projection.
GODMODE_MAX_AGE_S = 1500
OUTWARD_MAX_AGE_S = 3600
HUD_MAX_AGE_S = 900

# Spiral guards (Knowledge EVOLUTIONARY_SPIRAL_R085, FEEDBACK_STABILITY_R086): a repair must
# be a strictly-progressing step, not a loop — a strictly increasing potential excludes
# cycles, and a re-action on a stale read is the feedback case that oscillates. So: the same
# action may not repeat unboundedly in one run, a failed action backs off before retry, and
# exactly one driver owns the repair chain at a time (the same pid-stamped lease weave uses).
MAX_ACTION_STREAK = 3
MAX_RUN_STEPS = 48
FAIL_BACKOFF_S = 120.0
DRIVER_LOCK_NAME = "steward_run.lock"


def _iso_age_s(value) -> float | None:
    """Age in seconds of an ISO-8601 UTC stamp, or None when absent/unparseable."""
    try:
        dt = datetime.datetime.fromisoformat(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return (datetime.datetime.now(datetime.timezone.utc) - dt).total_seconds()
    except Exception:
        return None


def _round_age(age) -> int | None:
    return None if age is None else int(round(age))


def _last_jsonl(path: Path) -> dict | None:
    """Last parseable JSON object in a JSONL file, or None."""
    if not path.is_file():
        return None
    last = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict):
            last = row
    return last


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _sha(obj) -> str:
    return hashlib.sha256(_canon(obj).encode("utf-8")).hexdigest()


def _action_argv(action: str, repo: Path) -> list[str]:
    argv = list(_ARGV[action])
    if action == "decide_pending_pieces":
        pending = _pending_pieces(repo)
        count = int(pending.get("pending", 0)) if pending and "error" not in pending else 0
        return [*argv, "--max", str(count)]
    if action == "anchor":
        # The anchor signs with the owner's key, same signer cycle_check uses for its
        # anchor-LAST step; an unsigned append is refused on a signed chain.
        from .cycle_check import WITNESS_KEY  # noqa: PLC0415 (lazy: cycle_check imports steward)
        return [*argv, "--key", WITNESS_KEY, "--note", "steward repair anchor"]
    return argv


def _state_dir(repo) -> Path:
    d = Path(repo) / "engine_state"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _pending_pieces(repo):
    """Ledger pieces with no decision yet, read-only; None when there is no ledger."""
    led = Path(repo) / "engine_state" / "archaeology_ledger.db"
    if not led.is_file():
        return None
    try:
        conn = sqlite3.connect("file:" + led.as_posix() + "?mode=ro", uri=True, timeout=5.0)
        try:
            hashes = conn.execute("SELECT COUNT(DISTINCT content_sha256) FROM occurrence").fetchone()[0]
            subjects = conn.execute("SELECT COUNT(DISTINCT subject) FROM decision").fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM (SELECT DISTINCT content_sha256 FROM occurrence "
                "EXCEPT SELECT substr(subject, 8) FROM decision WHERE subject LIKE 'sha256:%')"
            ).fetchone()[0]
        finally:
            conn.close()
        return {"distinct_hashes": hashes, "decided_subjects": subjects,
                "pending": pending}
    except Exception as exc:
        return {"error": str(exc)[:120]}


def _probe(action: str, repo: Path):
    """(needs_repair, evidence) for one action; read-only."""
    if action == "proof":
        from . import proof as m
        st = m.status(repo=repo)
        return (not (st.get("present") and st.get("fresh"))), {"present": st.get("present"), "fresh": st.get("fresh")}
    if action == "math_bridge":
        from . import math_bridge as m
        st = m.status(repo=repo)
        return (not (st.get("present") and st.get("fresh"))), {"present": st.get("present"), "fresh": st.get("fresh")}
    if action == "physics_bridge":
        from . import physics_bridge as m
        st = m.status(repo=repo)
        return (not (st.get("present") and st.get("fresh"))), {"present": st.get("present"), "fresh": st.get("fresh")}
    if action == "scm_sync":
        from . import scm_sync as m
        st = m.status(repo)
        return (not (st.get("fresh") and st.get("ok"))), {"present": st.get("present"), "fresh": st.get("fresh"), "ok": st.get("ok")}
    if action == "trace_gap":
        from . import trace_gap as m
        st = m.status(repo=repo)
        if not st.get("present"):
            return True, {"present": False}
        cur = sorted(g["id"] for g in m.detect(Path(repo)))
        rec = sorted(g["id"] for g in st.get("gaps", []))
        return (cur != rec), {"present": True, "gaps_now": cur, "gaps_recorded": rec, "ok": st.get("ok")}
    if action == "reattest_lexicon":
        return _reattest_plan(repo)
    if action == "self_challenge":
        from . import self_challenge as m
        st = m.status(Path(repo))
        if not st.get("present"):
            return True, {"present": False}
        match = st.get("inputs_sha") == m.inputs_sha(Path(repo))
        return (not match), {"present": True, "inputs_match": match, "ok": st.get("ok")}
    if action == "decide_pending_pieces":
        p = _pending_pieces(repo)
        if not p or "error" in p:
            return False, {"ledger": p}
        return (p["pending"] > 0), p
    if action == "consume":
        from . import consume as m
        cpath = repo / "engine_state" / "consumption.jsonl"
        if not cpath.is_file():
            return True, {"consumption": "absent"}
        st = m.status(repo, m.Store(cpath, create=False))
        return (st.get("pending", 0) > 0), {"pending": st.get("pending"), "consumed": st.get("consumed"), "live_modules": st.get("live_modules")}
    if action == "suite":
        from . import suite as m
        busy = m.running(repo)
        if busy:
            # another driver is running the suite right now; its stamp will answer the need
            return False, {"suite": "running", "pid": busy}
        st = m.status(repo)
        return (not (st.get("present") and st.get("ok") and st.get("fresh"))), {"present": st.get("present"), "ok": st.get("ok"), "fresh": st.get("fresh"), "status": st.get("status")}
    if action == "weave":
        from . import weave as m
        st = m.status(repo)
        return (not (st.get("present") and st.get("fresh") and st.get("ok"))), {"present": st.get("present"), "fresh": st.get("fresh"), "ok": st.get("ok"), "checks": st.get("checks")}
    if action == "one_root":
        from . import one_root as m
        st = m.status(repo)
        return (not (st.get("present") and st.get("fresh") and st.get("ok"))), {"present": st.get("present"), "fresh": st.get("fresh"), "ok": st.get("ok"), "checks": st.get("checks")}
    if action == "brains":
        from . import brains as m
        st = m.status(repo)
        return (not (st.get("present") and st.get("fresh") and st.get("ok"))), {"present": st.get("present"), "fresh": st.get("fresh"), "ok": st.get("ok"), "checks": st.get("checks")}
    if action == "godmode":
        cur = Path(repo) / "engine_state" / "god_mode_current.json"
        if not cur.is_file():
            return True, {"god_mode_current": "absent"}
        try:
            doc = json.loads(cur.read_text(encoding="utf-8"))
        except Exception:
            doc = {}
        age = _iso_age_s(doc.get("utc"))
        return (age is None or age > GODMODE_MAX_AGE_S), {"utc": doc.get("utc"), "fidelity": doc.get("fidelity"), "age_s": _round_age(age)}
    if action == "outward":
        last = _last_jsonl(Path(repo) / "engine_state" / "core_outward_ledger.jsonl")
        if last is None:
            return True, {"ledger": "absent_or_unreadable"}
        age = _iso_age_s(last.get("utc"))
        return (age is None or age > OUTWARD_MAX_AGE_S), {"ledger_utc": last.get("utc"), "age_s": _round_age(age)}
    if action == "hud":
        hud = Path(repo) / "engine_state" / "estate_operating_hud.json"
        if not hud.is_file():
            return True, {"hud": "absent"}
        try:
            doc = json.loads(hud.read_text(encoding="utf-8"))
        except Exception:
            doc = {}
        age = _iso_age_s(doc.get("generated_at_utc"))
        return (age is None or age > HUD_MAX_AGE_S), {"generated_at_utc": doc.get("generated_at_utc"), "age_s": _round_age(age)}
    if action == "anchor":
        from . import witness
        st = witness.anchor_status(repo_root=Path(repo))
        anchored = st.get("anchored")
        signer = st.get("signer") or {}
        # DRIFTED/REGRESSED/NO_ANCHOR or a broken/untrusted chain all need the anchor action;
        # the criterion (godmode._anchor_verdict) is the same bar.
        need = bool(anchored != "CURRENT" or not st.get("chain_ok", True)
                    or (st.get("signed_records") and signer.get("trusted") is False)
                    or (st.get("receipts_invalid") or []))
        return need, {"anchored": anchored, "last_seq": st.get("last_seq"),
                      "pinned_changed": st.get("pinned_changed"),
                      "regressed": st.get("regressed"),
                      "signer_trusted": signer.get("trusted"),
                      "receipts_verified": st.get("receipts_verified")}
    raise KeyError(action)


def _stale_info(repo: Path):
    """lexicon verify result, or None when there is no lexicon."""
    lex = Path(repo) / "engine_state" / "lexicon.jsonl"
    if not lex.is_file():
        return None
    from . import lexicon
    st = lexicon.Store(lex, create=False)
    return {"store": st, "verify": lexicon.verify(st)}


def _sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _reattest_plan(repo: Path):
    """A derived term whose source regenerated while its generator stayed byte-identical."""
    info = _stale_info(repo)
    if not info:
        return False, {"lexicon": "absent"}
    stale = info["verify"].get("stale") or []
    if not stale:
        return False, {"stale": 0}
    eligible, blocked = [], []
    for item in stale:
        term = item.get("term")
        row = info["store"].definitions.get(term) or {}
        core = row.get("core") or {}
        proof = row.get("proof") or row.get("proof_status") or {}
        if isinstance(proof, str):
            proof = {"status": proof}
        gen = Path(core.get("file", ""))
        gen_ok = bool(core.get("file") and gen.is_file() and _sha_file(gen) == core.get("sha256"))
        loc = item.get("locator", "")
        src_ok = bool(loc and (Path(loc) if Path(loc).is_absolute() else repo / loc).is_file())
        if row.get("state") == "DERIVED" and proof.get("status") == "SOURCE_ATTESTED" and gen_ok and src_ok:
            eligible.append(item)
        else:
            blocked.append({"term": term, "state": row.get("state"), "generator_unchanged": gen_ok,
                            "source_present": src_ok, "reason": item.get("reason")})
    return bool(eligible and not blocked), {"eligible": [e.get("term") for e in eligible], "blocked": blocked}


def _reattest(repo: Path) -> dict:
    """Append the back-propagation cycle for every eligible derived term."""
    info = _stale_info(repo)
    if not info:
        raise FileNotFoundError("lexicon.jsonl")
    st = info["store"]
    ok_plan, plan = _reattest_plan(repo)
    if not ok_plan:
        raise ValueError("no eligible stale derived terms: " + _canon(plan))
    from . import lexicon
    done = []
    for item in info["verify"].get("stale") or []:
        term = item["term"]
        if term not in plan["eligible"]:
            continue
        loc = item["locator"]
        p = Path(loc) if Path(loc).is_absolute() else repo / loc
        pin = {"locator": loc, "sha256": _sha_file(p), "bytes": p.stat().st_size}
        row = st.definitions.get(term) or {}
        lexicon.revise(st, term, state="UNRESOLVED", proof_status="INVALIDATED",
                       basis="back-propagation: recorded source regenerated on disk; generator unchanged; "
                             "term unresolved until re-attested")
        lexicon.revise(st, term, state="DERIVED", proof_status="SOURCE_ATTESTED", sources=[pin],
                       core=row.get("core"),
                       basis="re-attested: source regenerated by unchanged generator; measured bytes pinned; "
                             "invalidation history retained")
        for edge in list(st.edges.values()):
            if edge.get("subject") == term:
                lexicon.relink(st, term, edge["predicate"], edge["object"],
                               "relink after automatic re-attestation")
        done.append(term)
    st.reload()
    return {"reattested": done, "verify": lexicon.verify(st)}


def _escalations(repo: Path):
    """Conditions the steward must not 'repair' by itself — surfaced for the owner."""
    out = []
    lex = repo / "engine_state" / "lexicon.jsonl"
    if lex.is_file():
        try:
            from . import lexicon
            st = lexicon.Store(lex, create=False)
            v = lexicon.verify(st)
            if not v.get("ok") or v.get("stale") or v.get("stale_edges"):
                ok_plan, plan = _reattest_plan(repo)
                if not ok_plan:
                    out.append({"kind": "lexicon_verify", "ok": v.get("ok"),
                                "stale": len(v.get("stale") or []), "stale_edges": len(v.get("stale_edges") or []),
                                "plan": plan})
        except Exception as exc:
            out.append({"kind": "lexicon_verify_error", "error": str(exc)[:120]})
    try:
        from . import trace_gap as m
        st = m.status(repo=repo)
        if st.get("present"):
            cur = sorted(g["id"] for g in m.detect(repo))
            rec = sorted(g["id"] for g in st.get("gaps", []))
            if cur == rec and st.get("ok") is False:
                out.append({"kind": "open_trace_gaps", "open_gaps": st.get("open_gaps")})
    except Exception:
        pass
    try:
        from . import self_challenge as m
        st = m.status(Path(repo))
        if st.get("present") and st.get("inputs_sha") == m.inputs_sha(repo) and st.get("ok") is False:
            out.append({"kind": "self_challenge_open", "note": st.get("note")})
    except Exception:
        pass
    try:
        from . import suite as m
        st = m.status(repo)
        if st.get("present") and st.get("fresh") and not st.get("ok"):
            out.append({"kind": "tests_failing", "tests": st.get("tests"), "returncode": st.get("returncode")})
    except Exception:
        pass
    return out


def _needs(repo: Path):
    """Ordered repair needs and escalations, recomputed from disk."""
    needs = []
    for action, _, _ in ACTIONS:
        try:
            need, ev = _probe(action, repo)
        except Exception as exc:
            needs.append({"action": action, "evidence": {"probe_error": str(exc)[:120]}})
            continue
        if need:
            needs.append({"action": action, "evidence": ev})
    return needs, _escalations(repo)


def _signature(needs, escalations) -> str:
    return _sha({"needs": [{"action": n["action"], "evidence": n.get("evidence", {})} for n in needs],
                 "escalations": escalations})


def _read_log(repo: Path):
    p = Path(repo) / "engine_state" / LOG_NAME
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def _append_log(repo: Path, row: dict) -> None:
    p = _state_dir(repo) / LOG_NAME
    with p.open("a", encoding="utf-8") as fh:
        fh.write(_canon(row) + "\n")


def _ts_epoch(ts) -> float | None:
    try:
        dt = datetime.datetime.strptime(str(ts), "%Y-%m-%dT%H:%M:%SZ")
        return dt.replace(tzinfo=datetime.timezone.utc).timestamp()
    except Exception:
        return None


def _recent_failure(repo: Path, action: str, within_s: float = FAIL_BACKOFF_S) -> float | None:
    """Seconds left before a failed action may be retried (None = free to act).

    Reads the steward's own append-only log: if the most recent attempt of ``action`` failed
    and is younger than the backoff window, the loop pauses instead of hammering a broken
    action (the 2026-12-31 weave retry loop was an invisible failure being retried raw).
    """
    now = time.time()
    for row in reversed(_read_log(repo)):
        if row.get("kind") != "steward_action" or row.get("action") != action:
            continue
        if row.get("ok"):
            return None
        epoch = _ts_epoch(row.get("ts"))
        if epoch is None:
            return None
        age = now - epoch
        if 0 <= age < within_s:
            return round(within_s - age, 1)
        return None
    return None


def _driver_lock(repo: Path):
    """Non-blocking single-driver lease (the pid-stamped lock weave/suite already use).

    Two steward chains running at once (observed 2026-12-31) thrash the same needs; the
    second caller now gets a skipped result instead of a parallel repair chain.
    """
    try:
        from .weave import _RefreshLock
    except Exception:
        return None
    lock = _RefreshLock(_state_dir(repo), wait_s=0.0, name=DRIVER_LOCK_NAME)
    return lock if lock.acquire() else None


def _batons():
    from . import steward_batons
    return steward_batons


def _baton_claim(repo, action: str, evidence: dict):
    """Materialise the need as a work baton (best effort; the pid gate stays authoritative)."""
    try:
        return _batons().claim(repo, action, evidence)
    except Exception as exc:
        return {"ok": False, "reason": f"baton_error:{type(exc).__name__}"}


def _baton_settle(repo, action: str, rc: int, evidence: dict, seq: int):
    try:
        return _batons().settle(repo, action, rc, evidence, seq=seq)
    except Exception as exc:
        return {"ok": False, "reason": f"baton_error:{type(exc).__name__}"}


def _baton_reconcile(repo, needs):
    try:
        return _batons().reconcile(repo, needs)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:120], "changes": []}


def _frontier_loop(repo):
    """One automatic frontier -> baton -> hive plan/execute step (best effort, plan-only
    without a provider registry; never blocks the steward's own repair chain)."""
    try:
        from . import frontier_loop
        return frontier_loop.run_once(repo)
    except Exception as exc:
        return {"ok": False, "status": "ERROR",
                "error": f"{type(exc).__name__}: {exc}"[:120]}


def _run_estate_script(script: str, extra: list[str], repo: Path, timeout: int) -> int:
    """Run an engine_state script with the same env/timeout contract as the CLI actions."""
    try:
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        r = subprocess.run([sys.executable, "-B", str(Path(repo) / "engine_state" / script), *extra],
                           cwd=str(repo), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int(r.returncode)
    except subprocess.TimeoutExpired:
        return 124


def _default_exec(action: str, argv, repo: Path) -> int:
    if argv == ["__reattest__"]:
        try:
            _reattest(Path(repo))
            return 0
        except Exception:
            return 1
    if argv == ["__godmode__"]:
        return _run_estate_script("godmode.py", [], repo, _TIMEOUT.get(action, 600))
    if argv == ["__outward__"]:
        return _run_estate_script("core_outward_orchestrator.py", ["--once"], repo, _TIMEOUT.get(action, 300))
    if argv == ["__hud__"]:
        return _run_estate_script("estate_operating_hud.py", ["render"], repo, _TIMEOUT.get(action, 120))
    try:
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        r = subprocess.run([sys.executable, "-B", "-m", "Core.recomposition", *argv],
                           cwd=str(repo), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env,
                           timeout=_TIMEOUT.get(action, 300),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int(r.returncode)
    except subprocess.TimeoutExpired:
        return 124


def step(repo=None, executor=None):
    """One repair step: detect, act on the first need, record. Never loops."""
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    executor = executor or _default_exec
    needs, escs = _needs(repo)
    if not needs:
        return {"engine": ENGINE, "acted": None, "needs": [], "escalations": escs}
    a = needs[0]["action"]
    backoff_s = _recent_failure(repo, a)
    if backoff_s is not None:
        return {"engine": ENGINE, "acted": None, "action": a, "backoff_s": backoff_s,
                "needs_before": [n["action"] for n in needs], "escalations": escs}
    ev0 = needs[0].get("evidence") or {}
    b_claim = _baton_claim(repo, a, ev0)
    argv = _action_argv(a, repo)
    rc = executor(a, argv, repo)
    rows = _read_log(repo)
    seq = len(rows) + 1
    b_settle = _baton_settle(repo, a, rc, ev0, seq)
    rec = {"kind": "steward_action", "seq": seq, "engine": ENGINE, "action": a,
           "argv": argv, "rc": rc, "ok": rc == 0,
           "before": needs[0]["evidence"], "ts": _now(), "authority_effect": "NONE",
           "baton": {"claim": {k: b_claim.get(k) for k in ("ok", "baton_id", "reused", "activated",
                                                          "opened", "reason") if b_claim.get(k) is not None},
                     "settle": {k: b_settle.get(k) for k in ("ok", "baton_id", "return",
                                                            "checkpoint", "reason")
                                if b_settle.get(k) is not None}}}
    _append_log(repo, rec)
    return {"engine": ENGINE, "acted": rec, "needs_before": [n["action"] for n in needs],
            "escalations": escs}


def run(repo=None, max_steps: int | None = None, executor=None):
    """Drive until convergence or a real failure/no-progress boundary.

    ``max_steps`` is an optional caller-selected stop, not a default work cap.  Spiral
    guards bound the unbounded cases: one driver at a time (pid lease), a failed action
    backs off instead of being retried raw, and the same action may not repeat past
    ``MAX_ACTION_STREAK`` without clearing its need.
    """
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    executor = executor or _default_exec
    lock = _driver_lock(repo)
    if lock is None and (_state_dir(repo) / DRIVER_LOCK_NAME).is_file():
        needs_b, escs_b = _needs(repo)
        return {"engine": ENGINE, "kind": "steward_run", "skipped": True, "stage": "driver_busy",
                "converged": not needs_b, "actions": [],
                "needs_after": [n["action"] for n in needs_b], "escalations": escs_b,
                "stop_reason": "driver_busy", "authority_effect": "NONE"}
    done = []
    stop_reason = None
    guard_escalations = []
    action_counts = {}
    same_action_streak = 0
    needs_before_count = None
    try:
        _fl = _frontier_loop(repo)
        _baton_reconcile(repo, _needs(repo)[0])
        while max_steps is None or len(done) < max(0, int(max_steps)):
            needs_before, escs_before = _needs(repo)
            if needs_before_count is None:
                needs_before_count = len(needs_before)
            if not needs_before:
                break
            sig_before = _signature(needs_before, escs_before)
            res = step(repo, executor=executor)
            if res["acted"] is None:
                if res.get("backoff_s") is not None:
                    stop_reason = "action_backoff"
                    guard_escalations.append({"kind": "action_backoff", "action": res.get("action"),
                                              "retry_after_s": res.get("backoff_s")})
                break
            acted = res["acted"]
            done.append({"action": acted["action"], "rc": acted["rc"], "ok": acted["ok"]})
            action_counts[acted["action"]] = action_counts.get(acted["action"], 0) + 1
            if acted["rc"] != 0:
                stop_reason = "action_failed"
                break
            needs_after, escs_after = _needs(repo)
            if _signature(needs_after, escs_after) == sig_before:
                stop_reason = "no_progress"
                break
            ev_before = next((n.get("evidence") for n in needs_before
                              if n.get("action") == acted["action"]), None)
            still = next((n for n in needs_after if n.get("action") == acted["action"]), None)
            if still is not None and _sha(still.get("evidence")) == _sha(ev_before):
                # The same action is still needed with identical evidence: the repair did
                # not move its own need. A few repeats are tolerated (a ripple may settle),
                # past that this is a spiral stall, not progress.
                same_action_streak += 1
                if same_action_streak >= MAX_ACTION_STREAK:
                    stop_reason = "spiral_action_streak"
                    guard_escalations.append({"kind": "repair_spiral_streak",
                                              "action": acted["action"], "attempts": same_action_streak,
                                              "needs": [n["action"] for n in needs_after]})
                    break
            else:
                same_action_streak = 0
            if len(done) >= MAX_RUN_STEPS:
                stop_reason = "spiral_step_ceiling"
                guard_escalations.append({"kind": "repair_step_ceiling", "steps": len(done),
                                          "attempts": action_counts})
                break
    finally:
        if lock is not None:
            lock.release()
    needs, escs = _needs(repo)
    baton_reconcile = _baton_reconcile(repo, needs)
    try:
        _fl_summary = {"status": _fl.get("status"),
                       "opened": (_fl.get("materialise") or {}).get("opened"),
                       "cancelled": (_fl.get("materialise") or {}).get("cancelled"),
                       "cycle_status": (_fl.get("cycle") or {}).get("status"),
                       "capsules": (_fl.get("cycle") or {}).get("capsule_count"),
                       "returned": (_fl.get("cycle") or {}).get("returned"),
                       "reason": _fl.get("reason")}
    except Exception:
        _fl_summary = {"status": "ERROR"}
    if guard_escalations:
        escs = list(escs) + guard_escalations
    if needs and stop_reason is None and max_steps is not None and len(done) >= max(0, int(max_steps)):
        stop_reason = "step_limit"
    sig = _signature(needs, escs)
    rows = _read_log(repo)
    acts = [r for r in rows if r.get("kind") == "steward_action"]
    summary = {"engine": ENGINE, "kind": "steward_run", "ts": _now(), "signature": sig,
               "converged": not needs, "actions": done, "attempts": action_counts,
               "potential": {"needs_before": needs_before_count if needs_before_count is not None else 0,
                             "needs_after": len(needs)},
               "needs_after": [n["action"] for n in needs],
               "escalations": escs, "stop_reason": stop_reason,
               "baton_changes": len(baton_reconcile.get("changes") or []),
               "frontier_loop": _fl_summary,
               "authority_effect": "NONE"}
    _append_log(repo, summary)
    snap = {"engine": ENGINE, "kind": "steward", "ts": _now(), "signature": sig,
            "converged": not needs, "needs": needs, "escalations": escs,
            "actions_ok": sum(1 for r in acts if r.get("ok")),
            "actions_failed": sum(1 for r in acts if not r.get("ok")),
            "log_rows": len(_read_log(repo)), "authority_effect": "NONE"}
    snap["digest"] = _sha(snap)
    (_state_dir(repo) / SNAP_NAME).write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    return {"engine": ENGINE, "converged": not needs, "actions": done,
            "needs_after": [n["action"] for n in needs], "escalations": escs,
            "stop_reason": stop_reason, "actions_ok": snap["actions_ok"],
            "actions_failed": snap["actions_failed"], "digest": snap["digest"],
            "baton_changes": len(baton_reconcile.get("changes") or []),
            "frontier_loop": _fl_summary,
            "authority_effect": "NONE"}


def status(repo=None) -> dict:
    """Live recomputation compared against the last snapshot; ``fresh`` is earned."""
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    needs, escs = _needs(repo)
    sig = _signature(needs, escs)
    sp = Path(repo) / "engine_state" / SNAP_NAME
    snap = None
    if sp.is_file():
        try:
            snap = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            snap = None
    present = snap is not None
    fresh = bool(present and snap.get("signature") == sig)
    rows = _read_log(repo)
    acts = [r for r in rows if r.get("kind") == "steward_action"]
    ok_runs = [r for r in rows if r.get("kind") == "steward_run" and r.get("converged")]
    converged = not needs
    ok = bool(present and fresh and converged and not escs and any(r.get("ok") for r in acts) and ok_runs)
    return {"engine": ENGINE, "kind": "steward", "present": present, "fresh": fresh,
            "ok": ok, "converged": converged, "needs": needs, "escalations": escs,
            "signature": sig, "actions_ok": sum(1 for r in acts if r.get("ok")),
            "actions_failed": sum(1 for r in acts if not r.get("ok")),
            "converged_runs": len(ok_runs), "log_rows": len(rows),
            "digest": (snap or {}).get("digest"), "authority_effect": "NONE"}
