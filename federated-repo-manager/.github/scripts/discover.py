#!/usr/bin/env python3
"""Federated discovery script - called by discover.yml"""
import json, hashlib, time, os
from pathlib import Path

def main():
    # These are passed via environment variables from the workflow
    owner = os.environ.get("DISCOVER_OWNER", "")
    repo = os.environ.get("DISCOVER_REPO", "")
    url = os.environ.get("DISCOVER_URL", "")
    intent = os.environ.get("DISCOVER_INTENT", "")
    metadata_json = os.environ.get("DISCOVER_METADATA", "{}")
    clone_verified = os.environ.get("DISCOVER_CLONE_VERIFIED", "false") == "true"
    actor = os.environ.get("DISCOVER_ACTOR", "unknown")

    metadata = json.loads(metadata_json)

    receipt = {
        "schema": "fu_federated_discovery_receipt_v1",
        "intent": intent,
        "discovered_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "discovered_by": actor,
        "repo_url": url,
        "metadata": metadata,
        "clone_verified": clone_verified,
        "status": "pool"
    }

    discovery_dir = Path("engine_state/discovered_repos")
    discovery_dir.mkdir(parents=True, exist_ok=True)
    prev_files = sorted(discovery_dir.glob("*.json"))
    if prev_files:
        last = json.loads(prev_files[-1].read_text())
        receipt["previous_receipt_sha256"] = last.get("receipt_sha256")

    payload = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
    receipt["receipt_sha256"] = hashlib.sha256(payload).hexdigest()

    receipt_path = discovery_dir / f"{owner}_{repo}_{int(time.time())}.json"
    receipt_path.write_text(json.dumps(receipt, indent=1, sort_keys=True))

    print(f"receipt_path={receipt_path}")
    print(f"receipt_sha256={receipt['receipt_sha256']}")

    # Write outputs for GitHub Actions
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"receipt_path={receipt_path}\n")
        f.write(f"receipt_sha256={receipt['receipt_sha256']}\n")

if __name__ == "__main__":
    main()
