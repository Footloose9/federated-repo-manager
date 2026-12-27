"""FuCycleCheck - deterministic supervised check/repair for the Fabrica Ultima
deterministic protocol (added 2026-12-27).

One tick (default) does, in order:

  1. skip silently if another Core.recomposition steward/suite is running
     (single-writer rule; a tick must not fight the live daemon or a concurrent
     committer's repair),
  2. decide pending ledger pieces (`run --max 30`, then `consume --action run`),
  3. if the steward needs something other than `suite`, run the steward with a
     bounded step count (the steward re-derives proof/math/physics/trace_gap/
     self_challenge/weave/consume itself),
  4. if a new owner anchor is needed, record it LAST, with the pinned key,
  5. run `trace-gap --action run` and verify every criterion,
  6. if a criterion is still non-PASS, one bounded repair round, then report.

The suite is deliberately NOT run unattended: when `suite` is the live need the
tick reports it (once it has been stale for NAG_AFTER_S) instead of starting a
4-minute run that a concurrent editor could invalidate half-way.

Nothing is written into the estate except the protocol's own outputs, so the tick
cannot create ledger occurrences of itself; the JSONL log lives outside the repo.

Stdout is empty when the tick was a clean no-op (nothing changed, all PASS) -
the cron job then stays silent. It prints one line when it repaired something,
when a criterion is still red, or when a stale suite needs a re-run.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_DEFAULT = Path(r"C:/Users/iamhu/FabricaUltima")
LOG_DEFAULT = Path(r"C:/Users/iamhu/AppData/Local/FabricaUltima/cycle_check.jsonl")
WITNESS_KEY = r"C:/Users/iamhu/AppData/Local/FabricaUltima/witness/keys/laptop_signer.pem"
MAX_PENDING_PER_TICK = 30
STEWARD_MAX_STEPS = 6
STALE_NAG_S = 600
QUIET_S = 300
SUBPROCESS_TIMEOUT = 420


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run_cli(root: Path, *args: str, timeout: int = SUBPROCESS_TIMEOUT):
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "Core.recomposition", *args],
        cwd=str(root), capture_output=True, text=True, timeout=timeout,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _ledger_pending(root: Path) -> int:
    db = root / "engine_state" / "archaeology_ledger.db"
    if not db.exists():
        return -1
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return int(conn.execute(
            "SELECT COUNT(*) FROM (SELECT DISTINCT content_sha256 FROM occurrence "
            "EXCEPT SELECT substr(subject,8) FROM decision WHERE subject LIKE 'sha256:%')"
        ).fetchone()[0])
    finally:
        conn.close()


def _ledger_max_id(root: Path) -> int:
    db = root / "engine_state" / "archaeology_ledger.db"
    if not db.exists():
        return 0
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return int(conn.execute("SELECT COALESCE(MAX(id),0) FROM ledger.event").fetchone()[0])
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def _newest_source_mtime(root: Path) -> float:
    newest = 0.0
    for part in ("Core", "Faculties", "Tests"):
        for p in (root / part).rglob("*.py"):
            try:
                newest = max(newest, p.stat().st_mtime)
            except OSError:
                pass
    return newest


def _suite_state(root: Path) -> dict:
    path = root / "engine_state" / "test_run.json"
    if not path.exists():
        return {"exists": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"exists": False}
    fresh = bool(data.get("fresh"))
    return {
        "exists": True,
        "ok": bool(data.get("ok")),
        "tests": data.get("tests"),
        "ts": data.get("ts"),
        "started_epoch": data.get("started_epoch"),
        "fresh": fresh,
        "newest_source_mtime": _newest_source_mtime(root),
        "quiet_s": round(time.time() - _newest_source_mtime(root), 1),
    }


def _steward_state(root: Path) -> dict:
    try:
        from Core.recomposition import steward  # noqa: PLC0415 (repo on sys.path)
        return steward.status(root)
    except Exception as exc:  # pragma: no cover - defensive
        return {"error": repr(exc), "needs": []}


def _anchor_state(root: Path) -> dict:
    try:
        from Core.recomposition import witness  # noqa: PLC0415
        info = witness.anchor_status(repo_root=root)
        return {
            "anchored": info.get("anchored"),
            "records": info.get("records"),
            "pinned_changed": list(info.get("pinned_changed") or []),
        }
    except Exception as exc:  # pragma: no cover
        return {"error": repr(exc)}


def _trace_gap(root: Path) -> dict:
    rc, out = _run_cli(root, "trace-gap", "--action", "run", timeout=300)
    start = out.find("{")
    if start < 0:
        return {"rc": rc, "parse_error": out[-400:]}
    try:
        data = json.loads(out[start:])
    except ValueError:
        return {"rc": rc, "parse_error": out[-400:]}
    verification = data.get("verification", {})
    nonpass = {k: s for k, s in verification.items() if s != "PASS"}
    return {
        "rc": rc,
        "criteria": len(verification),
        "pass": sum(1 for s in verification.values() if s == "PASS"),
        "nonpass": nonpass,
        "open_gaps": data.get("open_gaps"),
        "predictions_verified": data.get("predictions_verified"),
        "predictions_unverified": data.get("predictions_unverified"),
        "parse_error": None,
    }


def _busy() -> bool:
    """True when a live steward/suite from another process owns the estate."""
    try:
        import psutil  # noqa: PLC0415
    except ImportError:
        return False
    me = os.getpid()
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            if proc.pid == me:
                continue
            cmdline = " ".join(proc.info["cmdline"] or [])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if "Core.recomposition" not in cmdline:
            continue
        if "suite" in cmdline or "steward" in cmdline:
            return True
    return False


def _snippet(out: str, n: int = 300) -> str:
        lines = [l for l in out.strip().splitlines() if l.strip()]
        return " | ".join(lines)[-n:]


_QUICK_ACTIONS = {
    "consume": ["consume", "--action", "run"],
    "weave": ["weave", "--action", "run"],
    "trace_gap": ["trace-gap", "--action", "run"],
    "self_challenge": ["self-challenge", "--action", "run"],
    "proof": ["proof-engine", "--action", "run"],
    "math_bridge": ["math-bridge", "--action", "run"],
    "physics_bridge": ["physics-bridge", "--action", "run"],
    "scm_sync": ["scm-sync", "--action", "sync"],
    # decide_pending_pieces is handled by `run` + `consume`; the suite is never
    # started here (an unattended tick must not begin a 4-minute suite).
    "decide_pending_pieces": None,
    "suite": None,
}


def _run_quick_actions(root: Path, actions: list, tick: dict) -> list:
    """Run the non-suite steward needs directly and return the fresh needs.

    The steward is not used for this: its action order puts `suite` in the
    middle, so a bounded steward run could start the suite mid-tick.
    """
    for action in [a for a in actions if a != "suite"]:
        argv = _QUICK_ACTIONS.get(action)
        if argv is None:
            tick["repairs"].append(f"no direct CLI for need {action}")
            continue
        rc, out = _run_cli(root, *argv, timeout=SUBPROCESS_TIMEOUT)
        tick["repairs"].append(f"{action} rc={rc}" + ("" if rc == 0 else f" :: {_snippet(out)}"))
    st = _steward_state(root)
    tick["steward"].update({
        "fresh": st.get("fresh"), "ok": st.get("ok"), "converged": st.get("converged"),
        "needs": [n.get("action") for n in (st.get("needs") or [])],
    })
    return [n.get("action") for n in (st.get("needs") or [])]


def _log(entry: dict, log_path: Path) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    except OSError:
        pass


def _last_log(log_path: Path) -> dict:
    if not log_path.exists():
        return {}
    try:
        lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        return json.loads(lines[-1]) if lines else {}
    except (OSError, ValueError):
        return {}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(REPO_DEFAULT))
    ap.add_argument("--log", default=str(LOG_DEFAULT))
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    ap.add_argument("--max-pending", type=int, default=MAX_PENDING_PER_TICK)
    ap.add_argument("--max-steps", type=int, default=STEWARD_MAX_STEPS)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    # when executed as a script the repo root is not on sys.path; the steward/witness
    # imports below need it (the cron wrapper runs the copy by path).
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    log_path = Path(args.log)
    started = _now()
    tick: dict = {"ts": started, "busy": False, "repairs": [], "pending": {}, 
                  "steward": {}, "anchor": {}, "trace_gap": {}, "output": ""}

    if _busy():
        tick["busy"] = True
        tick["output"] = ""
        _log(tick, log_path)
        if args.verbose:
            print("busy: another steward/suite is running; tick skipped")
        return 0

    pending_before = _ledger_pending(root)
    tick["pending"]["before"] = pending_before

    if pending_before > 0 and not args.dry_run:
        rc, out = _run_cli(root, "run", "--max", str(args.max_pending), timeout=SUBPROCESS_TIMEOUT)
        tick["repairs"].append(f"run --max {args.max_pending} rc={rc}" + ("" if rc == 0 else f" :: {_snippet(out)}"))
        rc2, out2 = _run_cli(root, "consume", "--action", "run", timeout=SUBPROCESS_TIMEOUT)
        tick["repairs"].append(f"consume rc={rc2}" + ("" if rc2 == 0 else f" :: {_snippet(out2)}"))
    pending_after = _ledger_pending(root)
    tick["pending"]["after"] = pending_after

    steward_before = _steward_state(root)
    needs = [n.get("action") for n in (steward_before.get("needs") or [])]
    # the suite action sits 5th in ACTIONS; cap at 4 steps when it is a need so a
    # tick can never start it
    steward_steps = 4 if "suite" in needs else args.max_steps
    tick["steward"] = {
        "fresh": steward_before.get("fresh"), "ok": steward_before.get("ok"),
        "converged": steward_before.get("converged"), "needs": needs,
    }

    suite = _suite_state(root)
    stale = bool(suite.get("exists")) and not suite.get("fresh")
    quiet_s = suite.get("quiet_s")
    stale_since = None
    last = _last_log(log_path)
    if stale:
        prev = last.get("suite_stale_since")
        stale_since = prev if prev else time.time()
    nag_suite = stale and stale_since and (time.time() - stale_since) >= STALE_NAG_S

    if "suite" in needs and stale and nag_suite:
        tick["output"] = (
            f"cycle {started}: suite stale and quiet for {quiet_s}s "
            f"(last run {suite.get('ts')}, newest source "
            f"{datetime.fromtimestamp(suite['newest_source_mtime'], timezone.utc).strftime('%H:%M:%S')}Z) "
            f"— re-run `suite --action run` when a quiet window exists"
        )
        tick["suite_stale_since"] = stale_since
        _log(tick, log_path)
        print(tick["output"])
        return 0
    if "suite" in needs and stale and not nag_suite:
        tick["output"] = ""  # the suite is only briefly stale; the nag thresholds below decide when it matters

    if not args.dry_run:
        rc, out = _run_cli(root, "steward", "--action", "run", "--max-steps", str(steward_steps), timeout=SUBPROCESS_TIMEOUT)
        try:
            data = json.loads(out[out.index("{"):])
            tick["repairs"].append(f"steward rc={rc} converged={data.get('converged')}" + ("" if rc == 0 else f" :: {_snippet(out)}"))
        except ValueError:
            tick["repairs"].append(f"steward rc={rc} (no json)" + ("" if rc == 0 else f" :: {_snippet(out)}"))

    # a second bounded pass covers needs that appeared while the first was running;
    # the steward is capped at 4 steps when the suite is a need (it sits 5th in
    # ACTIONS), and any non-suite need left over is run directly instead
    steward_after = _steward_state(root)
    needs_after = [n.get("action") for n in (steward_after.get("needs") or [])]
    tick["steward"].update({
        "fresh": steward_after.get("fresh"), "ok": steward_after.get("ok"),
        "converged": steward_after.get("converged"), "needs": needs_after,
    })
    if needs_after and not args.dry_run:
        if "suite" in needs_after:
            needs_after = _run_quick_actions(root, needs_after, tick)
        else:
            rc, out = _run_cli(root, "steward", "--action", "run", "--max-steps", str(steward_steps), timeout=SUBPROCESS_TIMEOUT)
            tick["repairs"].append(f"steward2 rc={rc}" + ("" if rc == 0 else f" :: {_snippet(out)}"))
            steward_after = _steward_state(root)
            needs_after = [n.get("action") for n in (steward_after.get("needs") or [])]
            tick["steward"].update({
                "fresh": steward_after.get("fresh"), "ok": steward_after.get("ok"),
                "converged": steward_after.get("converged"), "needs": needs_after,
            })
            if any(n != "suite" for n in needs_after):
                needs_after = _run_quick_actions(root, needs_after, tick)

    # anchor LAST: the anchor pins ledger/scope/NOW state, so it follows every write
    anchor_before = _anchor_state(root)
    tick["anchor"] = anchor_before
    if anchor_before.get("anchored") != "CURRENT" and not args.dry_run:
        rc, out = _run_cli(root, "witness", "--action", "anchor",
                          "--key", WITNESS_KEY,
                          "--note", f"cycle check repair {started}", timeout=120)
        tick["repairs"].append(f"anchor rc={rc}" + ("" if rc == 0 else f" :: {_snippet(out)}"))
        tick["anchor"] = _anchor_state(root)

    tg = _trace_gap(root)
    tick["trace_gap"] = tg
    nonpass = tg.get("nonpass") or {}
    # a suite that is merely stale-but-not-yet-nag-eligible is transient (someone
    # is editing); only report/red on it once the nag threshold has passed
    suite_only_stale = bool(stale) and "suite_green" in nonpass and not nag_suite
    other_red = {k: v for k, v in nonpass.items() if k != "suite_green"}
    red = bool(tg.get("parse_error")) or tg.get("rc") != 0 or bool(other_red) or tg.get("criteria", 0) < 28

    if red and not args.dry_run and not suite_only_stale:
        # one bounded pass before reporting a red criterion that isn't the suite
        _run_quick_actions(root, [n.get("action") for n in (_steward_state(root).get("needs") or [])], tick)
        _run_cli(root, "trace-gap", "--action", "run", timeout=300)
        tg2 = _trace_gap(root)
        tick["repairs"].append("trace-gap re-run")
        tg_ok = (not tg2.get("parse_error") and tg2.get("rc") == 0 and not tg2.get("nonpass")
                 and tg2.get("criteria", 0) >= 28)
        if not tg_ok:
            tg = tg2
            tick["trace_gap"] = tg
        else:
            tick["repairs"].append("repaired to all-PASS")

    tick["suite"] = {"stale": stale, "quiet_s": quiet_s, "nag": nag_suite}
    if stale and nag_suite:
        tick["output"] = (
            f"cycle {started}: suite still stale after the cycle "
            f"(last run {suite.get('ts')}, newest source "
            f"{datetime.fromtimestamp(suite['newest_source_mtime'], timezone.utc).strftime('%H:%M:%S')}Z) "
            f"— re-run `suite --action run` when a quiet window exists"
        )
    elif red:
        detail = ", ".join(f"{k}={v}" for k, v in sorted(other_red.items())) or "unparseable trace-gap output"
        tick["output"] = f"cycle {started}: RED after repairs — {detail} (open_gaps={tg.get('open_gaps')})"
    elif tick["repairs"] and not suite_only_stale:
        tick["output"] = (
            f"cycle {started}: repaired ({'; '.join(tick['repairs'])}); "
            f"trace-gap {tg.get('pass')}/{tg.get('criteria')} PASS"
        )

    tick["pending"]["after_final"] = _ledger_pending(root)
    _log(tick, log_path)
    if args.verbose:
        print(json.dumps(tick, indent=1, sort_keys=True, default=str))
    elif tick["output"]:
        print(tick["output"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())