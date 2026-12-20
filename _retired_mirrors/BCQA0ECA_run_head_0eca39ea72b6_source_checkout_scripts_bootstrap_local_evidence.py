"""Offline, one-time local evidence bootstrap.

The frozen bytes are deliberately excluded from Git. This utility imports
an owner-supplied local directory only if every source matches the exact
bundled manifest pin, refuses replacing a different revision and makes no
network/native Root/PB calls.
"""
from __future__ import annotations
import argparse, json, os, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
import target_evidence_import as e

NATIVE_FIXTURE_SHA="EB7B7CF4CD43280643355B85C45056A2008831A435438B9264C7C180781B4A79"

def copy_pinned(source:Path,destination:Path,expected:str)->None:
    if not source.is_file() or source.is_symlink() or destination.is_symlink():
        raise RuntimeError("SOURCE_OR_DESTINATION_NOT_REGULAR")
    data=source.read_bytes()
    if e.digest(data)!=expected:
        raise RuntimeError("LOCAL_PIN_MISMATCH:"+source.name)
    if destination.exists():
        if e.digest(destination.read_bytes())!=expected:
            raise RuntimeError("EXISTING_DESTINATION_REVISION_CONFLICT:"+destination.name)
        return
    with destination.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if e.digest(destination.read_bytes())!=expected:
        raise RuntimeError("DESTINATION_COLD_HASH_MISMATCH:"+destination.name)

def main():
    parser=argparse.ArgumentParser(description="Install local hash-pinned evidence (not Git tracked)")
    parser.add_argument("--frozen-source-dir",required=True,type=Path)
    parser.add_argument("--native-observation",type=Path)
    args=parser.parse_args()
    origin=args.frozen_source_dir
    if not origin.is_dir() or origin.is_symlink():
        raise RuntimeError("FROZEN_SOURCE_DIRECTORY_INVALID")
    evidence=e.verify_bundle_manifest()
    target=ROOT/"data/frozen"
    if target.exists() and target.is_symlink():
        raise RuntimeError("DESTINATION_DIR_SYMLINK_REFUSED")
    target.mkdir(parents=True,exist_ok=True)
    received=[]
    for row in evidence["sources"]:
        name=row["id"]+".json"
        copy_pinned(origin/name,target/name,row["sha256"])
        received.append({"source_id":row["id"],"sha256":e.digest((target/name).read_bytes())})
    if args.native_observation:
        native=args.native_observation
        value=json.loads(native.read_text(encoding="utf-8"))
        if (value.get("schema")!="BG_P3_READ_ONLY_NATIVE_SHADOW_OBSERVATION_R001"
            or value.get("authority_effect")!="NONE"):
            raise RuntimeError("NATIVE_FIXTURE_INVALID")
        target_native=ROOT/"data/native"
        if target_native.exists() and target_native.is_symlink():
            raise RuntimeError("NATIVE_DESTINATION_SYMLINK")
        target_native.mkdir(exist_ok=True)
        copy_pinned(native,target_native/"R003_P3_NATIVE_READ_ONLY_OBSERVATION.json",NATIVE_FIXTURE_SHA)
    print(json.dumps({"status":"OWNER_LOCAL_FROZEN_INPUTS_VERIFIED","files":received,
        "native_fixture":bool(args.native_observation),
        "git_tracking":"EXCLUDED_BY_GITIGNORE",
        "authority_effect":"NONE","network_calls":0},indent=2))

if __name__=="__main__":
    main()
