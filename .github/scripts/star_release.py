#!/usr/bin/env python3
"""Star release receipt - called by star-event.yml"""
import json, hashlib, time
from pathlib import Path

receipt = {
    "schema": "fu_federated_star_discovery_receipt_v1",
    "repo": "${REPO}",
    "starred_at": "${STARRED_AT}",
    "unstarred_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "action": "deleted",
    "disposition": "released",
    "receipt_sha256": ""
}

# In actual use, env vars would be substituted
# This is a template - the workflow substitutes the values
payload = json.dumps({k:v for k,v in receipt.items() if k!="receipt_sha256"}, sort_keys=True, separators=(",",":")).encode()
receipt["receipt_sha256"] = hashlib.sha256(payload).hexdigest()

Path("engine_state/star_discoveries").mkdir(parents=True, exist_ok=True)
path = Path(f"engine_state/star_discoveries/{os.environ.get('REPO','').replace('/','_')}_{int(time.time())}.json")
path.write_text(json.dumps(receipt, indent=1, sort_keys=True))
print(f"Star release receipt: {path}")
