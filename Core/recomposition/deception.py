"""Estate deception digest (R294) — the Pi 5 Trapman pilot's events, digested by Fabrica Ultima.

Trapman (Apache-2.0, colombo-77/Trapman, pinned commit) is the decoy engine; its raw event log
is the *source*.  This module never runs Trapman and never touches the Pi: it reads the pulled
snapshot ``engine_state/estate_deception_events.jsonl`` plus the pin
``engine_state/estate_deception_config.json`` and writes ``engine_state/estate_deception.json``.

What is ours here, and not Trapman's:

* the **clue graph** — ``reveals``/``leaks`` arrays in the events are read as a typed graph
  (hosts = objects, clue edges = morphisms), its closure from the first host and the visitor's
  depth are computed by breadth-first search (a tiny category-theoretic reading of the decoy
  world: composition of clues = depth);
* nine falsifiable **invariants** over the event stream (schema, loopback only, host labels,
  monotonic time, bounded responses, session fields, known methods, clue-graph closure,
  parameter names only — never query values);
* a deterministic **waste accounting** block (requests, bytes, tokens at a declared ratio, the
  documented $1–$5 per 1M-token cost band) that the estate ledger can compare across visits;
* a canonical **digest** over all of it, so drift in the events or the pin is detectable by
  trace-gap G16 and the godmode criterion ``estate_deception_digested``.

Record only: nothing is deleted, sent, or executed.  Raw events are attacker-influenced text;
this module only reads their typed fields and never puts them into a prompt or the lexicon.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import statistics
import time
from collections import Counter, deque
from pathlib import Path

ENGINE = "ESTATE_DECEPTION_DIGEST_R001"
SCHEMA = "fu_estate_deception_v1"
OUT_NAME = "estate_deception.json"
EVENTS_NAME = "estate_deception_events.jsonl"
CONFIG_NAME = "estate_deception_config.json"

REPO = Path(__file__).resolve().parents[2]

# Trapman compact-mode event keys (the full-mode log adds nothing beyond these).
ALLOWED_KEYS = frozenset({
    "auth", "bytes", "fp", "host", "id", "ip", "issuer", "leaks", "method", "params", "path",
    "reveals", "rid", "sid", "status", "theme", "ts", "ua",
})
LOOPBACK = "127.0.0.1"
METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "HEAD", "OPTIONS", "DELETE"})
HOST_LABEL_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+){0,2}$")
PARAM_NAME_RE = re.compile(r"^[A-Za-z0-9_\-\[\].]+$")
MAX_RESPONSE_BYTES = 65536

# Waste accounting. Tokens read is a parameterised estimate (0.25 tokens per response byte),
# and the cost band is Trapman's own documented rough range ($1–$5 per 1M tokens).
TOKENS_PER_BYTE = 0.25
USD_PER_MTOKEN_LOW = 1.0
USD_PER_MTOKEN_HIGH = 5.0


def _state(base=None) -> Path:
    return (Path(base) if base else REPO) / "engine_state"


def events_path(base=None) -> Path:
    return _state(base) / EVENTS_NAME


def config_path(base=None) -> Path:
    return _state(base) / CONFIG_NAME


def _sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read_json(path, attempts: int = 4, delay: float = 0.05):
    """Read a JSON file, retrying briefly on a transient error (as in estate_disposition)."""
    last = None
    for i in range(attempts):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            last = exc
            time.sleep(delay * (i + 1))
    raise last


def _read_events(path) -> list:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    out = []
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            raise ValueError(f"{Path(path).name}: line {i} is not JSON: {exc}") from exc
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _iso(epoch: float) -> str:
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _graph(events):
    """Typed clue graph: host -> targets from the `reveals` and `leaks` arrays."""
    edges = {}
    reveal_n = leak_n = 0
    for e in events:
        h = e.get("host")
        if not isinstance(h, str) or not h:
            continue
        for key in ("reveals", "leaks"):
            v = e.get(key)
            if not isinstance(v, list):
                continue
            for t in v:
                if isinstance(t, str) and t:
                    edges.setdefault(h, set()).add(t)
                    if key == "reveals":
                        reveal_n += 1
                    else:
                        leak_n += 1
    return edges, reveal_n, leak_n


def _levels(edges, root):
    if not isinstance(root, str) or not root:
        return {}
    dist = {root: 0}
    q = deque([root])
    while q:
        u = q.popleft()
        for v in sorted(edges.get(u, ())):
            if v not in dist:
                dist[v] = dist[u] + 1
                q.append(v)
    return dist


def _invariants(events, cfg, edges, dist):
    n = len(events)
    inv = []

    def add(iid, ok, detail):
        inv.append({"id": iid, "ok": bool(ok), "detail": detail})

    bad_keys = sorted({k for e in events for k in e} - ALLOWED_KEYS)
    add("I1_schema", not bad_keys, f"{n} events; unknown keys: {bad_keys}" if bad_keys else f"{n} events, allowed keys only")

    ips = Counter(e.get("ip") for e in events)
    add("I2_loopback", set(ips) == {LOOPBACK}, f"source addresses: {dict(ips)}")

    labels = set()
    for e in events:
        h = e.get("host")
        if isinstance(h, str):
            labels.add(h)
        for key in ("reveals", "leaks"):
            for t in e.get(key) or []:
                if isinstance(t, str):
                    labels.add(t)
    bad_hosts = sorted(x for x in labels if not HOST_LABEL_RE.match(x))
    add("I3_host_labels", not bad_hosts, f"{len(labels)} labels; offending: {bad_hosts[:5]}" if bad_hosts else f"{len(labels)} host labels match the compact grammar")

    ts = [e.get("ts") for e in events]
    ts_ok = all(isinstance(t, int) and not isinstance(t, bool) for t in ts)
    mono = ts_ok and all(ts[i] <= ts[i + 1] for i in range(len(ts) - 1))
    add("I4_time_monotonic", mono, "ts is missing or not integer" if not ts_ok else ("non-decreasing" if mono else "out-of-order ts"))

    byts = [e.get("bytes") for e in events]
    byts_ok = all(isinstance(b, int) and not isinstance(b, bool) and 0 <= b <= MAX_RESPONSE_BYTES for b in byts)
    mx = max((b for b in byts if isinstance(b, int)), default=0)
    add("I5_response_bounded", byts_ok, f"max response {mx} B (cap {MAX_RESPONSE_BYTES})")

    fields_ok = all(isinstance(e.get("sid"), str) and e.get("sid") and isinstance(e.get("rid"), str) and e.get("rid") for e in events)
    add("I6_session_fields", fields_ok, f"{len({e.get('sid') for e in events})} session(s)")

    bad_m = sorted({str(e.get("method")) for e in events} - METHODS)
    add("I7_methods_known", not bad_m, f"unknown methods: {bad_m}" if bad_m else "methods within the HTTP set")

    root = events[0].get("host") if events else None
    observed = {e.get("host") for e in events if isinstance(e.get("host"), str)}
    outside = sorted(observed - set(dist))
    add("I8_clue_closure", not outside, f"{len(observed)} observed hosts; outside root closure: {outside[:5]}" if outside else f"{len(observed)}/{len(observed)} observed hosts lie in the clue-graph closure of {root!r}")

    bad_params = []
    for e in events:
        for p in e.get("params") or []:
            if isinstance(p, str) and not (PARAM_NAME_RE.match(p) and "=" not in p and "/" not in p):
                bad_params.append(p)
        for key in ("reveals", "leaks"):
            for t in e.get(key) or []:
                if isinstance(t, str) and ("/" in t or "=" in t or "://" in t):
                    bad_params.append(t)
    add("I9_names_only", not bad_params, f"value-like tokens: {bad_params[:5]}" if bad_params else "params are bare names; clue targets are host labels")

    return inv


def summarize(events, cfg, events_sha: str, config_sha: str, events_bytes: int = 0) -> dict:
    """Deterministic digest body over an event list and the config pin (no clock inside)."""
    n = len(events)
    cfg = cfg if isinstance(cfg, dict) else {}
    env = cfg.get("env") if isinstance(cfg.get("env"), dict) else {}
    pin_sha = (cfg.get("events") or {}).get("sha256") if isinstance(cfg.get("events"), dict) else None
    pin_match = bool(pin_sha) and pin_sha == events_sha

    edges, reveal_n, leak_n = _graph(events)
    root = events[0].get("host") if events else None
    dist = _levels(edges, root)
    observed = {e.get("host") for e in events if isinstance(e.get("host"), str)}

    ts = [e["ts"] for e in events if isinstance(e.get("ts"), int)]
    span_s = round((max(ts) - min(ts)) / 1000.0, 3) if len(ts) >= 2 else 0.0
    gaps = [ts[i + 1] - ts[i] for i in range(len(ts) - 1)] if len(ts) >= 2 else []
    keys = ["sid", "ip", "ua", "host", "theme", "status", "method", "auth"]
    engagement = {
        "requests": n,
        "sessions": len({e.get("sid") for e in events}),
        "ips": sorted({e.get("ip") for e in events if isinstance(e.get("ip"), str)}),
        "user_agents": dict(Counter(e.get("ua") for e in events if isinstance(e.get("ua"), str))),
        "span_s": span_s,
        "requests_per_s": round(n / span_s, 3) if span_s > 0 else None,
        "median_gap_ms": round(float(statistics.median(gaps)), 1) if gaps else None,
        "max_gap_ms": max(gaps) if gaps else None,
        "keys_seen": {k: sum(1 for e in events if k in e) for k in keys},
    }
    depth_hist = Counter(dist.values())
    clue_graph = {
        "root": root,
        "edges": sum(len(v) for v in edges.values()),
        "reveal_entries": reveal_n,
        "leak_entries": leak_n,
        "hosts_in_closure": len(dist),
        "max_depth": max(dist.values()) if dist else 0,
        "observed_hosts": len(observed),
        "frontier_hosts": len(set(dist) - observed),
        "observed_outside_closure": len(observed - set(dist)),
        "depth_histogram": {str(k): depth_hist[k] for k in sorted(depth_hist)},
    }
    bytes_total = sum(e.get("bytes", 0) for e in events if isinstance(e.get("bytes"), int))
    bytes_max = max((e.get("bytes", 0) for e in events if isinstance(e.get("bytes"), int)), default=0)
    tokens = round(bytes_total * TOKENS_PER_BYTE)
    waste = {
        "requests": n,
        "response_bytes": bytes_total,
        "bytes_max": bytes_max,
        "est_tokens_read": tokens,
        "est_cost_usd": [round(tokens / 1_000_000 * USD_PER_MTOKEN_LOW, 4),
                         round(tokens / 1_000_000 * USD_PER_MTOKEN_HIGH, 4)],
        "basis": f"tokens/byte={TOKENS_PER_BYTE}; cost band ${USD_PER_MTOKEN_LOW:g}-${USD_PER_MTOKEN_HIGH:g} per 1M tokens (Trapman README range)",
    }
    inv = _invariants(events, cfg, edges, dist)
    body = {
        "source": {
            "events_sha256": events_sha,
            "events_bytes": int(events_bytes or 0),
            "events_lines": n,
            "config_sha256": config_sha,
            "pin_match": pin_match,
            "pulled_utc": cfg.get("pulled_utc"),
            "host": cfg.get("host"),
            "phase": cfg.get("phase"),
            "mode": cfg.get("mode"),
            "trapman_commit": (cfg.get("trapman") or {}).get("commit"),
            "trapman_version": (cfg.get("trapman") or {}).get("version"),
            "trapman_license": (cfg.get("trapman") or {}).get("license"),
            "unit_sha256": cfg.get("unit_sha256"),
            "env_sha256": cfg.get("env_sha256"),
            "compact": str(env.get("TRAP_COMPACT", "")),
        },
        "engagement": engagement,
        "clue_graph": clue_graph,
        "themes": dict(Counter(("unthemed" if x.get("theme") is None else str(x.get("theme"))) for x in events)),
        "status_counts": {str(k): v for k, v in Counter(e.get("status") for e in events).items()},
        "methods": {str(k): v for k, v in Counter(e.get("method") for e in events).items()},
        "auth_true": sum(1 for e in events if e.get("auth") is True),
        "response": {"bytes_total": bytes_total, "bytes_max": bytes_max},
        "waste": waste,
        "invariants": inv,
        "invariants_total": len(inv),
        "invariants_passed": sum(1 for x in inv if x["ok"]),
        "invariants_ok": all(x["ok"] for x in inv),
    }
    return body


def body_digest(doc: dict) -> str:
    """Canonical digest over the deterministic body of a digest document."""
    keys = ("source", "engagement", "clue_graph", "themes", "status_counts", "methods", "auth_true",
            "response", "waste", "invariants", "invariants_total", "invariants_passed", "invariants_ok")
    return hashlib.sha256(_canon({k: doc.get(k) for k in keys})).hexdigest()


def run(base=None) -> dict:
    """Recompute the digest from the pulled events + pin and write estate_deception.json."""
    es = _state(base)
    ep, cp = es / EVENTS_NAME, es / CONFIG_NAME
    if not ep.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "events",
                "error": f"no {EVENTS_NAME} in engine_state"}
    if not cp.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "config",
                "error": f"no {CONFIG_NAME} in engine_state"}
    raw = ep.read_bytes()
    events_sha = hashlib.sha256(raw).hexdigest()
    try:
        cfg = _read_json(cp)
    except (OSError, ValueError) as exc:
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "config", "error": str(exc)[:200]}
    if not isinstance(cfg, dict):
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "config", "error": "config is not an object"}
    try:
        events = _read_events(ep)
    except (OSError, ValueError) as exc:
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "events", "error": str(exc)[:200]}
    config_sha = _sha_file(cp)
    body = summarize(events, cfg, events_sha, config_sha, events_bytes=len(raw))
    doc = {"engine": ENGINE, "schema": SCHEMA}
    doc.update(body)
    doc["digest"] = body_digest(doc)
    doc["generated_epoch"] = time.time()
    doc["generated_utc"] = _iso(doc["generated_epoch"])
    doc["ok"] = bool(doc["invariants_ok"] and doc["source"]["pin_match"] and doc["engagement"]["requests"] > 0)
    if not doc["ok"]:
        doc["stage"] = "pin" if not doc["source"]["pin_match"] else ("invariants" if not doc["invariants_ok"] else "empty")
    tmp = es / (OUT_NAME + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(es / OUT_NAME)
    return doc


def status(base=None) -> dict:
    """Read-only state of the deception digest against the live events snapshot and pin."""
    es = _state(base)
    path = es / OUT_NAME
    ep, cp = es / EVENTS_NAME, es / CONFIG_NAME
    if not path.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False,
                "note": "no deception digest yet; run `python -B -m Core.recomposition deception --action run`"}
    try:
        doc = _read_json(path)
    except (OSError, ValueError) as exc:
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False, "error": str(exc)[:160]}
    if not isinstance(doc, dict):
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False, "error": "digest is not an object"}
    src = doc.get("source") if isinstance(doc.get("source"), dict) else {}
    events_sha = _sha_file(ep) if ep.is_file() else None
    config_sha = _sha_file(cp) if cp.is_file() else None
    recomputed = body_digest(doc) == doc.get("digest")
    events_current = bool(events_sha) and events_sha == src.get("events_sha256")
    config_current = bool(config_sha) and config_sha == src.get("config_sha256")
    current = recomputed and events_current and config_current
    cg = doc.get("clue_graph") if isinstance(doc.get("clue_graph"), dict) else {}
    eng = doc.get("engagement") if isinstance(doc.get("engagement"), dict) else {}
    w = doc.get("waste") if isinstance(doc.get("waste"), dict) else {}
    inv_ok = bool(doc.get("invariants_ok"))
    return {
        "engine": ENGINE, "schema": SCHEMA, "present": True,
        "ok": bool(current and inv_ok and (eng.get("requests") or 0) > 0),
        "current": current, "digest_recomputed": recomputed,
        "events_current": events_current, "config_current": config_current,
        "invariants_ok": inv_ok,
        "invariants_passed": doc.get("invariants_passed"), "invariants_total": doc.get("invariants_total"),
        "failed_invariants": [x.get("id") for x in (doc.get("invariants") or []) if not x.get("ok")],
        "requests": eng.get("requests"), "sessions": eng.get("sessions"),
        "observed_hosts": cg.get("observed_hosts"), "hosts_in_closure": cg.get("hosts_in_closure"),
        "max_depth": cg.get("max_depth"), "frontier_hosts": cg.get("frontier_hosts"),
        "est_tokens_read": w.get("est_tokens_read"), "est_cost_usd": w.get("est_cost_usd"),
        "digest": doc.get("digest"), "generated_utc": doc.get("generated_utc"),
        "source": {k: src.get(k) for k in ("events_sha256", "events_lines", "events_bytes", "config_sha256",
                                           "pulled_utc", "host", "phase", "mode", "trapman_commit")},
        "age_s": round(max(0.0, time.time() - float(doc.get("generated_epoch") or 0.0)), 1),
    }
