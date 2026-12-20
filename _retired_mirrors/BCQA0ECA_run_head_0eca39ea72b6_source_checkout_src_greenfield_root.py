"""Target-first offline Root vertical slice.

This is a non-authoritative P2 candidate.  It intentionally has no network,
service, PB Store, legacy grant-writer, or protected effect integration.
Every database must be explicitly named TARGET_DISPOSABLE_*.sqlite.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


SCHEMA = "ROOT_TARGET_GREENFIELD_VERTICAL_V1"
IDENTITY = "TEST_ONLY_GREENFIELD_NOT_M001"
SIMULATED_EFFECT = "SIMULATED_NO_EXTERNAL_EFFECT"
TEST_DOMAINS = {"TEST_DOMAIN_A", "TEST_DOMAIN_B"}
TEST_TIME_SOURCE = "TEST_ONLY_DETERMINISTIC_TIME"
EVIDENCE_PROOF_SCHEMA = "BG_TARGET_VERIFIED_EVIDENCE_PROOF_V1"
UNSAFE_FIXTURE_MODE = "UNSAFE_HISTORICAL_TEST_FIXTURE"
VERIFIED_CANDIDATE_MODE = "VERIFIED_SOURCE_BOUND_CANDIDATE"


class TargetError(RuntimeError):
    pass


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: str | bytes) -> str:
    if isinstance(value, str):
        value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest().upper()


def parse_time(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError) as exc:
        raise TargetError("INVALID_TEST_TIME") from exc


def _require_hex_digest(value: str, code: str) -> None:
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdefABCDEF" for c in value):
        raise TargetError(code)


@contextmanager
def connection(path: Path) -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(str(path), timeout=3, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
    finally:
        con.close()


class DisposableStore:
    """Transactional state/history and learning custody for the candidate."""

    def __init__(self, path: Path):
        self.path = Path(path)
        if self.path.suffix.lower() != ".sqlite" or not self.path.name.startswith("TARGET_DISPOSABLE_"):
            raise TargetError("ONLY_NAMED_TARGET_DISPOSABLE_DATABASE_ALLOWED")
        if any(part.lower() in {"project-brain-runtime", "fresh-genesis-v1", "immutable-runtime"} for part in self.path.parts):
            raise TargetError("CANONICAL_RUNTIME_PATH_REFUSED")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise TargetError("DATABASE_REPARSE_OR_SYMLINK_REFUSED")
        with connection(self.path) as con:
            con.execute("BEGIN IMMEDIATE")
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    previous_digest TEXT NOT NULL,
                    event_digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS work(
                    task_id TEXT PRIMARY KEY,
                    domain TEXT NOT NULL,
                    privacy_class TEXT NOT NULL,
                    intent_json TEXT NOT NULL,
                    source_refs_json TEXT NOT NULL,
                    cause_edges_json TEXT NOT NULL,
                    generation TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('PENDING','COMPLETE')),
                    receipt_id TEXT
                );
                CREATE TABLE IF NOT EXISTS authorizations(
                    decision_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL REFERENCES work(task_id),
                    issuer_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    signature_b64 TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('ACTIVE','REVOKED')),
                    UNIQUE(task_id, issuer_id)
                );
                CREATE TABLE IF NOT EXISTS issuer_anchors(
                    anchor_id TEXT PRIMARY KEY,
                    issuer_id TEXT UNIQUE NOT NULL,
                    public_key_b64 TEXT NOT NULL,
                    anchor_digest TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('ACTIVE','REVOKED')),
                    classification TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nonce_registry(
                    issuer_id TEXT NOT NULL,
                    nonce TEXT NOT NULL,
                    decision_id TEXT UNIQUE NOT NULL,
                    PRIMARY KEY(issuer_id, nonce)
                );
                CREATE TABLE IF NOT EXISTS revocation_nonces(
                    issuer_id TEXT NOT NULL,
                    nonce TEXT NOT NULL,
                    decision_id TEXT NOT NULL,
                    PRIMARY KEY(issuer_id, nonce)
                );
                CREATE TABLE IF NOT EXISTS evidence_proofs(
                    proof_id TEXT PRIMARY KEY,
                    generation TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    privacy_class TEXT NOT NULL,
                    effect TEXT NOT NULL,
                    source_refs_json TEXT NOT NULL,
                    proof_digest TEXT UNIQUE NOT NULL,
                    custody_class TEXT NOT NULL,
                    authority_effect TEXT NOT NULL CHECK(authority_effect='NONE')
                );
                CREATE TABLE IF NOT EXISTS receipts(
                    receipt_id TEXT PRIMARY KEY,
                    task_id TEXT UNIQUE NOT NULL REFERENCES work(task_id),
                    effect TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    receipt_digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS learning(
                    task_id TEXT PRIMARY KEY REFERENCES work(task_id),
                    receipt_id TEXT NOT NULL REFERENCES receipts(receipt_id),
                    domain TEXT NOT NULL,
                    privacy_class TEXT NOT NULL,
                    ack_digest TEXT NOT NULL,
                    accepted INTEGER NOT NULL CHECK(accepted=1)
                );
                CREATE TABLE IF NOT EXISTS owner_local_receipts(
                    receipt_id TEXT PRIMARY KEY,
                    receipt_json TEXT NOT NULL,
                    receipt_digest TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('APPLIED','ROLLED_BACK')),
                    authority_effect TEXT NOT NULL CHECK(authority_effect='NONE'),
                    native_acceptance INTEGER NOT NULL CHECK(native_acceptance=0)
                );
                CREATE TABLE IF NOT EXISTS capability_activations(
                    activation_id TEXT PRIMARY KEY,
                    capability_id TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    result_digest TEXT UNIQUE NOT NULL,
                    classification TEXT NOT NULL,
                    consumer_identity TEXT NOT NULL,
                    effect_scope TEXT NOT NULL,
                    authority_effect TEXT NOT NULL CHECK(authority_effect='NONE'),
                    native_acceptance INTEGER NOT NULL CHECK(native_acceptance=0)
                );
                """
            )
            con.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('schema',?)", (SCHEMA,))
            con.commit()

    def _append_event(self, con: sqlite3.Connection, event_type: str, payload: Mapping[str, Any]) -> str:
        previous = con.execute("SELECT event_digest FROM events ORDER BY sequence DESC LIMIT 1").fetchone()
        previous_digest = previous[0] if previous else "0" * 64
        body = canonical({"previous_digest": previous_digest, "event_type": event_type, "payload": payload})
        event_digest = digest(body)
        event_id = "TARGET_EVENT:" + event_digest
        con.execute(
            "INSERT INTO events(event_id,event_type,payload_json,previous_digest,event_digest) VALUES(?,?,?,?,?)",
            (event_id, event_type, canonical(payload), previous_digest, event_digest),
        )
        return event_digest

    def verify_chain(self) -> dict[str, Any]:
        with connection(self.path) as con:
            rows = con.execute("SELECT event_id,event_type,payload_json,previous_digest,event_digest FROM events ORDER BY sequence").fetchall()
        previous = "0" * 64
        for event_id, event_type, body, previous_digest, event_digest in rows:
            expected = digest(canonical({"previous_digest": previous_digest, "event_type": event_type, "payload": json.loads(body)}))
            if previous_digest != previous or expected != event_digest or event_id != "TARGET_EVENT:" + event_digest:
                raise TargetError("EVENT_CHAIN_TAMPERED")
            previous = event_digest
        return {"status": "PASS", "events": len(rows), "last_digest": previous, "authority": "NONE"}

    def record_owner_local_receipt(self, receipt: Mapping[str, Any], *, status: str = "APPLIED") -> dict[str, Any]:
        """Persist an owner-local receipt without making it learning or native authority."""
        required = {
            "schema", "generation", "domain", "privacy_class", "execution_mode",
            "authority_effect", "relative_path", "content_sha256", "target_identity", "created_new",
            "idempotent", "native_acceptance", "receipt_sha256",
        }
        if not isinstance(receipt, Mapping) or set(receipt) != required:
            raise TargetError("OWNER_LOCAL_RECEIPT_FIELDS_INVALID")
        if receipt.get("schema") != "BG_TARGET_OWNER_LOCAL_WORKSPACE_RECEIPT_V2":
            raise TargetError("OWNER_LOCAL_RECEIPT_SCHEMA_INVALID")
        if receipt.get("authority_effect") != "NONE" or receipt.get("native_acceptance") is not False:
            raise TargetError("OWNER_LOCAL_RECEIPT_AUTHORITY_ASSERTION")
        if receipt.get("execution_mode") != "OWNER_LOCAL_CANDIDATE":
            raise TargetError("OWNER_LOCAL_RECEIPT_MODE_INVALID")
        if status not in {"APPLIED", "ROLLED_BACK"}:
            raise TargetError("OWNER_LOCAL_RECEIPT_STATUS_INVALID")
        body = {key: receipt[key] for key in required if key != "receipt_sha256"}
        expected = digest(canonical(body))
        if receipt.get("receipt_sha256") != expected:
            raise TargetError("OWNER_LOCAL_RECEIPT_DIGEST_INVALID")
        receipt_id = "TARGET_OWNER_LOCAL_RECEIPT:" + expected[:32]
        receipt_json = canonical(dict(receipt))
        with connection(self.path) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT receipt_json,receipt_digest,status,authority_effect,native_acceptance FROM owner_local_receipts WHERE receipt_id=?",
                (receipt_id,),
            ).fetchone()
            if row:
                if row[0] != receipt_json or row[1] != expected or row[3:] != ("NONE", 0):
                    raise TargetError("OWNER_LOCAL_RECEIPT_IDENTITY_CONFLICT")
                if row[2] != status:
                    con.rollback()
                    return {"receipt_id": receipt_id, "status": row[2], "idempotent": True, "authority_effect": "NONE", "native_acceptance": False}
                con.commit()
                return {"receipt_id": receipt_id, "status": row[2], "idempotent": True, "authority_effect": "NONE", "native_acceptance": False}
            con.execute(
                "INSERT INTO owner_local_receipts(receipt_id,receipt_json,receipt_digest,status,authority_effect,native_acceptance) VALUES(?,?,?,?,?,0)",
                (receipt_id, receipt_json, expected, status, "NONE"),
            )
            self._append_event(con, "TARGET_OWNER_LOCAL_RECEIPT_RECORDED", {
                "receipt_id": receipt_id, "status": status, "authority_effect": "NONE", "native_acceptance": False,
            })
            con.commit()
        return {"receipt_id": receipt_id, "status": status, "idempotent": False, "authority_effect": "NONE", "native_acceptance": False}

    def update_owner_local_receipt_status(self, receipt_id: str, status: str) -> dict[str, Any]:
        if status not in {"APPLIED", "ROLLED_BACK"}:
            raise TargetError("OWNER_LOCAL_RECEIPT_STATUS_INVALID")
        with connection(self.path) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT status FROM owner_local_receipts WHERE receipt_id=?", (receipt_id,)).fetchone()
            if not row:
                raise TargetError("OWNER_LOCAL_RECEIPT_NOT_FOUND")
            if row[0] == status:
                con.commit()
                return {"receipt_id": receipt_id, "status": status, "idempotent": True, "authority_effect": "NONE", "native_acceptance": False}
            if row[0] != "APPLIED" or status != "ROLLED_BACK":
                raise TargetError("OWNER_LOCAL_RECEIPT_STATUS_TRANSITION_INVALID")
            con.execute("UPDATE owner_local_receipts SET status=? WHERE receipt_id=?", (status, receipt_id))
            self._append_event(con, "TARGET_OWNER_LOCAL_RECEIPT_ROLLED_BACK", {
                "receipt_id": receipt_id, "status": status, "authority_effect": "NONE", "native_acceptance": False,
            })
            con.commit()
        return {"receipt_id": receipt_id, "status": status, "idempotent": False, "authority_effect": "NONE", "native_acceptance": False}

    def retrieve_owner_local_receipt(self, receipt_id: str) -> dict[str, Any]:
        self.verify_chain()
        with connection(self.path) as con:
            row = con.execute(
                "SELECT receipt_json,receipt_digest,status,authority_effect,native_acceptance FROM owner_local_receipts WHERE receipt_id=?",
                (receipt_id,),
            ).fetchone()
        if not row:
            raise TargetError("OWNER_LOCAL_RECEIPT_NOT_FOUND")
        receipt = json.loads(row[0])
        body = {key: receipt[key] for key in receipt if key != "receipt_sha256"}
        if digest(canonical(body)) != row[1] or receipt.get("receipt_sha256") != row[1]:
            raise TargetError("OWNER_LOCAL_RECEIPT_TAMPERED")
        return {
            "receipt_id": receipt_id, "status": row[2], "receipt": receipt,
            "authority_effect": row[3], "native_acceptance": bool(row[4]),
            "learning_acknowledged": False,
        }

    def owner_local_receipt_projection(self) -> dict[str, Any]:
        """Read-only HUD input; never upgrades owner-local custody to native status."""
        self.verify_chain()
        with connection(self.path) as con:
            rows = con.execute(
                "SELECT receipt_id,receipt_json,status,authority_effect,native_acceptance FROM owner_local_receipts ORDER BY receipt_id"
            ).fetchall()
        entries = []
        for row in rows:
            receipt = json.loads(row[1])
            entries.append({
                "receipt_id": row[0],
                "status": row[2],
                "relative_path": receipt.get("relative_path"),
                "content_sha256": receipt.get("content_sha256"),
                "authority_effect": row[3],
                "native_acceptance": bool(row[4]),
                "learning_acknowledged": False,
            })
        return {
            "schema": "TARGET_OWNER_LOCAL_RECEIPT_PROJECTION_V1",
            "status": "OWNER_LOCAL_VERIFIED" if entries else "EMPTY",
            "entries": entries,
            "count": len(entries),
            "authority_effect": "NONE",
            "native_acceptance": False,
            "learning_acknowledged": False,
        }

    def capability_activation_projection(self) -> dict[str, Any]:
        """Read-only projection of source-bound capability consumption."""
        self.verify_chain()
        with connection(self.path) as con:
            rows = con.execute(
                "SELECT activation_id,capability_id,source_sha256,result_digest,classification,consumer_identity,effect_scope,authority_effect,native_acceptance FROM capability_activations ORDER BY activation_id"
            ).fetchall()
        entries = [{
            "activation_id": row[0],
            "capability_id": row[1],
            "source_sha256": row[2],
            "result_digest": row[3],
            "classification": row[4],
            "consumer_identity": row[5],
            "effect_scope": row[6],
            "authority_effect": row[7],
            "native_acceptance": bool(row[8]),
        } for row in rows]
        return {
            "schema": "TARGET_CAPABILITY_ACTIVATION_PROJECTION_V1",
            "status": "OWNER_LOCAL_CONSUMED" if entries else "EMPTY",
            "entries": entries,
            "count": len(entries),
            "authority_effect": "NONE",
            "native_acceptance": False,
        }

    def record_capability_activation(self, activation: Mapping[str, Any]) -> dict[str, Any]:
        """Persist one idempotent, non-authoritative capability result."""
        required = {
            "activation_id", "capability_id", "source_sha256", "result",
            "result_digest", "classification", "consumer_identity",
            "effect_scope", "authority_effect", "native_acceptance",
        }
        if set(activation) != required:
            raise TargetError("CAPABILITY_ACTIVATION_FIELDS_INVALID")
        if activation["authority_effect"] != "NONE" or activation["native_acceptance"] is not False:
            raise TargetError("CAPABILITY_ACTIVATION_AUTHORITY_ASSERTION")
        if not isinstance(activation["source_sha256"], str) or len(activation["source_sha256"]) != 64:
            raise TargetError("CAPABILITY_ACTIVATION_SOURCE_DIGEST_INVALID")
        result_json = canonical(activation["result"])
        expected_digest = digest(result_json)
        if activation["result_digest"] != expected_digest:
            raise TargetError("CAPABILITY_ACTIVATION_RESULT_DIGEST_INVALID")
        with connection(self.path) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT capability_id,source_sha256,result_json,result_digest,classification,consumer_identity,effect_scope,authority_effect,native_acceptance FROM capability_activations WHERE activation_id=?",
                (activation["activation_id"],),
            ).fetchone()
            expected_row = (
                activation["capability_id"], activation["source_sha256"], result_json,
                activation["result_digest"], activation["classification"],
                activation["consumer_identity"], activation["effect_scope"], "NONE", 0,
            )
            if row:
                if tuple(row) != expected_row:
                    raise TargetError("CAPABILITY_ACTIVATION_IDENTITY_CONFLICT")
                con.commit()
                return {
                    "activation_id": activation["activation_id"],
                    "idempotent": True,
                    "authority_effect": "NONE",
                    "native_acceptance": False,
                }
            con.execute(
                "INSERT INTO capability_activations(activation_id,capability_id,source_sha256,result_json,result_digest,classification,consumer_identity,effect_scope,authority_effect,native_acceptance) VALUES(?,?,?,?,?,?,?,?,?,0)",
                (activation["activation_id"], activation["capability_id"], activation["source_sha256"],
                 result_json, activation["result_digest"], activation["classification"],
                 activation["consumer_identity"], activation["effect_scope"], "NONE"),
            )
            self._append_event(con, "TARGET_CAPABILITY_CONSUMER_ACTIVATED_OWNER_LOCAL", {
                "activation_id": activation["activation_id"],
                "capability_id": activation["capability_id"],
                "result_digest": activation["result_digest"],
                "consumer_identity": activation["consumer_identity"],
                "authority_effect": "NONE",
                "native_acceptance": False,
            })
            con.commit()
        return {
            "activation_id": activation["activation_id"],
            "idempotent": False,
            "authority_effect": "NONE",
            "native_acceptance": False,
        }

    def snapshot(self) -> dict[str, Any]:
        self.verify_chain()
        with connection(self.path) as con:
            pending = con.execute("SELECT task_id,domain,status FROM work WHERE status='PENDING' ORDER BY task_id").fetchall()
            completed = con.execute("SELECT task_id,receipt_id FROM receipts ORDER BY task_id").fetchall()
        return {
            "schema": SCHEMA,
            "identity": IDENTITY,
            "authority": "NONE",
            "root_native_accepted": False,
            "pending": [{"task_id": x[0], "domain": x[1], "status": x[2]} for x in pending],
            "completed": [{"task_id": x[0], "receipt_id": x[1]} for x in completed],
            "capability_activations": self.capability_activation_projection(),
            "event_chain": self.verify_chain(),
        }

    def enroll_test_anchor(self, anchor: Mapping[str, Any]) -> None:
        if anchor.get("classification") != "TEST_ONLY_NOT_NATIVE":
            raise TargetError("NATIVE_ANCHOR_ENROLLMENT_NOT_AVAILABLE")
        with connection(self.path) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT anchor_digest,public_key_b64,status FROM issuer_anchors WHERE issuer_id=?", (anchor["issuer_id"],)).fetchone()
            if row:
                if row[0] != anchor["anchor_digest"] or row[1] != anchor["public_key_b64"]:
                    raise TargetError("ANCHOR_IDENTITY_CONFLICT")
                con.commit()
                return
            con.execute(
                "INSERT INTO issuer_anchors(anchor_id,issuer_id,public_key_b64,anchor_digest,status,classification) VALUES(?,?,?,?,?,?)",
                (anchor["anchor_id"], anchor["issuer_id"], anchor["public_key_b64"], anchor["anchor_digest"], "ACTIVE", anchor["classification"]),
            )
            self._append_event(con, "TARGET_TEST_ANCHOR_ENROLLED", {"anchor_id": anchor["anchor_id"], "issuer_id": anchor["issuer_id"], "anchor_digest": anchor["anchor_digest"]})
            con.commit()

    def get_anchor(self, issuer_id: str) -> dict[str, Any] | None:
        with connection(self.path) as con:
            row = con.execute("SELECT * FROM issuer_anchors WHERE issuer_id=?", (issuer_id,)).fetchone()
        return dict(row) if row else None

    def revoke_test_anchor(self, issuer_id: str) -> None:
        with connection(self.path) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE issuer_anchors SET status='REVOKED' WHERE issuer_id=?", (issuer_id,))
            self._append_event(con, "TARGET_TEST_ANCHOR_REVOKED", {"issuer_id": issuer_id})
            con.commit()


class TestIssuer:
    """Disposable Ed25519 issuer used only for candidate tests."""

    def __init__(self, issuer_id: str = "TEST_ISSUER_GREENFIELD_001", *, private_key: Ed25519PrivateKey | None = None):
        self.issuer_id = issuer_id
        self.anchor_id = "TEST_ANCHOR:" + issuer_id
        self._private = private_key or Ed25519PrivateKey.generate()
        self.public_key = self._private.public_key()
        self.revoked = False

    def private_key_bytes(self) -> bytes:
        """Disposable candidate key export; never a Root-native credential."""
        return self._private.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )

    def export_anchor(self) -> dict[str, Any]:
        public_key_b64 = base64.b64encode(self.public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode("ascii")
        anchor_digest = digest(canonical({"anchor_id": self.anchor_id, "issuer_id": self.issuer_id, "public_key_b64": public_key_b64}))
        return {"anchor_id": self.anchor_id, "issuer_id": self.issuer_id, "public_key_b64": public_key_b64, "anchor_digest": anchor_digest, "classification": "TEST_ONLY_NOT_NATIVE"}

    def sign(self, payload: Mapping[str, Any]) -> str:
        if self.revoked:
            raise TargetError("ISSUER_REVOKED")
        return base64.b64encode(self._private.sign(canonical(payload).encode("utf-8"))).decode("ascii")

    def verify(self, payload: Mapping[str, Any], signature_b64: str) -> None:
        if self.revoked:
            raise TargetError("ISSUER_REVOKED")
        try:
            self.public_key.verify(base64.b64decode(signature_b64, validate=True), canonical(payload).encode("utf-8"))
        except Exception as exc:
            raise TargetError("SIGNATURE_INVALID") from exc

    @staticmethod
    def verify_with_public_key(payload: Mapping[str, Any], signature_b64: str, public_key_b64: str) -> None:
        try:
            public_key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64, validate=True))
            public_key.verify(base64.b64decode(signature_b64, validate=True), canonical(payload).encode("utf-8"))
        except Exception as exc:
            raise TargetError("SIGNATURE_INVALID") from exc


class GreenfieldRoot:
    """One-process logical fabric: plan, authorize, execute, learn, project."""

    def __init__(self, store: DisposableStore, *, issuer: TestIssuer, generation: str = "TARGET_GENERATION_001", now_utc: str = "2026-11-05T15:00:00Z"):
        self.store = store
        self.issuer = issuer
        self.generation = generation
        self.now_utc = now_utc
        self.time_source = TEST_TIME_SOURCE
        self.store.enroll_test_anchor(self.issuer.export_anchor())

    def _validate_source_refs(self, source_refs: list[Mapping[str, Any]]) -> None:
        if not source_refs:
            raise TargetError("SOURCE_BOUND_EVIDENCE_REQUIRED")
        for ref in source_refs:
            if not ref.get("source_id"):
                raise TargetError("SOURCE_ID_REQUIRED")
            if ref.get("sha256") is not None:
                _require_hex_digest(ref.get("sha256"), "SOURCE_DIGEST_REQUIRED")
            else:
                _require_hex_digest(ref.get("source_sha256"), "SOURCE_DIGEST_REQUIRED")
                _require_hex_digest(ref.get("record_sha256"), "RECORD_DIGEST_REQUIRED")

    def _validate_evidence_proof(
        self,
        con: sqlite3.Connection,
        proof: Mapping[str, Any],
        *,
        source_refs: list[Mapping[str, Any]],
        domain: str,
        privacy_class: str,
        effect: str,
    ) -> None:
        required = {
            "schema", "proof_id", "proof_digest", "generation", "domain",
            "privacy_class", "effect", "source_refs", "custody_class",
            "factual_truth_independently_verified", "authority_effect",
        }
        if not isinstance(proof, Mapping) or set(proof) != required:
            raise TargetError("EVIDENCE_PROOF_FIELDS_INVALID")
        if proof.get("schema") != EVIDENCE_PROOF_SCHEMA:
            raise TargetError("EVIDENCE_PROOF_SCHEMA_INVALID")
        if proof.get("generation") != self.generation:
            raise TargetError("EVIDENCE_PROOF_GENERATION_MISMATCH")
        if proof.get("domain") != domain or proof.get("privacy_class") != privacy_class or proof.get("effect") != effect:
            raise TargetError("EVIDENCE_PROOF_SCOPE_MISMATCH")
        if proof.get("custody_class") != "HISTORICAL_NONCANONICAL_EVIDENCE_ONLY":
            raise TargetError("EVIDENCE_PROOF_CUSTODY_CLASS_INVALID")
        if proof.get("factual_truth_independently_verified") is not False or proof.get("authority_effect") != "NONE":
            raise TargetError("EVIDENCE_PROOF_AUTHORITY_ASSERTION_INVALID")
        if canonical(proof.get("source_refs")) != canonical(source_refs):
            raise TargetError("EVIDENCE_PROOF_SOURCE_SCOPE_MISMATCH")
        body = {key: proof[key] for key in required if key not in {"proof_id", "proof_digest"}}
        expected_digest = digest(canonical(body))
        expected_id = "TARGET_EVIDENCE_PROOF:" + expected_digest[:32]
        if proof.get("proof_digest") != expected_digest or proof.get("proof_id") != expected_id:
            raise TargetError("EVIDENCE_PROOF_DIGEST_INVALID")
        row = con.execute(
            "SELECT generation,domain,privacy_class,effect,source_refs_json,proof_digest,custody_class,authority_effect "
            "FROM evidence_proofs WHERE proof_id=?",
            (expected_id,),
        ).fetchone()
        if not row or tuple(row) != (
            self.generation, domain, privacy_class, effect, canonical(source_refs),
            expected_digest, proof["custody_class"], "NONE",
        ):
            raise TargetError("EVIDENCE_PROOF_CUSTODY_NOT_FOUND")

    def propose(
        self,
        *,
        domain: str,
        intent: str,
        source_refs: list[Mapping[str, Any]],
        cause_edges: list[Mapping[str, Any]],
        effect: str = SIMULATED_EFFECT,
        privacy_class: str = "TEST_ONLY",
        evidence_proof: Mapping[str, Any] | None = None,
        unsafe_fixture: bool = False,
    ) -> dict[str, Any]:
        if domain not in TEST_DOMAINS or privacy_class != "TEST_ONLY" or effect != SIMULATED_EFFECT:
            raise TargetError("EFFECT_OR_DOMAIN_NOT_QUALIFIED")
        if not isinstance(intent, str) or not intent.strip():
            raise TargetError("INTENT_REQUIRED")
        self._validate_source_refs(source_refs)
        if unsafe_fixture:
            if evidence_proof is not None:
                raise TargetError("UNSAFE_FIXTURE_CANNOT_CARRY_EVIDENCE_PROOF")
            execution_mode = UNSAFE_FIXTURE_MODE
        else:
            if evidence_proof is None:
                raise TargetError("EVIDENCE_PROOF_REQUIRED")
            execution_mode = VERIFIED_CANDIDATE_MODE
        plan = {
            "domain": domain, "privacy_class": privacy_class, "intent": intent.strip(),
            "effect": effect, "source_refs": source_refs, "cause_edges": cause_edges,
            "generation": self.generation, "identity": IDENTITY,
            "execution_mode": execution_mode,
            "evidence_proof": dict(evidence_proof) if evidence_proof is not None else None,
        }
        task_id = "TARGET_TASK:" + digest(canonical(plan))[:32]
        self.store.verify_chain()
        with connection(self.store.path) as con:
            con.execute("BEGIN IMMEDIATE")
            if execution_mode == VERIFIED_CANDIDATE_MODE:
                self._validate_evidence_proof(
                    con, evidence_proof, source_refs=source_refs,
                    domain=domain, privacy_class=privacy_class, effect=effect,
                )
            if con.execute("SELECT 1 FROM work WHERE task_id=?", (task_id,)).fetchone():
                con.commit()
                return {"task_id": task_id, "status": "PENDING", "idempotent": True, "authority": "NONE"}
            con.execute(
                "INSERT INTO work(task_id,domain,privacy_class,intent_json,source_refs_json,cause_edges_json,generation,status) VALUES(?,?,?,?,?,?,?,?)",
                (task_id, domain, privacy_class, canonical(plan), canonical(source_refs), canonical(cause_edges), self.generation, "PENDING"),
            )
            self.store._append_event(con, "TARGET_WORK_PROPOSED", {"task_id": task_id, "source_refs": source_refs, "cause_edges": cause_edges})
            con.commit()
        return {"task_id": task_id, "status": "PENDING", "idempotent": False, "authority": "NONE"}

    def authorize_simulated(self, task_id: str, *, ttl_seconds: int = 60, nonce: str | None = None) -> dict[str, Any]:
        with connection(self.store.path) as con:
            row = con.execute("SELECT domain,privacy_class,intent_json,generation,status FROM work WHERE task_id=?", (task_id,)).fetchone()
        if not row:
            raise TargetError("UNKNOWN_TASK")
        if row[4] != "PENDING":
            raise TargetError("TASK_NOT_PENDING")
        issued = parse_time(self.now_utc)
        expires = datetime.fromtimestamp(issued.timestamp() + ttl_seconds, tz=timezone.utc)
        plan = json.loads(row[2])
        execution_mode = plan.get("execution_mode")
        if execution_mode not in {UNSAFE_FIXTURE_MODE, VERIFIED_CANDIDATE_MODE}:
            raise TargetError("EXECUTION_MODE_INVALID")
        if execution_mode == VERIFIED_CANDIDATE_MODE:
            with connection(self.store.path) as con:
                self._validate_evidence_proof(
                    con, plan.get("evidence_proof"), source_refs=plan["source_refs"],
                    domain=row[0], privacy_class=row[1], effect=SIMULATED_EFFECT,
                )
        nonce = nonce or ("TEST_NONCE:" + uuid.uuid4().hex)
        payload = {
            "schema": "TARGET_TEST_SIGNED_EFFECT_AUTH_V1", "decision_id": "TARGET_DECISION:" + uuid.uuid4().hex,
            "issuer_id": self.issuer.issuer_id, "task_id": task_id, "domain": row[0],
            "privacy_class": row[1], "effect": SIMULATED_EFFECT, "generation": row[3],
            "issued_at_utc": self.now_utc, "expires_at_utc": expires.isoformat().replace("+00:00", "Z"),
            "time_source": self.time_source, "classification": "TEST_ONLY_NOT_NATIVE",
            "execution_mode": plan["execution_mode"],
            "anchor_id": self.issuer.anchor_id, "anchor_digest": self.issuer.export_anchor()["anchor_digest"],
            "nonce": nonce, "capabilities": ["SIMULATED_EXECUTE"],
            "plan_digest": digest(canonical(plan)),
            "source_refs_digest": digest(canonical(plan["source_refs"])),
            "cause_edges_digest": digest(canonical(plan["cause_edges"])),
        }
        signature = self.issuer.sign(payload)
        with connection(self.store.path) as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                con.execute("INSERT INTO nonce_registry(issuer_id,nonce,decision_id) VALUES(?,?,?)", (self.issuer.issuer_id, nonce, payload["decision_id"]))
                con.execute("INSERT INTO authorizations(decision_id,task_id,issuer_id,payload_json,signature_b64,status) VALUES(?,?,?,?,?,?)", (payload["decision_id"], task_id, self.issuer.issuer_id, canonical(payload), signature, "ACTIVE"))
            except sqlite3.IntegrityError as exc:
                raise TargetError("NONCE_REPLAY_OR_DECISION_COLLISION") from exc
            self.store._append_event(con, "TARGET_AUTHORIZATION_ISSUED_TEST_ONLY", {"decision_id": payload["decision_id"], "task_id": task_id, "issuer_id": self.issuer.issuer_id})
            con.commit()
        return {"decision_id": payload["decision_id"], "task_id": task_id, "signature_b64": signature, "classification": "TEST_ONLY_NOT_NATIVE"}

    def _verify_authorization(self, con: sqlite3.Connection, task_id: str) -> dict[str, Any]:
        task = con.execute("SELECT domain,privacy_class,intent_json,generation,status FROM work WHERE task_id=?", (task_id,)).fetchone()
        row = con.execute("SELECT decision_id,payload_json,signature_b64,status FROM authorizations WHERE task_id=? AND issuer_id=?", (task_id, self.issuer.issuer_id)).fetchone()
        if not row or row[3] != "ACTIVE":
            raise TargetError("AUTHORIZATION_MISSING_OR_REVOKED")
        if not task:
            raise TargetError("UNKNOWN_TASK")
        payload = json.loads(row[1])
        anchor = self.store.get_anchor(self.issuer.issuer_id)
        if not anchor or anchor["status"] != "ACTIVE":
            raise TargetError("ISSUER_ANCHOR_REVOKED_OR_MISSING")
        if payload.get("task_id") != task_id or payload.get("generation") != task[3] or payload.get("effect") != SIMULATED_EFFECT:
            raise TargetError("AUTHORIZATION_BINDING_MISMATCH")
        if payload.get("domain") != task[0] or payload.get("privacy_class") != task[1]:
            raise TargetError("AUTHORIZATION_TENANT_BINDING_MISMATCH")
        plan = json.loads(task[2])
        execution_mode = plan.get("execution_mode")
        if execution_mode not in {UNSAFE_FIXTURE_MODE, VERIFIED_CANDIDATE_MODE}:
            raise TargetError("EXECUTION_MODE_INVALID")
        if payload.get("execution_mode") != execution_mode:
            raise TargetError("AUTHORIZATION_EXECUTION_MODE_MISMATCH")
        if execution_mode == VERIFIED_CANDIDATE_MODE:
            self._validate_evidence_proof(
                con, plan.get("evidence_proof"), source_refs=plan["source_refs"],
                domain=task[0], privacy_class=task[1], effect=SIMULATED_EFFECT,
            )
        if payload.get("capabilities") != ["SIMULATED_EXECUTE"] or len(set(payload.get("capabilities", []))) != 1:
            raise TargetError("CAPABILITY_SET_INVALID")
        if payload.get("plan_digest") != digest(canonical(plan)) or payload.get("source_refs_digest") != digest(canonical(plan["source_refs"])) or payload.get("cause_edges_digest") != digest(canonical(plan["cause_edges"])):
            raise TargetError("AUTHORIZATION_PLAN_BINDING_MISMATCH")
        if payload.get("anchor_id") != anchor["anchor_id"] or payload.get("anchor_digest") != anchor["anchor_digest"]:
            raise TargetError("ISSUER_ANCHOR_BINDING_MISMATCH")
        TestIssuer.verify_with_public_key(payload, row[2], anchor["public_key_b64"])
        nonce_row = con.execute("SELECT decision_id FROM nonce_registry WHERE issuer_id=? AND nonce=?", (self.issuer.issuer_id, payload.get("nonce"))).fetchone()
        if not nonce_row or nonce_row[0] != row[0]:
            raise TargetError("NONCE_PROVENANCE_MISMATCH")
        now = parse_time(self.now_utc)
        if not (parse_time(payload["issued_at_utc"]) <= now < parse_time(payload["expires_at_utc"])):
            raise TargetError("AUTHORIZATION_EXPIRED")
        used = con.execute("SELECT 1 FROM events WHERE event_type='TARGET_EFFECT_COMMITTED' AND payload_json LIKE ?", (f'%"task_id":"{task_id}"%',)).fetchone()
        if used:
            raise TargetError("AUTHORIZATION_REPLAY")
        return payload

    def execute_simulated(self, task_id: str, *, interrupt_before_commit: bool = False) -> dict[str, Any]:
        self.store.verify_chain()
        with connection(self.store.path) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT domain,privacy_class,intent_json,status FROM work WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                raise TargetError("UNKNOWN_TASK")
            if row[3] == "COMPLETE":
                return self.retrieve(task_id, row[0])
            auth = self._verify_authorization(con, task_id)
            plan = json.loads(row[2])
            result = {"schema": "TARGET_SIMULATED_EFFECT_RECEIPT_V1", "task_id": task_id, "domain": row[0], "effect": SIMULATED_EFFECT, "result_sha256": digest(plan["intent"]), "authorization_id": auth["decision_id"], "authority": "NONE"}
            receipt_json = canonical(result)
            receipt_id = "TARGET_RECEIPT:" + digest(receipt_json)[:32]
            receipt_digest = digest(receipt_json)
            ack_digest = digest(canonical({"task_id": task_id, "receipt_digest": receipt_digest, "domain": row[0], "privacy_class": row[1]}))
            con.execute("INSERT INTO receipts(receipt_id,task_id,effect,result_json,receipt_digest) VALUES(?,?,?,?,?)", (receipt_id, task_id, SIMULATED_EFFECT, receipt_json, receipt_digest))
            con.execute("INSERT INTO learning(task_id,receipt_id,domain,privacy_class,ack_digest,accepted) VALUES(?,?,?,?,?,1)", (task_id, receipt_id, row[0], row[1], ack_digest))
            self.store._append_event(con, "TARGET_EFFECT_COMMITTED", {"task_id": task_id, "receipt_id": receipt_id, "effect": SIMULATED_EFFECT, "authority": "NONE"})
            self.store._append_event(con, "TARGET_LEARNING_ACK_COMMITTED", {"task_id": task_id, "receipt_id": receipt_id, "ack_digest": ack_digest})
            con.execute("UPDATE work SET status='COMPLETE',receipt_id=? WHERE task_id=?", (receipt_id, task_id))
            if interrupt_before_commit:
                raise TargetError("INTERRUPTED_BEFORE_COMMIT")
            con.commit()
        return {"status": "SIMULATED_COMPLETE", "receipt_id": receipt_id, "ack_digest": ack_digest, "authority": "NONE"}

    def retrieve(self, task_id: str, requester_domain: str) -> dict[str, Any]:
        self.store.verify_chain()
        with connection(self.store.path) as con:
            row = con.execute("SELECT domain,privacy_class,receipt_id,ack_digest FROM learning WHERE task_id=?", (task_id,)).fetchone()
            receipt = con.execute("SELECT result_json,receipt_digest FROM receipts WHERE receipt_id=(SELECT receipt_id FROM learning WHERE task_id=?)", (task_id,)).fetchone()
        if not row or not receipt:
            raise TargetError("LEARNING_ACK_NOT_FOUND")
        if row[0] != requester_domain or row[1] != "TEST_ONLY":
            raise TargetError("DOMAIN_OR_PRIVACY_SCOPE_DENIED")
        if digest(receipt[0]) != receipt[1]:
            raise TargetError("RECEIPT_TAMPERED")
        expected = digest(canonical({"task_id": task_id, "receipt_digest": receipt[1], "domain": row[0], "privacy_class": row[1]}))
        if expected != row[3]:
            raise TargetError("LEARNING_ACK_TAMPERED")
        return {"status": "COLD_RETRIEVAL_PASS", "task_id": task_id, "receipt_id": row[2], "ack_digest": row[3], "authority": "NONE", "native_acceptance": False}

    def next_work(self) -> dict[str, Any]:
        self.store.verify_chain()
        with connection(self.store.path) as con:
            rows = con.execute("SELECT task_id,domain FROM work WHERE status='PENDING' ORDER BY task_id").fetchall()
        return {"schema": SCHEMA, "status": "PROPOSAL_ONLY", "next_work": [{"task_id": x[0], "domain": x[1]} for x in rows], "selected_native_work": False, "authority": "NONE"}

    def hud_projection(self) -> dict[str, Any]:
        receipts = self.store.owner_local_receipt_projection()
        activations = self.store.capability_activation_projection()
        trace_items = []
        if receipts["count"]:
            trace_items.append({
                "code": "OWNER_LOCAL_RECEIPT_NOT_NATIVE_ACCEPTED",
                "reason": "Owner-local receipt is durable and verified but has no PB or Root native acceptance",
                "receipt_count": receipts["count"],
                "native_gate_required": True,
            })
        if activations["count"]:
            trace_items.append({
                "code": "CAPABILITY_CONSUMER_NOT_NATIVE_ACCEPTED",
                "reason": "Existing source-bound capability consumer was invoked and read back owner-locally; native registration remains unproven",
                "activation_count": activations["count"],
                "native_gate_required": True,
            })
        trace_gap = {
            "schema": "TARGET_TRACE_GAP_OWNER_LOCAL_BOUNDARY_V1",
            "status": "OPEN_OWNER_LOCAL_NOT_NATIVE" if trace_items else "NO_OWNER_LOCAL_RECEIPTS",
            "items": trace_items,
            "authority_effect": "NONE",
        }
        return {"schema": "TARGET_READ_ONLY_HUD_PROJECTION_V1", "root_status": "CANDIDATE_ONLY", "authority": "NONE", "snapshot": self.store.snapshot(), "next_work": self.next_work(), "owner_local_receipts": receipts, "capability_activations": activations, "trace_gap": trace_gap}

    def revoke_with_envelope(self, task_id: str, envelope: Mapping[str, Any], signature_b64: str) -> None:
        required = {"schema", "decision_id", "task_id", "issuer_id", "anchor_id", "anchor_digest", "nonce", "issued_at_utc", "expires_at_utc", "generation", "reason"}
        if set(envelope) != required or envelope.get("task_id") != task_id or envelope.get("issuer_id") != self.issuer.issuer_id:
            raise TargetError("REVOCATION_SCOPE_INVALID")
        anchor = self.store.get_anchor(self.issuer.issuer_id)
        if not anchor or anchor["status"] != "ACTIVE" or envelope.get("anchor_id") != anchor["anchor_id"] or envelope.get("anchor_digest") != anchor["anchor_digest"]:
            raise TargetError("REVOCATION_ANCHOR_INVALID")
        if envelope.get("generation") != self.generation:
            raise TargetError("REVOCATION_GENERATION_MISMATCH")
        TestIssuer.verify_with_public_key(envelope, signature_b64, anchor["public_key_b64"])
        now = parse_time(self.now_utc)
        if not (parse_time(envelope["issued_at_utc"]) <= now < parse_time(envelope["expires_at_utc"])):
            raise TargetError("REVOCATION_EXPIRED")
        with connection(self.store.path) as con:
            con.execute("BEGIN IMMEDIATE")
            decision = con.execute("SELECT decision_id,status FROM authorizations WHERE task_id=? AND issuer_id=?", (task_id, self.issuer.issuer_id)).fetchone()
            if not decision or decision[0] != envelope["decision_id"]:
                raise TargetError("REVOCATION_DECISION_NOT_FOUND")
            try:
                con.execute("INSERT INTO revocation_nonces(issuer_id,nonce,decision_id) VALUES(?,?,?)", (self.issuer.issuer_id, envelope["nonce"], task_id))
            except sqlite3.IntegrityError as exc:
                raise TargetError("REVOCATION_NONCE_REPLAY") from exc
            con.execute("UPDATE authorizations SET status='REVOKED' WHERE task_id=? AND issuer_id=?", (task_id, self.issuer.issuer_id))
            self.store._append_event(con, "TARGET_AUTHORIZATION_REVOKED_TEST_ONLY", {"task_id": task_id, "decision_id": envelope["decision_id"], "revocation_nonce": envelope["nonce"], "signature_b64": signature_b64})
            con.commit()

    def revoke(self, task_id: str, *, reason: str = "owner-test-revocation", nonce: str | None = None) -> None:
        with connection(self.store.path) as con:
            row = con.execute("SELECT decision_id FROM authorizations WHERE task_id=? AND issuer_id=?", (task_id, self.issuer.issuer_id)).fetchone()
        if not row:
            raise TargetError("REVOCATION_DECISION_NOT_FOUND")
        issued = parse_time(self.now_utc)
        expires = datetime.fromtimestamp(issued.timestamp() + 60, tz=timezone.utc)
        anchor = self.store.get_anchor(self.issuer.issuer_id)
        envelope = {
            "schema": "TARGET_TEST_SIGNED_REVOCATION_V1", "decision_id": row[0], "task_id": task_id,
            "issuer_id": self.issuer.issuer_id, "anchor_id": anchor["anchor_id"], "anchor_digest": anchor["anchor_digest"],
            "nonce": nonce or ("TEST_REVOKE_NONCE:" + uuid.uuid4().hex), "issued_at_utc": self.now_utc,
            "expires_at_utc": expires.isoformat().replace("+00:00", "Z"), "generation": self.generation, "reason": reason,
        }
        self.revoke_with_envelope(task_id, envelope, self.issuer.sign(envelope))


def resource_snapshot() -> dict[str, Any]:
    result = {"pid": os.getpid(), "rss_bytes": None, "source": "UNAVAILABLE"}
    try:
        import psutil
        result["rss_bytes"] = psutil.Process().memory_info().rss
        result["source"] = "psutil"
    except Exception:
        try:
            import resource
            result["rss_bytes"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            result["source"] = "resource.getrusage"
        except Exception:
            pass
    return result


def make_disposable_path(prefix: str = "TARGET_DISPOSABLE_") -> Path:
    directory = Path(tempfile.mkdtemp(prefix="root-target-")).resolve()
    return directory / f"{prefix}{uuid.uuid4().hex}.sqlite"
