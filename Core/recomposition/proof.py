"""Spartan 300 Proof Engine: the live surface the lexicon's definitions flow into.

Every definition in the core lexicon becomes a proof obligation.  The engine
checks, deterministically and read-only over the lexicon:

  * every source pin still hashes to its recorded sha256;
  * the core anchor file still hashes to the recorded core sha256;
  * every typed edge touching the term recomputes its fingerprint and still
    points at the current definition fingerprints of both endpoints.

Proof status per term: CORE_ATTESTED / SOURCE_ATTESTED / UNPROVEN / INVALIDATED.
Nothing is imported, no definition is edited, no legacy code is executed.  The
engine writes one append-only record per distinct lexicon state under
engine_state/proof_ledger.jsonl plus a snapshot proof.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from . import lexicon

REPO = Path(__file__).resolve().parents[2]
ENGINE = "SPARTAN_300_PROOF_ENGINE_R001"
LEDGER_NAME = "proof_ledger.jsonl"
SNAP_NAME = "proof.json"


def _sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _base(repo=None) -> Path:
    return Path(repo) if repo else REPO


def _lexicon_path(base: Path) -> Path:
    return base / "engine_state" / "lexicon.jsonl"


def run(repo=None) -> dict:
    base = _base(repo)
    lpath = _lexicon_path(base)
    if not lpath.is_file():
        return {"present": False, "error": "lexicon store missing"}
    store = lexicon.Store(lpath, create=False)
    lex_sha = _sha256_file(lpath)
    edges = list(store.edges.values())
    verdicts = {}
    for term, rec in sorted(store.definitions.items()):
        srcs_ok, srcs_bad = 0, []
        for src in rec.get("sources", []):
            loc = src.get("locator", "")
            if os.path.isfile(loc) and _sha256_file(loc) == src.get("sha256"):
                srcs_ok += 1
            else:
                srcs_bad.append(loc)
        core = rec.get("core") or {}
        cfile = core.get("file", "")
        cpath = cfile if os.path.isabs(cfile) else str(base / cfile)
        core_ok = bool(cfile and os.path.isfile(cpath) and _sha256_file(cpath) == core.get("sha256"))
        inc = [e for e in edges if e.get("subject") == term or e.get("object") == term]
        edge_bad = []
        for e in inc:
            fresh_edge = lexicon.edge_fingerprint(e) == e.get("fingerprint")
            srec = store.definitions.get(e.get("subject", ""))
            orec = store.definitions.get(e.get("object", ""))
            ends_ok = bool(srec and orec
                           and srec.get("fingerprint") == e.get("subject_fingerprint")
                           and orec.get("fingerprint") == e.get("object_fingerprint"))
            if not (fresh_edge and ends_ok):
                edge_bad.append(e.get("fingerprint"))
        if srcs_bad or not core:
            status = "INVALIDATED" if srcs_bad else "UNPROVEN"
        elif edge_bad:
            status = "UNPROVEN"
        elif core_ok and srcs_ok == len(rec.get("sources", [])):
            status = "CORE_ATTESTED"
        else:
            status = "SOURCE_ATTESTED"
        verdicts[term] = {
            "fingerprint": rec.get("fingerprint"),
            "status": status,
            "sources_ok": srcs_ok,
            "sources_total": len(rec.get("sources", [])),
            "sources_bad": srcs_bad,
            "core_ok": core_ok,
            "edges_checked": len(inc),
            "edges_bad": edge_bad,
            "obligations": [f"source:{s}" for s in rec.get("sources", [])]
                            + ([f"core:{cfile}"] if cfile else [])
                            + [f"edge:{f}" for f in [e.get("fingerprint") for e in inc]],
            "basis": "computed",
        }
    counts = {}
    for v in verdicts.values():
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    engine_input = {"engine": ENGINE, "lexicon_sha": lex_sha,
                    "definitions": len(store.definitions), "edges": len(edges),
                    "verdicts": {t: v["status"] for t, v in verdicts.items()}}
    run_digest = lexicon.digest(engine_input)
    out_dir = base / "engine_state"
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = out_dir / LEDGER_NAME
    last = None
    if ledger.is_file():
        lines = [x for x in ledger.read_text(encoding="utf-8").splitlines() if x.strip()]
        if lines:
            last = json.loads(lines[-1]).get("digest")
    if last != run_digest:
        row = {"kind": "proof_run", "engine": ENGINE, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "lexicon_sha": lex_sha, "digest": run_digest, "verdicts": verdicts,
               "authority_effect": "NONE"}
        with open(ledger, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    snap = {"present": True, "engine": ENGINE, "digest": run_digest, "lexicon_sha": lex_sha,
            "definitions": len(store.definitions), "edges": len(edges), "counts": counts,
            "verdicts": verdicts, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "authority": "proof only; no definition imported or edited"}
    (out_dir / SNAP_NAME).write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    return snap


def status(repo=None) -> dict:
    base = _base(repo)
    snap_path = base / "engine_state" / SNAP_NAME
    if not snap_path.is_file():
        return {"present": False, "engine": ENGINE, "fresh": False,
                "note": "run `python -B -m Core.recomposition proof-engine --action run`"}
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    lpath = _lexicon_path(base)
    fresh = bool(lpath.is_file() and _sha256_file(lpath) == snap.get("lexicon_sha"))
    store = lexicon.Store(lpath, create=False) if lpath.is_file() else None
    snap["present"] = True
    snap["fresh"] = fresh
    snap["lexicon_definitions_now"] = len(store.definitions) if store else 0
    return snap
