"""Physics bridge: live physics surface bound read-only to the core lexicon.

Runs Core.physics.laws (exact-rational dimension algebra) and records which of
the surface's concepts are named by current lexicon definitions.  The lexicon
is the naming authority; the bridge never writes to it.  A snapshot and an
append-only ledger are written under engine_state/physics_*.
"""
from __future__ import annotations

from pathlib import Path

import hashlib
import json
import time

from Core.physics import laws as physics_laws

from . import lexicon

REPO = Path(__file__).resolve().parents[2]
ENGINE = "CORE_PHYSICS_SURFACE_R001"
SNAP_NAME = "physics_surface.json"
LEDGER_NAME = "physics_surface_ledger.jsonl"

CONCEPTS = ("FORCE", "MASS", "ACCELERATION", "MOMENTUM", "WORK", "ENERGY", "POWER",
            "CHARGE", "PRESSURE", "RESISTANCE", "SPEED_OF_LIGHT", "TIME", "LENGTH")


def _sha(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def run(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    lpath = base / "engine_state" / "lexicon.jsonl"
    if not lpath.is_file():
        return {"present": False, "error": "lexicon store missing"}
    lsha = _sha(lpath)
    st = lexicon.Store(lpath, create=False)
    terms = {r.get("term"): r.get("fingerprint") for r in st.definitions.values()}
    bound = {c: terms[c] for c in CONCEPTS if c in terms}
    unmapped = [c for c in CONCEPTS if c not in terms]
    verdicts = physics_laws.check_all()
    files = {}
    pdir = Path(physics_laws.__file__).resolve().parent
    for f in ("dimensions.py", "laws.py"):
        files[f] = _sha(pdir / f)
    payload = {"engine": ENGINE, "lexicon_sha": lsha, "lexicon_definitions": len(st.definitions),
               "terms_known": len(terms), "concepts_bound": bound, "concepts_unmapped": unmapped,
               "laws": verdicts, "laws_total": len(verdicts),
               "laws_passed": sum(1 for v in verdicts if v["ok"]), "physics_files": files}
    digest = lexicon.digest(payload)
    od = base / "engine_state"
    od.mkdir(parents=True, exist_ok=True)
    last = None
    led = od / LEDGER_NAME
    if led.is_file():
        lines = [x for x in led.read_text(encoding="utf-8").splitlines() if x.strip()]
        if lines:
            last = json.loads(lines[-1]).get("digest")
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if last != digest:
        row = dict(payload, kind="physics_surface_run", digest=digest, ts=ts,
                   authority="measurement only; no lexicon definition written")
        with open(led, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    valid = payload["laws_passed"] == payload["laws_total"] and payload["laws_total"] > 0
    snap = dict(payload, present=True, valid=valid, digest=digest, ts=ts,
                note="bound to lexicon names; unmapped concepts await owner definitions")
    (od / SNAP_NAME).write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    return snap


def status(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    sp = base / "engine_state" / SNAP_NAME
    if not sp.is_file():
        return {"present": False, "engine": ENGINE, "fresh": False,
                "note": "run `python -B -m Core.recomposition physics-bridge --action run`"}
    snap = json.loads(sp.read_text(encoding="utf-8"))
    lpath = base / "engine_state" / "lexicon.jsonl"
    snap["fresh"] = bool(lpath.is_file() and _sha(lpath) == snap.get("lexicon_sha"))
    return snap
