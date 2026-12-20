"""Read-only live owner-local token and grant qualification probe."""
import json
import sys
from pathlib import Path
sys.path.insert(0, r"C:\Users\iamhu\OpenClaw\project-brain-control-plane")
from src.security.windows_owner_local_auth import attest_current_windows_owner, qualify_live_retrieve_grants
manifest = Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json")
binding = Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\PB_LOCAL_HIVE_CATALOG_BINDING.json")
m = json.loads(manifest.read_text(encoding="utf-8-sig"))
identity = attest_current_windows_owner(runtime_manifest_path=manifest,catalog_binding_path=binding)
grant = qualify_live_retrieve_grants(runtime_manifest=m,request_domains=list(m["scope"]["domains"]))
print(json.dumps({"identity":identity,"grants":grant},sort_keys=True))
raise SystemExit(0 if identity["status"] == "PASS" and grant["status"] == "PASS" else 2)
