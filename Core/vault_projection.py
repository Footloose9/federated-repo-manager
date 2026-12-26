"""Post-cycle projection from the Fabrica Ultima core into the Obsidian vault.

The vault is both an assimilation source (vault -> core store) and a read
contract (core -> vault notes).  This module owns the second direction:

* ``EXCELSIOR/PROGRESS_TRACKER.md`` — measured runtime snapshot and assimilation
  origin counts, refreshed from the engine after the cycle completed.
* ``EXCELSIOR/OPERATING_HUD.md`` — the canonical human HUD rendered by
  ``engine_state/estate_operating_hud.py`` with a fresh post-cycle runtime
  snapshot prepended, so a stale ledger cannot masquerade as this cycle.
* ``EXCELSIOR/CORE_INTEGRATION.md`` — the wiring contract between core
  assimilation, retrieval, the post-cycle hook, and the vault notes.
* ``INDEX.md`` — a bounded, idempotent link block pointing at those notes.

All writes are atomic (tmp + replace) and idempotent.  Projection is advisory:
it is read-contract output, never a lease, gate, or authorization.
"""

from __future__ import annotations

import datetime as _dt
import importlib.util
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


SCHEMA = "core_vault_projection_v1"
LINK_START = "<!-- CORE_INTEGRATION_LINKS:START -->"
LINK_END = "<!-- CORE_INTEGRATION_LINKS:END -->"

PROGRESS_REL = "EXCELSIOR/PROGRESS_TRACKER.md"
HUD_REL = "EXCELSIOR/OPERATING_HUD.md"
INTEGRATION_REL = "EXCELSIOR/CORE_INTEGRATION.md"
INDEX_REL = "INDEX.md"


def default_vault_root() -> Optional[str]:
    """Return the configured vault root when it exists, else ``None``."""
    root = os.environ.get("FABRICA_OBSIDIAN_VAULT") or r"C:\Users\iamhu\Obsidian"
    return root if os.path.isdir(root) else None


def _utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _origin_bucket(source_path: str, vault_root: Optional[str] = None) -> str:
    low = (source_path or "").replace("/", "\\").lower()
    if vault_root and source_path:
        try:
            src = os.path.normcase(os.path.abspath(source_path))
            vr = os.path.normcase(os.path.abspath(vault_root))
            if os.path.commonpath([src, vr]) == vr:
                return "obsidian_vault"
        except (ValueError, OSError):
            pass
    if "\\obsidian\\" in low:
        return "obsidian_vault"
    if "\\fabricaultima\\" in low:
        return "fabrica_ultima"
    if "\\root brain\\" in low:
        return "root_brain"
    return "other"


def _store_origins(store: Dict[str, Any], vault_root: Optional[str] = None) -> Dict[str, int]:
    counts = {"obsidian_vault": 0, "fabrica_ultima": 0, "root_brain": 0, "other": 0}
    for rec in (store or {}).values():
        if not isinstance(rec, dict):
            continue
        bucket = _origin_bucket(str(rec.get("source_path") or ""), vault_root)
        counts[bucket] = counts.get(bucket, 0) + 1
    return counts


def _engine_morphisms(engine: Any) -> List[Any]:
    getter = getattr(engine, "_get_all_morphisms", None)
    if callable(getter):
        try:
            return list(getter())
        except Exception:
            pass
    te = getattr(engine, "transfer_engine", None)
    morphs = getattr(te, "morphisms", None)
    if isinstance(morphs, dict):
        out = []
        for group in morphs.values():
            if isinstance(group, (list, tuple)):
                out.extend(group)
        return out
    return []


def _capability_count(engine: Any) -> int:
    te = getattr(engine, "transfer_engine", None)
    idx = getattr(te, "capability_index", None)
    if hasattr(idx, "__len__"):
        try:
            return len(idx)
        except Exception:
            return 0
    caps = getattr(engine, "capabilities", None)
    if hasattr(caps, "__len__"):
        try:
            return len(caps)
        except Exception:
            return 0
    return 0


def build_engine_snapshot(engine: Any, result: Any = None,
                          vault_root: Optional[str] = None) -> Dict[str, Any]:
    """Build a plain-data snapshot from the live engine *after* a cycle."""
    cycle = getattr(result, "cycle", None)
    if cycle is None:
        cycle = getattr(engine, "cycle_count", 0)
    store = getattr(engine, "_assimilation_store", None) or {}
    if not isinstance(store, dict):
        store = {}
    origins = _store_origins(store, vault_root)
    morphs = _engine_morphisms(engine)
    proven = [m for m in morphs if getattr(m, "proven", False)]
    fidelities = []
    for m in proven:
        try:
            fidelities.append(float(getattr(m, "fidelity", 0.0)))
        except (TypeError, ValueError):
            pass
    measured = (sum(fidelities) / len(fidelities)) if fidelities else 0.0

    roots: List[str] = []
    for attr in ("estate_roots", "_assimilation_roots"):
        values = getattr(engine, attr, None) or []
        if isinstance(values, (str, bytes)):
            values = [values]
        for value in values:
            try:
                item = os.path.abspath(str(value))
            except Exception:
                continue
            if item not in roots:
                roots.append(item)

    def _f(name: str, default: Any = None) -> Any:
        value = getattr(result, name, default) if result is not None else default
        return value

    return {
        "schema": SCHEMA,
        "projected_at_utc": _utc_now(),
        "cycle": cycle,
        "cycle_count": getattr(engine, "cycle_count", cycle),
        "fidelity": _f("excelsior_fidelity", None),
        "hypothesis_fidelity": _f("excelsior_hypothesis_fidelity", None),
        "measured_fidelity": measured,
        "proven_morphisms": len(proven),
        "total_morphisms": len(morphs),
        "capabilities": _capability_count(engine),
        "treasures_acquired": _f("treasures_acquired", 0),
        "monsters_slain": _f("monsters_slain", 0),
        "synthesis_count": _f("synthesis_count", 0),
        "assessment": _f("assessment", "IN_PROGRESS"),
        "assimilation_store_records": len(store),
        "assimilation_origins": origins,
        "estate_roots": roots,
        "projection_schema": "core_vault_projection_v1",
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _snapshot_table(snap: Dict[str, Any]) -> str:
    origins = snap.get("assimilation_origins") or {}
    return "\n".join([
        "| Field | Value |",
        "|---|---|",
        f"| Cycle | `{_fmt(snap.get('cycle'))}` |",
        f"| Measured fidelity | `{_fmt(snap.get('fidelity'))}` |",
        f"| Hypothesis fidelity | `{_fmt(snap.get('hypothesis_fidelity'))}` |",
        f"| Proven / total morphisms | `{_fmt(snap.get('proven_morphisms'))}` / `{_fmt(snap.get('total_morphisms'))}` |",
        f"| Capabilities | `{_fmt(snap.get('capabilities'))}` |",
        f"| Treasures · monsters · syntheses | `{_fmt(snap.get('treasures_acquired'))}` · `{_fmt(snap.get('monsters_slain'))}` · `{_fmt(snap.get('synthesis_count'))}` |",
        f"| Assessment | `{_fmt(snap.get('assessment'))}` |",
        f"| Assimilation store records | `{_fmt(snap.get('assimilation_store_records'))}` |",
        f"| Vault-origin records | `{_fmt(origins.get('obsidian_vault', 0))}` |",
        f"| Fabrica / Root Brain / other | `{_fmt(origins.get('fabrica_ultima', 0))}` / `{_fmt(origins.get('root_brain', 0))}` / `{_fmt(origins.get('other', 0))}` |",
    ])


def _read_lineage(estate_root: Optional[Path]) -> Dict[str, Any]:
    if estate_root is None:
        return {}
    path = estate_root / "lineage_learning_index.json"
    try:
        import json
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _render_canonical_hud() -> str:
    """Render the existing HUD module in-process; returns '' on failure."""
    hud_path = _repo_root() / "engine_state" / "estate_operating_hud.py"
    try:
        spec = importlib.util.spec_from_file_location(
            "_fu_estate_operating_hud_for_projection", str(hud_path))
        if spec is None or spec.loader is None:
            return ""
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        model = module.build_model()
        return module.render_markdown(model)
    except Exception as exc:
        return f"_HUD render unavailable: {type(exc).__name__}: {exc}_\n"


def _render_progress(snap: Dict[str, Any], lineage: Dict[str, Any]) -> str:
    faculty = lineage.get("faculty_distribution") or {}
    top_faculty = sorted(faculty.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    fac_lines = "\n".join(f"| {name} | `{count}` |" for name, count in top_faculty) or "| — | — |"
    roots = "\n".join(f"- `{r}`" for r in snap.get("estate_roots", [])) or "- —"
    return f"""# Progress Tracker — Fabrica Ultima

<!-- fabrica-ultima:generated-projection v1 -->
*Post-cycle projection written by `Core/vault_projection.py`. Generated {snap['projected_at_utc']}.*

> Read-only projection over one Root state. This note is not a lease, gate, or authorization.

## Live runtime snapshot (this cycle)

{_snapshot_table(snap)}

## Historical lineage index

| Field | Value |
|---|---|
| Generation | `{_fmt(lineage.get('current_generation'))}` |
| Historical cycles | `{_fmt(lineage.get('historical_cycles'))}` |
| Historical morphisms | `{_fmt(lineage.get('current_morphisms'))}` |
| Historical fidelity | `{_fmt(lineage.get('current_fidelity'))}` |
| Historical capabilities | `{_fmt(lineage.get('current_capabilities'))}` |
| Symbionic state | `{_fmt(lineage.get('symbionic_state'))}` |

> The lineage index is the persisted historical summary; the snapshot above is the
> cycle that just completed and may legitimately be newer.

### Top faculty distribution (lineage)

| Faculty | Count |
|---|---|
{fac_lines}

## Estate roots in scope

{roots}

## Related notes

- [Operating HUD](OPERATING_HUD.md)
- [Core integration contract](CORE_INTEGRATION.md)
- [Vault master index](../INDEX.md)
"""


def _render_integration(snap: Dict[str, Any]) -> str:
    return f"""# Core Integration — Fabrica Ultima ↔ Obsidian Vault

<!-- fabrica-ultima:generated-projection v1 -->
*Written by `Core/vault_projection.py`. Generated {snap['projected_at_utc']}.*

> The vault is an assimilation source **and** a read contract. Projection is advisory and
> read-only with respect to the engine; it never grants authority.

## Bidirectional wiring

| Direction | Mechanism | Location |
|---|---|---|
| Vault → core | Bounded rotating assimilation (content-hash idempotent, read-only roots, `.obsidian` skipped) | `Core/assimilation.py`, engine `configure_assimilation` |
| Query | BM25-style retrieval over title/body text, paths excluded from ranking | `Core.assimilation.retrieve`, engine `retrieve_knowledge` |
| Core → vault | Post-cycle projection hook inside `run_cycle` | `Core/autonomous_integration.py` → `Core/vault_projection.py` |
| Human read contract | Canonical HUD plus fresh post-cycle snapshot | [OPERATING_HUD.md](OPERATING_HUD.md) |
| Progress | Runtime snapshot + lineage summary | [PROGRESS_TRACKER.md](PROGRESS_TRACKER.md) |

## Latest cycle projection

{_snapshot_table(snap)}

## Retrieval contract

`engine.retrieve_knowledge(query, limit=10)` returns ranked records with title,
source path, score, and excerpt. Ranking uses document title and body tokens only;
generated capability keys and file paths are excluded so a hit demonstrates stored
knowledge rather than a guessed name.

## Post-cycle guarantee

After `run_cycle` persists state and records archaeology, `_project_vault_after_cycle`
atomically rewrites the three EXCELSIOR notes and refreshes the bounded link block in
`INDEX.md`. Failures are logged as warnings and never abort a cycle. Projection is
throttled by `configure_vault_projection(root, every=1)`.

## Related notes

- [Operating HUD](OPERATING_HUD.md)
- [Progress tracker](PROGRESS_TRACKER.md)
- [Vault master index](../INDEX.md)
"""


def _render_hud(snap: Dict[str, Any]) -> str:
    canonical = _render_canonical_hud()
    banner = f"""# Operating HUD — Fabrica Ultima

<!-- fabrica-ultima:generated-projection v1 -->
*Post-cycle projection {snap['projected_at_utc']} · read-only projection · not a lease or authorization.*

## Post-cycle runtime snapshot

{_snapshot_table(snap)}

---

"""
    if canonical:
        # Drop the canonical module's own H1 so the note keeps one title.
        body = re.sub(r"^#\s+Operating HUD[^\n]*\n+", "", canonical, count=1)
        return banner + body
    return banner + "## Canonical HUD unavailable\n\nSee [PROGRESS_TRACKER.md](PROGRESS_TRACKER.md).\n"


def _link_block() -> str:
    return "\n".join([
        LINK_START,
        "## Core ↔ vault projection",
        "- [EXCELSIOR/PROGRESS_TRACKER.md](EXCELSIOR/PROGRESS_TRACKER.md) — post-cycle runtime snapshot",
        "- [EXCELSIOR/OPERATING_HUD.md](EXCELSIOR/OPERATING_HUD.md) — human read contract",
        "- [EXCELSIOR/CORE_INTEGRATION.md](EXCELSIOR/CORE_INTEGRATION.md) — bidirectional wiring contract",
        LINK_END,
    ])


def _update_index(vault_root: Path) -> None:
    path = vault_root / INDEX_REL
    existing = path.read_text(encoding="utf-8") if path.exists() else "# Fabrica Ultima Obsidian Vault — Master Index\n"
    block = _link_block()
    pattern = re.compile(
        re.escape(LINK_START) + r".*?" + re.escape(LINK_END), re.DOTALL)
    if pattern.search(existing):
        updated = pattern.sub(lambda _m: block, existing, count=1)
    else:
        anchor = "\n## 19 Faculty Tags"
        if anchor in existing:
            updated = existing.replace(anchor, "\n" + block + "\n" + anchor, 1)
        else:
            updated = existing.rstrip("\n") + "\n\n" + block + "\n"
    if updated != existing or not path.exists():
        _atomic_write(path, updated if updated.endswith("\n") else updated + "\n")


def project_core_to_vault(
    engine: Any,
    result: Any = None,
    *,
    vault_root: str,
    estate_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Project post-cycle core state into the vault; returns written paths."""
    root = Path(vault_root)
    eroot = Path(estate_root) if estate_root else _repo_root()
    snap = build_engine_snapshot(engine, result, vault_root=str(root))
    lineage = _read_lineage(eroot)

    progress_text = _render_progress(snap, lineage)
    hud_text = _render_hud(snap)
    integration_text = _render_integration(snap)

    _atomic_write(root / PROGRESS_REL, progress_text)
    _atomic_write(root / HUD_REL, hud_text)
    _atomic_write(root / INTEGRATION_REL, integration_text)
    _update_index(root)

    return {
        "schema": SCHEMA,
        "projected_at_utc": snap["projected_at_utc"],
        "cycle": snap["cycle"],
        "vault_root": str(root),
        "written": [PROGRESS_REL, HUD_REL, INTEGRATION_REL, INDEX_REL],
        "snapshot": snap,
    }
