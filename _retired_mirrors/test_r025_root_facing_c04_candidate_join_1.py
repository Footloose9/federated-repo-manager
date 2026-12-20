"""End-to-end owner-local C04 candidate join through the Root-facing consumer."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from root_c04_effect_owner_resolver_candidate import (
    ACTIVE,
    ATTESTATION_SCHEMA,
    BOUND_FIELDS,
    SNAPSHOT_SCHEMA,
    canonical,
)
from root_c04_owner_local_receiver_candidate import (
    ARTIFACT_SOURCE_SHA256,
    BINDING_SOURCE_SHA256,
    CAPABILITY,
    DESTINATION_ID,
    RECEIVER_ID,
)
from root_facing_consumer_adapter import ConsumerRefused
from root_facing_c04_candidate_consumer import RootFacingC04CandidateConsumer


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _sign(key: Ed25519PrivateKey, payload: dict) -> str:
    return _b64(key.sign(canonical(payload)))


class RootFacingC04CandidateJoinTests(unittest.TestCase):
    def _evidence(self, task_id: str) -> tuple[dict, str, dict]:
        now = datetime.now(timezone.utc)
        issued = (now - timedelta(seconds=30)).isoformat().replace("+00:00", "Z")
        expires = (now + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
        registrar = Ed25519PrivateKey.generate()
        owner = Ed25519PrivateKey.generate()
        registrar_public = _b64(registrar.public_key().public_bytes_raw())
        owner_public = _b64(owner.public_key().public_bytes_raw())
        source_sha = hashlib.sha256(
            (SRC / "root_c04_owner_local_receiver_candidate.py").read_bytes()
        ).hexdigest().upper()
        bound = {
            "receiver_id": RECEIVER_ID,
            "task_id": task_id,
            "effect_owner_id": "EFFECT_OWNER:R025_DISPOSABLE_OWNER",
            "process_id": os.getpid(),
            "process_creation_time": issued,
            "release_id": "R024_CANDIDATE_ROOT_FACING_JOIN",
            "release_manifest_sha256": "A" * 64,
            "executing_source_sha256": source_sha,
            "command_line_sha256": "B" * 64,
            "runtime_generation": "ROOT_LOCAL_GENERATION_R025",
            "destination_id": DESTINATION_ID,
            "capability": CAPABILITY,
            "grant_id": "GRANT:R025:C04:" + task_id,
            "grant_scope": "C04_METADATA_RECEIVE:ONE_OWNER_LOCAL_EFFECT",
            "ack_store_id": "TARGET_DISPOSABLE_ROOT_RUNTIME:R025",
        }
        payload = {
            **bound,
            "status": ACTIVE,
            "revoked": False,
            "issued_at_utc": issued,
            "expires_at_utc": expires,
            "nonce": "R025-NONCE-" + task_id[-12:],
            "effect_owner_issuer_id": "ISSUER:R025_DISPOSABLE_OWNER",
            "effect_owner_anchor_digest": "C" * 64,
            "effect_owner_public_key_b64": owner_public,
        }
        snapshot = {
            "schema": SNAPSHOT_SCHEMA,
            "source_kind": "CANDIDATE_REGISTRAR_SNAPSHOT",
            "native_registration": False,
            "registrar_public_key_b64": registrar_public,
            "payload": payload,
            "registrar_signature_b64": _sign(registrar, payload),
        }
        receiver_record = {
            **bound,
            "evidence_origin": "SELECTED_EFFECT_OWNER",
            "authenticated_by_effect_owner": True,
            "selected": True,
            "revoked": False,
            "attestation": {
                "schema": ATTESTATION_SCHEMA,
                "payload": bound,
                "signature_b64": _sign(owner, bound),
            },
        }
        return snapshot, registrar_public, receiver_record

    def _start_process(self, state: Path) -> subprocess.Popen[str]:
        env = os.environ.copy()
        env.pop("OPENAI_API_KEY", None)
        env.pop("OPENAI_API_BASE", None)
        return subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-B",
                str(SRC / "root_facing_c04_candidate_consumer.py"),
                "--state",
                str(state),
            ],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )

    def _rpc(self, process: subprocess.Popen[str], request_id: int, method: str, params: dict) -> dict:
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}) + "\n")
        process.stdin.flush()
        line = process.stdout.readline()
        self.assertTrue(line, "candidate consumer process returned no response")
        response = json.loads(line)
        self.assertEqual(response.get("id"), request_id)
        self.assertNotIn("error", response)
        return response["result"]

    def test_real_consumer_effect_and_cold_readback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="root-r025-c04-join-") as raw:
            state = Path(raw)
            process = self._start_process(state)
            try:
                initialized = self._rpc(process, 1, "initialize", {})
                token = initialized["session_token"]
                self.assertIn("root_local_c04_candidate_execute", initialized["methods"])
                submitted = self._rpc(
                    process,
                    2,
                    "root_local_c04_candidate_submit",
                    {"session_token": token, "objective": "ROOT_NUCLEUS:R025_C04_CONSUMER_JOIN"},
                )
                task_id = submitted["submission"]["task_id"]
                snapshot, registrar_public, receiver_record = self._evidence(task_id)
                accepted = self._rpc(
                    process,
                    3,
                    "root_local_c04_candidate_execute",
                    {
                        "session_token": token,
                        "task_id": task_id,
                        "snapshot": snapshot,
                        "registrar_public_key_b64": registrar_public,
                        "receiver_record": receiver_record,
                    },
                )
            finally:
                assert process.stdin is not None
                process.stdin.close()
                process.wait(timeout=10)
                self.assertEqual(process.returncode, 0, process.stderr.read() if process.stderr else "")
            self.assertEqual(accepted["status"], "OWNER_LOCAL_C04_CANDIDATE_EFFECT_ACCEPTED")
            self.assertFalse(accepted["native_acceptance"])
            self.assertEqual(accepted["authority_effect"], "NONE")
            self.assertEqual(
                accepted["candidate_join"]["operation"]["ack"]["status"],
                "RECEIVER_ACK_COMMITTED_OWNER_LOCAL",
            )
            effect_path = state / "c04-effect-workspace" / "root-cycle" / "c04-r012" / "D6EE611B35F84564930BEE2F.json"
            self.assertTrue(effect_path.is_file())

            cold_process = self._start_process(state)
            try:
                cold_init = self._rpc(cold_process, 4, "initialize", {})
                cold = self._rpc(
                    cold_process,
                    5,
                    "root_local_c04_readback",
                    {"session_token": cold_init["session_token"], "task_id": task_id},
                )
            finally:
                assert cold_process.stdin is not None
                cold_process.stdin.close()
                cold_process.wait(timeout=10)
                self.assertEqual(cold_process.returncode, 0, cold_process.stderr.read() if cold_process.stderr else "")
            self.assertEqual(cold["receiver"]["status"], "COLD_OWNER_LOCAL_RECEIVER_ACK_PASS")
            self.assertEqual(cold["receiver"]["task_id"], task_id)
            self.assertFalse(cold["native_acceptance"])

    def test_consumer_refuses_tampered_candidate_scope_before_effect(self) -> None:
        with tempfile.TemporaryDirectory(prefix="root-r025-c04-negative-") as raw:
            state = Path(raw)
            consumer = RootFacingC04CandidateConsumer(state)
            token = consumer.handle({"method": "initialize"})["session_token"]
            submitted = consumer.handle({
                "method": "root_local_c04_candidate_submit",
                "params": {"session_token": token, "objective": "ROOT_NUCLEUS:R025_C04_TAMPER_REFUSAL"},
            })
            task_id = submitted["submission"]["task_id"]
            snapshot, registrar_public, receiver_record = self._evidence(task_id)
            receiver_record["capability"] = "C04_UNAUTHORIZED_CAPABILITY"
            with self.assertRaisesRegex(ConsumerRefused, "C04_BOUND_FIELD_MISMATCH:capability"):
                consumer.handle({
                    "method": "root_local_c04_candidate_execute",
                    "params": {
                        "session_token": token,
                        "task_id": task_id,
                        "snapshot": snapshot,
                        "registrar_public_key_b64": registrar_public,
                        "receiver_record": receiver_record,
                    },
                })
            self.assertFalse((state / "c04-effect-workspace").exists() and any(
                (state / "c04-effect-workspace").rglob("*.json")
            ))


if __name__ == "__main__":
    unittest.main(verbosity=2)
