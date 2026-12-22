"""Project the recomposition lexicon into the Small Concept Model (SCM) concept layer.

Owner direction: the lexicon is the concept layer the SCM and the rest of the runtime
read from; legacy ``engine_state/concept_store.json`` is raw material whose senses are
not inherited (see Knowledge/DISCONNECTION_AND_LOCAL_MODEL_AUDIT_20261222.md).

What this does, deterministically and without side effects on the lexicon:
  * reads ``engine_state/lexicon.jsonl`` through ``lexicon.Store``
  * loads every definition into a ``Core.concept_model.ConceptDictionary`` entry
    (human statement as canonical text, lexicon fingerprint + machine fields as the
    machine-readable binding, lexicon epistemic state preserved, never upgraded)
  * carries every lexicon edge across as an SCM ``RelationAssertion`` record
  * writes ONE derived file, ``engine_state/lexicon_scm_dictionary.json`` (pure
    function of the lexicon: same lexicon -> byte-identical file)
  * ``verify`` recomputes the projection and compares it with what is on disk.

It never writes the lexicon, never writes the legacy concept_store, never deletes,
never executes anything and never invents a term or an edge.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Tuple

from Core import concept_model as cm
from Core.recomposition import lexicon

SCHEMA = "recomposition_scm_layer_v1"
OUT_NAME = "lexicon_scm_dictionary.json"
REPO = Path(os.environ.get("FABRICA_REPO", "C:/Users/iamhu/FabricaUltima"))
STATES = {"SOURCE_ASSERTED", "DERIVED", "HYPOTHESIS", "CONFLICTING", "UNRESOLVED", "REJECTED"}


def out_path(repo: Path = REPO) -> Path:
    return Path(repo) / "engine_state" / OUT_NAME


def _state(raw: str) -> str:
    s = (raw or "").upper()
    if s in STATES:
        return s
    if s == "SOURCE_ATTESTED":
        return "SOURCE_ASSERTED"
    return "UNRESOLVED"


def project(store: lexicon.Store) -> dict:
    """Return the deterministic SCM-shaped concept layer for the lexicon."""
    cd = cm.ConceptDictionary()
    for term in sorted(store.definitions):
        d = store.definitions[term]
        mf = d.get("machine") or {}
        semantic: List[Tuple[str, str]] = [
            ("fingerprint", d.get("fingerprint", "")),
            ("revision", str(d.get("revision", 1))),
            ("format", str(mf.get("format", ""))),
            ("predicates_used", ",".join(sorted(mf.get("predicates_used") or []))),
            ("refs", ",".join(sorted(d.get("refs") or []))),
        ]
        rec = cm.DefinitionRecord(
            text=d.get("statement", ""),
            source_ref="lexicon:" + d.get("fingerprint", ""),
            source_generation=1,
            epistemic_state=_state(d.get("state")),
            semantic=tuple(semantic),
        )
        cd._ensure_concept(term)
        cd._add_definition(term, rec)

    # an edge endpoint that has no definition stays a concept with no canonical text
    # (state UNRESOLVED, never invented prose)
    for e in store.edges.values():
        cd._ensure_concept(e["subject"])
        cd._ensure_concept(e["object"])

    relations = []
    for fp in sorted(store.edges):
        e = store.edges[fp]
        subj = cm.normalize_term(e["subject"])
        obj = cm.normalize_term(e["object"])
        s_id = cd.entries[subj].identity.id if subj in cd.entries else ""
        o_id = cd.entries[obj].identity.id if obj in cd.entries else ""
        relations.append({
            "id": e.get("fingerprint", ""),
            "predicate": e.get("predicate", ""),
            "subject": e.get("subject", ""),
            "object": e.get("object", ""),
            "subject_id": s_id,
            "object_id": o_id,
            "epistemic_state": _state(e.get("state")),
            "basis": e.get("basis", ""),
            "subject_fingerprint": e.get("subject_fingerprint", ""),
            "object_fingerprint": e.get("object_fingerprint", ""),
            "source": "engine_state/lexicon.jsonl",
        })

    doc = cd.to_dict()
    doc["relations"] = relations
    layer = {
        "schema": SCHEMA,
        "source": "engine_state/lexicon.jsonl",
        "definitions": len(store.definitions),
        "edges": len(store.edges),
        "dictionary": doc,
    }
    layer["digest"] = _digest(layer)
    return layer


def _digest(layer: dict) -> str:
    body = {k: v for k, v in layer.items() if k != "digest"}
    blob = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def sync(repo: Path = REPO) -> dict:
    """Write the derived SCM concept layer from the lexicon (atomic replace of our own file)."""
    repo = Path(repo)
    store = lexicon.Store(repo / "engine_state" / "lexicon.jsonl", create=False)
    layer = project(store)
    path = out_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(layer, sort_keys=True, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return status(repo)


def status(repo: Path = REPO) -> dict:
    repo = Path(repo)
    out = {"store": str(out_path(repo)), "writes": "engine_state/lexicon_scm_dictionary.json only"}
    try:
        store = lexicon.Store(repo / "engine_state" / "lexicon.jsonl", create=False)
        fresh = project(store)
    except Exception as exc:
        out.update({"ok": False, "error": str(exc)[:200]})
        return out
    path = out_path(repo)
    on_disk = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    entries = (on_disk or {}).get("dictionary", {}).get("entries", {})
    defs_ok = bool(on_disk) and all(
        cm.normalize_term(t) in entries
        and (entries[cm.normalize_term(t)].get("canonical") or {}).get("text") == store.definitions[t].get("statement", "")
        and entries[cm.normalize_term(t)].get("state") in STATES
        for t in store.definitions
    )
    rel = (on_disk or {}).get("dictionary", {}).get("relations", [])
    rel_ok = len(rel) == len(store.edges) and all(r.get("id") in store.edges for r in rel)
    fresh_ok = bool(on_disk) and on_disk.get("digest") == fresh.get("digest")
    out.update({
        "definitions": len(store.definitions),
        "edges": len(store.edges),
        "in_dictionary": len(entries),
        "relations": len(rel),
        "definitions_match": defs_ok,
        "relations_match": rel_ok,
        "digest": (on_disk or {}).get("digest"),
        "fresh": fresh_ok,
        "ok": bool(defs_ok and rel_ok and fresh_ok),
        "legacy_concept_store": "raw material, not read",
    })
    return out
