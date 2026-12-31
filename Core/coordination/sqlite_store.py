# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/store/sqlite_store.py
# Only import paths (if any) are changed to the FU coordination package (S6 assimilation).
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 2

DDL = [
"""CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
)""",
"""CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at_utc TEXT
)""",
"""CREATE TABLE IF NOT EXISTS objects (
    object_id TEXT PRIMARY KEY,
    object_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    domain_id TEXT NOT NULL,
    privacy_class TEXT NOT NULL,
    epistemic_class TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    supersedes TEXT,
    created_at_utc TEXT,
    updated_at_utc TEXT
)""",
"""CREATE TABLE IF NOT EXISTS object_provenance (
    object_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    PRIMARY KEY (object_id, source_id),
    FOREIGN KEY(object_id) REFERENCES objects(object_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
)""",
"""CREATE TABLE IF NOT EXISTS edges (
    edge_id TEXT PRIMARY KEY,
    relation_type TEXT NOT NULL,
    from_object_id TEXT NOT NULL,
    to_object_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT,
    FOREIGN KEY(from_object_id) REFERENCES objects(object_id),
    FOREIGN KEY(to_object_id) REFERENCES objects(object_id)
)""",
"""CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT
)""",
"""CREATE TABLE IF NOT EXISTS authority_grants (
    grant_id TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    domain_id TEXT NOT NULL,
    capability TEXT NOT NULL,
    authorized_by TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at_utc TEXT,
    revoked_at_utc TEXT,
    revoked_by TEXT
)""",
"""CREATE TABLE IF NOT EXISTS security_audit (
    audit_event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    actor_id TEXT,
    subject_id TEXT,
    domain_id TEXT,
    capability TEXT,
    grant_id TEXT,
    decision TEXT,
    reason_code TEXT,
    details_json TEXT NOT NULL,
    created_at_utc TEXT
)"""
]

class StoreError(Exception):
    pass

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

class ProjectBrainStore:
    def __init__(self, path, connection_factory=None):
        self.path = str(Path(path))
        self.connection_factory = connection_factory or sqlite3.connect

    @contextmanager
    def connect(self):
        con = self.connection_factory(self.path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def initialize(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            for ddl in DDL:
                con.execute(ddl)
            con.execute(
                "INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version',?)",
                (str(SCHEMA_VERSION),)
            )

    def schema_version(self):
        with self.connect() as con:
            row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            return int(row["value"]) if row else None

    def register_source(self, source_type, source_ref, content: bytes, metadata=None, created_at_utc=None):
        digest = sha256_bytes(content)
        source_id = f"SRC:{digest}"
        metadata_json = canonical_json(metadata or {})
        with self.connect() as con:
            existing = con.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
            if existing:
                return {"status":"ATTACHED_TO_EXISTING","source_id":source_id,"sha256":digest}
            con.execute(
                """INSERT INTO sources(source_id,source_type,source_ref,content_sha256,byte_size,metadata_json,created_at_utc)
                   VALUES(?,?,?,?,?,?,?)""",
                (source_id,source_type,source_ref,digest,len(content),metadata_json,created_at_utc)
            )
        return {"status":"REGISTERED","source_id":source_id,"sha256":digest}

    def upsert_object(self, obj, source_ids=None, expected_state_version=None):
        required = ["object_id","object_type","subject_id","domain_id","privacy_class","epistemic_class"]
        for k in required:
            if not obj.get(k):
                raise StoreError(f"missing_{k}")
        payload_json = canonical_json(obj)
        with self.connect() as con:
            row = con.execute("SELECT * FROM objects WHERE object_id=?", (obj["object_id"],)).fetchone()
            if row is None:
                if expected_state_version not in (None,0):
                    raise StoreError("state_version_mismatch")
                version = 1
                con.execute(
                    """INSERT INTO objects(object_id,object_type,subject_id,domain_id,privacy_class,epistemic_class,payload_json,state_version,supersedes,created_at_utc,updated_at_utc)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (obj["object_id"],obj["object_type"],obj["subject_id"],obj["domain_id"],obj["privacy_class"],obj["epistemic_class"],payload_json,version,obj.get("supersedes"),obj.get("created_at"),obj.get("updated_at"))
                )
                status = "REGISTERED"
            else:
                identity = (row["object_type"],row["subject_id"],row["domain_id"])
                incoming = (obj["object_type"],obj["subject_id"],obj["domain_id"])
                if identity != incoming:
                    raise StoreError("stable_identity_collision")
                if expected_state_version is not None and row["state_version"] != expected_state_version:
                    raise StoreError("state_version_mismatch")
                if row["payload_json"] == payload_json:
                    version = row["state_version"]
                    status = "ATTACHED_TO_EXISTING"
                else:
                    version = row["state_version"] + 1
                    con.execute(
                        """UPDATE objects SET privacy_class=?, epistemic_class=?, payload_json=?, state_version=?, supersedes=?, updated_at_utc=?
                           WHERE object_id=?""",
                        (obj["privacy_class"],obj["epistemic_class"],payload_json,version,obj.get("supersedes"),obj.get("updated_at"),obj["object_id"])
                    )
                    status = "UPDATED"
            for source_id in source_ids or []:
                if not con.execute("SELECT 1 FROM sources WHERE source_id=?", (source_id,)).fetchone():
                    raise StoreError("unknown_source_id")
                con.execute(
                    "INSERT OR IGNORE INTO object_provenance(object_id,source_id) VALUES(?,?)",
                    (obj["object_id"],source_id)
                )
        return {"status":status,"object_id":obj["object_id"],"state_version":version}

    def decode_object_payload(self, row):
        return json.loads(row["payload_json"])

    def get_object(self, object_id):
        with self.connect() as con:
            row = con.execute("SELECT * FROM objects WHERE object_id=?", (object_id,)).fetchone()
            if not row:
                return None
            obj = self.decode_object_payload(row)
            obj["_state_version"] = row["state_version"]
            obj["_source_ids"] = [r["source_id"] for r in con.execute(
                "SELECT source_id FROM object_provenance WHERE object_id=? ORDER BY source_id",(object_id,)
            )]
            return obj

    def list_objects(self, *, subject_id=None, domain_id=None, object_types=None,
                     privacy_classes=None):
        clauses=[]; params=[]
        if subject_id is not None:
            clauses.append("subject_id=?"); params.append(subject_id)
        if domain_id is not None:
            clauses.append("domain_id=?"); params.append(domain_id)
        types=sorted(set(object_types or []))
        if types:
            clauses.append("object_type IN (" + ",".join("?" for _ in types) + ")")
            params.extend(types)
        privacy=sorted(set(privacy_classes or []))
        if privacy:
            clauses.append("privacy_class IN (" + ",".join("?" for _ in privacy) + ")")
            params.extend(privacy)
        sql="SELECT * FROM objects"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY object_id"
        with self.connect() as con:
            rows=con.execute(sql,tuple(params)).fetchall()
            out=[]
            for row in rows:
                obj=self.decode_object_payload(row)
                obj["_state_version"]=row["state_version"]
                obj["_source_ids"]=[r["source_id"] for r in con.execute(
                    "SELECT source_id FROM object_provenance WHERE object_id=? ORDER BY source_id",
                    (row["object_id"],)
                )]
                out.append(obj)
        return out

    def list_edges(self, *, relation_types=None, from_object_id=None, to_object_id=None):
        clauses=[]; params=[]
        rels=sorted(set(relation_types or []))
        if rels:
            clauses.append("relation_type IN (" + ",".join("?" for _ in rels) + ")")
            params.extend(rels)
        if from_object_id is not None:
            clauses.append("from_object_id=?"); params.append(from_object_id)
        if to_object_id is not None:
            clauses.append("to_object_id=?"); params.append(to_object_id)
        sql="SELECT payload_json FROM edges"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY edge_id"
        with self.connect() as con:
            rows=con.execute(sql,tuple(params)).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def add_edge(self, edge):
        required = ["edge_id","relation_type","from_object_id","to_object_id"]
        for k in required:
            if not edge.get(k):
                raise StoreError(f"missing_{k}")
        with self.connect() as con:
            for endpoint in (edge["from_object_id"],edge["to_object_id"]):
                if not con.execute("SELECT 1 FROM objects WHERE object_id=?", (endpoint,)).fetchone():
                    raise StoreError("unresolved_endpoint")
            payload = canonical_json(edge)
            row = con.execute("SELECT payload_json FROM edges WHERE edge_id=?", (edge["edge_id"],)).fetchone()
            if row:
                if row["payload_json"] != payload:
                    raise StoreError("edge_identity_collision")
                return {"status":"ATTACHED_TO_EXISTING","edge_id":edge["edge_id"]}
            con.execute(
                "INSERT INTO edges(edge_id,relation_type,from_object_id,to_object_id,payload_json,created_at_utc) VALUES(?,?,?,?,?,?)",
                (edge["edge_id"],edge["relation_type"],edge["from_object_id"],edge["to_object_id"],payload,edge.get("created_at"))
            )
        return {"status":"REGISTERED","edge_id":edge["edge_id"]}

    def get_event(self, event_id):
        if not event_id:
            return None
        with self.connect() as con:
            row=con.execute(
                "SELECT payload_json FROM events WHERE event_id=?",
                (event_id,)
            ).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def record_event(self, event):
        if not event.get("event_id") or not event.get("event_type"):
            raise StoreError("invalid_event")
        payload = canonical_json(event)
        with self.connect() as con:
            row = con.execute("SELECT payload_json FROM events WHERE event_id=?", (event["event_id"],)).fetchone()
            if row:
                if row["payload_json"] != payload:
                    raise StoreError("event_identity_collision")
                return {"status":"NO_ACTION","reason":"EVENT_REPLAY","event_id":event["event_id"]}
            con.execute(
                "INSERT INTO events(event_id,event_type,payload_json,created_at_utc) VALUES(?,?,?,?)",
                (event["event_id"],event["event_type"],payload,event.get("created_at"))
            )
        return {"status":"RECORDED","event_id":event["event_id"]}


    def record_security_audit(self, event):
        required = ["audit_event_id","event_type"]
        for key in required:
            if not event.get(key):
                raise StoreError(f"missing_{key}")
        payload = canonical_json(event.get("details") or {})
        with self.connect() as con:
            row = con.execute(
                "SELECT * FROM security_audit WHERE audit_event_id=?",
                (event["audit_event_id"],)
            ).fetchone()
            if row:
                same = (
                    row["event_type"] == event["event_type"] and
                    row["actor_id"] == event.get("actor_id") and
                    row["subject_id"] == event.get("subject_id") and
                    row["domain_id"] == event.get("domain_id") and
                    row["capability"] == event.get("capability") and
                    row["grant_id"] == event.get("grant_id") and
                    row["decision"] == event.get("decision") and
                    row["reason_code"] == event.get("reason_code") and
                    row["details_json"] == payload
                )
                if not same:
                    raise StoreError("security_audit_identity_collision")
                return {"status":"NO_ACTION","reason":"AUDIT_REPLAY","audit_event_id":event["audit_event_id"]}
            con.execute(
                """INSERT INTO security_audit(
                    audit_event_id,event_type,actor_id,subject_id,domain_id,capability,
                    grant_id,decision,reason_code,details_json,created_at_utc
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    event["audit_event_id"],event["event_type"],event.get("actor_id"),
                    event.get("subject_id"),event.get("domain_id"),event.get("capability"),
                    event.get("grant_id"),event.get("decision"),event.get("reason_code"),
                    payload,event.get("created_at_utc")
                )
            )
        return {"status":"RECORDED","audit_event_id":event["audit_event_id"]}

    def register_authority_grant(self, grant, *, audit_event_id):
        required = ["grant_id","actor_id","subject_id","domain_id","capability","authorized_by"]
        for key in required:
            if not grant.get(key):
                raise StoreError(f"missing_{key}")
        if grant.get("status","ACTIVE") != "ACTIVE":
            raise StoreError("new_grant_must_be_active")
        with self.connect() as con:
            row = con.execute("SELECT * FROM authority_grants WHERE grant_id=?", (grant["grant_id"],)).fetchone()
            if row:
                comparable = (
                    row["actor_id"],row["subject_id"],row["domain_id"],row["capability"],row["authorized_by"]
                )
                incoming = (
                    grant["actor_id"],grant["subject_id"],grant["domain_id"],grant["capability"],grant["authorized_by"]
                )
                if comparable != incoming:
                    raise StoreError("grant_identity_collision")
                status = "ATTACHED_TO_EXISTING"
            else:
                con.execute(
                    """INSERT INTO authority_grants(
                        grant_id,actor_id,subject_id,domain_id,capability,authorized_by,status,created_at_utc
                    ) VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        grant["grant_id"],grant["actor_id"],grant["subject_id"],grant["domain_id"],
                        grant["capability"],grant["authorized_by"],"ACTIVE",grant.get("created_at_utc")
                    )
                )
                status = "REGISTERED"
        self.record_security_audit({
            "audit_event_id":audit_event_id,
            "event_type":"AUTHORITY_GRANT_REGISTERED",
            "actor_id":grant["actor_id"],
            "subject_id":grant["subject_id"],
            "domain_id":grant["domain_id"],
            "capability":grant["capability"],
            "grant_id":grant["grant_id"],
            "decision":"ALLOW",
            "reason_code":"EXPLICIT_GRANT_REGISTERED",
            "details":{"authorized_by":grant["authorized_by"]},
            "created_at_utc":grant.get("created_at_utc")
        })
        return {"status":status,"grant_id":grant["grant_id"]}

    def revoke_authority_grant(self, grant_id, *, audit_event_id, revoked_by, revoked_at_utc=None):
        if not grant_id or not audit_event_id or not revoked_by:
            raise StoreError("invalid_revocation")
        with self.connect() as con:
            row = con.execute("SELECT * FROM authority_grants WHERE grant_id=?", (grant_id,)).fetchone()
            if not row:
                raise StoreError("unknown_grant")
            if row["status"] == "REVOKED":
                status = "NO_ACTION"
            elif row["status"] != "ACTIVE":
                raise StoreError("unknown_grant_status")
            else:
                con.execute(
                    "UPDATE authority_grants SET status='REVOKED',revoked_at_utc=?,revoked_by=? WHERE grant_id=?",
                    (revoked_at_utc,revoked_by,grant_id)
                )
                status = "REVOKED"
            snapshot = dict(row)
        self.record_security_audit({
            "audit_event_id":audit_event_id,
            "event_type":"AUTHORITY_GRANT_REVOKED",
            "actor_id":snapshot["actor_id"],
            "subject_id":snapshot["subject_id"],
            "domain_id":snapshot["domain_id"],
            "capability":snapshot["capability"],
            "grant_id":grant_id,
            "decision":"DENY",
            "reason_code":"GRANT_REVOKED",
            "details":{"revoked_by":revoked_by},
            "created_at_utc":revoked_at_utc
        })
        return {"status":status,"grant_id":grant_id}

    def evaluate_compartment_authority(self, *, actor_id, subject_id, domain_id, capability):
        if not all((actor_id,subject_id,domain_id,capability)):
            return {"decision":"FAIL_CLOSED","reason_code":"UNRESOLVED_IDENTITY_OR_SCOPE","grant_refs":[]}
        with self.connect() as con:
            rows = con.execute(
                """SELECT grant_id FROM authority_grants
                   WHERE actor_id=? AND subject_id=? AND domain_id=? AND capability=? AND status='ACTIVE'
                   ORDER BY grant_id""",
                (actor_id,subject_id,domain_id,capability)
            ).fetchall()
        refs=[row["grant_id"] for row in rows]
        if not refs:
            return {"decision":"DENY","reason_code":"MISSING_ACTIVE_EXPLICIT_GRANT","grant_refs":[]}
        return {"decision":"ALLOW","reason_code":"ACTIVE_EXPLICIT_GRANT","grant_refs":refs}
