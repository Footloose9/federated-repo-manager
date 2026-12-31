"""Tessera — the Fabrica Ultima clue-category layer over the deception estate (R295, private).

Tessera takes the deception digest (R294) one step further: it re-reads the Trapman pilot's
``reveals``/``leaks`` arrays as a *typed clue category* — hosts are objects, clue edges are
morphisms labelled from the closed predicate vocabulary ``(reveals, leaks)``, each edge carries
provenance (rid, path, ts) — and checks six falsifiable obligations over the graph and the
order of events:

  T1 reveal-before-visit   an observed host (not the root) was revealed at or before its
                           first observation (no teleporting into the maze)
  T2 leak-is-also-revealed every leak target appears among the reveal targets
  T3 single-facet-per-host a host wears at most one hunt theme (facet) across the visit
  T4 target-grammar        every host and clue target matches the compact host-label grammar
  T5 root-first            the root is the first observed host and is never a clue target
                           (there is no door into the maze from behind)
  T6 revealed-by-observed  every observed host (not the root) was revealed by a host that had
                           already been observed before it (causal descent from the root)

It also records a per-facet profile (theme -> requests, bytes, hosts, depth range) and keeps
the append-only, reversible **adaptation ledger** (``engine_state/tessera_adaptation.jsonl``):
learning is proposed as a rule with scope + provenance, applied explicitly, and can be
reverted; no rule is ever rewritten in place (the Trapman lesson: no silent global rewrite).

Record only.  Nothing is sent, executed, or published; raw attacker-influenced text is read
only for its typed fields and never placed in a prompt or the lexicon.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

from . import deception as dcm

ENGINE = "TESSERA_CLUE_CATEGORY_R001"
SCHEMA = "fu_tessera_v1"
OUT_NAME = "tessera.json"
ADAPT_NAME = "tessera_adaptation.jsonl"
PREDICATES = ("reveals", "leaks")
REPO = Path(__file__).resolve().parents[2]

OBLIGATIONS = ("T1_reveal_before_visit", "T2_leak_is_also_revealed", "T3_single_facet_per_host",
               "T4_target_grammar", "T5_root_first", "T6_revealed_by_observed")

_TS = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _state(base=None) -> Path:
    return (Path(base) if base else REPO) / "engine_state"


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _graph(events):
    """Clue edges with provenance: list of (src, predicate, dst, rid, path, ts)."""
    edges = []
    for e in events:
        h = e.get("host")
        if not isinstance(h, str) or not h:
            continue
        for key in PREDICATES:
            v = e.get(key)
            if not isinstance(v, list):
                continue
            for t in v:
                if isinstance(t, str) and t:
                    edges.append((h, key, t, e.get("rid"), e.get("path"), e.get("ts")))
    return edges


def _closure(edges, root):
    adj = defaultdict(set)
    for s, _p, t, *_r in edges:
        adj[s].add(t)
    if not isinstance(root, str) or not root:
        return {}
    dist = {root: 0}
    q = deque([root])
    while q:
        u = q.popleft()
        for v in sorted(adj.get(u, ())):
            if v not in dist:
                dist[v] = dist[u] + 1
                q.append(v)
    return dist


def obligations(events, edges):
    """Return (list of obligation dicts, first_observed_index map, root)."""
    first_idx = {}
    for i, e in enumerate(events):
        h = e.get("host")
        if isinstance(h, str) and h not in first_idx:
            first_idx[h] = i
    root = events[0].get("host") if events else None
    observed = set(first_idx)
    first_reveal = {}
    first_leak = {}
    reveal_targets, leak_targets = set(), set()
    rev_by = defaultdict(set)
    for i, e in enumerate(events):
        h = e.get("host")
        for t in e.get("reveals") or []:
            if isinstance(t, str):
                reveal_targets.add(t)
                first_reveal.setdefault(t, i)
                rev_by[t].add(h)
        for t in e.get("leaks") or []:
            if isinstance(t, str):
                leak_targets.add(t)
                first_leak.setdefault(t, i)
                rev_by[t].add(h)

    out = []

    def add(oid, ok, detail):
        out.append({"id": oid, "ok": bool(ok), "detail": detail})

    # T1: reveal at or before first observation (root exempt)
    bad1 = []
    for h in sorted(observed):
        if h == root:
            continue
        fr = first_reveal.get(h)
        if fr is None or fr > first_idx[h]:
            bad1.append({"host": h, "first_reveal_index": fr, "first_observed_index": first_idx[h]})
    add("T1_reveal_before_visit", not bad1,
        f"{len(bad1)} observed host(s) seen before any reveal, e.g. {bad1[:3]}" if bad1
        else f"{len(observed)} observed hosts, every non-root host revealed at or before first visit")

    # T2: leak targets are among reveal targets
    not_revealed = sorted(leak_targets - reveal_targets)
    add("T2_leak_is_also_revealed", not not_revealed,
        f"leak targets never revealed: {not_revealed[:5]}" if not_revealed
        else f"{len(leak_targets)} leak targets, all present in the reveal vocabulary")

    # T3: one facet (theme) per host
    themes = defaultdict(set)
    for e in events:
        h, th = e.get("host"), e.get("theme")
        if isinstance(h, str) and th:
            themes[h].add(str(th))
    multi = {h: sorted(v) for h, v in themes.items() if len(v) > 1}
    add("T3_single_facet_per_host", not multi,
        f"hosts with several themes: {list(multi)[:5]}" if multi
        else f"{len(themes)} themed hosts, each wearing one facet")

    # T4: host + target labels obey the grammar
    labels = set(observed) | reveal_targets | leak_targets
    bad4 = sorted(x for x in labels if not dcm.HOST_LABEL_RE.match(x))
    add("T4_target_grammar", not bad4,
        f"offending labels: {bad4[:5]}" if bad4
        else f"{len(labels)} host labels match the grammar")

    # T5: root is the first observed host and never a clue target
    root_target = root in (reveal_targets | leak_targets)
    first_is_root = bool(events) and observed and (min(first_idx, key=lambda h: first_idx[h]) == root)
    add("T5_root_first", first_is_root and not root_target,
        f"root={root!r} first={first_is_root} revealed_as_target={root_target}")

    # T6: every observed non-root host revealed by an already-observed host at an earlier index
    bad6 = []
    for h in sorted(observed):
        if h == root:
            continue
        ok = any(j < first_idx[h] and e.get("host") in observed
                 and (h in (e.get("reveals") or []) or h in (e.get("leaks") or []))
                 for j, e in enumerate(events))
        if not ok:
            bad6.append(h)
    add("T6_revealed_by_observed", not bad6,
        f"observed hosts without a prior observed revealer: {bad6[:5]}" if bad6
        else f"{len(observed) - 1} non-root observed hosts each revealed by a prior observed host")

    return out, first_idx, root


def facets(events, edges, first_idx):
    """Per-facet (theme) profile over the visit, including the unthemed facet."""
    themes = {}
    for e in events:
        h = e.get("host")
        if isinstance(h, str) and e.get("theme"):
            themes.setdefault(h, str(e.get("theme")))
    root = events[0].get("host") if events else None
    dist = _closure(edges, root)
    profile = {}
    for e in events:
        key = str(e.get("theme")) if e.get("theme") else "unthemed"
        f = profile.setdefault(key, {"requests": 0, "bytes": 0, "hosts": set(), "depths": set()})
        f["requests"] += 1
        if isinstance(e.get("bytes"), int):
            f["bytes"] += e["bytes"]
        h = e.get("host")
        if isinstance(h, str):
            f["hosts"].add(h)
            if h in dist:
                f["depths"].add(dist[h])
    out = {}
    for key in sorted(profile):
        f = profile[key]
        out[key] = {
            "requests": f["requests"], "bytes": f["bytes"], "hosts": len(f["hosts"]),
            "depth_min": min(f["depths"]) if f["depths"] else None,
            "depth_max": max(f["depths"]) if f["depths"] else None,
        }
    return out


def summarize(events, deception_digest: str, events_sha: str) -> dict:
    """Deterministic body of the tessera record (no clock inside)."""
    edges = _graph(events)
    obl, first_idx, root = obligations(events, edges)
    dist = _closure(edges, root)
    objects = set(first_idx)
    targets = {t for _s, _p, t, *_r in edges}
    kinds = Counter(h.split("-")[0] for h in (objects | targets))
    self_loops = sum(1 for s, _p, t, *_r in edges if s == t)
    returns = Counter()
    for e in events:
        h = e.get("host")
        if isinstance(h, str):
            returns[h] += 1
    by_pred = Counter(p for _s, p, _t, *_r in edges)
    body = {
        "source": {"deception_digest": deception_digest, "events_sha256": events_sha,
                   "events": len(events)},
        "clue_category": {
            "objects_observed": len(objects),
            "objects_in_closure": len(dist),
            "morphisms": len(edges),
            "predicate_vocabulary": list(PREDICATES),
            "morphisms_by_predicate": {p: by_pred.get(p, 0) for p in PREDICATES},
            "self_loops": self_loops,
            "root": root,
            "returning_hosts": sum(1 for v in returns.values() if v > 1),
            "host_kinds": dict(sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))),
        },
        "facets": facets(events, edges, first_idx),
        "obligations": obl,
        "obligations_total": len(obl),
        "obligations_passed": sum(1 for x in obl if x["ok"]),
        "obligations_ok": all(x["ok"] for x in obl),
    }
    return body


def body_digest(doc: dict) -> str:
    keys = ("source", "clue_category", "facets", "obligations", "obligations_total",
            "obligations_passed", "obligations_ok")
    return hashlib.sha256(_canon({k: doc.get(k) for k in keys})).hexdigest()


def run(base=None) -> dict:
    es = _state(base)
    ep = es / dcm.EVENTS_NAME
    dp = es / dcm.OUT_NAME
    if not dp.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "deception",
                "error": f"no {dcm.OUT_NAME} yet; run `python -B -m Core.recomposition deception --action run`"}
    if not ep.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "events",
                "error": f"no {dcm.EVENTS_NAME} in engine_state"}
    try:
        dec = dcm._read_json(dp)
        events = dcm._read_events(ep)
    except (OSError, ValueError) as exc:
        return {"engine": ENGINE, "schema": SCHEMA, "ok": False, "stage": "read", "error": str(exc)[:200]}
    events_sha = hashlib.sha256(ep.read_bytes()).hexdigest()
    dec_digest = str(dec.get("digest") or "")
    dec_ok = bool(dec.get("ok")) and (dec.get("source") or {}).get("events_sha256") == events_sha
    body = summarize(events, dec_digest, events_sha)
    doc = {"engine": ENGINE, "schema": SCHEMA}
    doc.update(body)
    doc["digest"] = body_digest(doc)
    doc["generated_epoch"] = time.time()
    doc["generated_utc"] = _TS()
    doc["ok"] = bool(doc["obligations_ok"] and dec_ok and len(events) > 0)
    if not doc["ok"]:
        doc["stage"] = "obligations" if not doc["obligations_ok"] else "deception_source"
    tmp = es / (OUT_NAME + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(es / OUT_NAME)
    return doc


def status(base=None) -> dict:
    es = _state(base)
    path = es / OUT_NAME
    ep, dp = es / dcm.EVENTS_NAME, es / dcm.OUT_NAME
    if not path.is_file():
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False,
                "note": "no tessera record yet; run `python -B -m Core.recomposition tessera --action run`"}
    try:
        doc = dcm._read_json(path)
    except (OSError, ValueError) as exc:
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False, "error": str(exc)[:160]}
    if not isinstance(doc, dict):
        return {"engine": ENGINE, "schema": SCHEMA, "present": False, "ok": False, "error": "not an object"}
    src = doc.get("source") if isinstance(doc.get("source"), dict) else {}
    recomputed = body_digest(doc) == doc.get("digest")
    events_sha = hashlib.sha256(ep.read_bytes()).hexdigest() if ep.is_file() else None
    events_current = bool(events_sha) and events_sha == src.get("events_sha256")
    dec_digest = None
    if dp.is_file():
        try:
            dec_digest = str((dcm._read_json(dp) or {}).get("digest") or "")
        except (OSError, ValueError):
            dec_digest = None
    deception_current = bool(dec_digest) and dec_digest == src.get("deception_digest")
    current = recomputed and events_current and deception_current
    cat = doc.get("clue_category") if isinstance(doc.get("clue_category"), dict) else {}
    ob = doc.get("obligations") if isinstance(doc.get("obligations"), list) else []
    obl_ok = bool(doc.get("obligations_ok"))
    adapt = adaptation(base)
    return {
        "engine": ENGINE, "schema": SCHEMA, "present": True,
        "ok": bool(current and obl_ok),
        "current": current, "digest_recomputed": recomputed, "events_current": events_current,
        "deception_current": deception_current, "obligations_ok": obl_ok,
        "obligations_passed": doc.get("obligations_passed"), "obligations_total": doc.get("obligations_total"),
        "failed_obligations": [x.get("id") for x in ob if not x.get("ok")],
        "objects_observed": cat.get("objects_observed"), "objects_in_closure": cat.get("objects_in_closure"),
        "morphisms": cat.get("morphisms"), "self_loops": cat.get("self_loops"),
        "facets": sorted((doc.get("facets") or {}).keys()),
        "adaptation": {k: adapt.get(k) for k in ("present", "rules", "proposed", "applied", "reverted")},
        "digest": doc.get("digest"), "generated_utc": doc.get("generated_utc"),
        "deception_digest": src.get("deception_digest"),
        "age_s": round(max(0.0, time.time() - float(doc.get("generated_epoch") or 0.0)), 1),
    }


# ---------------------------------------------------------------------------------------------
# Append-only reversible adaptation ledger (recursive learning without global rewrites)
# ---------------------------------------------------------------------------------------------

def _ledger_path(base=None) -> Path:
    return _state(base) / ADAPT_NAME


def _rows(base=None) -> list:
    p = _ledger_path(base)
    if not p.is_file():
        return []
    rows = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except ValueError as exc:
            raise ValueError(f"{ADAPT_NAME} line {i} is not JSON: {exc}") from exc
    return rows


def rules(base=None) -> dict:
    """Reduce the append-only ledger to the current state of every rule."""
    out = {}
    for r in _rows(base):
        kind, rid = r.get("kind"), r.get("id")
        if not rid:
            continue
        if kind == "propose":
            out[rid] = {"id": rid, "rule": r.get("rule"), "scope": r.get("scope"),
                        "rationale": r.get("rationale"), "provenance": r.get("provenance"),
                        "state": "proposed", "proposed_utc": r.get("ts_utc"),
                        "applied_utc": None, "reverted_utc": None, "revert_reason": None}
        elif kind == "apply" and rid in out:
            if out[rid]["state"] != "proposed":
                continue
            out[rid]["state"] = "applied"
            out[rid]["applied_utc"] = r.get("ts_utc")
        elif kind == "revert" and rid in out:
            out[rid]["state"] = "reverted"
            out[rid]["reverted_utc"] = r.get("ts_utc")
            out[rid]["revert_reason"] = r.get("reason")
    return out


def _append(base, row) -> dict:
    p = _ledger_path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    row = dict(row)
    row.setdefault("ts_utc", _TS())
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return row


def propose(base=None, rule=None, scope="global", rationale="", provenance=None) -> dict:
    """Append a proposed adaptation rule (never applies it)."""
    if not isinstance(rule, dict) or not rule:
        raise ValueError("rule must be a non-empty object")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ValueError("rationale is required")
    rows = _rows(base)
    base_id = hashlib.sha256(_canon({"rule": rule, "scope": scope, "n": len(rows)})).hexdigest()[:8]
    rid = "trule-" + base_id
    if any(r.get("id") == rid for r in rows):
        rid = rid + "-" + str(sum(1 for r in rows if r.get("id") == rid) + 1)
    return _append(base, {"kind": "propose", "id": rid, "rule": rule, "scope": scope,
                          "rationale": rationale, "provenance": provenance or {}})


def apply(base=None, rule_id=None) -> dict:
    cur = rules(base).get(rule_id)
    if not cur:
        raise KeyError(f"unknown rule {rule_id!r}")
    if cur["state"] != "proposed":
        raise ValueError(f"rule {rule_id!r} is {cur['state']}, only a proposed rule can be applied")
    return _append(base, {"kind": "apply", "id": rule_id})


def revert(base=None, rule_id=None, reason="") -> dict:
    cur = rules(base).get(rule_id)
    if not cur:
        raise KeyError(f"unknown rule {rule_id!r}")
    if cur["state"] == "reverted":
        raise ValueError(f"rule {rule_id!r} is already reverted")
    return _append(base, {"kind": "revert", "id": rule_id, "reason": reason})


def adaptation(base=None) -> dict:
    """Current state of the reversible adaptation ledger."""
    try:
        rows = _rows(base)
        cur = rules(base)
    except (OSError, ValueError) as exc:
        return {"present": False, "rows": 0, "rules": 0, "proposed": 0, "applied": 0,
                "reverted": 0, "error": str(exc)[:160]}
    return {"present": _ledger_path(base).is_file(), "rows": len(rows), "rules": len(cur),
            "proposed": sum(1 for r in cur.values() if r["state"] == "proposed"),
            "applied": sum(1 for r in cur.values() if r["state"] == "applied"),
            "reverted": sum(1 for r in cur.values() if r["state"] == "reverted")}
