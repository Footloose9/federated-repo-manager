"""Visitor telemetry summary for the public decoy mazes (R301): what each visitor did.

Reads every engine_state/decoy_maze/data*/events.jsonl and summarises per maze: traffic, client IPs,
user-agent kinds, methods/paths/statuses, clue depth (longest reveal chain from the root), themes,
auth attempts, sessions (ip, ua, request count, span, rate, hosts visited, first/last). Writes
engine_state/decoy_maze/visitors.json and prints a compact view. Stdlib only.
Usage: python -B Scripts/maze_visitors.py [--json path]
"""
from __future__ import annotations
import argparse, collections, glob, json, os, statistics, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def _ua_kind(ua):
    u = (ua or "").lower()
    if "curl" in u: return "curl"
    if "python" in u or "requests" in u or "go-http" in u or "wget" in u: return "script"
    if "mozilla" in u: return "browser-like"
    if not u: return "empty"
    return "other"

def _depth(rows):
    # longest clue chain from the root: edges host -> revealed target, breadth over reveals+leaks
    edges = collections.defaultdict(set)
    for r in rows:
        for t in (r.get("reveals") or []) + (r.get("leaks") or []):
            edges[r["host"]].add(t)
    if not any(r["host"] == "www" for r in rows): return 0
    seen, frontier, d = {"www"}, {"www"}, 0
    while frontier:
        nxt = set()
        for h in frontier:
            for t in edges.get(h, ()):
                if t not in seen: seen.add(t); nxt.add(t)
        if not nxt: break
        d += 1; frontier = nxt
    return d

def _ip_timeline(rows):
    """Per client IP: first/last seen, sessions, requests, bytes, hosts, themes, auth tries, top paths."""
    by = {}
    for r in rows:
        ip = r.get("ip") or "?"; e = by.setdefault(ip, {"ip": ip, "first_ts": r.get("ts") or 0, "last_ts": r.get("ts") or 0,
                                                        "sessions": set(), "requests": 0, "bytes": 0, "hosts": set(),
                                                        "themes": set(), "auth": 0, "ua_kinds": set(), "paths": collections.Counter()})
        e["first_ts"] = min(e["first_ts"], r.get("ts") or 0); e["last_ts"] = max(e["last_ts"], r.get("ts") or 0)
        e["sessions"].add(r.get("sid")); e["requests"] += 1; e["bytes"] += int(r.get("bytes") or 0)
        e["hosts"].add(r.get("host")); e["ua_kinds"].add(_ua_kind(r.get("ua")))
        if r.get("theme"): e["themes"].add(r["theme"])
        if r.get("auth"): e["auth"] += 1
        e["paths"][(r.get("method") or "GET") + " " + (r.get("path") or "").split("?")[0]] += 1
    out = []
    for e in by.values():
        out.append({"ip": e["ip"], "first_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e["first_ts"] / 1000.0)),
                    "last_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e["last_ts"] / 1000.0)),
                    "sessions": len(e["sessions"]), "requests": e["requests"], "bytes": e["bytes"],
                    "hosts": sorted(h for h in e["hosts"] if h), "themes": sorted(e["themes"]), "auth_attempts": e["auth"],
                    "ua_kinds": sorted(e["ua_kinds"]), "top_paths": [p for p, _ in e["paths"].most_common(3)]})
    out.sort(key=lambda x: (-x["requests"], x["ip"]))
    return out[:20]

def summarise(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try: rows.append(json.loads(line))
                except ValueError: pass
    if not rows: return None
    ts = [r.get("ts") or 0 for r in rows]; span = max(0, (max(ts) - min(ts)) / 1000.0)
    sessions = {}
    for r in rows:
        s = sessions.setdefault(r.get("sid"), {"sid": r.get("sid"), "ip": r.get("ip"), "ua": r.get("ua"),
                                               "requests": 0, "bytes": 0, "hosts": set(), "themes": set(),
                                               "auth": 0, "first_ts": r.get("ts"), "last_ts": r.get("ts"), "paths": set()})
        s["requests"] += 1; s["bytes"] += int(r.get("bytes") or 0); s["hosts"].add(r.get("host"))
        if r.get("theme"): s["themes"].add(r["theme"])
        if r.get("auth"): s["auth"] += 1
        s["first_ts"] = min(s["first_ts"], r.get("ts") or 0); s["last_ts"] = max(s["last_ts"], r.get("ts") or 0)
        s["paths"].add(r.get("path"))
    sess = []
    for s in sessions.values():
        dur = max(0.0, (s["last_ts"] - s["first_ts"]) / 1000.0)
        sess.append({"sid": s["sid"], "ip": s["ip"], "ua": s["ua"], "ua_kind": _ua_kind(s["ua"]),
                     "requests": s["requests"], "bytes": s["bytes"], "duration_s": round(dur, 2),
                     "rps": round(s["requests"] / dur, 2) if dur > 0 else None, "hosts": len(s["hosts"]),
                     "themes": sorted(s["themes"]), "auth_attempts": s["auth"], "paths": len(s["paths"])})
    sess.sort(key=lambda x: -x["requests"])
    counts = collections.Counter(r["host"] for r in rows)
    return {"events": len(rows), "sessions": len(sess), "requests": len(rows), "span_s": round(span, 1),
            "first_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(min(ts) / 1000.0)),
            "last_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(ts) / 1000.0)),
            "ips": dict(collections.Counter(r.get("ip") for r in rows).most_common(10)),
            "ua_kinds": dict(collections.Counter(_ua_kind(r.get("ua")) for r in rows)),
            "user_agents": dict(collections.Counter(r.get("ua") or "" for r in rows).most_common(8)),
            "methods": dict(collections.Counter(r.get("method") for r in rows)),
            "statuses": dict(collections.Counter(str(r.get("status")) for r in rows)),
            "hosts": dict(counts.most_common(12)), "hosts_observed": len(counts),
            "themes": dict(collections.Counter(r.get("theme") or "unthemed" for r in rows)),
            "auth_attempts": sum(1 for r in rows if r.get("auth")),
            "clue_edges": sum(len(r.get("reveals") or []) for r in rows),
            "leak_edges": sum(len(r.get("leaks") or []) for r in rows),
            "clue_depth_reachable": _depth(rows), "top_paths": dict(collections.Counter((r.get("method", "GET") + " " + (r.get("path") or "").split("?")[0]) for r in rows).most_common(12)),
            "sessions_detail": sess, "ip_timeline": _ip_timeline(rows)}

def _learned_summary(L):
    """Trapman's own learned report (techniques/tools/wanted/traces/flaws/puzzles/baits) -> compact."""
    if not isinstance(L, dict): return None
    def top(lst, n=8):
        lst = lst if isinstance(lst, list) else []
        return [{k: e.get(k) for k in ("name", "count", "sessions") if k in e} for e in lst[:n]]
    return {"techniques": top(L.get("techniques")), "tools": top(L.get("tools")), "wanted": top(L.get("wanted")),
            "traces": top(L.get("traces")), "baits": top(L.get("baits")),
            "flaws_touched": [e.get("name") for e in (L.get("flaws") or []) if (e.get("count") or 0) > 0][:20],
            "puzzles_touched": [e.get("name") for e in (L.get("puzzles") or []) if (e.get("try") or 0) + (e.get("open") or 0) + (e.get("solved") or 0) > 0][:20],
            "counts": {"techniques": len(L.get("techniques") or []), "tools": len(L.get("tools") or []),
                       "wanted": len(L.get("wanted") or []), "traces": len(L.get("traces") or []),
                       "baits": len(L.get("baits") or []), "flaws": len(L.get("flaws") or []), "puzzles": len(L.get("puzzles") or [])}}

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--base", default=str(ROOT / "engine_state" / "decoy_maze"))
    ap.add_argument("--json", default=None); a = ap.parse_args(argv)
    base = Path(a.base); out = {"engine": "MAZE_VISITORS_R001", "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "mazes": {}}
    for p in sorted(glob.glob(str(base / "data*" / "events.jsonl"))):
        key = Path(p).parent.name; s = summarise(p)
        if s: out["mazes"][key] = s
    for k, s in out["mazes"].items():
        lname = k[5:].replace("_v2", "") if k.startswith("data_") else k
        lp = base / ("learned_%s.json" % lname)
        if lp.is_file():
            try:
                lj = json.loads(lp.read_text(encoding="utf-8"))
                s["learned"] = _learned_summary(lj.get("learned"))
                ov = lj.get("overview") or {}
                if isinstance(ov, dict):
                    s["overview"] = {"totals": ov.get("totals"), "networks": ov.get("networks"), "adapt": ov.get("adapt"),
                                     "capture": bool(ov.get("capture")), "runs": len(ov.get("runs") or []),
                                     "operators": len(ov.get("operators") or []), "pauses": len(ov.get("pauses") or []),
                                     "log_bytes": (ov.get("log") or {}).get("bytes")}
            except ValueError:
                pass
    jp = Path(a.json) if a.json else base / "visitors.json"
    jp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    # native history (estate-independent record; the chat delivery is only a convenience copy)
    tot_ev = sum(int(m.get("events") or 0) for m in out["mazes"].values())
    tot_se = sum(int(m.get("sessions") or 0) for m in out["mazes"].values())
    ips = set(); tools = set(); tech = set(); uk = collections.Counter()
    for m in out["mazes"].values():
        ips.update((m.get("ips") or {}).keys()); uk.update(m.get("ua_kinds") or {})
        lr = m.get("learned") or {}
        tools.update(t.get("name") for t in (lr.get("tools") or []) if t.get("name"))
        tech.update(t.get("name") for t in (lr.get("techniques") or []) if t.get("name"))
    try:
        with (base / "visitor_history.jsonl").open("a", encoding="utf-8", newline="\n") as h:
            h.write(json.dumps({"ts_utc": out["generated_utc"], "engine": "MAZE_VISITORS_R001", "mazes": len(out["mazes"]),
                                "events": tot_ev, "sessions": tot_se, "distinct_ips": len(ips), "ua_kinds": dict(uk),
                                "learned_tools": sorted(tools), "learned_techniques": sorted(tech)}, sort_keys=True) + "\n")
    except OSError:
        pass
    for k, s in out["mazes"].items():
        print(k, "events", s["events"], "sessions", s["sessions"], "ips", list(s["ips"])[:4], "ua", s["ua_kinds"], "depth", s["clue_depth_reachable"], "themes", s["themes"])
        if s.get("learned"):
            lr = s["learned"]; print("   learned", "tools", [t.get("name") for t in lr["tools"]], "techniques", [t.get("name") for t in lr["techniques"]], "wanted", [t.get("name") for t in lr["wanted"]], "flaws_touched", len(lr["flaws_touched"]))
        if s.get("overview"):
            ov = s["overview"]; print("   overview", "totals", ov.get("totals"), "adapt", ov.get("adapt"), "capture", ov.get("capture"))
        for it in s.get("ip_timeline", [])[:3]:
            print("   ip", it["ip"], "req", it["requests"], "sessions", it["sessions"], it["first_utc"], "->", it["last_utc"], it["ua_kinds"], it["top_paths"][:2])
        for d in s["sessions_detail"][:4]:
            print("   ", d["sid"], d["ip"], d["ua_kind"], "req", d["requests"], "dur", d["duration_s"], "hosts", d["hosts"], "auth", d["auth_attempts"])
    print("wrote", jp)
    return 0
if __name__ == "__main__":
    sys.exit(main())
