"""COMPOSITE_BRAINS_CONSOLIDATION_R001 — materialise the composite brains in the one tree.

R283 declared one root and named its composite brains from the census. This module makes
the composite brains physical members of the one tree:

  * their in-tree declaration is the ``Brains/`` package (``Brains.<id>.py``), read by
    ``Core.recomposition.one_root`` so the one-root snapshot and the modules agree;
  * the small authoritative artifact set of each brain — Project Brain handoffs and
    shell state, the Blueprint Genesis R025 manifests, the Root Brain work README,
    GitHub metadata export and soak summary — is copied verbatim (never moved, never
    deleted) to ``Brains/artifacts/<id>/`` with a per-file provenance catalog in
    ``Brains/catalogs/<id>.json``.

Custody stays where the estate keeps it (C:, F:, R:); the bulk of the lineages — the
~533k-file Root Brain work tree, the 1.6 GB Blueprint Genesis custody on R:,
RootBrainLocalGit — is not copied, only the declared artifact sets.

``run`` writes only inside the repo: new copies under ``Brains/artifacts/**``, the
catalogs, the derived snapshot ``engine_state/composite_brains.json`` and the append-only
``engine_state/composite_brains_log.jsonl``. ``status`` re-reads the sources, re-hashes
the copies and re-binds to the one_root digest; the benchmark criterion
``composite_brains_consolidated`` reads it. ``woven`` checks the one-OS weave projection
(``engine_state/fabrica_ultima_weave.json``, layer L1B, ``brain.*`` threads) against the
same registry and catalogs; the benchmark criterion ``composite_brains_in_weave`` reads it.
authority_effect: NONE — nothing outside the repo is written; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from Brains import BRAINS
from Brains._model import ROOT_ID, enumerate_set, norm

ENGINE = "COMPOSITE_BRAINS_CONSOLIDATION_R001"
# The weave-side projection of the same registry (the one-OS view of the brains).
WOVEN_ENGINE = "COMPOSITE_BRAINS_IN_WEAVE_R001"
SCHEMA = "fu_composite_brains_v1"
CATALOG_SCHEMA = "fu_brain_catalog_v1"
SNAP_NAME = "composite_brains.json"
LOG_NAME = "composite_brains_log.jsonl"
AUTHORITY = "NONE — copies only inside the repo; SPARTAN_300_AGENTS.md governs"
REPO = Path(__file__).resolve().parents[2]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _canon_sha(obj) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def _plan(specs):
    """Enumerate every declared artifact set and hash its source file."""
    planned = []
    for spec in specs:
        arts: list[dict] = []
        skipped: list[dict] = []
        for aset in spec.artifact_sets:
            items, sk = enumerate_set(aset)
            skipped.extend(sk)
            for it in items:
                try:
                    sha = _sha_file(Path(it["source"]))
                except OSError:
                    skipped.append({"source": it["source"], "reason": "unreadable"})
                    continue
                arts.append({
                    "path": f"{spec.artifacts_rel}/{it['rel']}",
                    "source": it["source"],
                    "sha256": sha,
                    "bytes": it["bytes"],
                })
        planned.append((spec, arts, skipped))
    return planned


def _catalog(spec, arts, skipped, base: Path) -> dict:
    """Deterministic catalog of what this brain materialises (no timestamps)."""
    listed = {a["path"] for a in arts}
    root = base / spec.artifacts_rel
    extras: list[str] = []
    if root.is_dir():
        for p in sorted(root.rglob("*")):
            if p.is_file():
                rel = p.relative_to(base).as_posix()
                if rel not in listed:
                    extras.append(rel)
    return {
        "schema": CATALOG_SCHEMA,
        "brain": {
            "id": spec.id, "name": spec.name, "role": spec.role, "parent": ROOT_ID,
            "module": spec.module_rel, "artifacts_dir": spec.artifacts_rel,
        },
        "custody_locations": [{"path": norm(p), "exists": os.path.exists(p)} for p in spec.locations],
        "materialized": arts,
        "materialized_count": len(arts),
        "materialized_bytes": sum(int(a["bytes"]) for a in arts),
        "skipped": skipped,
        "unlisted_copies": extras,
    }


def _artifacts_digest(arts) -> str:
    return _canon_sha([[a["path"], a["sha256"]] for a in sorted(arts, key=lambda x: x["path"])])


def _evaluate(base: Path, specs) -> dict:
    es = base / "engine_state"
    one = _load(es / "one_root.json")
    declared = {b.get("id"): b for b in one.get("composite_brains") or []}
    one_ok = bool(one.get("digest") and (one.get("root") or {}).get("sovereign") is True
                  and all(spec.id in declared for spec in specs))
    brains = []
    catalogs = {}
    materialized = {}
    artifacts_ok = True
    for spec, arts, skipped in _plan(specs):
        cat = _catalog(spec, arts, skipped, base)
        catalogs[spec.id] = cat
        cat_sha = _canon_sha(cat)
        disk_arts_ok = True
        for a in arts:
            dest = base / a["path"]
            if not dest.is_file() or _sha_file(dest) != a["sha256"]:
                disk_arts_ok = False
                break
        artifacts_ok = artifacts_ok and disk_arts_ok
        on_disk = _load(base / spec.catalog_rel)
        cat_present = bool(on_disk) and _canon_sha(on_disk) == cat_sha
        entry = {
            "id": spec.id, "name": spec.name, "module": spec.module_rel,
            "catalog": spec.catalog_rel, "catalog_sha256": cat_sha,
            "artifacts": len(arts), "bytes": cat["materialized_bytes"],
            "artifacts_digest": _artifacts_digest(arts),
            "module_present": (base / spec.module_rel).is_file(),
            "catalog_present": cat_present,
            "artifacts_present": disk_arts_ok,
            "declared_in_one_root": bool(declared.get(spec.id)
                                         and declared[spec.id].get("module") == spec.module_rel),
        }
        brains.append(entry)
        materialized[spec.id] = arts
    checks = {
        "one_root_declares_each_brain": bool(
            one_ok and all(b["declared_in_one_root"] for b in brains)),
        "modules_in_tree": all(b["module_present"] for b in brains),
        "artifacts_in_tree_match_sources": bool(artifacts_ok and all(b["artifacts"] > 0 for b in brains)),
        "catalogs_match_expected": all(b["catalog_present"] for b in brains),
    }
    model = {
        "one_root_digest": one.get("digest"),
        "brains": [{k: b[k] for k in ("id", "module", "catalog_sha256", "artifacts", "bytes",
                                      "artifacts_digest")} for b in brains],
    }
    return {
        "engine": ENGINE, "schema": SCHEMA, "authority_effect": AUTHORITY,
        "one_root_digest": one.get("digest"),
        "brains": brains,
        "counts": {"brains": len(brains),
                   "artifacts": sum(b["artifacts"] for b in brains),
                   "bytes": sum(b["bytes"] for b in brains)},
        "checks": checks,
        "ok": all(checks.values()),
        "digest": _canon_sha(model),
        "generated_utc": _now(),
        "catalogs": catalogs,
        "materialized": materialized,
    }


def build(base=None, specs=None) -> dict:
    """Evaluate the consolidation from live sources and the tree, without writing."""
    base = Path(base) if base else REPO
    specs = tuple(specs) if specs is not None else BRAINS
    return _evaluate(base, specs)


def run(base=None, specs=None) -> dict:
    """Copy the declared artifact sets into Brains/artifacts, write catalogs and snapshot."""
    base = Path(base) if base else REPO
    specs = tuple(specs) if specs is not None else BRAINS
    es = base / "engine_state"
    ev = _evaluate(base, specs)
    copied = 0
    for brain_id, arts in ev["materialized"].items():
        for a in arts:
            dest = base / a["path"]
            if dest.is_file() and _sha_file(dest) == a["sha256"]:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".copy.tmp")
            shutil.copyfile(a["source"], tmp)
            os.replace(tmp, dest)
            if _sha_file(dest) != a["sha256"]:
                raise RuntimeError(f"readback mismatch after copy: {a['path']}")
            copied += 1
    for spec in specs:
        _write_json(base / spec.catalog_rel, ev["catalogs"][spec.id])
    ev = _evaluate(base, specs)
    snapshot = {k: v for k, v in ev.items() if k not in ("catalogs", "materialized")}
    snapshot["present"] = True
    _write_json(es / SNAP_NAME, snapshot)
    try:
        _append_jsonl(es / LOG_NAME, {
            "kind": "brains_run", "ts": snapshot["generated_utc"], "engine": ENGINE,
            "digest": snapshot["digest"], "ok": snapshot["ok"], "copied": copied,
            "counts": snapshot["counts"],
        })
    except Exception:
        pass
    return snapshot


def status(base=None, specs=None) -> dict:
    """Read-only: are the composite brains materialised in-tree, hash-verified and current?"""
    base = Path(base) if base else REPO
    es = base / "engine_state"
    snap = _load(es / SNAP_NAME)
    if not snap:
        return {
            "engine": ENGINE, "present": False, "fresh": False, "ok": False, "digest": None,
            "note": "no composite_brains.json yet; run `python -B -m Core.recomposition brains --action run`",
            "authority_effect": AUTHORITY,
        }
    specs = tuple(specs) if specs is not None else BRAINS
    ev = _evaluate(base, specs)
    fresh = bool(snap.get("digest") == ev["digest"]
                 and snap.get("one_root_digest") == ev["one_root_digest"])
    checks = dict(ev["checks"])
    checks["snapshot_current"] = fresh
    return {
        "engine": ENGINE, "present": True, "fresh": fresh, "ok": all(checks.values()),
        "digest": ev["digest"], "recorded_digest": snap.get("digest"),
        "one_root_digest": ev["one_root_digest"],
        "counts": ev["counts"],
        "brains": [{k: b[k] for k in ("id", "name", "module", "artifacts", "bytes",
                                      "artifacts_digest", "declared_in_one_root")} for b in ev["brains"]],
        "checks": checks,
        "generated_utc": snap.get("generated_utc"),
        "authority_effect": AUTHORITY,
    }


def verify(base=None, specs=None) -> dict:
    """Re-derive from the sources and report whether the tree/snapshot agree."""
    base = Path(base) if base else REPO
    specs = tuple(specs) if specs is not None else BRAINS
    snap = _load(base / "engine_state" / SNAP_NAME)
    ev = _evaluate(base, specs)
    return {
        "engine": ENGINE, "present": bool(snap), "agrees": bool(snap and snap.get("digest") == ev["digest"]
                                                           and snap.get("one_root_digest") == ev["one_root_digest"]),
        "ok": ev["ok"], "checks": ev["checks"], "digest": ev["digest"],
        "recorded_digest": snap.get("digest"), "counts": ev["counts"],
    }


def woven(base=None, specs=None) -> dict:
    """Is the composite-brain registry woven into the one-OS weave projection?

    Reads the weave document (built by ``engine_state/weave_build.py`` from the Brains/
    catalogs) and compares it with the registry and the catalog bytes on disk: every
    brain present with its current catalog sha, its module a ``brain.*`` thread, and the
    L1B composite-brains layer present. Read-only.
    """
    base = Path(base) if base else REPO
    specs = tuple(specs) if specs is not None else BRAINS
    wj = _load(base / "engine_state" / "fabrica_ultima_weave.json")
    cb = wj.get("composite_brains") or {}
    rows = {b.get("id"): b for b in cb.get("brains") or [] if isinstance(b, dict)}
    threads = wj.get("threads") or {}
    layers = {l.get("id"): l for l in
              ((wj.get("one_operating_system") or {}).get("layers") or []) if isinstance(l, dict)}
    checks = {"weave_present": bool(wj)}
    out = []
    for spec in specs:
        row = rows.get(spec.id) or {}
        cat_path = base / spec.catalog_rel
        cat_sha = _sha_file(cat_path) if cat_path.is_file() else None
        tid = "brain." + Path(spec.module_rel).stem
        out.append({
            "id": spec.id, "woven": bool(row),
            "catalog_sha256": cat_sha,
            "catalog_sha_matches": bool(row.get("catalog_sha256") and cat_sha
                                        and row.get("catalog_sha256") == cat_sha),
            "thread": tid, "thread_present": tid in threads,
        })
    checks["each_brain_woven"] = bool(out) and all(r["woven"] for r in out)
    checks["catalog_sha_matches"] = bool(out) and all(r["catalog_sha_matches"] for r in out)
    checks["brain_threads_present"] = bool(out) and all(r["thread_present"] for r in out)
    checks["count_matches"] = cb.get("count") == len(specs)
    checks["layer_present"] = bool(layers.get("L1B")
                                   and layers["L1B"].get("thread_count") == len(specs))
    return {
        "engine": WOVEN_ENGINE, "present": bool(cb), "ok": all(checks.values()),
        "checks": checks, "brains": out,
        "woven_ids": sorted(k for k in rows if k),
        "expected_ids": [s.id for s in specs],
        "count": cb.get("count"),
        "materialized_count": cb.get("materialized_count"),
        "materialized_bytes": cb.get("materialized_bytes"),
        "thread_ids": sorted(t for t in threads if str(t).startswith("brain.")),
    }
