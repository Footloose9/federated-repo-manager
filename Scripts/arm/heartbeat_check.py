"""Witness heartbeat monitor (R313): alert (stdout) when the 5-minute attestation beat is missed.
Reads engine_state/attestation.json mtime; silent when fresh (< 15 min); alert when stale or missing."""
import json, os, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
A = ROOT / "engine_state" / "attestation.json"
AL = ROOT / "engine_state" / "witness_heartbeat_alerts.jsonl"
MAX_AGE = 900
def main():
    now = time.time()
    if not A.is_file():
        age = None
    else:
        age = now - A.stat().st_mtime
    if age is not None and age <= MAX_AGE:
        return 0
    row = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "engine": "WITNESS_HEARTBEAT_R001",
           "kind": "heartbeat_stale" if age is not None else "attestation_missing",
           "age_s": round(age) if age is not None else None, "max_age_s": MAX_AGE}
    with AL.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    print(json.dumps(row))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
