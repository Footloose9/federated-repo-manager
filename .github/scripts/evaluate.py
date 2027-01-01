#!/usr/bin/env python3
"""Federated evaluation script - called by evaluate.yml"""
import json, hashlib, time, os, subprocess, sys
from pathlib import Path

def main():
    owner = os.environ.get("EVAL_OWNER", "")
    repo = os.environ.get("EVAL_REPO", "")
    intent = os.environ.get("EVAL_INTENT", "evaluate")
    metadata_json = os.environ.get("EVAL_METADATA", "{}")
    actor = os.environ.get("EVAL_ACTOR", "unknown")

    metadata = json.loads(metadata_json)
    pool_path = Path("engine_state/federation_candidates.json")
    pool = json.loads(pool_path.read_text()) if pool_path.exists() else []

    # Find and update candidate
    candidate = None
    for c in pool:
        if c.get("owner") == owner and c.get("repo") == repo:
            candidate = c
            break

    if not candidate:
        print(f"Candidate not found: {owner}/{repo}", file=sys.stderr)
        sys.exit(1)

    candidate["status"] = "evaluating"
    candidate["evaluation_started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    pool_path.write_text(json.dumps(pool, indent=1))

    # Run evaluation checks
    results = {
        "license": check_license(metadata),
        "secret_scan": run_secret_scan(owner, repo),
        "path_denylist": check_path_denylist(owner, repo),
        "test_run": run_local_tests(owner, repo),
        "morphism_fit": check_morphism_fit(owner, repo),
        "activity_signal": check_activity(metadata)
    }

    # Overall decision
    passed = all(r.get("passed", False) for r in results.values())
    candidate["status"] = "admitted" if passed else "rejected"
    candidate["evaluation_completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    candidate["evaluation_results"] = results
    candidate["evaluation_notes"] = "; ".join(r.get("note", "") for r in results.values() if not r.get("passed", False))

    pool_path.write_text(json.dumps(pool, indent=1))

    # Generate admission receipt if admitted
    if passed:
        generate_admission_receipt(owner, repo, candidate, results)

    print(f"Evaluation complete: {candidate['status']}")
    print(json.dumps(results, indent=2))

def check_license(metadata):
    license_id = metadata.get("license")
    if license_id is None:
        return {"passed": False, "note": "No license declared"}
    license_id = license_id.upper()
    green = {"MIT", "APACHE-2.0", "BSD-3-CLAUSE", "BSD-2-CLAUSE", "ISC", "UNLICENSE"}
    review = {"GPL-3.0", "GPL-2.0", "LGPL-3.0", "AGPL-3.0"}
    if license_id in green:
        return {"passed": True, "note": f"License {license_id} approved"}
    elif license_id in review:
        return {"passed": False, "note": f"License {license_id} requires legal review"}
    else:
        return {"passed": False, "note": f"License {license_id} not in approved list"}

def run_secret_scan(owner, repo):
    # Placeholder - would run gitleaks/trufflehog
    return {"passed": True, "note": "Secret scan not implemented yet"}

def check_path_denylist(owner, repo):
    deny = [".env", "engine_state/", "ChatGPT/", "Root Brain/", "OpenClaw/", "*.pem", "*.key", "id_rsa", "*.kdbx"]
    # Would check repo tree against deny list
    return {"passed": True, "note": "Path denylist check not implemented yet"}

def run_local_tests(owner, repo):
    # Would clone and run tests
    return {"passed": True, "note": "Local test run not implemented yet"}

def check_morphism_fit(owner, repo):
    # Would check against capabilities.json
    return {"passed": True, "note": "Morphism fit check not implemented yet"}

def check_activity(metadata):
    pushed = metadata.get("pushed_at", "")
    if pushed:
        from datetime import datetime, timezone
        push_dt = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
        days = (datetime.now(timezone.utc) - push_dt).days
        if days < 90:
            return {"passed": True, "note": f"Active: last push {days} days ago"}
    return {"passed": False, "note": "Inactive or no push date"}

def generate_admission_receipt(owner, repo, candidate, results):
    import hashlib
    receipt = {
        "schema": "fu_federated_admission_receipt_v1",
        "admitted_at": candidate["evaluation_completed_at"],
        "owner": owner,
        "repo": repo,
        "evaluation_results": results,
        "admitted_by": os.environ.get("EVAL_ACTOR", "unknown")
    }
    payload = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
    receipt["receipt_sha256"] = hashlib.sha256(payload).hexdigest()
    receipt_dir = Path("engine_state/admission_receipts")
    receipt_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = receipt_dir / f"{owner}_{repo}_{int(time.time())}.json"
    receipt_path.write_text(json.dumps(receipt, indent=1, sort_keys=True))
    print(f"Admission receipt: {receipt_path}")

if __name__ == "__main__":
    main()
