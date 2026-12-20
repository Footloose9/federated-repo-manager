"""Exercise the R004 Root-facing custody consumer in fresh local processes."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

ROOT = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain")
REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
R016 = REPO / "evidence" / "R013_K8_LOCAL_DEVELOPMENT_CYCLE_RECEIPT.json"
R016_SHA256 = "25E2CC8880824198695605A01CDE3532B349654300AD89594D4B2713C798D280"
OUT = Path(os.environ.get("ROOT_R004_OUTPUT", str(REPO / "runs" / "R004_ROOT_LOCAL_CYCLE")))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def run_session(state: Path, name: str, content: str, relative_path: str) -> dict[str, Any]:
    env = dict(os.environ)
    env.pop("OPENAI_API_KEY", None)
    env.pop("OPENAI_API_BASE", None)
    env["ROOT_PB_UNAVAILABLE_FOR_TEST"] = "1"
    requests = []
    proc = subprocess.Popen(
        [sys.executable, "-B", str(SRC / "root_facing_consumer_adapter.py"), "--state", str(state)],
        cwd=str(REPO), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=env,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None

        def exchange(method: str, params: dict[str, Any]) -> dict[str, Any]:
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": len(requests) + 1, "method": method, "params": params}, sort_keys=True) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError(f"CONSUMER_EOF:{name}")
            response = json.loads(line)
            requests.append(response)
            return response

        initialized = exchange("initialize", {})["result"]
        token = initialized["session_token"]
        unauth = exchange("root_local_status", {"session_token": "FORGED_SESSION"})
        if "error" not in unauth or "UNAUTHENTICATED_ROOT_CONSUMER_SESSION" not in unauth["error"]["message"]:
            raise RuntimeError(f"UNAUTHENTICATED_REFUSAL_NOT_PROVEN:{name}")
        submitted = exchange("root_local_objective_submit", {
            "session_token": token,
            "objective": f"ROOT_NUCLEUS:R004 custody {name}",
            "relative_path": relative_path,
            "content": content,
        })["result"]
        executed = exchange("root_local_select_execute", {"session_token": token})["result"]
        status = exchange("root_local_status", {"session_token": token})["result"]
        replay = exchange("root_local_select_execute", {"session_token": token})
        if "error" not in replay or "NO_ELIGIBLE_ROOT_WORK" not in replay["error"]["message"]:
            raise RuntimeError(f"REPLAY_REFUSAL_NOT_PROVEN:{name}")
        return {"initialized": initialized, "submitted": submitted, "executed": executed, "status": status, "replay": replay}
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait(timeout=15)
        if proc.returncode != 0:
            stderr = proc.stderr.read() if proc.stderr is not None else ""
            raise RuntimeError(f"CONSUMER_EXIT_{proc.returncode}:{name}:{stderr[:300]}")


def cold_readback(state: Path, task_ids: list[str]) -> list[dict[str, Any]]:
    env = dict(os.environ)
    env.pop("OPENAI_API_KEY", None)
    env.pop("OPENAI_API_BASE", None)
    env["ROOT_PB_UNAVAILABLE_FOR_TEST"] = "1"
    code = (
        "import json,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
        "from root_facing_consumer_adapter import RootFacingConsumer; "
        "c=RootFacingConsumer(Path(sys.argv[2])); t=c.handle({'method':'initialize','params':{}})['session_token']; "
        "print(json.dumps([c.handle({'method':'root_local_readback','params':{'session_token':t,'task_id':x}}) for x in sys.argv[3:]],sort_keys=True))"
    )
    run = subprocess.run(
        [sys.executable, "-B", "-c", code, str(SRC), str(state), *task_ids],
        cwd=str(REPO), capture_output=True, text=True, check=True, env=env, timeout=15,
    )
    return json.loads(run.stdout)


def main() -> int:
    if OUT.exists():
        raise RuntimeError(f"OUTPUT_ALREADY_EXISTS:{OUT}")
    if not R016.is_file() or R016.is_symlink():
        raise RuntimeError("R016_SOURCE_UNAVAILABLE")
    if sha256(R016) != R016_SHA256:
        raise RuntimeError("R016_SOURCE_DIGEST_DRIFT")
    OUT.mkdir(parents=True)
    state = OUT / "state"
    first = run_session(state, "A", "r004-owner-effect-a\n", "root-cycle/r004-a.txt")
    second = run_session(state, "B", "r004-owner-effect-b\n", "root-cycle/r004-b.txt")
    task_ids = [first["submitted"]["task_id"], second["submitted"]["task_id"]]
    cold = cold_readback(state, task_ids)
    if [item["status"] for item in cold] != ["COLD_OWNER_LOCAL_VERIFIED", "COLD_OWNER_LOCAL_VERIFIED"]:
        raise RuntimeError("COLD_READBACK_NOT_VERIFIED")
    safe_sessions = []
    for session in (first, second):
        redacted = dict(session)
        redacted["initialized"] = {key: value for key, value in session["initialized"].items()
                                  if key != "session_token"}
        safe_sessions.append(redacted)
    checkpoint = {
        "schema": "BG_ROOT_FIRST_FUNCTIONAL_CYCLE_R004_V1",
        "classification": "OWNER_LOCAL_FUNCTIONAL_NONAUTHORITATIVE",
        "consumer_id": first["initialized"]["consumer_id"],
        "consumer_surface": first["initialized"]["methods"],
        "selected_live_runtime": False,
        "transport_donor": first["initialized"]["transport_donor"],
        "r016_source_sha256": sha256(R016),
        "sessions": safe_sessions,
        "ephemeral_session_tokens_redacted": True,
        "cold_readbacks": cold,
        "pb_available": False,
        "provider_calls": 0,
        "root_native_acceptance": False,
        "authority_effect": "NONE",
        "protected_effects": [],
        "lock_hardening": "R011_OWNER_LOCK_IDENTITY_BOUND_RELEASE",
        "notes": [
            "Both tasks were selected from persisted Root-local work, not passed directly into execution.",
            "Each task has a distinct task identity, claim identity, destination scope and effect receipt.",
            "The disposable test issuer and candidate Store are owner-local evidence only; no Root/PB protected state changed.",
            "PB, the tunnel, cloud credentials and provider access were not required.",
        ],
    }
    checkpoint_path = OUT / "R004_ROOT_EFFECT_CUSTODY_CHECKPOINT.json"
    checkpoint_path.write_text(json.dumps(checkpoint, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({
        "checkpoint": str(checkpoint_path),
        "checkpoint_sha256": sha256(checkpoint_path),
        "task_ids": task_ids,
        "receipt_ids": [first["executed"]["receipt_id"], second["executed"]["receipt_id"]],
        "claim_ids": [first["executed"]["claim_id"], second["executed"]["claim_id"]],
        "cold_statuses": [item["status"] for item in cold],
        "state_db_sha256": sha256(state / "TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
