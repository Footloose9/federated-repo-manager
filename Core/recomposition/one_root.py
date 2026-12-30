"""ONE ROOT — the single sovereign root brain and its composite brains (R283).

There is one root brain: Fabrica Ultima / Original Root M001 at the canonical
checkout. The estate had been described with plural roots — the archaeology
census labels every walked path a ``root`` (hundreds of labels), the weave tiers
repository-root modules under a ``root.`` prefix, and the historical work lives
in other directories — but none of those is a second root:

  * Project Brain, Blueprint Genesis and the Root Brain work are composite
    brains inside the one root;
  * the subsystem weaves, faculties and their threads are its inner weaves
    (a weave within a weave);
  * the archive, mirror and work locations recorded by the census are custody
    locations of the same one root.

This module declares that single-root model from live sources and checks it.
It never edits the estate. ``run`` writes only the derived snapshot
``engine_state/one_root.json`` and the append-only
``engine_state/one_root_log.jsonl``. ``authority_effect``: NONE —
SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

ENGINE = "SOVEREIGN_ONE_ROOT_R001"
SCHEMA = "fu_one_root_v1"
SNAP_NAME = "one_root.json"
LOG_NAME = "one_root_log.jsonl"
AUTHORITY = "NONE — read-only declaration of the one root; SPARTAN_300_AGENTS.md governs"
REPO = Path(__file__).resolve().parents[2]

ROOT_ID = "FABRICA_ULTIMA_M001"
ROOT_NAME = "Fabrica Ultima"
ROOT_ALIASES = ("Original Root M001", "the one root brain")

ROOT_STATEMENT = (
    "There is one root: Fabrica Ultima, the one root brain and the one runtime. Project Brain, "
    "Blueprint Genesis and the Root Brain work are composite brains inside it; the subsystem "
    "weaves and faculties are inner weaves of the same root; the archive, mirror and work "
    "locations named in the archaeology census are custody locations of this one root, never "
    "separate roots. Fabrica Ultima brings it all together — a weave within a weave."
)

# The named composite brains inside the one root. Each entry's parent is the root; none is
# sovereign. Locations are observed for existence only (never walked: some hold >500k files).
COMPOSITE_BRAINS = (
    {
        "id": "project_brain",
        "name": "Project Brain",
        "role": "constituent project-brain lineage — composite brain inside the one root",
        "locations": (
            "C:/Users/iamhu/Documents/ChatGPT/Project Brain — Constituent Engineering",
            "C:/Users/iamhu/Documents/ProjectBrain",
            "C:/Users/iamhu/.project-brain",
        ),
        "repo_evidence": (
            "engine_state/root_brain_catalog_batch1.json",
            "Knowledge/R281_ESTATE_ASSIMILATION_SCOPE_DRAFT_20261228.md",
        ),
    },
    {
        "id": "blueprint_genesis",
        "name": "Blueprint Genesis",
        "role": "genesis lineage — composite brain inside the one root",
        "locations": (
            "C:/Users/iamhu/BlueprintGenesisRootBrain-R025",
            "R:/BlueprintGenesis",
            "R:/Blueprint_Genesis_Root_Recovery",
            "R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL",
        ),
        "repo_evidence": (
            "engine_state/estate_assimilation_manifest_batch2_genesis_recovery.json",
            "Knowledge/LIVING_BLUEPRINT_GENEALOGY_R150_20261218.md",
        ),
    },
    {
        "id": "root_brain_work",
        "name": "Root Brain work",
        "role": "owner-local Root Brain work lineage — composite brain inside the one root",
        "locations": (
            "C:/Users/iamhu/Documents/ChatGPT/Root Brain",
            "C:/Users/iamhu/Documents/RootBrainLocalGit",
        ),
        "repo_evidence": (
            "engine_state/estate_assimilation_manifest_batch1_root_brain.json",
            "engine_state/root_brain_catalog_batch1.json",
        ),
    },
)

# Location families for the census `root` labels: (family id, label, prefixes).
# The census calls every walked path a "root"; these families classify those labels as
# live subtrees of the one root or custody/archive/mirror copies of it. Longest prefix wins.
LOCATION_FAMILIES = (
    ("root_brain_work", "Root Brain work (C:)",
     ("C:/Users/iamhu/Documents/ChatGPT/Root Brain", "C:/Users/iamhu/Documents/RootBrainLocalGit")),
    ("project_brain_work", "Project Brain work (C:)",
     ("C:/Users/iamhu/Documents/ChatGPT/Project Brain", "C:/Users/iamhu/Documents/ProjectBrain",
      "C:/Users/iamhu/.project-brain")),
    ("blueprint_genesis", "Blueprint Genesis (C:/R:)",
     ("C:/Users/iamhu/BlueprintGenesisRootBrain-R025", "R:/BlueprintGenesis",
      "R:/Blueprint_Genesis_Root_Recovery", "R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL")),
    ("github_reconciliation", "GitHub reconciliation 20261216 (C:/F:)",
     ("C:/Users/iamhu/Documents/GitHub_Reconciliation_20261216",
      "F:/EstateArchive/GitHub_Reconciliation_20261216")),
    ("clawmas", "CLAWMAS sandbox (C:/F:)",
     ("C:/Users/iamhu/Documents/CLAWMAS_2026", "F:/EstateArchive/Documents_CLAWMAS_2026")),
    ("openclaw", "OpenClaw state (C:)",
     ("C:/Users/iamhu/.openclaw", "C:/Users/iamhu/OpenClaw")),
    ("estate_archive_f", "Estate archive (F:)", ("F:/EstateArchive",)),
    ("fabricaultima_archive_f", "FabricaUltima archive (F:)", ("F:/FabricaUltima",)),
    ("fabricaultima_archive_r", "FabricaUltima archive (R:)", ("R:/FabricaUltima",)),
    ("github_estate", "GitHub estate mirror (F:)", ("F:/GitHub_Estate",)),
    ("obsidian_vault", "Obsidian vault — Fabrica Ultima state store (C:)",
     ("C:/Users/iamhu/Obsidian", "C:/Users/iamhu/Documents/Obsidian Vault")),
    ("codex_work", "Codex work (C:/Users/iamhu/Documents/Codex)",
     ("C:/Users/iamhu/Documents/Codex",)),
    ("rara_work", "RaRa dossiers / work (C:)",
     ("C:/Users/iamhu/Documents/_RaRa_Dossiers", "C:/Users/iamhu/Documents/_RaRa_Work")),
    ("scientia_universalis", "Scientia Universalis (C:)",
     ("C:/Users/iamhu/Documents/ScientiaUniversalis",)),
    ("r052k6", "R052K6 lineage (C:)", ("C:/Users/iamhu/Documents/R052K6",)),
    ("chatgpt_work_parent", "ChatGPT work parent (C:)",
     ("C:/Users/iamhu/Documents/ChatGPT",)),
    ("owner_home_other", "Other owner-home work (C:/Users/iamhu)",
     ("C:/Users/iamhu",)),
)

RUNTIME_ARTIFACTS = (
    "weave_runtime.json", "fabrica_ultima_weave.json", "steward.json", "trace_gap.json",
    "self_drive_status.json", "lexicon.jsonl", "archaeology_ledger.db",
)

DIGEST_KEYS = ("root", "composite_brains", "inner_weaves", "location_families", "sources")

NOTES = (
    "The archaeology ledger's `root` column names the walk source of each occurrence, not a "
    "sovereign root; location_families classifies every such label as a live subtree of the "
    "one root or a custody/archive/mirror copy of it.",
    "The weave's `root.` thread tier names modules at the repository root (a path tier); it "
    "is not a second root.",
    "hashes_upper_bound sums each label's distinct hashes; the same content seen under two "
    "labels is counted under both.",
)


# --------------------------------------------------------------------------- io helpers
def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _atomic_write_json(path: Path, obj) -> str:
    text = json.dumps(obj, indent=1, sort_keys=True) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def _norm_path(p) -> str:
    return os.fspath(p).replace("\\", "/").rstrip("/")


# --------------------------------------------------------------------------- sources
def _ledger_counts(base: Path):
    """Cheap ledger identity: occurrence count, max id, distinct census labels."""
    db = base / "engine_state" / "archaeology_ledger.db"
    if not db.is_file():
        return None
    try:
        conn = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True, timeout=10.0)
        try:
            occ = int(conn.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0])
            mx = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM occurrence").fetchone()[0])
            labels = int(conn.execute("SELECT COUNT(DISTINCT root) FROM occurrence").fetchone()[0])
        finally:
            conn.close()
        return {"occurrences": occ, "max_id": mx, "root_labels": labels}
    except Exception:
        return None


def _ledger_labels(base: Path):
    """Expensive census aggregate: (root label, occurrences, distinct hashes) per label."""
    db = base / "engine_state" / "archaeology_ledger.db"
    if not db.is_file():
        return []
    try:
        conn = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True, timeout=30.0)
        try:
            rows = conn.execute(
                "SELECT root, COUNT(*), COUNT(DISTINCT content_sha256) FROM occurrence "
                "GROUP BY root"
            ).fetchall()
        finally:
            conn.close()
        return [(str(r[0]), int(r[1]), int(r[2])) for r in rows]
    except Exception:
        return []


def source_state(base=None) -> dict:
    """The cheap identity of what this snapshot is derived from (freshness contract)."""
    base = Path(base) if base else REPO
    es = base / "engine_state"
    rt = _load(es / "weave_runtime.json")
    lc = _ledger_counts(base)
    return {
        "weave_digest": rt.get("digest"),
        "ledger_occurrences": (lc or {}).get("occurrences"),
        "ledger_max_id": (lc or {}).get("max_id"),
        "ledger_root_labels": (lc or {}).get("root_labels"),
    }


# --------------------------------------------------------------------------- classification
def _family_for(label: str, base_norm: str):
    low = _norm_path(label).lower()
    root_norm = base_norm.lower()
    if low == root_norm or low.startswith(root_norm + "/"):
        return ("sovereign_root", "Fabrica Ultima live tree (the one root)")
    best = None
    for fid, flabel, prefixes in LOCATION_FAMILIES:
        for pref in prefixes:
            p = pref.lower()
            if low == p or low.startswith(p + "/"):
                if best is None or len(p) > best[0]:
                    best = (len(p), fid, flabel)
    if best:
        return (best[1], best[2])
    parts = [x for x in _norm_path(label).split("/") if x]
    key = "/".join(parts[:3]) or "(empty)"
    return ("other:" + key.lower(), "Other: " + key)


def _location_families(base: Path, labels):
    base_norm = _norm_path(base)
    fam = {}
    for label, occ, hashes in labels:
        fid, flabel = _family_for(label, base_norm)
        e = fam.setdefault(fid, {
            "id": fid, "label": flabel, "sovereign": False,
            "within_root": fid == "sovereign_root",
            "census_labels": 0, "occurrences": 0, "hashes_upper_bound": 0,
            "sample_labels": [],
        })
        e["census_labels"] += 1
        e["occurrences"] += int(occ)
        e["hashes_upper_bound"] += int(hashes)
        if len(e["sample_labels"]) < 3:
            e["sample_labels"].append(_norm_path(label))
    out = sorted(fam.values(), key=lambda e: (-e["occurrences"], e["id"]))
    for e in out:
        e["role"] = ("live subtree of the one root" if e["within_root"]
                     else "custody / archive / mirror copy of the one root")
    return out


def _composite_entries(base: Path):
    entries = []
    for spec in COMPOSITE_BRAINS:
        locs = []
        for raw in spec["locations"]:
            try:
                exists = os.path.exists(raw)
            except OSError:
                exists = False
            locs.append({"path": _norm_path(raw), "exists": bool(exists)})
        evidence = [{"path": rel, "exists": (base / rel).is_file()} for rel in spec["repo_evidence"]]
        entries.append({
            "id": spec["id"], "name": spec["name"], "kind": "composite_brain",
            "role": spec["role"], "parent": ROOT_ID, "sovereign": False, "within_root": True,
            "locations": locs, "repo_evidence": evidence,
            "basis_present": bool(any(l["exists"] for l in locs) or any(e["exists"] for e in evidence)),
        })
    return entries


def _inner_weaves(base: Path, weave_doc: dict):
    threads = weave_doc.get("threads") or {}
    subs = weave_doc.get("subsystems") or {}
    tiers = {}
    for tid in threads:
        tier = str(tid).split(".")[0]
        tiers[tier] = tiers.get(tier, 0) + 1
    subsystems = []
    for key in sorted(subs):
        v = subs[key] if isinstance(subs[key], dict) else {}
        subsystems.append({
            "id": v.get("id") or key, "name": v.get("name") or key,
            "threads": len(v.get("threads") or []),
        })
    faculties = []
    for key in sorted(threads):
        v = threads[key]
        if isinstance(v, dict) and v.get("kind") == "faculty":
            faculties.append({
                "id": v.get("id") or key,
                "name": str(key).split(".")[-1].replace("_", " ").title(),
                "path": v.get("path"),
            })
    return {
        "statement": ("The subsystem weaves and faculties are inner weaves of the one root — "
                      "a weave within a weave; none is a competing OS or a separate root."),
        "subsystems": subsystems,
        "faculties": faculties,
        "threads": {"total": len(threads), "by_tier": dict(sorted(tiers.items()))},
        "tier_note": ("The 'root' tier is modules at the repository root (a path tier), "
                      "not a second root."),
    }


def _one_runtime(base: Path, es: Path, rt: dict):
    sds = _load(es / "self_drive_status.json")
    active = sds.get("active_drivers")
    homes = []
    try:
        homes = sorted(p.name for p in base.iterdir() if p.is_dir() and p.name == "engine_state")
    except OSError:
        pass
    artifacts = {name: (es / name).is_file() for name in RUNTIME_ARTIFACTS}
    return {
        "id": ROOT_ID + "_RUNTIME",
        "state_home": _norm_path(es),
        "state_homes": homes,
        "cli": "python -B -m Core.recomposition",
        "governing_entrypoint": "SPARTAN_300_AGENTS.md",
        "driver_pid": sds.get("pid"),
        "live_drivers": [str(d).split("|")[0] for d in active] if isinstance(active, list) else [],
        "active_drivers": list(active) if isinstance(active, list) else [],
        "last_outcome": sds.get("last_outcome"),
        "measured_fidelity": sds.get("measured_fidelity"),
        "proven_morphisms": sds.get("proven_morphisms"),
        "weave_cycle": rt.get("cycle"),
        "weave_digest": rt.get("digest"),
        "artifacts": artifacts,
    }


# --------------------------------------------------------------------------- checks
def _checks(base: Path, root: dict, composite: list, inner: dict, families: list,
            one_runtime: dict, sources: dict) -> dict:
    try:
        from . import weave as wvm
        wst = wvm.status(base)
    except Exception:
        wst = {}
    seeds = [root] + composite + families
    one_sovereign = bool(
        root.get("sovereign") is True and int(root.get("count", 0)) == 1
        and all(x.get("sovereign") is False for x in seeds[1:])
    )
    composite_ok = bool(
        len(composite) == len(COMPOSITE_BRAINS)
        and all(b.get("parent") == ROOT_ID and b.get("sovereign") is False for b in composite)
        and all(b.get("basis_present") for b in composite)
    )
    tiers_total = sum((inner.get("threads") or {}).get("by_tier", {}).values())
    inner_ok = bool(
        len(inner.get("subsystems") or []) > 0
        and len(inner.get("faculties") or []) > 0
        and tiers_total == (inner.get("threads") or {}).get("total")
        and tiers_total > 0
    )
    families_ok = bool(
        families
        and all(f.get("sovereign") is False for f in families)
        and any(f.get("within_root") for f in families)
        and sum(int(f.get("census_labels", 0)) for f in families) == sources.get("ledger_root_labels")
    )
    homes = one_runtime.get("state_homes") or []
    home_ok = bool(homes == ["engine_state"]
                   and _norm_path(base / "engine_state") == one_runtime.get("state_home"))
    # A scheduled invocation that finds the long-lived watcher alive records last_outcome
    # "skipped" with that one driver in active_drivers — that is one driver, not two.
    # Two or more distinct drivers listed at once is the plural-runtime condition.
    live = {str(d).split("|")[0] for d in (one_runtime.get("active_drivers") or []) if str(d)}
    single_driver = bool(
        isinstance(one_runtime.get("driver_pid"), int) and len(live) <= 1
    )
    artifacts_ok = bool(all((one_runtime.get("artifacts") or {}).values()))
    weave_ok = bool(wst.get("present") and wst.get("fresh") and wst.get("ok"))
    return {
        "one_sovereign_root": one_sovereign,
        "composite_brains_under_root": composite_ok,
        "inner_weaves_under_root": inner_ok,
        "location_families_of_one_root": families_ok,
        "one_state_home": home_ok,
        "single_driver": single_driver,
        "runtime_artifacts_in_one_home": artifacts_ok,
        "weave_runtime_current": weave_ok,
    }


# --------------------------------------------------------------------------- build / run / status
def build(base=None) -> dict:
    """Evaluate the single-root model from live sources (no writes)."""
    base = Path(base) if base else REPO
    base = base.resolve()
    es = base / "engine_state"
    weave_doc = _load(es / "fabrica_ultima_weave.json")
    rt = _load(es / "weave_runtime.json")
    sources = source_state(base)
    labels = _ledger_labels(base) if sources.get("ledger_root_labels") else []

    root = {
        "id": ROOT_ID, "name": ROOT_NAME, "aliases": list(ROOT_ALIASES),
        "sovereign": True, "count": 1,
        "path": _norm_path(base), "state_home": _norm_path(es),
        "governing_entrypoint": "SPARTAN_300_AGENTS.md",
        "runtime_entrypoint": "python -B -m Core.recomposition",
        "statement": ROOT_STATEMENT,
    }
    composite = _composite_entries(base)
    inner = _inner_weaves(base, weave_doc)
    families = _location_families(base, labels)
    one_runtime = _one_runtime(base, es, rt)
    checks = _checks(base, root, composite, inner, families, one_runtime, sources)
    checks["sources_current"] = True

    payload = {
        "engine": ENGINE,
        "schema": SCHEMA,
        "authority_effect": AUTHORITY,
        "root": root,
        "sovereign_count": 1,
        "composite_brains": composite,
        "inner_weaves": inner,
        "location_families": families,
        "location_families_total": len(families),
        "census_root_labels": sources.get("ledger_root_labels"),
        "one_runtime": one_runtime,
        "sources": sources,
        "checks": checks,
        "ok": all(checks.values()),
        "notes": list(NOTES),
        "generated_utc": _now(),
    }
    # The digest covers the deterministic model only: live runtime observations (driver pid,
    # last outcome, checks recomputed from live files) are evidence, not identity.
    digest_src = {k: payload[k] for k in DIGEST_KEYS}
    payload["digest"] = hashlib.sha256(
        json.dumps(digest_src, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return payload


def run(base=None) -> dict:
    """Build and publish engine_state/one_root.json (the only write, plus an append log row)."""
    base = Path(base) if base else REPO
    es = Path(base) / "engine_state"
    payload = build(base)
    prev = _load(es / SNAP_NAME)
    payload["present"] = True
    payload["generated_utc"] = _now()
    _atomic_write_json(es / SNAP_NAME, payload)
    row = {
        "kind": "one_root_run", "ts": payload["generated_utc"], "engine": ENGINE,
        "digest": payload["digest"], "ok": payload["ok"],
        "changed": prev.get("digest") != payload["digest"],
        "sources": payload["sources"],
        "checks": payload["checks"],
        "authority": "read-only declaration; nothing in the estate edited",
    }
    try:
        _append_jsonl(es / LOG_NAME, row)
    except Exception:
        pass
    return payload


def status(base=None) -> dict:
    """Read-only: is the recorded one-root declaration current and green?"""
    base = Path(base) if base else REPO
    es = Path(base) / "engine_state"
    snap = _load(es / SNAP_NAME)
    if not snap:
        return {
            "engine": ENGINE, "present": False, "fresh": False, "ok": False,
            "digest": None, "sources": source_state(base),
            "note": "no one_root.json yet; run `python -B -m Core.recomposition one-root --action run`",
            "authority_effect": AUTHORITY,
        }
    cur = source_state(base)
    fresh = bool(snap.get("sources") == cur)
    checks = dict(snap.get("checks") or {})
    checks["sources_current"] = fresh
    # live facts are re-read rather than trusted from the snapshot
    sds = _load(es / "self_drive_status.json")
    active = sds.get("active_drivers") if isinstance(sds.get("active_drivers"), list) else []
    live = {str(d).split("|")[0] for d in active if str(d)}
    checks["single_driver"] = bool(isinstance(sds.get("pid"), int) and len(live) <= 1)
    checks["runtime_artifacts_in_one_home"] = all((es / name).is_file() for name in RUNTIME_ARTIFACTS)
    ok = bool(checks) and all(checks.values())
    return {
        "engine": ENGINE,
        "present": True,
        "fresh": fresh,
        "ok": ok,
        "digest": snap.get("digest"),
        "root": snap.get("root") or {},
        "sovereign_count": snap.get("sovereign_count"),
        "composite_brains": snap.get("composite_brains") or [],
        "inner_weaves": {
            "subsystems": len((snap.get("inner_weaves") or {}).get("subsystems") or []),
            "faculties": len((snap.get("inner_weaves") or {}).get("faculties") or []),
            "threads": ((snap.get("inner_weaves") or {}).get("threads") or {}),
        },
        "location_families_total": snap.get("location_families_total"),
        "census_root_labels": snap.get("census_root_labels"),
        "one_runtime": snap.get("one_runtime") or {},
        "sources": snap.get("sources"),
        "checks": checks,
        "generated_utc": snap.get("generated_utc"),
        "authority_effect": AUTHORITY,
    }


def verify(base=None) -> dict:
    """Re-evaluate from live sources and report whether the recorded snapshot agrees."""
    base = Path(base) if base else REPO
    es = Path(base) / "engine_state"
    snap = _load(es / SNAP_NAME)
    fresh_build = build(base)
    if not snap:
        return {"engine": ENGINE, "present": False, "agrees": False, "ok": fresh_build["ok"],
                "checks": fresh_build["checks"]}
    # compare the deterministic model only (stamps and live observations are evidence)
    diffs = [k for k in DIGEST_KEYS if snap.get(k) != fresh_build.get(k)]
    return {
        "engine": ENGINE, "present": True, "agrees": not diffs, "diff_keys": diffs,
        "ok": fresh_build["ok"], "checks": fresh_build["checks"],
        "digest": fresh_build["digest"], "recorded_digest": snap.get("digest"),
    }
