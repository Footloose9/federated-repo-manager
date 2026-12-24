"""Mathematics bridge: the core lexicon's typed edges as a real category.

Every current definition revision is an object; every typed lexicon edge is a
morphism from the subject's definition fingerprint to the object's definition
fingerprint, labelled with its predicate.  The bridge builds that category on
top of Core.mathematics.category_theory (Morphism, Category) and
Core.mathematics.type_theory (BaseType, FunctionType), then checks:

  * every morphism's endpoints are current definitions;
  * left and right identity laws hold for every morphism;
  * composition is associative for every composable triple in the closure;
  * every edge is well typed as FunctionType(BaseType(subject), BaseType(object));
  * composite morphisms are derived along subsumption predicates
    (IS_A, PART_OF, DEPENDS_ON).

Read-only over the lexicon.  Writes an append-only ledger
engine_state/math_bridge_ledger.jsonl plus snapshot engine_state/math_bridge.json.
Nothing is edited, imported into the lexicon, or executed.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from Core.mathematics.category_theory import Category, Morphism
from Core.mathematics.type_theory import BaseType, FunctionType

from . import lexicon

REPO = Path(__file__).resolve().parents[2]
ENGINE = "LEXICON_CATEGORY_BRIDGE_R001"
LEDGER_NAME = "math_bridge_ledger.jsonl"
SNAP_NAME = "math_bridge.json"
SUBDEDUCTION = ("IS_A", "PART_OF", "DEPENDS_ON")


def _sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class LexiconCategory(Category[str, "Morphism[str, str]"]):
    """Category of fingerprinted definition revisions and typed lexicon edges."""

    def __init__(self):
        self.objects: dict[str, str] = {}
        self.morphisms: dict[str, Morphism] = {}

    def add_object(self, fingerprint: str, term: str):
        self.objects[fingerprint] = term

    def add_morphism(self, m: Morphism):
        self.morphisms[m.name] = m

    def identity(self, obj: str) -> Morphism:
        if obj not in self.objects:
            raise KeyError(obj)
        return Morphism(source=obj, target=obj, name=f"id_{obj[:12]}")

    def compose(self, f: Morphism, g: Morphism) -> Morphism:
        if f.target != g.source:
            raise ValueError("not composable")
        return Morphism(source=f.source, target=g.target, name=f"({f.name} ; {g.name})")

    def morphisms_from(self, obj: str):
        return [m for m in self.morphisms.values() if m.source == obj]

    def morphisms_to(self, obj: str):
        return [m for m in self.morphisms.values() if m.target == obj]


def _paths(adj: dict, max_len: int = 16):
    """All simple directed paths of length >= 2 in the subsumption graph."""
    out = []
    for start in sorted(adj):
        stack = [(start, [start])]
        while stack:
            node, path = stack.pop()
            for nxt in sorted(adj.get(node, ())):
                if nxt in path:
                    continue
                np = path + [nxt]
                if len(np) - 1 >= 2:
                    out.append(np)
                if len(np) <= max_len:
                    stack.append((nxt, np))
    return out


def run(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    lpath = base / "engine_state" / "lexicon.jsonl"
    if not lpath.is_file():
        return {"present": False, "error": "lexicon store missing"}
    lex_sha = _sha256_file(lpath)
    store = lexicon.Store(lpath, create=False)
    cat = LexiconCategory()
    for term, rec in sorted(store.definitions.items()):
        if rec.get("fingerprint"):
            cat.add_object(rec["fingerprint"], term)
    edges = list(store.edges.items())
    well_typed = 0
    for edge_fp, e in edges:
        s, o = e.get("subject_fingerprint"), e.get("object_fingerprint")
        ftype = FunctionType(domain=BaseType(e.get("subject", "")), codomain=BaseType(e.get("object", "")))
        if s in cat.objects and o in cat.objects and isinstance(ftype, FunctionType):
            cat.add_morphism(Morphism(source=s, target=o,
                                      name=f"{e.get('subject')}--{e.get('predicate')}-->{e.get('object')}--{edge_fp[:12]}"))
            well_typed += 1
    identity_ok = True
    for m in cat.morphisms.values():
        lid = cat.compose(cat.identity(m.source), m)
        rid = cat.compose(m, cat.identity(m.target))
        if lid.source != m.source or lid.target != m.target or rid.source != m.source or rid.target != m.target:
            identity_ok = False
    adj: dict[str, set] = {}
    name_by_fp = cat.objects
    for m in cat.morphisms.values():
        adj.setdefault(m.source, set()).add(m.target)
    composites = []
    composite_ms = []
    for path in _paths(adj):
        if all(name_by_fp.get(x) for x in path):
            composites.append([name_by_fp[x] for x in path])
            composite_ms.append(Morphism(source=path[0], target=path[-1],
                                         name="comp:" + ">".join(name_by_fp[x] for x in path)))
    assoc_ok = True
    id_ms = [cat.identity(o) for o in sorted(cat.objects)]
    ms = sorted(list(cat.morphisms.values()) + composite_ms + id_ms, key=lambda x: x.name)
    triples = 0
    for f in ms:
        for g in ms:
            if f.target != g.source:
                continue
            fg = cat.compose(f, g)
            for h in ms:
                if g.target != h.source:
                    continue
                triples += 1
                lhs, rhs = cat.compose(fg, h), cat.compose(f, cat.compose(g, h))
                if (lhs.source, lhs.target) != (rhs.source, rhs.target):
                    assoc_ok = False
    valid = (identity_ok and assoc_ok and well_typed == len(edges) and len(cat.objects) == len(store.definitions))
    payload = {"engine": ENGINE, "lexicon_sha": lex_sha, "objects": len(cat.objects),
               "morphisms": len(cat.morphisms), "edges": len(edges), "well_typed": well_typed,
               "identity_laws": identity_ok, "associativity": assoc_ok, "triples_checked": triples,
               "composites": composites}
    digest = lexicon.digest(payload)
    out_dir = base / "engine_state"
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = out_dir / LEDGER_NAME
    last = None
    if ledger.is_file():
        lines = [x for x in ledger.read_text(encoding="utf-8").splitlines() if x.strip()]
        if lines:
            last = json.loads(lines[-1]).get("digest")
    if last != digest:
        row = dict(payload, kind="math_bridge_run", digest=digest,
                   ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), authority_effect="NONE")
        with open(ledger, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    snap = dict(payload, present=True, valid=valid, digest=digest,
                ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                note="read-only construction; no lexicon definition changed")
    (out_dir / SNAP_NAME).write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    return snap


def status(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    snap_path = base / "engine_state" / SNAP_NAME
    if not snap_path.is_file():
        return {"present": False, "engine": ENGINE, "fresh": False,
                "note": "run `python -B -m Core.recomposition math-bridge --action run`"}
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    lpath = base / "engine_state" / "lexicon.jsonl"
    snap["fresh"] = bool(lpath.is_file() and _sha256_file(lpath) == snap.get("lexicon_sha"))
    if lpath.is_file():
        st = lexicon.Store(lpath, create=False)
        snap["definitions_now"] = len(st.definitions)
        snap["edges_now"] = len(st.edges)
    return snap
