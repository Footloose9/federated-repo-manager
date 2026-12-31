"""Read Trapman's own learned intelligence (techniques, tools, wanted paths, baits) per local maze.

The maze dashboards listen on 127.0.0.1 only (19091 nipio, 19092 funnel) and require a dashboard
token that Trapman keeps only as a hash; the raw token lives in engine_state/decoy_maze/
dash_token_<data>.txt (gitignored) and is never printed or stored in the learned output.
POST /login {token} (Origin must equal http://127.0.0.1:<port>, JSON) -> cookie -> GET /api/learned.
Writes engine_state/decoy_maze/learned_<name>.json and merges a summary into visitors.json later.
Usage: python -B Scripts/maze_learned.py
"""
from __future__ import annotations
import json, os, time, urllib.request, urllib.error
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
MAZES = {"nipio": ("data_nipio_v2", 19091), "funnel": ("data_funnel_v2", 19092)}

def fetch(name, data_dir, port):
    base = ROOT / "engine_state" / "decoy_maze"
    tf = base / ("dash_token_%s.txt" % data_dir)
    if not tf.is_file(): return {"ok": False, "error": "no token file"}
    token = tf.read_text(encoding="ascii").strip()
    origin = "http://127.0.0.1:%d" % port
    req = urllib.request.Request(origin + "/login", data=json.dumps({"token": token}).encode(),
                                 headers={"Content-Type": "application/json", "Origin": origin})
    try:
        r = urllib.request.urlopen(req, timeout=8)
        cookie = (r.headers.get("Set-Cookie") or "").split(";", 1)[0]
        if not cookie: return {"ok": False, "error": "no cookie (status %s)" % r.status}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": "login HTTP %s" % e.code}
    def get(path):
        req = urllib.request.Request(origin + path, headers={"Cookie": cookie, "Origin": origin})
        try:
            raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else None
        except Exception:
            return None
    data = get("/api/learned")
    if data is None and not (base / ("learned_%s.json" % name)).is_file():
        return {"ok": False, "error": "learned fetch failed"}
    ov = get("/api/overview")
    out = {"engine": "MAZE_LEARNED_R001", "maze": name, "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "learned": data, "overview": ov}
    (base / ("learned_%s.json" % name)).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "maze": name, "learned": data, "overview": ov}

def main(argv=None):
    for name, (dd, port) in MAZES.items():
        r = fetch(name, dd, port)
        L = r.get("learned") if r.get("ok") else None
        if L is None:
            print(name, "->", r); continue
        def n(x): return len(x) if isinstance(x, (list, dict)) else x
        if isinstance(L, dict):
            print(name, "learned keys:", {k: (n(v) if isinstance(v, (list, dict)) else str(v)[:40]) for k, v in L.items()})
        else:
            print(name, "learned:", str(L)[:200])
        ov = r.get("overview") or {}
        if isinstance(ov, dict):
            print(name, "overview:", "totals", ov.get("totals"), "| adapt", ov.get("adapt"), "| capture", bool(ov.get("capture")),
                  "| networks", [(x.get("kind"), x.get("clients"), x.get("requests")) for x in (ov.get("networks") or [])][:4])
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
