# INCR-014 — Weave view layer: human views, zoom ladder, machine wall (2026-12-31)

Owner directive: the Blender estate weave must be live, dynamic and interactive; separate
views a human can open, zoom (micro → meso → macro, recursively) and inspect one at a
time, plus one machine view with every view visible at once on one plane; all views read
the same data and the same markers.

## 1. What was missing

`estate_weave.blend` had one scene with every layer and six cameras (`FU_CAMERA`,
`FU_CAMERA_TOP`, `FU_CAMERA_OVERVIEW`, `FU_CAMERA_COMPONENT_ATLAS`,
`FU_CAMERA_ESTATE_ATLAS`, `FU_CAMERA_FRONTIER`). A human could switch viewport-local
cameras, but there was no per-view scene, no zoom ladder, no machine multi-view wall, and no
single canonical view description a consumer could trust.

## 2. What changed

1. **`Core/recomposition/weave_views.py`** (new, stdlib only) — `WEAVE_VIEWS_R001`, the
   canonical view registry: six human views (`overview`, `core_weave`, `top_map`,
   `components`, `estate_atlas`, `frontier`) with title/question/target/frame_width/
   elevation/collections, the MICRO(0.4)/MESO(1.0)/MACRO(2.4) zoom-ladder camera names
   `FU_CAM_<VIEW>_<BAND>`, the machine wall grid (6 tiles, 3×2, origin (116, −200)),
   and the shared `marker_legend` (priority tiers, estate live/archive, frontier, label).
   `write_registry()` writes `engine_state/weave_views.json` stamped with the weave
   `source_digest` (content-stable: `generated_utc` alone never rewrites the file).
2. **`Core/recomposition/weave.py`** — `_refresh_body()` stamps the registry with the same
   canonical digest on every refresh (after the fixed-point loop), so every view is
   provably the same estate state as the weave runtime.
3. **`engine_state/blender_weave_scene.py`** — calls the new view builder after all base
   cameras exist; README text and DONE print include the view scenes.
4. **`engine_state/blender_weave_views.py`** (new) — turns the registry into Blender data:
   - zoom-ladder ortho cameras `FU_CAM_<VIEW>_{MICRO,MESO,MACRO}` (clip_end 2000, custom
     `fu_view_id/band/title/question/source_digest` properties);
   - one scene per human view `FU_VIEW_*` linking only that view's canonical collections
     (collections are shared datablocks → a data change moves every view at once) plus
     `FU_LIGHTS_CAMERA`; camera = the view's base camera; timeline markers on frames
     1/2/3 bound to MICRO/MESO/MACRO; scene opens on frame 2 (MESO);
   - the machine wall: `FU_MACHINE_WALL` collection with, per view, a backing pane, a flat
     label (`FU_TILE_LABEL_*`) and a collection instance (`FU_TILE_*`) of a
     `FU_STAGE_<VIEW>` collection (the same canonical collections, no duplicated data),
     scaled/positioned so world `p` maps to `tile_center + (p − target)·(tile_w/frame_w)`;
     straight-down ortho camera `FU_CAMERA_MACHINE_WALL`; scene `FU_VIEW_MACHINE_WALL`;
   - `FU_VIEWS_JSON` text datablock embeds the registry.
5. **`engine_state/blender_weave_live.py`** — the `Estate Weave Views` panel is now
   registry-driven: one box per human view with an "open scene" operator (`fu.weave_scene`)
   and MICRO/MESO/MACRO band buttons (`fu.weave_camera`), plus the machine wall scene and
   camera. Falls back to the old static camera list if the registry is absent. The updated
   add-on was copied to the user startup-scripts install location.
6. **`Tests/test_weave_views.py`** (new, 5 tests): determinism, zoom-ladder contract,
   unique ids/scenes, machine-wall tile grid on one plane, digest-stamped registry write.

Frame widths were widened after the first render showed the core ring and full component
grid spilling past their 16:9 panes (core_weave 60→92, components 66→96, estate_atlas
68→104, overview/top_map 306→330, frontier 40→48).

## 3. Verification (real runs, 2026-12-31)

- `python -B -m pytest Tests/test_weave_views.py Tests/test_weave_runtime.py
  Tests/test_composite_brains_in_weave.py -q` → 31 passed.
- `weave.refresh()` (locked) → `weave_runtime.json` digest `0ee44b11eccc…` equals
  `weave_views.json.source_digest`; blend rebuilt with the view layer.
- Headless inspect of `estate_weave.blend`: 8 scenes (`FU_SOVEREIGN_WEAVE` + 6 `FU_VIEW_*`
  + `FU_VIEW_MACHINE_WALL`), 18 `FU_CAM_*` ladder cameras, markers MICRO/MESO/MACRO bound
  on each view scene, 6 collection-instance tiles, `FU_CAMERA_MACHINE_WALL`,
  `FU_VIEWS_JSON` text present. `scene.frame_set(1/2/3)` selects MICRO/MESO/MACRO.
- Rendered the machine wall camera (`FU_VIEW_MACHINE_WALL`): 6 labelled tiles on one plane,
  no geometry outside its pane (second render after the frame-width fix).

## 4. Follow-up (same day): views wired into godmode / trace-gap + machine consumption

1. **Godmode criterion `weave_views_current`** (29th → now 33 criteria with adaptive):
   registered in `CRITERIA`, `LEVELS` L2, `GROUP`; evaluated from
   `weave_views.describe(repo)` — PASS only when the registry is present and its
   `source_digest` equals the weave runtime digest (evidence: digests, view ids, wall tile
   count, generated_utc, note).
2. **Trace-gap rule G10**: source `engine_state/weave_runtime.json` → snapshot
   `engine_state/weave_views.json` → criterion `weave_views_current`; a stale registry is
   `weave_views_drift` and predicts `weave_views_current` non-PASS.
3. **`weave_views.describe()` + `weave --views`**: machine view index on stdout (engine,
   schema, present, current, source_digest, runtime_digest, view_ids, views, machine_wall
   tiles, marker_legend, note). `weave_views.load()` reads the file.
4. **Wall snapshot always published**: `blender_weave_scene.py` renders
   `FU_VIEW_MACHINE_WALL` to `estate_weave_views_wall.png` on every build (even with
   `--no-render`; default path beside `--blend`); `weave._manifest_artifacts` now lists
   `preview_views_wall` and `views_registry`.
5. **Tests**: `Tests/test_weave_views.py` grew to 10 tests (describe freshness, criterion
   + G10 registration, stale-registry gap detection, CLI `--views`).

### Verification
- `pytest Tests/test_weave_views.py -q` → 10 passed; full suite `test_run.json` →
  ok true, **1180 passed** (07:03:05Z).
- `python -B -m Core.recomposition weave --views` → present true, current true.
- `weave --action run` rebuilt the blend; manifest/runtime artifacts include
  `preview_views_wall` (2,012,371 bytes — `estate_weave_views_wall.png`) and
  `views_registry` (9,981 bytes — `weave_views.json`).
- `engine_state/godmode.py` + `trace-gap --action run`: godmode fidelity 1.0;
  trace-gap `ok true`, 0 open gaps, 10 rules, self-test ok (G10 fired on the drifted copy);
  verification map: `weave_views_current PASS`, `weave_projection_current PASS`.

## 5. Still open / next

- Control panel + HUD projection of the registry (same view ids and markers).
- Deeper recursive views (focus view per subsystem / component neighbourhood) generated
  from the same registry; 5-band ladder if wanted.

## 6. Follow-up 2: recursive focus ladders + registry-driven human surface

### 6.1 Deep zoom ladder and generated focus views
- `BANDS` is now five ordered bands: `micro` 0.25 · `close` 0.5 · `meso` 1.0 · `wide` 1.8 ·
  `macro` 3.0. Each human view scene gets five timeline markers (frames 1–5) and opens on
  frame 3 (MESO); the saved `scene.camera` is the meso camera.
- `weave_views.build_focus(base)` generates recursive focus views from live estate data on
  the same ring geometry the blend uses:
  - level 1 — 30 subsystems (r=9.5 ring, frame 5.0) and 17 location families (estate
    atlas grid, frame 12.0);
  - level 2 — priority components (P0 tier + top priority-ranked ids, 10 today on the
    r=13.5/16/18.5 rings) carrying up to 12 stitched neighbours from `component_weave`.
  - each focus: id (`focus.subsystem.<SID>` / `focus.family.<FID>` /
    `focus.component.<CID>`), title, question, anchor, parent, target, frame_width,
    elevation and the 5 band cameras `<camera_prefix>_<BAND>`.
  - `_unique_prefix()` appends a hash suffix when truncated slugs collide (the live data
    had a `FABRICAULTIMA_ARCHIVE_` pair) so Blender names stay unique and ≤ 63 bytes.
  - `registry()` now carries `focus_views` and `recursion` (levels 0/1/2 → 6 / 47 / 10
    views; parent edges; root `overview`); the registry file is ~101 KB.
- Blender: 285 focus cameras (57 views × 5 bands) with `fu_focus_id / fu_focus_level /
  fu_focus_parent / fu_anchor_kind / fu_anchor_id`; `FU_VIEWS_JSON` embeds focus views
  compactly (75 KB) to respect the ~15 KB/s text datablock cost.
- Add-on panel: 5 band buttons per human view + a "Recursive focus ladders" group per level
  (title = meso camera, `in` = micro, `out` = macro); installed copy refreshed.
- Regression guard: a long-lived self_drive process had an older imported `weave_views`
  and re-stamped the registry without focus views after the upgrade — `_weave_views_module()`
  now reloads a cached module missing `build_focus`, and self_drive was restarted.

### 6.2 Human surface from the same registry
- HUD (`engine_state/estate_operating_hud.py`): `_weave_views_view()` → `model["views"]`
  (registry, present/current, source + runtime digest, the six views with ids/titles/
  questions/scenes/bands, machine-wall camera/scene/tiles + png, focus_count/levels,
  marker_legend); markdown adds a `## Weave views` table.
- Control panel: `/api/views` (full registry describe), compact `weave_views` in
  `/api/state` and `views` in `/api/estate-live`; `/estate/views/machine_wall` serves
  `estate_weave_views_wall.png`.
- Estate-live page: preview tabs are built from `views.views` (the six registry titles) plus
  a Machine wall tab; static buttons remain the fallback.

### Verification
- `pytest Tests/test_weave_views.py -q` → 14 passed; focused set (hud_presence,
  estate_operating_hud, weave_views, weave_runtime) → 37 passed.
- `weave --action run --force` → blend 2,187,440 b rebuilt, registry 101,129 b with digest
  match, wall png 2,010,579 b updated.
- Headless inspect: 8 scenes, 1,879 objects, 285 focus cameras over 57 focus ids, no
  duplicate names; `FU_VIEW_COMPONENTS` camera `FU_CAM_COMPONENTS_MESO` at frame 3 with
  markers MICRO/CLOSE/MESO/WIDE/MACRO (frames 1–5).
- HUD render: `views.present/current = true`, focus 57, levels [1, 2], 6 wall tiles;
  `EXCELSIOR/OPERATING_HUD.md` has the `## Weave views` table.
- Panel `/health` 200; `/api/views` focus_count 57, current true; estate page shows 6
  registry-driven tabs; clicking Machine wall loads `/estate/views/machine_wall`.
