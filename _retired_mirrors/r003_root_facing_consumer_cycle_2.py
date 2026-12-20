"""Run one bounded Root-facing consumer cycle in fresh local processes."""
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
R016 = ROOT / "work" / "ROOT_PARALLEL_LANE_E_R016_PINNED_CONSUMER_R001_20261107_E5C8D4A7" / "R002_EXACT_R016" / "receipts" / "R013_K8_LOCAL_DEVELOPMENT_CYCLE_RECEIPT.json"
OUT = Path(os.environ.get(
    "ROOT_R003_OUTPUT",
    str(ROOT / "work" / "ROOT_FIRST_FUNCTIONAL_CYCLE_R003_20261107"),
))
SCHEMA = "BG_ROOT_FACING_LOCAL_CONSUMER_R003_V1"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def result(response: dict[str, Any]) -> dict[str, Any]:
    if "error" in response:
        raise RuntimeError(response["error"])
    return response["result"]


def main() -> int:
    if OUT.exists():
        raise RuntimeError(f"OUTPUT_ALREADY_EXISTS:{OUT}")
    if not R016.is_file():
        raise RuntimeError("R016_SOURCE_UNAVAILABLE")
    OUT.mkdir(parents=True)
    state = OUT / "state"
    workspace = state / "effect-workspace"

    proc_env = dict(os.environ)
    proc_env.pop("OPENAI_API_KEY", None)
    proc_env.pop("OPENAI_API_BASE", None)
    proc_env["ROOT_PB_UNAVAILABLE_FOR_TEST"] = "1"
    proc = subprocess.Popen(
        [sys.executable, "-B", str(SRC / "root_facing_consumer_adapter.py"), "--state", str(state)],
        cwd=str(REPO), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=proc_env,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        def exchange(request: dict[str, Any]) -> dict[str, Any]:
            proc.stdin.write(json.dumps(request, sort_keys=True) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("CONSUMER_EOF")
            return json.loads(line)
        initialized = result(exchange({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}}))
        live_token = initialized["session_token"]
        unauth = exchange({"jsonrpc": "2.0", "id": 10.5, "method": "root_local_status", "params": {"session_token": "forged"}})
        if "error" not in unauth or "UNAUTHENTICATED_ROOT_CONSUMER_SESSION" not in unauth["error"]["message"]:
            raise RuntimeError("UNAUTHENTICATED_REFUSAL_NOT_PROVEN")
        submitted_result = result(exchange({"jsonrpc": "2.0", "id": 11, "method": "root_local_objective_submit", "params": {
            "session_token": live_token,
            "objective": "ROOT_NUCLEUS:R003 bounded Root consumer cycle",
            "relative_path": "root-cycle/r003-live.txt",
            "content": "root-facing-consumer-r003\n",
        }}))
        executed_result = result(exchange({"jsonrpc": "2.0", "id": 12, "method": "root_local_select_execute", "params": {"session_token": live_token}}))
        replay = exchange({"jsonrpc": "2.0", "id": 12.5, "method": "root_local_select_execute", "params": {"session_token": live_token}})
        if "error" not in replay or "NO_ELIGIBLE_ROOT_WORK" not in replay["error"]["message"]:
            raise RuntimeError("REPLAY_REFUSAL_NOT_PROVEN")
        status_result = result(exchange({"jsonrpc": "2.0", "id": 13, "method": "root_local_status", "params": {"session_token": live_token}}))
        task_id = submitted_result["task_id"]
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait(timeout=15)

    # Use a direct fresh-process invocation for the readback request with a
    # token generated in the same process.
    env = dict(os.environ)
    env.pop("OPENAI_API_KEY", None)
    env.pop("OPENAI_API_BASE", None)
    env["ROOT_PB_UNAVAILABLE_FOR_TEST"] = "1"
    cold = subprocess.run(
        [sys.executable, "-B", "-c", (
            "import json,sys; sys.path.insert(0,sys.argv[1]); "
            "from pathlib import Path; from root_facing_consumer_adapter import RootFacingConsumer; "
            "c=RootFacingConsumer(Path(sys.argv[2])); t=c.handle({'method':'initialize','params':{}})['session_token']; "
            "print(json.dumps(c.handle({'method':'root_local_readback','params':{'session_token':t,'task_id':sys.argv[3]}}),sort_keys=True))"
        ), str(SRC), str(state), task_id],
        cwd=str(REPO), capture_output=True, text=True, check=True, env=env, timeout=15,
    )
    cold_read_result = json.loads(cold.stdout)
    checkpoint = {
        "schema": "BG_ROOT_FIRST_FUNCTIONAL_CYCLE_R003_V1",
        "classification": "OWNER_LOCAL_FUNCTIONAL_NONAUTHORITATIVE",
        "consumer_id": initialized["consumer_id"],
        "consumer_surface": initialized["methods"],
        "selected_live_runtime": False,
        "transport_donor": initialized["transport_donor"],
        "root_mission": initialized["mission"],
        "r016_source_sha256": sha256(R016),
        "task_id": task_id,
        "submitted": submitted_result,
        "executed": executed_result,
        "status_projection": status_result,
        "cold_readback": cold_read_result,
        "pb_available": False,
        "provider_calls": 0,
        "root_native_acceptance": False,
        "authority_effect": "NONE",
        "protected_effects": [],
        "notes": [
            "R043 source is a pinned transport donor only; its live release was not modified.",
            "The disposable test issuer key is persisted solely for owner-local candidate recovery.",
            "PB, tunnel and cloud-provider access were not required for this cycle.",
        ],
    }
    checkpoint_path = OUT / "R003_ROOT_FACING_CONSUMER_CHECKPOINT.json"
    checkpoint_path.write_text(json.dumps(checkpoint, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({
        "checkpoint": str(checkpoint_path),
        "task_id": task_id,
        "receipt_id": executed_result["receipt_id"],
        "ack_digest": executed_result["ack_digest"],
        "cold_status": cold_read_result["status"],
        "checkpoint_sha256": sha256(checkpoint_path),
        "state_db_sha256": sha256(state / "TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
