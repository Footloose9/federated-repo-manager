"""Deception pull loop (R298): pull the Pi 5 pilot's events read-only, re-digest, alert on visitors.

The deception estate was fed by hand in R294.  This module is the loop: it runs one read-only
SSH command on ``g2-witness`` (``sudo -u trapman cat /var/lib/trapman/data/events.jsonl``),
compares the sha256 with the local snapshot, and only when the bytes changed does it rewrite
``engine_state/estate_deception_events.jsonl``, update the pin in
``engine_state/estate_deception_config.json`` (sha, bytes, lines, pulled_utc) and re-run the
deception digest (R294) and the Tessera clue category (R295).  It then compares the visit
shape before/after and appends an alert row to ``engine_state/deception_alerts.jsonl`` when
a new session appears (``new_visitor``) or an existing session grew (``visitor_activity``).

Record only; nothing on the Pi is written, no credential is read, no body/query value exists in
the event stream.  The runner is injectable so tests never touch a network.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

from . import deception as dcm
from . import tessera as tsm

ENGINE = "DECEPTION_PULL_R001"
SCHEMA = "fu_deception_pull_v1"
OUT_NAME = "deception_pull.json"
ALERTS_NAME = "deception_alerts.jsonl"
REPO = Path(__file__).resolve().parents[2]

SSH_ARGV = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "owner@g2-witness.local"]
REMOTE_CMD = "sudo -u trapman cat /var/lib/trapman/data/events.jsonl"


def _state(base=None) -> Path:
    return (Path(base) if base else REPO) / "engine_state"


def _utc(now=None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if now is None else now))


def ssh_runner(remote_cmd: str, timeout: int = 60):
    """Read-only pull over SSH; returns (rc, stdout bytes, stderr text)."""
    try:
        r = subprocess.run(SSH_ARGV + [remote_cmd], capture_output=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")[:300]
    except subprocess.TimeoutExpired:
        return 124, b"", "ssh timeout"
    except OSError as exc:
        return 127, b"", f"{type(exc).__name__}: {exc}"[:300]


def _read_json(path: Path, attempts: int = 4, delay: float = 0.05):
    last = None
    for i in range(attempts):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            last = exc
            time.sleep(delay * (i + 1))
    raise last


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    for i in range(10):
        try:
            tmp.replace(path)
            return
        except OSError:
            time.sleep(0.05 * (i + 1))
    tmp.replace(path)


def _visit(dec: dict | None) -> dict:
    d = dec if isinstance(dec, dict) else {}
    eng = d.get("engagement") if isinstance(d.get("engagement"), dict) else {}
    cg = d.get("clue_graph") if isinstance(d.get("clue_graph"), dict) else {}
    w = d.get("waste") if isinstance(d.get("waste"), dict) else {}
    return {"sessions": eng.get("sessions"), "requests": eng.get("requests"),
            "max_depth": cg.get("max_depth"), "observed_hosts": cg.get("observed_hosts"),
            "est_tokens_read": w.get("est_tokens_read"), "digest": d.get("digest")}


def _append_alert(base, row: dict) -> dict:
    p = _state(base) / ALERTS_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return row


def alerts(base=None) -> list:
    p = _state(base) / ALERTS_NAME
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def pull(base=None, runner=None, now=None) -> dict:
    """One read-only pull cycle: fetch, compare, re-digest, alert, record."""
    es = _state(base)
    runner = runner or ssh_runner
    now = time.time() if now is None else now
    res = {"engine": ENGINE, "schema": SCHEMA, "ts_utc": _utc(now)}

    try:
        out = runner(REMOTE_CMD)
    except Exception as exc:  # a custom runner may raise
        out = (127, b"", f"{type(exc).__name__}: {exc}"[:300])
    rc, data, err = (list(out) + [b"", ""])[:3] if isinstance(out, (tuple, list)) else (127, b"", "bad runner")
    if rc != 0:
        res.update({"ok": False, "stage": "ssh", "rc": rc, "error": str(err)[:200]})
        _write_atomic(es / OUT_NAME, json.dumps(res, indent=1, ensure_ascii=False).encode())
        return res
    data = bytes(data or b"")

    # parse before touching anything on disk
    try:
        lines = [json.loads(l) for l in data.decode("utf-8").splitlines() if l.strip()]
    except (UnicodeDecodeError, ValueError) as exc:
        res.update({"ok": False, "stage": "parse", "error": str(exc)[:200]})
        _write_atomic(es / OUT_NAME, json.dumps(res, indent=1, ensure_ascii=False).encode())
        return res

    ep = es / dcm.EVENTS_NAME
    cp = es / dcm.CONFIG_NAME
    old_sha = hashlib.sha256(ep.read_bytes()).hexdigest() if ep.is_file() else None
    new_sha = hashlib.sha256(data).hexdigest()
    before = None
    if (es / dcm.OUT_NAME).is_file():
        try:
            before = _visit(_read_json(es / dcm.OUT_NAME))
        except (OSError, ValueError):
            before = None

    changed = new_sha != old_sha
    if changed:
        _write_atomic(ep, data)
        cfg = {}
        if cp.is_file():
            try:
                cfg = _read_json(cp)
            except (OSError, ValueError):
                cfg = {}
        if not isinstance(cfg, dict):
            cfg = {}
        ev = cfg.get("events") if isinstance(cfg.get("events"), dict) else {}
        ev.update({"file": "engine_state/" + dcm.EVENTS_NAME, "sha256": new_sha,
                   "bytes": len(data), "lines": len(lines)})
        cfg["events"] = ev
        cfg["pulled_utc"] = _utc(now)
        _write_atomic(cp, json.dumps(cfg, indent=1, ensure_ascii=False).encode())

    dec_doc = dcm.run(base)
    tes_doc = tsm.run(base)
    dec_status = dcm.status(base)
    tes_status = tsm.status(base)
    after = _visit(dec_doc if dec_doc.get("ok") else None)

    alert = None
    if changed:
        sb, sa = (before or {}).get("sessions"), after.get("sessions")
        rb, ra = (before or {}).get("requests"), after.get("requests")
        if isinstance(sa, int) and (not isinstance(sb, int) or sa > sb):
            alert = _append_alert(base, {"ts_utc": _utc(now), "engine": ENGINE, "kind": "new_visitor",
                                         "sessions_before": sb, "sessions_after": sa,
                                         "requests_delta": (ra - rb) if isinstance(ra, int) and isinstance(rb, int) else None,
                                         "max_depth": after.get("max_depth"),
                                         "observed_hosts": after.get("observed_hosts"),
                                         "est_tokens_read": after.get("est_tokens_read"),
                                         "digest": after.get("digest"), "authority_effect": "NONE"})
        elif isinstance(sa, int) and isinstance(sb, int) and sa == sb and isinstance(ra, int) and isinstance(rb, int) and ra > rb:
            alert = _append_alert(base, {"ts_utc": _utc(now), "engine": ENGINE, "kind": "visitor_activity",
                                         "sessions_before": sb, "sessions_after": sa,
                                         "requests_delta": ra - rb, "max_depth": after.get("max_depth"),
                                         "observed_hosts": after.get("observed_hosts"),
                                         "est_tokens_read": after.get("est_tokens_read"),
                                         "digest": after.get("digest"), "authority_effect": "NONE"})

    res.update({
        "ok": bool(dec_status.get("ok") and tes_status.get("ok")),
        "changed": changed,
        "sha256_before": old_sha, "sha256_after": new_sha,
        "bytes": len(data), "lines": len(lines),
        "before": before, "after": after,
        "alert": alert,
        "deception": {k: dec_status.get(k) for k in ("ok", "current", "invariants_ok", "requests",
                                                      "observed_hosts", "max_depth", "digest")},
        "tessera": {k: tes_status.get(k) for k in ("ok", "current", "obligations_ok", "obligations_passed",
                                                    "obligations_total", "morphisms", "digest")},
    })
    if not res["ok"]:
        res["stage"] = "digest"
    _write_atomic(es / OUT_NAME, json.dumps(res, indent=1, ensure_ascii=False).encode())
    return res


def status(base=None) -> dict:
    es = _state(base)
    p = es / OUT_NAME
    if not p.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False,
                "note": "no pull record yet; run `python -B -m Core.recomposition deception-pull --action run`"}
    try:
        doc = _read_json(p)
    except (OSError, ValueError) as exc:
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False, "error": str(exc)[:160]}
    if not isinstance(doc, dict):
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False, "error": "not an object"}
    dec_ok = bool((doc.get("deception") or {}).get("ok"))
    tes_ok = bool((doc.get("tessera") or {}).get("ok"))
    live_dec = dcm.status(base)
    live_tes = tsm.status(base)
    snapshot_current = bool(live_dec.get("ok") and live_tes.get("ok"))
    try:
        al = alerts(base)
    except (OSError, ValueError):
        al = []
    return {
        "engine": ENGINE, "schema": SCHEMA, "present": True,
        "ok": bool(doc.get("ok") and dec_ok and tes_ok and snapshot_current),
        "last_pull_utc": doc.get("ts_utc"), "changed": doc.get("changed"),
        "sha256": doc.get("sha256_after"), "bytes": doc.get("bytes"), "lines": doc.get("lines"),
        "sessions": (doc.get("after") or {}).get("sessions"),
        "requests": (doc.get("after") or {}).get("requests"),
        "max_depth": (doc.get("after") or {}).get("max_depth"),
        "alert": doc.get("alert"), "alerts_total": len(al),
        "alerts_new_visitor": sum(1 for a in al if a.get("kind") == "new_visitor"),
        "alerts_activity": sum(1 for a in al if a.get("kind") == "visitor_activity"),
        "snapshot_current": snapshot_current, "stage": doc.get("stage"),
    }
