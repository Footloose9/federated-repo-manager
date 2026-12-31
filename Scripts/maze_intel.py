"""Passive visitor attribution/intel for the public decoy mazes (R305).

Reads every engine_state/decoy_maze/data*/events.jsonl and, per client IP: first/last seen, requests,
sessions, bytes, user-agent kinds and raw UAs, Trapman header-order fingerprints (fp = sha256 of
httpVersion|header-name order, 8 hex), hosts, top paths, auth attempts; tries reverse DNS (PTR).
Then clusters IPs that share a fingerprint or an identical user-agent: the same tool from two
addresses is one operator.  NO active probing of the visitor, no outbound connection to them;
PTR is an ordinary DNS lookup.  Writes engine_state/decoy_maze/intel.json.
Usage: python -B Scripts/maze_intel.py
"""
from __future__ import annotations
import argparse, collections, glob, json, socket, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SKIP = ("127.0.0.1", "192.168.40.113", "192.168.40.41")

def _ptr(ip, timeout=2.5):
    if ip in SKIP or ip.startswith(("10.", "192.168.", "172.16.", "172.17.")): return None
    old = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(timeout)
        return socket.gethostbyaddr(ip)[0]
    except Exception:
        return None
    finally:
        socket.setdefaulttimeout(old)

def build(base=None, webref=None):
    base = Path(base) if base else ROOT / "engine_state" / "decoy_maze"
    per_ip = {}; clusters_fp = collections.defaultdict(set); clusters_ua = collections.defaultdict(set); n_events = 0
    for f in sorted(glob.glob(str(base / "data*" / "events.jsonl"))):
        maze = Path(f).parent.name
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip(): continue
                try: r = json.loads(line)
                except ValueError: continue
                n_events += 1
                ip = r.get("ip") or "?"; e = per_ip.setdefault(ip, {"ip": ip, "mazes": set(), "sessions": set(), "requests": 0,
                    "bytes": 0, "hosts": collections.Counter(), "paths": collections.Counter(), "ua": collections.Counter(),
                    "fp": collections.Counter(), "auth": 0, "first": r.get("ts") or 0, "last": r.get("ts") or 0})
                e["mazes"].add(maze); e["sessions"].add(r.get("sid")); e["requests"] += 1; e["bytes"] += int(r.get("bytes") or 0)
                e["hosts"][r.get("host") or ""] += 1
                e["paths"][(r.get("method") or "GET") + " " + (r.get("path") or "").split("?")[0]] += 1
                e["ua"][r.get("ua") or ""] += 1
                if r.get("fp"): e["fp"][r["fp"]] += 1
                if r.get("auth"): e["auth"] += 1
                e["first"] = min(e["first"], r.get("ts") or 0); e["last"] = max(e["last"], r.get("ts") or 0)
                if r.get("fp"): clusters_fp[r["fp"]].add(ip)
                if r.get("ua"): clusters_ua[r["ua"]].add(ip)
    ips = []
    for ip, e in sorted(per_ip.items(), key=lambda kv: -kv[1]["requests"]):
        is_local = ip in SKIP
        ips.append({"ip": ip, "local": is_local, "ptr": None if is_local else _ptr(ip),
                    "mazes": sorted(e["mazes"]), "sessions": len(e["sessions"]), "requests": e["requests"], "bytes": e["bytes"],
                    "first_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e["first"] / 1000.0)),
                    "last_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e["last"] / 1000.0)),
                    "hosts": dict(e["hosts"].most_common(6)), "top_paths": dict(e["paths"].most_common(6)),
                    "user_agents": dict(e["ua"].most_common(4)), "fingerprints": dict(e["fp"].most_common(4)), "auth_attempts": e["auth"]})
    clusters = []
    for fp, members in clusters_fp.items():
        if len(members) > 1:
            clusters.append({"kind": "fingerprint", "value": fp, "ips": sorted(members),
                             "requests": sum(per_ip[i]["requests"] for i in members)})
    for ua, members in clusters_ua.items():
        if len(members) > 1 and ua:
            clusters.append({"kind": "user_agent", "value": ua[:120], "ips": sorted(members),
                             "requests": sum(per_ip[i]["requests"] for i in members)})
    clusters.sort(key=lambda c: -c["requests"])
    doc = {"engine": "MAZE_INTEL_R001", "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "events": n_events, "ips_total": len(ips), "ips_external": sum(1 for i in ips if not i["local"]),
           "ips": ips, "actor_clusters": clusters}
    (base / "intel.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    return doc

def main(argv=None):
    ap = argparse.ArgumentParser(); a = ap.parse_args(argv)
    d = build()
    print("Maze intel: events", d["events"], "ips", d["ips_total"], "external", d["ips_external"], "clusters", len(d["actor_clusters"]))
    for i in d["ips"][:8]:
        print("  ", i["ip"], "ptr", i["ptr"], "req", i["requests"], "sess", i["sessions"], "fp", list(i["fingerprints"])[:2], "paths", list(i["top_paths"])[:2])
    for c in d["actor_clusters"][:5]:
        print("   cluster", c["kind"], c["value"][:40], "ips", c["ips"], "requests", c["requests"])
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
