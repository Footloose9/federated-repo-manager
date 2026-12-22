"""Published capability counts derived from the AST inventory, not corpus size.

R244/R245 finding: the runtime registers one ``Capability`` per assimilated
evidence item, so the ``capabilities_count`` published in checkpoints, engine
cycle payloads and lineage entries equalled corpus size (~162k) rather than
what the software can execute. This module is the single derivation those
publishers use: ``capabilities_count`` is the number of modules under Core/
and Faculties/ with at least one public callable (static AST scan, nothing
imported), and the evidence-index size is carried alongside under
``evidence_index_count`` so no fact is hidden or renamed away.

Read-only toward the repository; only ``correct_legacy_lineage`` writes, and
only to the explicit path it is given.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from Core.archaeology import capabilities as _inventory

REPO_ROOT = Path(__file__).resolve().parents[1]
BASIS = "ast_module_inventory"

_cache: dict = {}


def verified_counts(repo_root=None) -> dict:
    """Verified capability counts for ``repo_root`` (cached per process)."""
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    key = str(root.resolve()) if root.exists() else str(root)
    cached = _cache.get(key)
    if cached is None:
        inv = _inventory.inventory(root)
        tiers = inv["tiers"]
        cached = {
            "capabilities_count": int(tiers["executable_module"]),
            "capabilities_tested": int(tiers["tested_module"]),
            "capabilities_consumed": int(tiers["consumed_module"]),
            "modules_total": int(inv["modules_total"]),
            "capability_basis": BASIS,
        }
        _cache[key] = cached
    return dict(cached)


def publish_counts(evidence_index_size: int, repo_root=None) -> dict:
    """Fields published beside a cycle or checkpoint.

    ``capabilities_count`` is the verified executable-module count;
    ``evidence_index_count`` is the corpus-size figure that used to be
    mislabeled as capabilities.
    """
    out = verified_counts(repo_root)
    out["evidence_index_count"] = int(evidence_index_size)
    return out


def latest_checkpoint(state_dir) -> Optional[Path]:
    best = None
    for p in Path(state_dir).glob("checkpoint_cycle_*.json"):
        try:
            cycle = int(p.stem.rsplit("_", 1)[1])
        except ValueError:
            continue
        if best is None or cycle > best[0]:
            best = (cycle, p)
    return best[1] if best else None


def checkpoint_evidence_size(state_dir) -> int:
    """Read the pre-fix corpus figure from the newest checkpoint, if any."""
    path = latest_checkpoint(state_dir)
    if path is None:
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    try:
        return int(data.get("evidence_index_count",
                            data.get("capabilities_count", 0)) or 0)
    except (TypeError, ValueError):
        return 0


def correct_legacy_lineage(path, repo_root=None,
                           evidence_size: Optional[int] = None) -> dict:
    """Correct a static legacy lineage snapshot's capability counter.

    The file has no live writer and is no longer read. Its
    ``current_capabilities`` value is replaced by the verified count; the
    superseded figure is kept under ``legacy_evidence_corpus_count`` and the
    provenance lives under ``capability_accounting``. Idempotent.
    """
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    first = data.get("capability_basis") != BASIS
    if first:
        data["legacy_evidence_corpus_count"] = data.get("current_capabilities")
    v = verified_counts(repo_root)
    if evidence_size is None:
        evidence_size = data.get("legacy_evidence_corpus_count")
        if evidence_size is None:
            evidence_size = data.get("current_capabilities")
    data["current_capabilities"] = v["capabilities_count"]
    data["capability_basis"] = BASIS
    acct = dict(data.get("capability_accounting") or {})
    acct.update({
        "capabilities_count": v["capabilities_count"],
        "capabilities_tested": v["capabilities_tested"],
        "capabilities_consumed": v["capabilities_consumed"],
        "modules_total": v["modules_total"],
        "evidence_index_count": int(evidence_size or 0),
        "superseded_field": "current_capabilities (previously evidence corpus size)",
    })
    if first or not acct.get("corrected_at"):
        acct["corrected_at"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    data["capability_accounting"] = acct
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return acct


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -B -m Core.capability_accounting")
    ap.add_argument("--repo-root", default=None)
    ap.add_argument("--correct-legacy-lineage", default=None,
                    help="correct this static lineage JSON in place")
    ap.add_argument("--evidence-size", type=int, default=None)
    args = ap.parse_args(argv)
    root = Path(args.repo_root) if args.repo_root else REPO_ROOT
    if args.correct_legacy_lineage:
        acct = correct_legacy_lineage(args.correct_legacy_lineage, root,
                                      args.evidence_size)
        print(json.dumps(acct, indent=2))
        return 0
    out = publish_counts(checkpoint_evidence_size(root / "engine_state"), root)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
