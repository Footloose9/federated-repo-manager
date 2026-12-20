from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
MODULE = ROOT / "root_operational_self_awareness_projection_r003.py"


def cold_run() -> dict:
    raw = subprocess.check_output(
        [sys.executable, "-I", "-B", str(MODULE)],
        cwd=str(ROOT),
        text=True,
    )
    return json.loads(raw)


def main() -> int:
    first = cold_run()
    second = cold_run()
    assert first["schema"] == "ROOT_OPERATIONAL_SELF_AWARENESS_PROJECTION_R003"
    assert first["status"] == "PASS"
    assert first["same_facts_digest"] is True
    assert first["semantic_digest_contract"]["observation_identity_is_semantic"] is False
    assert first["facts"]["facts_digest"] == second["facts"]["facts_digest"]
    assert first["semantic_digest_contract"]["observation_identity"] != second[
        "semantic_digest_contract"
    ]["observation_identity"]
    assert first["selector_observation"]["status"] == "PASS"
    assert first["selector_observation"]["operation"] == "root_artifact_metadata_read"
    assert first["selector_observation"]["data"]["name"] == "owned_canary.md"
    assert "content" not in first["selector_observation"]["data"]
    assert first["qualification"]["WINDOWS_DEV_QUALIFIED"] is True
    assert first["qualification"]["ROOT_DEV_SELECTOR_CALLABLE"] is True
    assert first["qualification"]["AUTHENTICATED_REMOTE_CANDIDATE"] is False
    assert first["qualification"]["REMOTE_READ_CALLABLE"] is False
    assert first["qualification"]["ROOT_NATIVE_PARITY_ACCEPTED"] is False
    assert first["qualification"]["REMOTE_ROOT_PARITY_ACCEPTED"] is False
    assert first["remote_disposition"]["remote_invocation"] == "NOT_INVOKED_UNQUALIFIED_CALLER"
    assert first["remote_disposition"]["replay_custody"]["qualified_cross_process"] is False
    assert first["root_native_currentness"] == "NOT_ESTABLISHED"
    assert first["authority_effect"] == "NONE"
    assert first["protected_store_mutation"] is False
    print("ROOT_OPERATIONAL_SELF_AWARENESS_PROJECTION_R003_TEST_PASS")
    print(f"semantic_facts_digest={first['facts']['facts_digest']}")
    print(
        "observation_identities_distinct="
        f"{first['semantic_digest_contract']['observation_identity'] != second['semantic_digest_contract']['observation_identity']}"
    )
    print("remote_invocation=NOT_INVOKED_UNQUALIFIED_CALLER")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
