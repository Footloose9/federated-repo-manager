"""Visitor-log retention prune (R314): drop rows older than RETENTION_DAYS (default 90) from
engine_state/cloak_ledger.jsonl and engine_state/decoy_maze/data*/events.jsonl.  Silent when nothing is
pruned; writes engine_state/arm/retention.json.  Run weekly (cron, no_agent)."""
import glob, json, os, re, sys, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
DAYS = int(os.environ.get("FU_RETENTION_DAYS", "90"))
CUT = time.time() - DAYS * 86400
def _iso(s):
    try: return time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except Exception: return None
def main():
    removed = {}; kept = {}
    led = ROOT / "engine_state" / "cloak_ledger.jsonl"
    if led.is_file():
        out = []; rm = 0
        for line in led.read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            try: t = _iso(json.loads(line).get("ts_utc") or "")
            except Exception: t = None
            if t is not None and t < CUT: rm += 1
            else: out.append(line)
        if rm:
            led.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8"); removed["cloak_ledger"] = rm; kept["cloak_ledger"] = len(out)
    for f in glob.glob(str(ROOT / "engine_state" / "decoy_maze" / "data*" / "events.jsonl")):
        out = []; rm = 0
        for line in open(f, encoding="utf-8"):
            if not line.strip(): continue
            try: t = (json.loads(line).get("ts") or 0) / 1000.0
            except Exception: t = 0
            if t and t < CUT: rm += 1
            else: out.append(line.rstrip("\n"))
        if rm:
            open(f, "w", encoding="utf-8", newline="\n").write("\n".join(out) + ("\n" if out else "")); removed[Path(f).parent.name] = rm; kept[Path(f).parent.name] = len(out)
    rec = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "retention_days": DAYS, "removed": removed, "kept": kept}
    p = ROOT / "engine_state" / "arm" / "retention.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    if removed: print(json.dumps(rec))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
