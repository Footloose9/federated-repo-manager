"""Additive metadata change only to isolated private plugin v0.3.0 candidate."""
from pathlib import Path
import json

root=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work"
          r"\ROOT_PLUGIN_MCP_NATIVE_DEV_R001_ISOLATED")
description=("Bounded sovereign Root observation and M055-qualified owner-local "
             "candidate workspace create, revision-checked file write and hash "
             "verification. Protected Root writes and independent remote caller "
             "authentication remain unavailable.")
long_description=("Original Root M001 read-only status plus four working M055/R041/M054 "
                  "native owner-local disposable developer-workspace operations. "
                  "No general machine control, protected Root/PB mutation, remote "
                  "caller attestation, or Desktop Commander replacement.")
prompt=("Check the bounded Original Root and current Project Brain. Use the actual "
        "native M055 owner-local MCP methods for approved candidate workspace "
        "create/write/hash readback when exposed; use connected Desktop Commander "
        "for other qualified reversible work. Never infer Root issuer/lease authority "
        "from Windows access; independently verify every effect.")
for name in ("plugin.json",".codex-plugin/plugin.json"):
    file=root/name
    m=json.loads(file.read_text(encoding="utf-8-sig"))
    assert m.get("version")=="0.2.3"
    assert m.get("name")=="blueprint-genesis-root-connector"
    m["version"]="0.3.0"
    m["description"]=description
    m["keywords"]=sorted(set(m.get("keywords",[])+[
       "candidate-write","owner-local-native","revision-checked","m055-broker"
    ]))
    ext=(m.get("extensions") or {}).get("com.openai") if name=="plugin.json" else m
    assert ext is not None
    ui=ext["interface"]
    ui["defaultPrompt"]=prompt
    ui["longDescription"]=long_description
    ui["shortDescription"]="Bounded Root status and native owner-local candidate writes"
    file.write_bytes((json.dumps(m,sort_keys=True,indent=2)+"\n").encode("utf-8"))
    assert json.loads(file.read_text())["version"]=="0.3.0"
print("ROOT_PLUGIN_MCP_MANIFESTS_PATCHED=2")
