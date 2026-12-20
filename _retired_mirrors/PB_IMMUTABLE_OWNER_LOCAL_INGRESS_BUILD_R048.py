"""Create an immutable one-shot owner-local PB ingress package.

This does not register a service, provider, Root principal, or worker authority.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import tempfile

SOURCE = Path(r"C:\Users\iamhu\OpenClaw\project-brain-control-plane")
INHERIT = Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\immutable-runtime\hive\2b774d7a2da3d36f")
PARENT = Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\immutable-runtime\owner-local-ingress")
RUNTIME = Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json")
runtime = json.loads(RUNTIME.read_text(encoding="utf-8-sig"))
assert runtime["runtime_epoch_id"] == "PB_RUNTIME_EPOCH:BLUEPRINT_GENESIS:024"
assert hashlib.sha256(RUNTIME.read_bytes()).hexdigest().upper() == "882CD80E717981AEC2FC1194EABC4B82BB46C35E06AEB15CEB9AEED1A9CF146F"
assert hashlib.sha256((INHERIT / "PB_IMMUTABLE_SERVICE_DEPLOYMENT.json").read_bytes()).hexdigest().upper() == "A93801370847871DE1F6FD1A9C077EDE33CFA382438980F5A7C06B9E9E3587DB"
files = {}
for path in INHERIT.rglob("*.py"):
    rel = path.relative_to(INHERIT).as_posix()
    if "__pycache__" not in path.parts:
        files[rel] = (path.read_bytes(), "PREEXISTING_HIVE_IMMUTABLE")
overrides = 0
additions = 0
for folder in ("src", "tools"):
    for path in (SOURCE / folder).rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(SOURCE).as_posix()
        data = path.read_bytes()
        if rel not in files:
            additions += 1
        elif files[rel][0] != data:
            overrides += 1
        files[rel] = (data, "CANONICAL_OWNER_LOCAL_WORKTREE_SNAPSHOT")
assert "src/security/windows_owner_local_auth.py" in files
assert "tools/pb_worker_check_in.py" in files
assert "src/core/hive_catalog_source_guard.py" in files
records = [
    {"path": name, "sha256": hashlib.sha256(data).hexdigest(),
     "source_class": origin}
    for name, (data, origin) in sorted(files.items())
]
bundle_id = hashlib.sha256(
    json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()[:16]
PARENT.mkdir(parents=True, exist_ok=True)
target = PARENT / bundle_id
doc = {
    "schema": "PB_IMMUTABLE_OWNER_LOCAL_INGRESS_DEPLOYMENT_V1",
    "status": "STAGED_QUALIFIED_FOR_OWNER_LOCAL_ONE_SHOT_RETRIEVE_ONLY",
    "deployment_id": bundle_id,
    "source_main_ref": runtime["canonical_main_ref"],
    "source_worktree_not_claimed_canonical_current": True,
    "runtime_epoch_at_build": runtime["runtime_epoch_id"],
    "entrypoint": "tools/pb_worker_check_in.py",
    "files": records,
    "inherited_immutable_hive_id": INHERIT.name,
    "source_overrides": overrides,
    "new_modules": additions,
    "no_daemon_registered": True,
    "no_network_listener_registered": True,
    "worker_return_authorized": False,
    "provider_execution_authorized": False,
    "root_authority_effect": "NONE",
}
if target.exists():
    assert json.loads((target / "PB_IMMUTABLE_OWNER_LOCAL_INGRESS_DEPLOYMENT.json").read_text(encoding="utf-8")) == doc
    assert all(
        hashlib.sha256((target / e["path"]).read_bytes()).hexdigest() == e["sha256"]
        for e in records
    )
    status = "ALREADY_STAGED_COLD_VERIFIED"
else:
    with tempfile.TemporaryDirectory(prefix=".owner-local-ingress-", dir=PARENT) as tmp:
        stage = Path(tmp)
        for rel, (data, _) in sorted(files.items()):
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(data)
        (stage / "PB_IMMUTABLE_OWNER_LOCAL_INGRESS_DEPLOYMENT.json").write_text(
            json.dumps(doc, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
        assert all(
            hashlib.sha256((stage / e["path"]).read_bytes()).hexdigest() == e["sha256"]
            for e in records
        )
        os.replace(stage, target)
    status = "STAGED_COLD_VERIFIED"
print(json.dumps({
    "schema": doc["schema"],
    "status": status,
    "deployment_id": bundle_id,
    "deployment_dir": str(target),
    "entrypoint": str(target / doc["entrypoint"]),
    "file_count": len(records),
    "source_overrides": overrides,
    "new_modules": additions,
    "deployment_manifest_sha256": hashlib.sha256(
        (target / "PB_IMMUTABLE_OWNER_LOCAL_INGRESS_DEPLOYMENT.json").read_bytes()
    ).hexdigest().upper(),
    "execution_performed": False,
    "root_effect": "NONE",
}, sort_keys=True))
