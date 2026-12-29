# INCR-013 — Owner-presence visibility in the operating HUD (2026-12-29)

Owner directive (INCR-011 open item 4): render the grant age and TTL in the estate
HUD / Obsidian note as a read-only projection.

## 1. What was missing

The HUD projected the cycle, workers, Obsidian/RAG coverage, Spartan surface and
findings, but not owner presence. `protected_effect_engine.status_for()` already
exposed an `owner_presence` facet; nothing human-readable surfaced the live grant
(id, strength, age, TTL, verification time) or its denial reason.

## 2. What changed

1. **`engine_state/estate_operating_hud.py`**
   - New `_owner_presence_view(now=None)`: calls the same
     `protected_effect_engine.presence_gate()` the enforcement path uses, so the
     projection cannot claim a grant the gate would reject. Any exception is
     fail-closed as `owner_presence_unavailable:<Type>`; the view carries
     `gate_ok`, `reason`, `present`, `within_ttl`, `strength`, `grant_id`,
     `age_s`, `ttl_s`, `method`, `verified_utc`.
   - `build_model()` exposes it as `estate.owner_presence` in the machine JSON.
   - `render_markdown()` adds an **Owner presence** section after the Core snapshot:
     gate state/reason, grant id, strength/method, age/TTL, verified UTC, plus a
     line stating the projection is read-only and neither grants nor authorizes.
   - The CLI summary now prints `owner_presence` (`gate_ok`, `reason`, `grant_id`).
2. **`Tests/test_hud_presence.py`** (new, 4 tests): helper mapping from the gate
   record; fail-closed on gate exception; markdown shows a present grant with its
   id and `ok`; markdown shows a denial without a grant id and with the reason.

`engine_state/` is runtime-local and gitignored, so the renderer itself is not in
git; the test and this record are tracked.

## 3. Verification (real runs, 2026-12-29)

- `python engine_state/estate_operating_hud.py render` → exit 0, wrote both twins.
  Machine JSON `estate.owner_presence`:
  `gate_ok true`, `owner_presence_grant:triple_round_colocated`,
  grant `PRESENCE_20261229T155533Z_5cb122`, age `10968s`, TTL `259200s`,
  method `windows_hello+phone_strongbox+pi5_ble`, verified `2026-12-29T15:55:24Z`.
- Human note section renders the same fields and the read-only disclaimer.
- `pytest Tests/test_hud_presence.py -q` → **4 passed**.
- The view uses the enforcement gate directly; a grant the gate would deny cannot
  be displayed as present, and an exception renders as denied/unavailable.

## 4. Rollback

Restore the prior `estate_operating_hud.py` (remove `_owner_presence_view`, the
`estate.owner_presence` key, the markdown section, and the CLI summary block) and
delete `Tests/test_hud_presence.py`. The HUD still renders without the section;
presence enforcement is unchanged either way (this increment adds no gate path).

## 5. Status

INCR-011 open item 4 is closed. Remaining open items from INCR-011: INCR-006
(undefined in the roadmap), the phone-side inbound listener, and phone adb
fragility (mitigated by the phone-free tier_local default).