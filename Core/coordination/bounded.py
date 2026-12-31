# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/export/bounded.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
import json
from .sqlite_store import canonical_json

def export_corpus(store, *, subject_id, domain_id=None, allowed_privacy_classes=None):
    allowed=set(allowed_privacy_classes or ["PROJECT_PRIVATE","SHARED_EXPLICIT","PUBLIC"])
    with store.connect() as con:
        rows=con.execute("SELECT * FROM objects WHERE subject_id=? ORDER BY object_id",(subject_id,)).fetchall()
        objects=[]
        included=set()
        for row in rows:
            if domain_id is not None and row["domain_id"] != domain_id: continue
            if row["privacy_class"] not in allowed: continue
            obj=store.decode_object_payload(row)
            obj["_state_version"]=row["state_version"]
            obj["_source_ids"]=[r["source_id"] for r in con.execute(
                "SELECT source_id FROM object_provenance WHERE object_id=? ORDER BY source_id",(row["object_id"],)
            )]
            objects.append(obj); included.add(row["object_id"])
        edges=[]
        for row in con.execute("SELECT * FROM edges ORDER BY edge_id").fetchall():
            if row["from_object_id"] in included and row["to_object_id"] in included:
                edges.append(json.loads(row["payload_json"]))
        source_ids=sorted({s for obj in objects for s in obj["_source_ids"]})
        sources=[]
        for sid in source_ids:
            row=con.execute("SELECT * FROM sources WHERE source_id=?",(sid,)).fetchone()
            sources.append({
                "source_id":row["source_id"],"source_type":row["source_type"],
                "source_ref":row["source_ref"],"content_sha256":row["content_sha256"],
                "byte_size":row["byte_size"],"metadata":json.loads(row["metadata_json"]),
                "created_at_utc":row["created_at_utc"]
            })
    return {
        "schema":"PROJECT_BRAIN_BOUNDED_CORPUS_EXPORT_V1",
        "subject_id":subject_id,"domain_id":domain_id,
        "allowed_privacy_classes":sorted(allowed),
        "objects":objects,"edges":edges,"sources":sources
    }

def export_json(store, **kwargs):
    return canonical_json(export_corpus(store,**kwargs))
