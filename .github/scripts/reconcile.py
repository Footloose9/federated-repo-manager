#!/usr/bin/env python3
"""Federated reconciliation script - called by reconcile.yml (Windows)"""
import json, subprocess, os, sys, hashlib, hmac, base64, time
from pathlib import Path

def main():
    caps = {}
    cap_path = Path("capabilities.json")
    if cap_path.exists():
        caps = json.loads(cap_path.read_text())

    receipts_file = Path(".federated/reconcile/receipt_list.txt")
    lines = [l.strip() for l in receipts_file.read_text().splitlines() if l.strip()]
    results = []

    for ref in lines:
        try:
            out = subprocess.run(
                ["git", "show", f"origin:{ref}"],
                capture_output=True, text=True, timeout=10
            )
            if out.returncode != 0:
                results.append({"ref": ref, "status": "MISSING", "error": out.stderr})
                continue
            receipt = json.loads(out.stdout)
        except Exception as e:
            results.append({"ref": ref, "status": "PARSE_ERROR", "error": str(e)})
            continue

        corr = receipt.get("correlation_id", "unknown")
        run = receipt.get("workflow_run", {})
        expected_sha = run.get("head_sha")
        expected_branch = run.get("head_branch")
        expected_conclusion = run.get("conclusion")
        repo = receipt.get("repository")

        secret = os.environ.get("FEDERATION_EVIDENCE_SECRET", "").encode()
        payload = json.dumps({k: v for k, v in receipt.items() if k != "signature"}, sort_keys=True, separators=(",", ":")).encode()
        expected_sig = base64.urlsafe_b64encode(hmac.new(secret, payload, hashlib.sha256).digest()).decode().rstrip("=")
        sig_ok = hmac.compare_digest(expected_sig, receipt.get("signature", ""))

        actual = {"sha": None, "conclusion": None, "branch": None}
        try:
            if repo and expected_sha:
                api_out = subprocess.run(
                    ["gh", "api", f"/repos/{repo}/actions/runs", "--jq", f".workflow_runs[] | select(.head_sha==\"{expected_sha}\") | {{sha: .head_sha, conclusion: .conclusion, branch: .head_branch}}"],
                    capture_output=True, text=True, timeout=15, env={**os.environ, "GH_TOKEN": os.environ.get("GH_TOKEN", "")}
                )
                if api_out.returncode == 0 and api_out.stdout.strip():
                    actual = json.loads(api_out.stdout.strip().splitlines()[-1])
        except Exception:
            pass

        status = "OPEN"
        notes = []
        if not sig_ok:
            status = "UNRESOLVED"
            notes.append("Signature verification failed")
        if expected_sha and actual.get("sha") == expected_sha:
            if expected_conclusion and actual.get("conclusion") == expected_conclusion:
                status = "RESOLVED"
            elif actual.get("conclusion"):
                status = "UNRESOLVED"
                notes.append(f"Conclusion drift: expected {expected_conclusion}, got {actual.get('conclusion')}")
        else:
            notes.append("Run not found or SHA mismatch")

        results.append({
            "ref": ref,
            "correlation_id": corr,
            "repository": repo,
            "expected_sha": expected_sha,
            "actual_sha": actual.get("sha"),
            "expected_conclusion": expected_conclusion,
            "actual_conclusion": actual.get("conclusion"),
            "status": status,
            "notes": notes,
            "reconciled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        })

    report = {
        "schema": "fu_federated_reconciliation_report_v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total": len(results),
        "resolved": sum(1 for r in results if r.get("status") == "RESOLVED"),
        "open": sum(1 for r in results if r.get("status") == "OPEN"),
        "unresolved": sum(1 for r in results if r.get("status") == "UNRESOLVED"),
        "results": results
    }
    Path(".federated/reconcile").mkdir(parents=True, exist_ok=True)
    report_path = Path(f".federated/reconcile/report_{int(time.time())}.json")
    report_path.write_text(json.dumps(report, indent=1, sort_keys=True))

    print(f"Reconciled {len(results)} receipts: {report['resolved']} resolved, {report['open']} open, {report['unresolved']} unresolved")
    for r in results:
        if r.get("status") != "RESOLVED":
            print(f"  [{r['status']}] {r['correlation_id']} @ {r.get('repository')} - {', '.join(r.get('notes', []))}")

    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"report_path={report_path}\n")
        f.write(f"unresolved_count={report['unresolved']}\n")
        f.write(f"open_count={report['open']}\n")

if __name__ == "__main__":
    main()