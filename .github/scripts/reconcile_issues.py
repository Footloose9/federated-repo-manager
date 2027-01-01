#!/usr/bin/env python3
"""Handle reconciliation issues - create for UNRESOLVED, close for RESOLVED"""
import json, subprocess, os, sys
from pathlib import Path

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["create", "close"], required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()

    report = json.loads(Path(args.report).read_text())

    if args.mode == "create":
        for r in report.get("results", []):
            if r.get("status") != "UNRESOLVED":
                continue
            corr = r.get("correlation_id", "unknown")
            repo = r.get("repository", "")
            notes = "; ".join(r.get("notes", []))
            expected_sha = r.get("expected_sha", "")
            actual_sha = r.get("actual_sha", "")
            expected_conc = r.get("expected_conclusion", "")
            actual_conc = r.get("actual_conclusion", "")
            
            # Check if issue exists
            existing = subprocess.run(
                ["gh", "api", "-H", "Accept: application/vnd.github+json",
                 f"/repos/{os.environ.get('GITHUB_REPOSITORY', 'Footloose9/federated-repo-manager')}/issues",
                 "--jq", f".[] | select(.title | contains(\"{corr}\")) | .number"],
                capture_output=True, text=True, timeout=30
            )
            if existing.returncode == 0 and existing.stdout.strip():
                issue_num = existing.stdout.strip()
                subprocess.run([
                    "gh", "api", "-X", "PATCH",
                    "-H", "Accept: application/vnd.github+json",
                    f"/repos/{os.environ.get('GITHUB_REPOSITORY', 'Footloose9/federated-repo-manager')}/issues/{issue_num}",
                    "-f", "state=open",
                    "-f", f"body=**Update**: Reconciliation still UNRESOLVED for correlation `{corr}` in {repo}.\n\n{notes}\n\n*Re-reconciled at {datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')}*"
                ], check=False)
            else:
                subprocess.run([
                    "gh", "api", "-X", "POST",
                    "-H", "Accept: application/vnd.github+json",
                    f"/repos/{os.environ.get('GITHUB_REPOSITORY', 'Footloose9/federated-repo-manager')}/issues",
                    "-f", f"title=[UNRESOLVED] Federated reconciliation: {corr}",
                    "-f", f"body=Federated reconciliation detected drift for correlation `{corr}` in repository **{repo}**.\n\n**Details:**\n- Expected SHA: {expected_sha}\n- Actual SHA: {actual_sha}\n- Expected conclusion: {expected_conc}\n- Actual conclusion: {actual_conc}\n- Notes: {notes}\n\n**Receipt:** `{r.get('ref', '')}`\n\n*First detected at {datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')}*",
                    "-f", 'labels=["federation","unresolved","reconciliation"]'
                ], check=False)

    elif args.mode == "close":
        for r in report.get("results", []):
            if r.get("status") != "RESOLVED":
                continue
            corr = r.get("correlation_id", "unknown")
            
            existing = subprocess.run(
                ["gh", "api", "-H", "Accept: application/vnd.github+json",
                 f"/repos/{os.environ.get('GITHUB_REPOSITORY', 'Footloose9/federated-repo-manager')}/issues",
                 "--jq", f".[] | select(.title | contains(\"{corr}\")) | .number"],
                capture_output=True, text=True, timeout=30
            )
            if existing.returncode == 0 and existing.stdout.strip():
                issue_num = existing.stdout.strip()
                subprocess.run([
                    "gh", "api", "-X", "PATCH",
                    "-H", "Accept: application/vnd.github+json",
                    f"/repos/{os.environ.get('GITHUB_REPOSITORY', 'Footloose9/federated-repo-manager')}/issues/{issue_num}",
                    "-f", "state=closed",
                    "-f", f"body=✅ **Resolved**: Reconciliation confirmed for correlation `{corr}`.\n\nExpected and actual state now match.\n\n*Resolved at {datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')}*"
                ], check=False)

if __name__ == "__main__":
    import os
    from datetime import datetime, timezone
    main()