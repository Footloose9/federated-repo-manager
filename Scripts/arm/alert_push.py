"""Alert push (R317): print any new rows from the security alert streams (intel alerts, canary-document
detections, witness heartbeat alerts) since the last run; silent when nothing new.  Run by cron every
10 minutes (no_agent watchdog); state engine_state/arm/alert_push_state.json."""
import json, os, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
ES = ROOT / "engine_state"
SOURCES = ["decoy_maze/intel_alerts.jsonl", "canary_docs/detections.jsonl", "witness_heartbeat_alerts.jsonl"]
STATE = ES / "arm" / "alert_push_state.json"
def main():
    try: st = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception: st = {}
    new = []
    for rel in SOURCES:
        p = ES / rel
        if not p.is_file(): continue
        lines = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        prev = int(st.get(rel, 0))
        for l in lines[prev:]:
            try: row = json.loads(l)
            except ValueError: row = {"raw": l[:200]}
            new.append({"source": rel, **row})
        st[rel] = len(lines)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
    if new:
        for r in new: print(json.dumps(r, ensure_ascii=False)[:400])
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
