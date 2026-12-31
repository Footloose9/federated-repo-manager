"""WEAVE_VIEWS_R001 — canonical view registry for the estate weave projection.

One registry defines every view once, so the Blender scene builder, the live add-on and
any downstream consumer (control panel, HTML, scripts) agree on the same view ids,
framing, collections, zoom ladder and marker vocabulary:

  * human views — one navigable view each (scene + base camera + micro/meso/macro
    zoom-ladder cameras + timeline markers bound to those cameras);
  * machine wall — every view as a labelled tile on one plane (collection instances of the
    same canonical collections, so a single datablock change updates every view at once);
  * markers — the shared legend (priority tiers, one-root live vs archive, frontier) so
    both a human and a machine read the same colours and meanings.

The registry is pure data (stdlib only): it writes ``engine_state/weave_views.json`` on
every weave refresh, stamped with the weave ``source_digest``, so every view is provably
the same state.  ``authority_effect``: NONE — read-only projection; SPARTAN_300_AGENTS.md
governs.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import math
import os
from pathlib import Path

ENGINE = "WEAVE_VIEWS_R001"
SCHEMA = "fu_weave_views_v1"
AUTHORITY = "NONE — read-only projection; SPARTAN_300_AGENTS.md governs"
GOVERNING = "SPARTAN_300_AGENTS.md"

# Every content collection in the weave scene; FU_LIGHTS_CAMERA is deliberately excluded so
# a collection instance never multiplies the scene lights.
ALL_CONTENT_COLLECTIONS = (
    "FU_L0_OS",
    "FU_L1_SUBSYSTEMS",
    "FU_L2_FACULTIES",
    "FU_L3_CORE",
    "FU_L4_COMPONENTS",
    "FU_L5_MORPHISM_WEAVE",
    "FU_RINGS",
    "FU_LABELS",
    "FU_WEAVE_LINKS",
    "FU_L1B_COMPOSITE_BRAINS",
    "FU_L6_COMPONENT_ATLAS",
    "FU_L7_ESTATE_ATLAS",
    "FU_L8_FRONTIER",
)

CORE_WEAVE_COLLECTIONS = (
    "FU_L0_OS",
    "FU_L3_CORE",
    "FU_L2_FACULTIES",
    "FU_L1_SUBSYSTEMS",
    "FU_L4_COMPONENTS",
    "FU_L5_MORPHISM_WEAVE",
    "FU_WEAVE_LINKS",
    "FU_LABELS",
    "FU_RINGS",
)

# Zoom bands, as multiples of the view's base frame width.  MICRO is the deepest detail,
# MACRO pulls back to the surrounding context; the ladder is ordered so a scrub (or a
# sorted band list) reads micro → close → meso → wide → macro.
BANDS = (
    ("micro", 0.25),
    ("close", 0.5),
    ("meso", 1.0),
    ("wide", 1.8),
    ("macro", 3.0),
)
MESO_BAND = "meso"

# Markers shared by every view (priority tier colours in priority_scores / blender_weave_scene
# and blender_weave_context, live-vs-archive in the estate atlas, the frontier panel colour).
MARKER_LEGEND = (
    {"id": "priority.P0_IMMEDIATE", "meaning": "P0 immediate priority", "material": "FU_CONTEXT_P0", "colour": "red"},
    {"id": "priority.P1_HIGH", "meaning": "P1 high priority", "material": "FU_CONTEXT_P1", "colour": "amber"},
    {"id": "priority.P2_ROUTINE", "meaning": "P2 routine priority", "material": "FU_CONTEXT_P2", "colour": "green"},
    {"id": "priority.unscored", "meaning": "no priority score yet", "material": "FU_CONTEXT_MAIN", "colour": "cyan"},
    {"id": "estate.live", "meaning": "live subtree (writable estate state)", "material": "FU_CONTEXT_LIVE", "colour": "green"},
    {"id": "estate.archive", "meaning": "archive / read-only location", "material": "FU_CONTEXT_ARCHIVE", "colour": "blue"},
    {"id": "frontier.snapshot", "meaning": "PPD / assimilation frontier snapshot", "material": "FU_CONTEXT_FRONTIER", "colour": "violet"},
    {"id": "text.label", "meaning": "human-readable label", "material": "FU_CONTEXT_TEXT", "colour": "white"},
)

# Each view: id, title, question (human-led), base_camera (existing render camera),
# target (world centre of the view), frame_width (world units at meso), elevation (degrees
# above the target for the ladder cameras; None = straight top-down), collections, and an
# optional top flag so ladder cameras are created straight down.
VIEW_DEFS = (
    {
        "id": "overview",
        "title": "Full Estate Overview",
        "kind": "human",
        "question": "What is the whole composite operating system doing right now?",
        "scene": "FU_VIEW_OVERVIEW",
        "base_camera": "FU_CAMERA_OVERVIEW",
        "target": [116.0, 0.0, 0.0],
        "frame_width": 330.0,
        "elevation": 300.0,
        "collections": list(ALL_CONTENT_COLLECTIONS),
    },
    {
        "id": "core_weave",
        "title": "Core Weave",
        "kind": "human",
        "question": "How are the Core threads, faculties, subsystems and components stitched together?",
        "scene": "FU_VIEW_CORE_WEAVE",
        "base_camera": "FU_CAMERA",
        "target": [0.0, 0.0, 1.0],
        "frame_width": 92.0,
        "elevation": 66.0,
        "collections": list(CORE_WEAVE_COLLECTIONS),
    },
    {
        "id": "top_map",
        "title": "Top Map",
        "kind": "human",
        "question": "Where is everything on the estate map, seen from directly above?",
        "scene": "FU_VIEW_TOP_MAP",
        "base_camera": "FU_CAMERA_TOP",
        "target": [116.0, 0.0, 0.0],
        "frame_width": 330.0,
        "elevation": None,
        "collections": list(ALL_CONTENT_COLLECTIONS),
    },
    {
        "id": "components",
        "title": "All Components",
        "kind": "human",
        "question": "Which of the every live component ids sits in which priority tier?",
        "scene": "FU_VIEW_COMPONENTS",
        "base_camera": "FU_CAMERA_COMPONENT_ATLAS",
        "target": [78.0, 0.0, 0.0],
        "frame_width": 96.0,
        "elevation": 110.0,
        "collections": ["FU_L6_COMPONENT_ATLAS"],
    },
    {
        "id": "estate_atlas",
        "title": "Locations + Census",
        "kind": "human",
        "question": "Which classified location families exist, which are live, and what is the measured census state?",
        "scene": "FU_VIEW_ESTATE_ATLAS",
        "base_camera": "FU_CAMERA_ESTATE_ATLAS",
        "target": [176.0, -2.0, 0.0],
        "frame_width": 104.0,
        "elevation": 110.0,
        "collections": ["FU_L7_ESTATE_ATLAS", "FU_L1B_COMPOSITE_BRAINS"],
    },
    {
        "id": "frontier",
        "title": "Frontier",
        "kind": "human",
        "question": "What is the observed PPD / assimilation frontier snapshot and what comes next?",
        "scene": "FU_VIEW_FRONTIER",
        "base_camera": "FU_CAMERA_FRONTIER",
        "target": [226.0, 0.0, 0.0],
        "frame_width": 48.0,
        "elevation": 90.0,
        "collections": ["FU_L8_FRONTIER"],
    },
)

# The machine wall: one plane, every view as a labelled tile, seen at once.
MACHINE_WALL = {
    "id": "machine_wall",
    "title": "Machine Wall — all views at once",
    "kind": "machine",
    "scene": "FU_VIEW_MACHINE_WALL",
    "camera": "FU_CAMERA_MACHINE_WALL",
    "collection": "FU_MACHINE_WALL",
    "origin": [116.0, -200.0, 0.0],
    "columns": 3,
    "tile_width": 120.0,
    "tile_height": 67.5,
    "gap": 10.0,
    "order": ["overview", "core_weave", "components", "top_map", "estate_atlas", "frontier"],
}


def _band_camera(view_id: str, band: str) -> str:
    return "FU_CAM_%s_%s" % (view_id.upper(), band.upper())


def views() -> list:
    """The human views with their derived zoom-ladder camera names (deterministic)."""
    out = []
    for view in VIEW_DEFS:
        item = copy.deepcopy(view)
        item["bands"] = {
            band: {"camera": _band_camera(view["id"], band), "scale": round(view["frame_width"] * mult, 3)}
            for band, mult in BANDS
        }
        item["stage_collection"] = "FU_STAGE_%s" % view["id"].upper()
        out.append(item)
    return out


def machine_wall_tiles() -> list:
    """Tile centres on the machine wall plane, in `order`."""
    order = MACHINE_WALL["order"]
    cols = MACHINE_WALL["columns"]
    rows = max(1, (len(order) + cols - 1) // cols)
    w = MACHINE_WALL["tile_width"]
    h = MACHINE_WALL["tile_height"]
    gap = MACHINE_WALL["gap"]
    ox, oy, oz = MACHINE_WALL["origin"]
    tiles = []
    for idx, view_id in enumerate(order):
        col, row = idx % cols, idx // cols
        cx = ox + (col - (cols - 1) / 2.0) * (w + gap)
        cy = oy + ((rows - 1) / 2.0 - row) * (h + gap)
        tiles.append({"view": view_id, "index": idx, "row": row, "column": col,
                      "center": [round(cx, 3), round(cy, 3), round(oz, 3)],
                      "width": w, "height": h})
    return tiles


# ------------------------------------------------------------------ recursive focus views
# The ring geometry below mirrors engine_state/blender_weave_scene.py (same RING_R, phase and
# ordering), so a focus camera lands on exactly the node the scene draws.
RING_R = {"core": 4.0, "fac": 6.5, "sub": 9.5, "gold": 13.5, "silver": 16.0, "copper": 18.5, "morph": 24.0}
STITCH_RING = (("gold_primary", "gold"), ("silver_secondary", "silver"), ("copper_tier4", "copper"))
FAMILY_COLUMNS = 4
FAMILY_X0, FAMILY_XS, FAMILY_Y0, FAMILY_YS = 158.0, 12.5, 23.0, 8.2
MAX_FOCUS_COMPONENTS = 16


def _ring_xy(radius: float, i: int, n: int, phase: float = 0.0):
    a = math.tau * i / max(1, n) + phase
    return (radius * math.cos(a), radius * math.sin(a))


def _slug(text, maxlen: int = 22) -> str:
    s = "".join(ch if ch.isalnum() else "_" for ch in str(text)).strip("_").upper()
    return (s or "X")[:maxlen]


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _focus_bands(prefix: str, frame_width: float) -> dict:
    return {band: {"camera": "%s_%s" % (prefix, band.upper()), "scale": round(frame_width * mult, 3)}
            for band, mult in BANDS}


def _unique_prefix(prefix: str, ident: str, used: set) -> str:
    """Blender camera names are capped at 63 bytes and must be unique; two slugs truncated to
    the same 22 chars (e.g. fabricaultima_archive_r / _f) would collide, so a hash suffix
    disambiguates deterministically."""
    if prefix not in used:
        used.add(prefix)
        return prefix
    suffix = hashlib.sha1(ident.encode("utf-8")).hexdigest()[:4].upper()
    base = prefix[: (57 - len(suffix) - 1)]
    candidate = "%s_%s" % (base, suffix)
    while candidate in used:
        suffix = hashlib.sha1((ident + suffix).encode("utf-8")).hexdigest()[:4].upper()
        candidate = "%s_%s" % (base[: (57 - len(suffix) - 1)], suffix)
    used.add(candidate)
    return candidate


def build_focus(base=None, *, max_components: int = MAX_FOCUS_COMPONENTS) -> list:
    """Generated recursive focus views derived from live estate data.

    level 1 = one focus per subsystem (the weave's r=9.5 ring) and per classified location
    family (the estate atlas grid); level 2 = one focus per priority component (P0 tier plus
    the top priority-ranked ids, on the r=13.5/16/18.5 component rings) carrying its stitched
    neighbours so a reader can keep descending by id.  Each focus has the same 5-band zoom
    ladder as the core views (cameras ``<camera_prefix>_<BAND>``) and a ``parent`` view,
    forming the recursion tree exported as ``recursion`` in the registry.
    """
    base = Path(base) if base else Path(__file__).resolve().parents[2]
    es = base / "engine_state"
    weave_doc = _read_json(es / "fabrica_ultima_weave.json") or {}
    prio_doc = _read_json(es / "priority_scores.json") or {}
    root_doc = _read_json(es / "one_root.json") or {}
    out = []

    subs = weave_doc.get("subsystems") or {}
    sub_ids = sorted(subs)
    for i, sid in enumerate(sub_ids):
        x, y = _ring_xy(RING_R["sub"], i, len(sub_ids), 0.1)
        info = subs.get(sid) or {}
        out.append({
            "id": "focus.subsystem.%s" % sid,
            "title": "Subsystem — %s" % (info.get("name") or sid),
            "kind": "focus", "level": 1,
            "anchor": {"kind": "subsystem", "id": sid},
            "parent": "core_weave",
            "question": "What lives inside subsystem %s and which %s threads belong to it?" % (
                sid, info.get("thread_count", len(info.get("threads") or []))),
            "target": [round(x, 3), round(y, 3), 0.5],
            "frame_width": 5.0, "elevation": 24.0,
            "collections": list(CORE_WEAVE_COLLECTIONS),
            "camera_prefix": "FU_FOCUS_SUB_%s" % _slug(sid),
            "threads": len(info.get("threads") or []),
        })

    families = root_doc.get("location_families") or []
    for idx, fam in enumerate(families):
        row, col = divmod(idx, FAMILY_COLUMNS)
        x = FAMILY_X0 + col * FAMILY_XS
        y = FAMILY_Y0 - row * FAMILY_YS
        fid = str((fam or {}).get("id") or "F%02d" % (idx + 1))
        out.append({
            "id": "focus.family.%s" % fid,
            "title": "Location — %s" % (fam.get("label") or fid),
            "kind": "focus", "level": 1,
            "anchor": {"kind": "location_family", "id": fid},
            "parent": "estate_atlas",
            "question": "What does location family %s cover and how much measured census state does it hold?" % fid,
            "target": [round(x, 3), round(y, 3), 0.3],
            "frame_width": 12.0, "elevation": 40.0,
            "collections": ["FU_L7_ESTATE_ATLAS"],
            "camera_prefix": "FU_FOCUS_FAM_%s" % _slug(fid),
            "census_labels": fam.get("census_labels"),
        })

    scores = {c: m for c, m in (prio_doc.get("scores") or {}).items() if isinstance(m, dict)}
    by_type = {}
    for cid, meta in scores.items():
        by_type.setdefault(str(meta.get("stitch_type") or "copper_tier4"), []).append(cid)
    pos = {}
    for stype, ring_key in STITCH_RING:
        group = sorted(by_type.get(stype, []),
                       key=lambda c: (-(scores[c].get("priority_score") or 0), c))
        for i, cid in enumerate(group):
            x, y = _ring_xy(RING_R[ring_key], i, len(group), 0.02)
            z = ((scores[cid].get("priority_score") or 0.0) / 100.0) * 6.0 - 2.2
            pos[cid] = (x, y, z)

    p0 = [c for c, m in scores.items() if str(m.get("priority_tier")) == "P0_IMMEDIATE"]
    ranked = sorted(scores, key=lambda c: (scores[c].get("priority_rank") or 999999, c))
    chosen = sorted(p0, key=lambda c: (scores[c].get("priority_rank") or 999999, c))
    for cid in ranked[:10]:
        if cid not in chosen:
            chosen.append(cid)
    chosen = chosen[:max_components]

    neighbors = {}
    for rel in ((weave_doc.get("component_weave") or {}).get("relations") or []):
        src, tgt = rel.get("source"), rel.get("target")
        if src and tgt:
            neighbors.setdefault(src, []).append(tgt)
            neighbors.setdefault(tgt, []).append(src)

    for n, cid in enumerate(chosen):
        if cid not in pos:
            continue
        x, y, z = pos[cid]
        meta = scores[cid]
        out.append({
            "id": "focus.component.%s" % cid,
            "title": "Component — %s" % cid[:44],
            "kind": "focus", "level": 2,
            "anchor": {"kind": "component", "id": cid,
                       "priority_tier": meta.get("priority_tier"),
                       "priority_rank": meta.get("priority_rank")},
            "parent": "core_weave",
            "question": "What is component %s and what is stitched to it?" % cid[:60],
            "target": [round(x, 3), round(y, 3), round(z, 3)],
            "frame_width": 4.0, "elevation": 14.0,
            "collections": list(CORE_WEAVE_COLLECTIONS),
            "camera_prefix": "FU_FOCUS_COMP_%02d" % (n + 1),
            "neighbors": sorted(set(neighbors.get(cid, [])))[:12],
        })

    used_prefixes = set()
    for view in out:
        view["camera_prefix"] = _unique_prefix(view["camera_prefix"], view["id"], used_prefixes)
        view["bands"] = _focus_bands(view["camera_prefix"], view["frame_width"])
    return out


def recursion_tree(focus_views: list) -> dict:
    """Levels and parent/child edges of the generated focus views (rooted at the core views)."""
    levels = {"0": [v["id"] for v in views()]}
    for lvl in sorted({int(f.get("level") or 1) for f in focus_views}):
        levels[str(lvl)] = [f["id"] for f in focus_views if int(f.get("level") or 1) == lvl]
    edges = [{"from": f.get("parent") or "core_weave", "to": f["id"]} for f in focus_views]
    return {"root": "overview", "levels": levels, "edges": edges}


def registry(digest: str = "", generated_utc: str = None, focus_views: list = None) -> dict:
    """The complete, deterministic view registry (human views + focus + machine wall + markers)."""
    if generated_utc is None:
        generated_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    focus = list(focus_views or [])
    return {
        "schema": SCHEMA,
        "engine": ENGINE,
        "generated_utc": generated_utc,
        "source_digest": digest or "",
        "governing_entrypoint": GOVERNING,
        "authority_effect": AUTHORITY,
        "coordinate_contract": {
            "plane": "XY (Z up)",
            "unit": "scene world units (weave coordinates)",
            "tile_mapping": "world p maps to tile_center + (p - target) * (tile_width / frame_width)",
        },
        "bands": [b for b, _ in BANDS],
        "marker_legend": [copy.deepcopy(m) for m in MARKER_LEGEND],
        "views": views(),
        "focus_views": focus,
        "recursion": recursion_tree(focus),
        "machine_wall": dict(copy.deepcopy(MACHINE_WALL), tiles=machine_wall_tiles()),
    }


def load(base=None):
    """Read engine_state/weave_views.json (None when absent or unreadable)."""
    base = Path(base) if base else Path(__file__).resolve().parents[2]
    try:
        return json.loads((base / "engine_state" / "weave_views.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def describe(base=None) -> dict:
    """Machine view index: the registry plus a freshness verdict against the weave runtime.

    ``current`` is true only when the registry's source digest equals the weave runtime's
    digest, so a machine reader can tell whether the views describe the live estate state.
    """
    base = Path(base) if base else Path(__file__).resolve().parents[2]
    es = base / "engine_state"
    reg = load(base)
    try:
        rt = json.loads((es / "weave_runtime.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rt = {}
    present = isinstance(reg, dict)
    src = (reg or {}).get("source_digest") or ""
    wall = (reg or {}).get("machine_wall") or {}
    views = (reg or {}).get("views") or []
    focus = (reg or {}).get("focus_views") or []
    current = bool(present and rt.get("digest") and src == rt.get("digest"))
    return {
        "engine": ENGINE,
        "schema": SCHEMA,
        "present": present,
        "current": current,
        "source_digest": src,
        "runtime_digest": rt.get("digest"),
        "generated_utc": (reg or {}).get("generated_utc"),
        "view_ids": [v.get("id") for v in views],
        "views": views,
        "focus_count": len(focus),
        "focus_views": focus,
        "recursion": (reg or {}).get("recursion") or {},
        "machine_wall": wall,
        "marker_legend": (reg or {}).get("marker_legend") or [],
        "authority_effect": AUTHORITY,
        "note": "" if current else (
            "view registry is missing or stale: run `python -B -m Core.recomposition weave --action run`"),
    }


def write_registry(base=None, digest: str = "") -> str:
    """Write engine_state/weave_views.json when its content (ignoring generated_utc) changed.

    The registry is stamped with the weave source digest, so a reader can tell whether the
    views describe the current estate state.
    """
    base = Path(base) if base else Path(__file__).resolve().parents[2]
    path = base / "engine_state" / "weave_views.json"
    doc = registry(digest=digest, focus_views=build_focus(base))
    prev = None
    try:
        prev = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = None
    if isinstance(prev, dict):
        prev_body = {k: v for k, v in prev.items() if k != "generated_utc"}
        body = {k: v for k, v in doc.items() if k != "generated_utc"}
        if prev_body == body:
            return str(path)
    tmp = path.with_suffix(".json.tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return str(path)


if __name__ == "__main__":
    print(json.dumps(registry(), indent=2, ensure_ascii=False))
