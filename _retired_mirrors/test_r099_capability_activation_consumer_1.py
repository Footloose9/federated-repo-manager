from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from greenfield_root import canonical, connection, digest
from root_facing_consumer_adapter import ConsumerRefused, RootFacingConsumer
import root_native_trust_gap_projection_r001 as trust_gap
from target_capability_activation import EXPECTED, R006_SOURCE


class R099CapabilityActivationConsumerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="r099-capability-consumer-")
        self.state = Path(self.temp.name) / "state"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _consumer(self) -> tuple[RootFacingConsumer, str]:
        consumer = RootFacingConsumer(self.state)
        token = consumer.handle({"method": "initialize", "params": {}})["session_token"]
        return consumer, token

    def test_selected_consumer_activation_projection_and_trace_gap(self) -> None:
        consumer, token = self._consumer()
        result = consumer.handle({
            "method": "root_local_capability_activate",
            "params": {"session_token": token, "capability_id": "FABRICA_R006_CONSUMER"},
        })
        activation = result["activation"]
        self.assertEqual(activation["status"], "OWNER_LOCAL_CAPABILITY_ACTIVATED")
        self.assertFalse(activation["native_acceptance"])
        self.assertEqual(result["activation_projection"]["count"], 1)
        self.assertEqual(
            result["root_hud_projection"]["root_local_cycle"]["trace_gap"]["status"],
            "OPEN_OWNER_LOCAL_NOT_NATIVE",
        )
        read = consumer.handle({
            "method": "root_local_capability_read",
            "params": {"session_token": token, "activation_id": activation["activation"]["activation_id"]},
        })
        self.assertEqual(read["retrieval"]["status"], "COLD_CAPABILITY_ACTIVATION_VERIFIED")
        self.assertFalse(read["retrieval"]["native_acceptance"])

    def test_capability_activation_is_bound_into_learning_and_trace_projection(self) -> None:
        consumer, token, activation_id = self._activation("FABRICA_R006_CONSUMER")
        projection = consumer.handle({
            "method": "root_local_capability_learning_read",
            "params": {"session_token": token, "activation_id": activation_id},
        })["capability_learning_projection"]
        self.assertEqual(projection["status"], "PASS_OWNER_LOCAL_CAPABILITY_CAUSAL_LEARNING_LINK")
        self.assertEqual(len(projection["causal_links"]), 4)
        self.assertEqual(projection["learning"]["status"], "OWNER_LOCAL_LEARNING_READBACK")
        self.assertEqual(projection["trace_gap"]["status"], "PASS_BOUNDED_SCOPE")
        self.assertFalse(projection["native_acceptance"])
        self.assertEqual(projection["authority_effect"], "NONE")

    def test_capability_learning_projection_rejects_unknown_activation(self) -> None:
        consumer, token = self._consumer()
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_ACTIVATION_NOT_FOUND"):
            consumer.handle({
                "method": "root_local_capability_learning_read",
                "params": {"session_token": token,
                           "activation_id": "TARGET_CAPABILITY_ACTIVATION:UNKNOWN"},
            })

    def test_root_native_trust_gap_is_bound_without_asserting_authority(self) -> None:
        consumer, token = self._consumer()
        result = consumer.handle({
            "method": "root_local_native_trust_gap_read",
            "params": {"session_token": token},
        })["native_trust_gap"]
        self.assertEqual(result["status"], "PASS_OWNER_LOCAL_NATIVE_TRUST_GAP_BOUND")
        self.assertEqual(result["first_unmet_predicate"],
                         "G1_NONEXPORTABLE_M001_ISSUER_CUSTODY_VERIFIED")
        self.assertEqual(result["remaining_chain"], [
            "G1_NONEXPORTABLE_M001_ISSUER_CUSTODY_VERIFIED",
            "G2B_PROTECTED_EXACT_HEAD_CAS_OFFHOST",
            "G4_NATIVE_REGISTRAR_ATOMIC_ADOPTION_AND_COLD_READBACK",
        ])
        self.assertEqual(result["next_human_gate"]["name"],
                         "QUALIFY_NAMED_REAL_PROTECTED_HEAD_API")
        self.assertFalse(result["next_human_gate"]["actionable"])
        self.assertFalse(result["native_root_acceptance"])
        self.assertEqual(result["native_librarian_ack"], "NOT_ESTABLISHED")

    def test_root_native_trust_gap_rejects_contract_drift(self) -> None:
        consumer, token = self._consumer()
        with patch.object(trust_gap, "CONTRACT_SHA256", "0" * 64):
            with self.assertRaisesRegex(ConsumerRefused, "R118_TRUST_GAP_SOURCE_DRIFT:CONTRACT"):
                consumer.handle({
                    "method": "root_local_native_trust_gap_read",
                    "params": {"session_token": token},
                })

    def test_status_exposes_native_trust_gap_without_accepting_authority(self) -> None:
        consumer, token = self._consumer()
        status = consumer.handle({
            "method": "root_local_status",
            "params": {"session_token": token},
        })
        self.assertEqual(
            status["native_trust_gap"]["first_unmet_predicate"],
            "G1_NONEXPORTABLE_M001_ISSUER_CUSTODY_VERIFIED",
        )
        self.assertEqual(status["native_trust_gap"]["native_librarian_ack"],
                         "NOT_ESTABLISHED")
        self.assertFalse(status["root_native_acceptance"])

    def test_status_exposes_learning_authority_gap_without_native_ack(self) -> None:
        consumer, token = self._consumer()
        status = consumer.handle({
            "method": "root_local_status",
            "params": {"session_token": token},
        })
        gap = status["learning_authority_gap"]
        self.assertEqual(gap["first_unmet_predicate"],
                         "C04_SELECTED_RECEIVER_EVIDENCE_UNAVAILABLE")
        self.assertEqual(gap["learning_catalog"]["native_learning_status"],
                         "NOT_SUBMITTED")
        self.assertEqual(gap["native_librarian_ack"], "NOT_ESTABLISHED")
        self.assertFalse(gap["native_acceptance"])

    def test_replay_is_idempotent_and_shadow_librarian_is_refused(self) -> None:
        consumer, token = self._consumer()
        request = {
            "method": "root_local_capability_activate",
            "params": {"session_token": token, "capability_id": "FABRICA_R008_GRAPH_PROJECTION"},
        }
        first = consumer.handle(request)
        second = consumer.handle(request)
        self.assertFalse(first["activation"]["activation"]["idempotent"])
        self.assertTrue(second["activation"]["activation"]["idempotent"])
        self.assertEqual(first["activation"]["activation"]["activation_id"], second["activation"]["activation"]["activation_id"])
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_NOT_SELECTED_FOR_ACTIVATION"):
            consumer.handle({
                "method": "root_local_capability_activate",
                "params": {"session_token": token, "capability_id": "M060_LIBRARIAN_SHADOW_CANDIDATE"},
            })

    def test_wrong_identity_and_unknown_activation_fail_closed(self) -> None:
        consumer, token = self._consumer()
        with self.assertRaisesRegex(ConsumerRefused, "UNAUTHENTICATED_ROOT_CONSUMER_SESSION"):
            consumer.handle({
                "method": "root_local_capability_activate",
                "params": {"session_token": "forged", "capability_id": "FABRICA_R006_CONSUMER"},
            })
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_ACTIVATION_NOT_FOUND"):
            consumer.handle({
                "method": "root_local_capability_read",
                "params": {"session_token": token, "activation_id": "TARGET_CAPABILITY_ACTIVATION:UNKNOWN"},
            })

    def _activation(self, capability_id: str = "FABRICA_R006_CONSUMER") -> tuple[RootFacingConsumer, str, str]:
        consumer, token = self._consumer()
        activation_id = consumer.handle({
            "method": "root_local_capability_activate",
            "params": {"session_token": token, "capability_id": capability_id},
        })["activation"]["activation"]["activation_id"]
        return consumer, token, activation_id

    def _read(self, consumer: RootFacingConsumer, token: str, activation_id: str) -> dict:
        return consumer.handle({
            "method": "root_local_capability_read",
            "params": {"session_token": token, "activation_id": activation_id},
        })

    def test_r100_unissued_row_is_rejected_without_event(self) -> None:
        consumer, token = self._consumer()
        db = consumer.runtime.db
        activation_id = "TARGET_CAPABILITY_ACTIVATION:R100_UNISSUED"
        result = {"authority_effect": "NONE", "native_acceptance": False}
        with connection(db) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "INSERT INTO capability_activations(activation_id,capability_id,source_sha256,result_json,result_digest,classification,consumer_identity,effect_scope,authority_effect,native_acceptance) VALUES(?,?,?,?,?,?,?,?,?,0)",
                (activation_id, "FABRICA_R006_CONSUMER", "0" * 64, canonical(result), digest(canonical(result)), "OWNER_LOCAL_CONSUMED", "R100_FORGED", "R100_FORGED", "NONE"),
            )
            con.commit()
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_ISSUANCE_EVENT_MISSING_OR_DUPLICATED"):
            self._read(consumer, token, activation_id)

    def test_r100_unissued_shadow_row_is_rejected_as_unselected(self) -> None:
        consumer, token = self._consumer()
        db = consumer.runtime.db
        activation_id = "TARGET_CAPABILITY_ACTIVATION:R100_SHADOW"
        result = {"authority_effect": "NONE", "native_acceptance": False}
        with connection(db) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "INSERT INTO capability_activations(activation_id,capability_id,source_sha256,result_json,result_digest,classification,consumer_identity,effect_scope,authority_effect,native_acceptance) VALUES(?,?,?,?,?,?,?,?,?,0)",
                (activation_id, "M060_LIBRARIAN_SHADOW_CANDIDATE", "0" * 64, canonical(result), digest(canonical(result)), "OWNER_LOCAL_CONSUMED", "R100_FORGED", "R100_FORGED", "NONE"),
            )
            con.commit()
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_NOT_SELECTED_FOR_ACTIVATION"):
            self._read(consumer, token, activation_id)

    def test_r100_source_hash_mutation_is_rejected(self) -> None:
        consumer, token, activation_id = self._activation()
        with connection(consumer.runtime.db) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE capability_activations SET source_sha256=? WHERE activation_id=?", ("F" * 64, activation_id))
            con.commit()
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_SOURCE_DIGEST_MISMATCH"):
            self._read(consumer, token, activation_id)

    def test_r100_consumer_and_scope_mutation_is_rejected(self) -> None:
        consumer, token, activation_id = self._activation("FABRICA_R008_GRAPH_PROJECTION")
        with connection(consumer.runtime.db) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE capability_activations SET consumer_identity=?,effect_scope=? WHERE activation_id=?", ("R100_FORGED_CONSUMER", "R100_FORGED_SCOPE", activation_id))
            con.commit()
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_CLASSIFICATION_OR_SCOPE_MISMATCH"):
            self._read(consumer, token, activation_id)

    def test_r100_duplicate_issuance_event_is_rejected(self) -> None:
        consumer, token, activation_id = self._activation()
        with connection(consumer.runtime.db) as con:
            con.execute("BEGIN IMMEDIATE")
            payload = con.execute(
                "SELECT payload_json FROM events WHERE event_type=? AND payload_json LIKE ?",
                ("TARGET_CAPABILITY_CONSUMER_ACTIVATED_OWNER_LOCAL", "%" + activation_id + "%"),
            ).fetchone()[0]
            consumer.runtime.store._append_event(
                con, "TARGET_CAPABILITY_CONSUMER_ACTIVATED_OWNER_LOCAL", json.loads(payload)
            )
            con.commit()
        with self.assertRaisesRegex(ConsumerRefused, "CAPABILITY_ISSUANCE_EVENT_MISSING_OR_DUPLICATED"):
            self._read(consumer, token, activation_id)

    def test_r100_independent_stdlib_cold_reader_accepts_only_bound_state(self) -> None:
        consumer, token, activation_id = self._activation()
        del token
        code = r'''
import hashlib, json, sqlite3, sys
db, activation_id, source_path, source_sha, consumer, scope = sys.argv[1:]
def canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
def sha(value):
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(raw).hexdigest().upper()
if sha(open(source_path, "rb").read()) != source_sha:
    raise SystemExit("SOURCE_PIN_MISMATCH")
con = sqlite3.connect("file:" + db + "?mode=ro", uri=True)
try:
    con.execute("PRAGMA query_only=ON")
    con.execute("BEGIN")
    row = con.execute("SELECT activation_id,capability_id,source_sha256,result_json,result_digest,classification,consumer_identity,effect_scope,authority_effect,native_acceptance FROM capability_activations WHERE activation_id=?", (activation_id,)).fetchone()
    if row is None or row[0] != activation_id:
        raise SystemExit("ACTIVATION_ROW_MISSING")
    if row[1] != "FABRICA_R006_CONSUMER" or row[2] != source_sha or row[5] != "OWNER_LOCAL_CONSUMED" or row[6] != consumer or row[7] != scope or row[8] != "NONE" or row[9] != 0:
        raise SystemExit("ACTIVATION_BINDING_MISMATCH")
    result = json.loads(row[3])
    if canon(result) != row[3] or sha(row[3]) != row[4] or result.get("authority_effect") != "NONE" or result.get("native_acceptance") is not False:
        raise SystemExit("RESULT_INTEGRITY_MISMATCH")
    events = con.execute("SELECT event_id,event_type,payload_json,previous_digest,event_digest FROM events ORDER BY sequence").fetchall()
    previous = "0" * 64
    matches = []
    for event_id,event_type,payload_json,previous_digest,event_digest in events:
        payload = json.loads(payload_json)
        if canon(payload) != payload_json or previous_digest != previous or event_digest != sha(canon({"previous_digest":previous_digest,"event_type":event_type,"payload":payload})) or event_id != "TARGET_EVENT:" + event_digest:
            raise SystemExit("EVENT_CHAIN_INVALID")
        previous = event_digest
        if event_type == "TARGET_CAPABILITY_CONSUMER_ACTIVATED_OWNER_LOCAL" and payload.get("activation_id") == activation_id:
            matches.append(payload)
    if len(matches) != 1:
        raise SystemExit("ISSUANCE_MEMBERSHIP_INVALID")
    expected_event = {"activation_id":activation_id,"capability_id":"FABRICA_R006_CONSUMER","result_digest":row[4],"consumer_identity":consumer,"authority_effect":"NONE","native_acceptance":False}
    if matches[0] != expected_event:
        raise SystemExit("EVENT_RELATION_INVALID")
    source = {"path":source_path,"sha256":source_sha,"bytes":__import__("os").path.getsize(source_path)}
    basis = {"capability_id":"FABRICA_R006_CONSUMER","source":source,"consumer":consumer,"result":result}
    if activation_id != "TARGET_CAPABILITY_ACTIVATION:" + sha(canon(basis))[:32]:
        raise SystemExit("ACTIVATION_ID_INVALID")
    print(json.dumps({"status":"PASS_INDEPENDENT_STDLIB_COLD_RETRIEVAL","activation_id":activation_id}, sort_keys=True))
finally:
    con.close()
'''
        env = {
            key: value for key, value in os.environ.items()
            if not key.upper().startswith(("OPENAI_", "ANTHROPIC_", "AWS_", "AZURE_"))
            and not key.upper().endswith(("_API_KEY", "_PASSWORD", "_SECRET", "_TOKEN"))
        }
        run = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code, str(consumer.runtime.db), activation_id,
             str(R006_SOURCE), EXPECTED["FABRICA_R006_CONSUMER"],
             "EXISTING_R006_ROADMAP_LEARNING_HUD_CONSUMER",
             "READ_ONLY_SOURCE_BOUND_PROJECTION"],
            capture_output=True, text=True, check=True, timeout=30, env=env,
        )
        self.assertEqual(json.loads(run.stdout)["status"], "PASS_INDEPENDENT_STDLIB_COLD_RETRIEVAL")

    def test_actual_jsonl_consumer_cold_retrieves_activation(self) -> None:
        consumer, token = self._consumer()
        activation = consumer.handle({
            "method": "root_local_capability_activate",
            "params": {"session_token": token, "capability_id": "FABRICA_R006_CONSUMER"},
        })["activation"]["activation"]["activation_id"]
        env = {key: value for key, value in os.environ.items() if not key.upper().startswith(("OPENAI_", "ANTHROPIC_", "AWS_", "AZURE_")) and not key.upper().endswith(("_API_KEY", "_PASSWORD", "_SECRET", "_TOKEN"))}
        child = subprocess.Popen(
            [sys.executable, "-B", str(SRC / "root_facing_consumer_adapter.py"), "--state", str(self.state)],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        try:
            assert child.stdin is not None and child.stdout is not None
            child.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n")
            child.stdin.flush()
            init_record = json.loads(child.stdout.readline())
            child_init = init_record["result"]
            child.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "root_local_capability_read", "params": {"session_token": child_init["session_token"], "activation_id": activation}}) + "\n")
            child.stdin.flush()
            read_record = json.loads(child.stdout.readline())
            self.assertEqual(read_record["result"]["retrieval"]["status"], "COLD_CAPABILITY_ACTIVATION_VERIFIED")
        finally:
            if child.stdin is not None:
                child.stdin.close()
            child.wait(timeout=15)
            if child.returncode != 0:
                stderr = child.stderr.read() if child.stderr is not None else ""
                self.fail(f"cold JSONL consumer exited {child.returncode}: {stderr}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
