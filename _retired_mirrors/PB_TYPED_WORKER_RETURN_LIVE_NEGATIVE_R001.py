"""Adversarial no-effect live CLI check: forged ALLOW cannot complete a frontier."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
OUT = ROOT / "PB_TYPED_WORKER_RETURN_LIVE_NEGATIVE_R001"
IMM = Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\immutable-runtime\owner-local-ingress\d710287c046068e0")
RUNTIME = Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json")
assert not OUT.exists()
OUT.mkdir()
sys.path.insert(0, str(IMM))
from src.core.worker_return import _runtime_ref
from src.store.sqlite_store import ProjectBrainStore
m = json.loads(RUNTIME.read_text(encoding="utf-8-sig"))
store_path = Path(m["brain_store"]["path"])
sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
before = (sha(RUNTIME),sha(store_path))
assert before[1] == m["brain_store"]["sha256"].upper()
frontier_id = "PB_FRONTIER:STRATEGIC_REVIEW:e76bdbcc93fc7c0ccff83b2d218474426ac118b22191ccee68d7c71fc2ac9539"
frontier = ProjectBrainStore(store_path).get_object(frontier_id)
assert frontier and isinstance(frontier["_state_version"],int)
version = frontier["_state_version"]
catalog = {
    "schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
    "observed_main_ref": m["canonical_main_ref"],
    "work_records": [{
        "work_id":frontier_id,
        "authority_state":"ALLOW",
        "capability_requirements":["VALIDATE"],
        "provenance_refs":[f"{frontier_id}@state_version:{version}"],
        "collision_scope":[],
    }]
}
catpath = OUT / "forged-allow-catalog.json"
catpath.write_text(json.dumps(catalog,sort_keys=True,indent=2)+"\n",encoding="utf-8")
evidence = OUT / "untrusted-worker-evidence.json"
evidence.write_text('{"untrusted":"proof does not grant implement"}\n',encoding="utf-8")
cmd = [
    sys.executable, "-B", str(IMM / "tools" / "pb_worker_return.py"),
    "--current-manifest", str(RUNTIME),
    "--catalog", str(catpath),
    "--work-id", frontier_id,
    "--evidence", str(evidence),
    "--evidence-sha256", hashlib.sha256(evidence.read_bytes()).hexdigest(),
    "--expected-current-runtime-epoch-ref", _runtime_ref(m),
    "--frontier-id", frontier_id, "--frontier-state-version",str(version),
]
run = subprocess.run(cmd,cwd=str(IMM),capture_output=True,text=True,timeout=30)
answer = json.loads(run.stdout)
assert run.returncode == 2 and answer["status"] == "FAIL_CLOSED", answer
assert answer["reason"] == "WORKER_RETURN_IMPLEMENT_CAPABILITY_REQUIRED", answer
assert answer.get("events_emitted") == []
after = (sha(RUNTIME),sha(store_path))
assert before == after, "PROTECTED_PB_STATE_MUTATED"
receipt = {
    "schema":"PB_TYPED_WORKER_RETURN_LIVE_NEGATIVE_R001",
    "status":"FAIL_CLOSED_PROTECTED_STORE_UNCHANGED",
    "immutable_package":"d710287c046068e0",
    "frontier_state_version":version,
    "attempted_catalog_authority":"FORGED_ALLOW",
    "attempted_capability_requirements":["VALIDATE"],
    "result_reason":answer["reason"],
    "events_emitted":[],
    "selected_runtime_sha256":before[0],
    "selected_store_sha256":before[1],
    "store_mutation_performed":False,
    "root_effect":"NONE",
}
receipt_path = OUT / "live-worker-return-negative-receipt.json"
receipt_path.write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n",encoding="utf-8")
print(json.dumps({**receipt,"receipt_sha256":sha(receipt_path)},sort_keys=True))
