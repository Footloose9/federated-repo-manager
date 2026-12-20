"""Run one real owner-local C04 intake through the selected R003 consumer."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
OUT = Path(os.environ.get(
    "ROOT_C04_R003_OUTPUT",
    r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_C04_R003_OPERATIONAL_INTEGRATION_20261108",
))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def call(proc: subprocess.Popen[str], request: dict) -> dict:
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps(request, sort_keys=True) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("C04_CONSUMER_EOF")
    response = json.loads(line)
    if "error" in response:
        raise RuntimeError(response["error"]["message"])
    return response["result"]


def run_process(state: Path):
    env = dict(os.environ)
    env.pop("OPENAI_API_KEY", None)
    env.pop("OPENAI_API_BASE", None)
    return subprocess.Popen(
        [sys.executable, "-B", str(SRC / "root_facing_consumer_adapter.py"), "--state", str(state)],
        cwd=str(REPO), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, env=env,
    )


def main() -> int:
    if OUT.exists():
        raise RuntimeError(f"OUTPUT_ALREADY_EXISTS:{OUT}")
    OUT.mkdir(parents=True)
    state = OUT / "state"
    proc = run_process(state)
    try:
        initialized = call(proc, {"method": "initialize", "params": {}})
        accepted = call(proc, {
            "method": "root_local_c04_intake",
            "params": {
                "session_token": initialized["session_token"],
                "objective": "ROOT_NUCLEUS:C04 R003 operational integration",
            },
        })
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait(timeout=15)

    task_id = accepted["task_id"]
    proc = run_process(state)
    try:
        fresh = call(proc, {"method": "initialize", "params": {}})
        cold = call(proc, {
            "method": "root_local_c04_readback",
            "params": {"session_token": fresh["session_token"], "task_id": task_id},
        })
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait(timeout=15)

    db = state / "TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"
    con = sqlite3.connect(db)
    try:
        effect = accepted["receiver"]["effect"]
        stored_json = con.execute(
            "SELECT receipt_json FROM owner_local_receipts WHERE receipt_id=?",
            (effect["effect_receipt_id"],),
        ).fetchone()[0]
        ack_count = con.execute(
            "SELECT COUNT(*) FROM c04_owner_local_receiver_acks WHERE task_id=?", (task_id,)
        ).fetchone()[0]
    finally:
        con.close()
    stored_receipt = json.loads(stored_json)
    effect_path = state / "c04-effect-workspace" / stored_receipt["relative_path"]
    if not effect_path.is_file() or sha(effect_path) != stored_receipt["content_sha256"]:
        raise RuntimeError("C04_EFFECT_DIGEST_MISMATCH")
    if ack_count != 1:
        raise RuntimeError("C04_ACK_CARDINALITY_INVALID")

    checkpoint = {
        "schema": "BG_ROOT_C04_R003_SELECTED_CONSUMER_OPERATIONAL_CHECKPOINT_V1",
        "classification": "OWNER_LOCAL_NONCANONICAL",
        "consumer_id": accepted["consumer_id"],
        "receiver_id": accepted["receiver_id"],
        "lifecycle_owner": accepted["lifecycle_owner"],
        "task_id": task_id,
        "submission_status": accepted["submission"]["status"],
        "acceptance_status": accepted["status"],
        "ack": accepted["receiver"]["ack"],
        "cold_readback": cold["receiver"],
        "effect_relative_path": stored_receipt["relative_path"],
        "effect_sha256": sha(effect_path),
        "effect_receipt_id": effect["effect_receipt_id"],
        "ack_count_for_task": ack_count,
        "native_librarian_ack": "NOT_ESTABLISHED",
        "native_acceptance": False,
        "authority_effect": "NONE",
        "pb_ready_work_consulted": False,
        "provider_calls": 0,
        "protected_effects": 0,
        "source_refs": {
            "r012_artifact_sha256": accepted["submission"]["source_sha256"],
            "r013_binding_sha256": accepted["submission"]["binding_sha256"],
        },
        "selected_source_head": subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip(),
        "rollback": "DISPOSABLE_STATE_DIRECTORY_REMOVABLE; selected source and protected state unchanged",
    }
    out = OUT / "R003_C04_SELECTED_CONSUMER_CHECKPOINT.json"
    out.write_text(json.dumps(checkpoint, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "checkpoint": str(out),
        "checkpoint_sha256": sha(out),
        "task_id": task_id,
        "ack_id": accepted["receiver"]["ack"]["ack_id"],
        "ack_digest": accepted["receiver"]["ack"]["ack_digest"],
        "effect_sha256": sha(effect_path),
        "cold_status": cold["receiver"]["status"],
        "native_librarian_ack": "NOT_ESTABLISHED",
        "authority_effect": "NONE",
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
