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
import json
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
# MACRO pulls back to the surrounding context.
BANDS = (
    ("micro", 0.4),
    ("meso", 1.0),
    ("macro", 2.4),
)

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


def registry(digest: str = "", generated_utc: str = None) -> dict:
    """The complete, deterministic view registry (human views + machine wall + markers)."""
    if generated_utc is None:
        generated_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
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
    doc = registry(digest=digest)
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
