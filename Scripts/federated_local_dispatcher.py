#!/usr/bin/env python3
"""
Local Federated Repo Manager Dispatcher

Runs the same GitHub Actions locally via `act` and dispatches to GitHub for external sync.
This is the Yin-Yang bridge: same Actions, same logic, two targets (local + GitHub).
"""
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]  # FabricaUltima (Scripts/ -> parents[1])
FRM_DIR = REPO_ROOT / "federated-repo-manager"
ENGINE_STATE = REPO_ROOT / "engine_state"
APPROVALS_LOG = ENGINE_STATE / "approvals.jsonl"

# Secrets for local signing (in production, use secure secret store)
ADMISSION_SECRET = os.environ.get("FEDERATION_ADMISSION_SECRET", "local-dev-secret-change-in-production").encode()
EVIDENCE_SECRET = os.environ.get("FEDERATION_EVIDENCE_SECRET", "local-dev-evidence-secret-change-in-production").encode()


def log_approval(action: str, subject: str, details: Dict):
    """Record every external mutation for audit."""
    ENGINE_STATE.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "action": action,
        "subject": subject,
        "details": details,
        "approved_by": os.environ.get("USER", "unknown")
    }
    with open(APPROVALS_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def issue_admission_token(intent: str, target_repo: str, correlation_id: str, sub: str = "local-owner") -> str:
    """Issue HS256 admission token (15 min TTL)."""
    import base64, hmac, hashlib
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "iss": "federated-repo-manager",
        "aud": target_repo,
        "sub": sub,
        "repo": target_repo,
        "intent": intent,
        "correlation_id": correlation_id,
        "exp": int(time.time()) + 900,  # 15 min
        "iat": int(time.time())
    }
    header_b64 = base64.urlsafe_b64encode(json.dumps(header, separators=(",", ":")).encode()).decode().rstrip("=")
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    signing_input = f"{header_b64}.{payload_b64}".encode()
    sig = base64.urlsafe_b64encode(hmac.new(ADMISSION_SECRET, signing_input, hashlib.sha256).digest()).decode().rstrip("=")
    return f"{header_b64}.{payload_b64}.{sig}"


def run_act(workflow: str, event_type: str, client_payload: Dict, secrets: Optional[Dict] = None) -> subprocess.CompletedProcess:
    """Run a GitHub Actions workflow locally via `act`."""
    # Write event file
    event_file = FRM_DIR / f".act-event-{event_type}.json"
    event = {
        "event_type": event_type,
        "client_payload": client_payload,
        "repository": {"full_name": "Footloose9/federated-repo-manager"},
        "sender": {"login": "Footloose9"}
    }
    event_file.write_text(json.dumps(event, indent=2))

    # Prepare secrets
    secret_args = []
    default_secrets = {
        "FEDERATION_ADMISSION_SECRET": ADMISSION_SECRET.decode(),
        "FEDERATION_EVIDENCE_SECRET": EVIDENCE_SECRET.decode(),
        "GITHUB_TOKEN": os.environ.get("GITHUB_TOKEN", "local-dev-token"),
        "WEBHOOK_SECRET": os.environ.get("WEBHOOK_SECRET", "local-dev-webhook-secret")
    }
    if secrets:
        default_secrets.update(secrets)
    for k, v in default_secrets.items():
        secret_args.extend(["-s", f"{k}={v}"])

    # Run act
    cmd = [
        "act", workflow,
        "--eventpath", str(event_file),
        "--container-architecture", "linux/amd64",
        "--reuse",  # reuse containers for speed
        *secret_args
    ]
    print(f"[DISPATCHER] Running: {' '.join(cmd)}")
    from Core.stream_run import run_stream
    result = run_stream(cmd, cwd=FRM_DIR, text=True, idle_timeout=300.0)
    
    # Clean up event file
    event_file.unlink(missing_ok=True)
    
    return result


def dispatch_to_github(event_type: str, client_payload: Dict) -> subprocess.CompletedProcess:
    """Dispatch repository_dispatch to GitHub for external sync."""
    # Write full request body to temp file for gh api
    import tempfile
    body = {"event_type": event_type, "client_payload": client_payload}
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(body, f)
        payload_file = f.name
    
    try:
        cmd = [
            "gh", "api", "-X", "POST",
            "-H", "Accept: application/vnd.github+json",
            "/repos/Footloose9/federated-repo-manager/dispatches",
            "--input", payload_file
        ]
        print(f"[DISPATCHER] GitHub dispatch: {event_type}")
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(payload_file)


def run_canary_slice(slice_id: str, repo_name: str, local_paths: List[str], intent: str = "contribute"):
    """Run a canary slice through the full Federated Repo Manager pipeline via GitHub dispatch."""
    correlation_id = str(uuid.uuid4())
    print(f"\n{'='*60}")
    print(f"CANARY SLICE: {slice_id} | REPO: {repo_name} | CORRELATION: {correlation_id}")
    print(f"{'='*60}")

    # 1. GITHUB DISCOVER
    print(f"\n[1/5] DISCOVER → {repo_name} (via GitHub dispatch)")
    discover_payload = {
        "repo_url": f"https://github.com/Footloose9/{repo_name}",
        "intent": "local_canary",
        "correlation_id": correlation_id
    }
    result = dispatch_to_github("discover", discover_payload)
    if result.returncode != 0:
        print(f"[ERROR] Discover dispatch failed: {result.stderr}")
        return False
    print(f"[OK] Discover dispatched to GitHub")

    # 2. GITHUB EVALUATE
    print(f"\n[2/5] EVALUATE → {repo_name} (via GitHub dispatch)")
    owner, repo = "Footloose9", repo_name
    evaluate_payload = {
        "owner": owner,
        "repo": repo,
        "intent": "local_canary",
        "correlation_id": correlation_id
    }
    result = dispatch_to_github("evaluate", evaluate_payload)
    if result.returncode != 0:
        print(f"[ERROR] Evaluate dispatch failed: {result.stderr}")
        return False
    print(f"[OK] Evaluate dispatched to GitHub")

    # 3. GITHUB ADMIT
    print(f"\n[3/5] ADMIT → {repo_name} (via GitHub dispatch)")
    admit_payload = {
        "owner": owner,
        "repo": repo,
        "action": "clone",
        "correlation_id": correlation_id
    }
    result = dispatch_to_github("admit", admit_payload)
    if result.returncode != 0:
        print(f"[ERROR] Admit dispatch failed: {result.stderr}")
        return False
    print(f"[OK] Admit dispatched to GitHub")

    # 4. LOCAL CONTRIBUTION PREP
    print(f"\n[4/5] CONTRIBUTION PREP → {slice_id}")
    for path in local_paths:
        full_path = REPO_ROOT / path
        if not full_path.exists():
            print(f"[WARN] Path not found: {path}")
        else:
            print(f"[OK] Path exists: {path}")
    
    token = issue_admission_token("contribute", f"Footloose9/{repo_name}", correlation_id)
    print(f"[OK] Admission token issued for contribution")

    # 5. HUMAN APPROVAL GATE
    print(f"\n[5/5] APPROVAL GATE → {slice_id}")
    print(f"    Correlation ID: {correlation_id}")
    print(f"    Slice: {slice_id}")
    print(f"    Paths: {local_paths}")
    print(f"    Token: {token[:50]}...")
    print(f"    >>> HUMAN REVIEW REQUIRED <<<")
    print(f"    Watch GitHub Actions for discover/evaluate/admit workflows")
    print(f"    Run leakage scan, tests, then approve to proceed to draft PR")
    
    log_approval("canary_contribution_requested", slice_id, {
        "correlation_id": correlation_id,
        "repo": repo_name,
        "paths": local_paths,
        "token_issued": True,
        "dispatched_to_github": True
    })
    
    return True


def main():
    if len(sys.argv) < 2:
        print("Usage: python local_dispatcher.py <command> [args...]")
        print("Commands:")
        print("  canary <slice_id> <repo_name> <path1> [path2...]  - Run canary slice through full pipeline")
        print("  discover <repo_url> [intent]                       - Trigger local discover")
        print("  evaluate <owner> <repo> [intent]                   - Trigger local evaluate")
        print("  admit <owner> <repo> <action>                      - Trigger local admit")
        print("  dispatch <event_type> <payload_json>               - Dispatch to GitHub")
        print("  token <intent> <target_repo> <correlation_id>      - Issue admission token")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "canary":
        if len(sys.argv) < 5:
            print("Usage: canary <slice_id> <repo_name> <path1> [path2...]")
            sys.exit(1)
        slice_id = sys.argv[2]
        repo_name = sys.argv[3]
        paths = sys.argv[4:]
        run_canary_slice(slice_id, repo_name, paths)

    elif cmd == "discover":
        if len(sys.argv) < 3:
            print("Usage: discover <repo_url> [intent]")
            sys.exit(1)
        url = sys.argv[2]
        intent = sys.argv[3] if len(sys.argv) > 3 else "discover"
        result = run_act("discover.yml", "discover", {"repo_url": url, "intent": intent})
        print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)

    elif cmd == "evaluate":
        if len(sys.argv) < 4:
            print("Usage: evaluate <owner> <repo> [intent]")
            sys.exit(1)
        owner, repo = sys.argv[2], sys.argv[3]
        intent = sys.argv[4] if len(sys.argv) > 4 else "evaluate"
        result = run_act("evaluate.yml", "evaluate", {"owner": owner, "repo": repo, "intent": intent})
        print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)

    elif cmd == "admit":
        if len(sys.argv) < 5:
            print("Usage: admit <owner> <repo> <action>")
            sys.exit(1)
        owner, repo, action = sys.argv[2], sys.argv[3], sys.argv[4]
        result = run_act("admit.yml", "admit", {"owner": owner, "repo": repo, "action": action})
        print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)

    elif cmd == "dispatch":
        if len(sys.argv) < 4:
            print("Usage: dispatch <event_type> <payload_json>")
            sys.exit(1)
        event_type = sys.argv[2]
        payload = json.loads(sys.argv[3])
        result = dispatch_to_github(event_type, payload)
        print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)

    elif cmd == "token":
        if len(sys.argv) < 5:
            print("Usage: token <intent> <target_repo> <correlation_id>")
            sys.exit(1)
        intent, target_repo, corr_id = sys.argv[2], sys.argv[3], sys.argv[4]
        token = issue_admission_token(intent, target_repo, corr_id)
        print(token)

    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    main()
