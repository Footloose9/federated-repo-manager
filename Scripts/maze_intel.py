"""Passive visitor attribution/intel for the public decoy mazes (R305/R306).

Reads every engine_state/decoy_maze/data*/events.jsonl and, per client IP: first/last seen, requests,
sessions, bytes, user-agent kinds and raw UAs, Trapman header-order fingerprints (fp = sha256 of
httpVersion|header-name order, 8 hex), hosts, top paths, auth attempts; tries reverse DNS (PTR) and
ASN/org via Team Cymru DNS TXT (plain DNS queries, no web API, nothing sent to the visitor).
Then clusters IPs that share a fingerprint or an identical user-agent: the same tool from two
addresses is one operator; clusters carry first/last/span hours and a `returning` flag (activity
over more than one visit/day).  Compares with the previous intel.json and appends alerts to
engine_state/decoy_maze/intel_alerts.jsonl: new_external_ip, new_actor_cluster, bait_used, depth.
NO active probing of the visitor; PTR/ASN are ordinary DNS lookups.  Writes intel.json + intel_alerts.jsonl.
Usage: python -B Scripts/maze_intel.py
"""
from __future__ import annotations
import argparse, collections, glob, json, random, socket, struct, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SKIP = ("127.0.0.1", "192.168.40.113", "192.168.40.41")
PRIVATE_PREFIX = ("10.", "192.168.", "172.16.", "172.17.", "172.18.", "172.19.")

def _is_public(ip):
    return ip not in SKIP and not ip.startswith(PRIVATE_PREFIX)

def _ptr(ip, timeout=2.5):
    if not _is_public(ip): return None
    old = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(timeout)
        return socket.gethostbyaddr(ip)[0]
    except Exception:
        return None
    finally:
        socket.setdefaulttimeout(old)

def _dns_txt(name, timeout=3.0):
    tid = random.randint(1, 65535)
    q = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\x00" + struct.pack(">HH", 16, 1)
    pkt = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0) + q
    for srv in ("1.1.1.1", "8.8.8.8"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(timeout)
        try:
            s.sendto(pkt, (srv, 53)); data, _ = s.recvfrom(4096)
            rid, flags, qd, an, ns, ar = struct.unpack(">HHHHHH", data[:12])
            if rid != tid: continue
            off = 12
            def skip(o):
                while True:
                    l = data[o]
                    if l == 0: return o + 1
                    if l & 0xC0 == 0xC0: return o + 2
                    o += 1 + l
            for _ in range(qd): off = skip(off) + 4
            out = []
            for _ in range(an):
                off = skip(off)
                t, cl, ttl, rdl = struct.unpack(">HHIH", data[off:off + 10]); off += 10
                rd = data[off:off + rdl]; off += rdl
                if t == 16:
                    i = 0; parts = []
                    while i < len(rd):
                        ln = rd[i]; parts.append(rd[i + 1:i + 1 + ln].decode("utf-8", "replace")); i += 1 + ln
                    out.append("".join(parts))
            if out: return out
        except Exception:
            pass
        finally:
            s.close()
    return []

def _asn(ip):
    if not _is_public(ip): return None
    q = ".".join(reversed(ip.split("."))) + ".origin.asn.cymru.com"
    txt = _dns_txt(q)
    if not txt: return None
    parts = [p.strip() for p in txt[0].split("|")]
    d = {"raw": txt[0], "asn": None, "prefix": None, "country": None, "registry": None, "org": None}
    if len(parts) >= 4:
        d.update(asn=parts[0].split()[0] if parts[0] else None, prefix=parts[1], country=parts[2], registry=parts[3])
    a = d.get("asn")
    if a and str(a).isdigit():
        t2 = _dns_txt("AS%s.asn.cymru.com" % a)
        if t2 and "|" in t2[0]:
            d["org"] = t2[0].rsplit("|", 1)[-1].strip() or None
    return d

def _uts(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000.0))

def build(base=None, alerts=True):
    base = Path(base) if base else ROOT / "engine_state" / "decoy_maze"
    per_ip = {}; cfp = collections.defaultdict(lambda: {"ips": set(), "first": None, "last": None, "req": 0})
    cua = collections.defaultdict(lambda: {"ips": set(), "first": None, "last": None, "req": 0}); n_events = 0
    for f in sorted(glob.glob(str(base / "data*" / "events.jsonl"))):
        maze = Path(f).parent.name
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip(): continue
                try: r = json.loads(line)
                except ValueError: continue
                n_events += 1; ts = r.get("ts") or 0
                ip = r.get("ip") or "?"; e = per_ip.setdefault(ip, {"ip": ip, "mazes": set(), "sessions": set(), "requests": 0,
                    "bytes": 0, "hosts": collections.Counter(), "paths": collections.Counter(), "ua": collections.Counter(),
                    "fp": collections.Counter(), "auth": 0, "first": ts, "last": ts})
                e["mazes"].add(maze); e["sessions"].add(r.get("sid")); e["requests"] += 1; e["bytes"] += int(r.get("bytes") or 0)
                e["hosts"][r.get("host") or ""] += 1
                e["paths"][(r.get("method") or "GET") + " " + (r.get("path") or "").split("?")[0]] += 1
                e["ua"][r.get("ua") or ""] += 1
                if r.get("fp"): e["fp"][r["fp"]] += 1
                if r.get("auth"): e["auth"] += 1
                e["first"] = min(e["first"], ts); e["last"] = max(e["last"], ts)
                for c, key in ((cfp, r.get("fp")), (cua, r.get("ua"))):
                    if not key: continue
                    d = c[key]; d["ips"].add(ip); d["req"] += 1
                    d["first"] = ts if d["first"] is None else min(d["first"], ts); d["last"] = ts if d["last"] is None else max(d["last"], ts)
    ips = []
    for ip, e in sorted(per_ip.items(), key=lambda kv: -kv[1]["requests"]):
        loc = not _is_public(ip)
        return_session = len(e["sessions"]) > 1 and (e["last"] - e["first"]) > 6 * 3600 * 1000
        ips.append({"ip": ip, "local": loc, "ptr": None if loc else _ptr(ip), "asn": None if loc else _asn(ip),
                    "mazes": sorted(e["mazes"]), "sessions": len(e["sessions"]), "requests": e["requests"], "bytes": e["bytes"],
                    "first_utc": _uts(e["first"]), "last_utc": _uts(e["last"]),
                    "returning": bool(return_session or (len(e["sessions"]) > 1 and len(e["mazes"]) > 1)),
                    "hosts": dict(e["hosts"].most_common(6)), "top_paths": dict(e["paths"].most_common(6)),
                    "user_agents": dict(e["ua"].most_common(4)), "fingerprints": dict(e["fp"].most_common(4)), "auth_attempts": e["auth"]})
    clusters = []
    for kind, c in (("fingerprint", cfp), ("user_agent", cua)):
        for val, d in c.items():
            if len(d["ips"]) > 1 and val:
                span_h = round((d["last"] - d["first"]) / 3600000.0, 2)
                clusters.append({"kind": kind, "value": str(val)[:120], "ips": sorted(d["ips"]), "requests": d["req"],
                                 "first_utc": _uts(d["first"]), "last_utc": _uts(d["last"]), "span_hours": span_h,
                                 "returning": span_h >= 6})
    clusters.sort(key=lambda x: -x["requests"])
    # baits used from Trapman's learned files
    baits = []
    for lp in sorted(glob.glob(str(base / "learned_*.json"))):
        try:
            L = json.loads(Path(lp).read_text(encoding="utf-8")).get("learned") or {}
        except Exception:
            continue
        for b in (L.get("baits") or []):
            if (b.get("used") or 0) > 0:
                baits.append({"maze": Path(lp).stem.replace("learned_", ""), "name": b.get("name"), "shown": b.get("shown"), "used": b.get("used")})
    # alerts vs previous run
    new_alerts = []
    if alerts:
        prev = None
        ipj = base / "intel.json"
        if ipj.is_file():
            try: prev = json.loads(ipj.read_text(encoding="utf-8"))
            except Exception: prev = None
        if isinstance(prev, dict):
            prev_ext = {i.get("ip") for i in prev.get("ips", []) if not i.get("local")}
            cur_ext = {i["ip"] for i in ips if not i["local"]}
            for ip in sorted(cur_ext - prev_ext):
                new_alerts.append({"ts_utc": _uts(time.time() * 1000), "kind": "new_external_ip", "ip": ip})
            prev_cl = {(c.get("kind"), c.get("value")) for c in prev.get("actor_clusters", [])}
            for c in clusters:
                if (c["kind"], c["value"]) not in prev_cl:
                    new_alerts.append({"ts_utc": _uts(time.time() * 1000), "kind": "new_actor_cluster",
                                       "cluster": c["kind"] + ":" + c["value"][:60], "ips": c["ips"]})
            prev_bait = sum((b.get("used") or 0) for b in prev.get("baits_used", []))
            cur_bait = sum((b.get("used") or 0) for b in baits)
            if cur_bait > prev_bait:
                new_alerts.append({"ts_utc": _uts(time.time() * 1000), "kind": "bait_used", "delta": cur_bait - prev_bait, "baits": baits})
            prev_depth = (prev.get("depth") or {}).get("max") or 0
            vis = base / "visitors.json"
            depth_now = 0
            if vis.is_file():
                try:
                    V = json.loads(vis.read_text(encoding="utf-8"))
                    for m in (V.get("mazes") or {}).values():
                        ov = m.get("overview") or {}
                        depth_now = max(depth_now, int((ov.get("totals") or {}).get("depth") or 0))
                except Exception:
                    pass
            if depth_now > prev_depth:
                new_alerts.append({"ts_utc": _uts(time.time() * 1000), "kind": "depth_reached", "depth": depth_now, "previous": prev_depth})
        if new_alerts:
            with (base / "intel_alerts.jsonl").open("a", encoding="utf-8", newline="\n") as ah:
                for a in new_alerts:
                    ah.write(json.dumps(a, sort_keys=True) + "\n")
    doc = {"engine": "MAZE_INTEL_R001", "generated_utc": _uts(time.time() * 1000),
           "events": n_events, "ips_total": len(ips), "ips_external": sum(1 for i in ips if not i["local"]),
           "ips": ips, "actor_clusters": clusters, "baits_used": baits, "alerts": new_alerts,
           "depth": {"max": 0}}
    # simplify depth computation (guard above is fragile); recompute cleanly
    dmax = 0
    vis = base / "visitors.json"
    if vis.is_file():
        try:
            for m in (json.loads(vis.read_text(encoding="utf-8")).get("mazes") or {}).values():
                dmax = max(dmax, int(((m.get("overview") or {}).get("totals") or {}).get("depth") or 0))
        except Exception:
            pass
    doc["depth"] = {"max": dmax}
    (base / "intel.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    return doc

def main(argv=None):
    ap = argparse.ArgumentParser(); a = ap.parse_args(argv)
    d = build()
    print("Maze intel: events", d["events"], "ips", d["ips_total"], "external", d["ips_external"], "clusters", len(d["actor_clusters"]), "alerts", len(d["alerts"]))
    for i in d["ips"][:8]:
        a_ = (i.get("asn") or {})
        print("  ", i["ip"], "ptr", i["ptr"], "asn", a_.get("asn"), a_.get("org"), a_.get("country"), "req", i["requests"], "returning", i["returning"], "fp", list(i["fingerprints"])[:2])
    for c in d["actor_clusters"][:5]:
        print("   cluster", c["kind"], c["value"][:40], "ips", c["ips"], "req", c["requests"], "span_h", c["span_hours"], "returning", c["returning"])
    for al in d["alerts"][:8]:
        print("   alert", al["kind"], al.get("ip") or al.get("cluster") or al.get("depth") or al.get("delta"))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
