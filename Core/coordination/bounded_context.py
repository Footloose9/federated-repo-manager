# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/retrieval/bounded_context.py
# Only import paths are changed to the FU coordination package (S7 frontier chain).
import json
from .sqlite_store import ProjectBrainStore

class RetrievalError(Exception):
    pass

def _tokens(query):
    return [t.lower() for t in query.split() if t.strip()]

def search_objects(store: ProjectBrainStore, query, *, subject_id=None, domain_id=None,
                   allowed_privacy_classes=None, limit=20):
    if limit < 1 or limit > 200:
        raise RetrievalError("invalid_limit")
    toks=_tokens(query)
    allowed=set(allowed_privacy_classes or ["PROJECT_PRIVATE","SHARED_EXPLICIT","PUBLIC"])
    with store.connect() as con:
        rows=con.execute(
            "SELECT object_id,subject_id,domain_id,privacy_class,payload_json,state_version FROM objects ORDER BY object_id"
        ).fetchall()
        out=[]
        for row in rows:
            if subject_id is not None and row["subject_id"] != subject_id:
                continue
            if domain_id is not None and row["domain_id"] != domain_id:
                continue
            if row["privacy_class"] not in allowed:
                continue
            payload=store.decode_object_payload(row)
            hay=json.dumps(payload,ensure_ascii=False).lower()
            score=sum(1 for t in toks if t in hay)
            if toks and score==0:
                continue
            source_ids=[r["source_id"] for r in con.execute(
                "SELECT source_id FROM object_provenance WHERE object_id=? ORDER BY source_id",
                (row["object_id"],)
            )]
            out.append({
                "object_id":row["object_id"],
                "domain_id":row["domain_id"],
                "privacy_class":row["privacy_class"],
                "state_version":row["state_version"],
                "score":score,
                "payload":payload,
                "source_ids":source_ids
            })
        out.sort(key=lambda x:(-x["score"],x["object_id"]))
        return out[:limit]

def compile_context(store: ProjectBrainStore, query, *, subject_id=None, domain_id=None,
                    allowed_privacy_classes=None, max_chars=12000, limit=20):
    if max_chars < 256:
        raise RetrievalError("max_chars_too_small")
    hits=search_objects(
        store,query,subject_id=subject_id,domain_id=domain_id,
        allowed_privacy_classes=allowed_privacy_classes,limit=limit
    )
    items=[]; used=0
    for hit in hits:
        text=hit["payload"].get("text")
        if not isinstance(text,str):
            text=json.dumps(hit["payload"],sort_keys=True,ensure_ascii=False)
        entry={
            "object_id":hit["object_id"],
            "domain_id":hit["domain_id"],
            "privacy_class":hit["privacy_class"],
            "state_version":hit["state_version"],
            "source_ids":hit["source_ids"],
            "text":text
        }
        rendered=json.dumps(entry,sort_keys=True,ensure_ascii=False)
        if items and used+len(rendered)>max_chars:
            break
        if not items and len(rendered)>max_chars:
            entry["text"]=entry["text"][:max(0,max_chars-512)]
            rendered=json.dumps(entry,sort_keys=True,ensure_ascii=False)
        items.append(entry); used+=len(rendered)
    return {
        "query":query,
        "subject_id":subject_id,
        "domain_id":domain_id,
        "allowed_privacy_classes":sorted(set(allowed_privacy_classes or ["PROJECT_PRIVATE","SHARED_EXPLICIT","PUBLIC"])),
        "items":items,
        "context_char_count":used
    }
