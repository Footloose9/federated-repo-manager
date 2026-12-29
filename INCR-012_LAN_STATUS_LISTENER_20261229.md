# INCR-012 — Persistent read-only LAN status listener on the laptop (2026-12-29)

Owner directive: "look at all the other possible ways and combinations that we can maximize the usage of the system… Wi-Fi, BLE, etc." Previous increment left the laptop↔phone Wi-Fi leg probe-only. This closes it.

## 1. What was wrong before

| # | Finding | Evidence |
|---|---------|----------|
| F1 | The laptop had **no persistent Wi-Fi target**. The pairwise matrix opened a temporary HTTP server on TCP 8791 for a few hundred milliseconds per probe, then shut it down. Any phone push between probes found nothing listening. | old `mw_pairwise_matrix.tcp_probe()` |
| F2 | That temporary server was a **`SimpleHTTPRequestHandler(directory=engine_state)`** — it answered with a directory listing of the whole engine state for the duration of the probe. Reachability testing should not expose files. | old handler line |
| F3 | The matrix probe only checked `GET /` returned 200; it never confirmed the reply came from a Fabrica Ultima endpoint. Any LAN server on 8791 would have read as success. | old check `http_code == "200"` |

## 2. What changed

1. **`engine_state/mw_lan_listener.py`** (new) — persistent read-only status server on TCP 8791.
   - Answers only `GET /` and `GET /status` with `mw/lan-status/v1`: host, UTC, pid, owner-presence grant state (`present`, `strength`, `grant_id`, `age_s`, `ttl_s`), and tier_local attestation freshness (`verified`, `age_s`, `issued_utc`, `round_digest`).
   - Other paths → 404 JSON; non-GET methods → 405 JSON. No file serving, no directory listing, no filesystem path, no secret material in the reply.
   - Per-request failures are reported in the JSON (`error`), never as a stack trace or 500.
   - `probe_status(host, port)` helper and `make_server(host, port)` for reuse and tests.
   - Scope: the Windows firewall rule `Fabrica Ultima MW` keeps TCP 8791 on the LAN subnet and the Wi-Fi profile stays Public.
2. **Scheduled task `\FabricaUltima\MutualWitnessLanListener`** — logon trigger (30 s delay), `InteractiveToken`, `LeastPrivilege`, no execution time limit, restart-on-failure 3× at 1 min, `IgnoreNew`. XML at `engine_state/mutual_witness/MutualWitnessLanListener.task.xml` (UTF-16). Started now: state Running, port listening.
3. **`engine_state/mw_pairwise_matrix.py`**
   - `tcp_probe()` now probes `GET /status` on the persistent listener; if no listener answers on 8791 it starts `mw_lan_listener.py` as a temporary child and stops it in `finally`. The transient directory listing is gone.
   - The probe succeeds only when HTTP 200 **and** the body parses as JSON with `schema == "mw/lan-status/v1"`. A foreign 200 no longer counts.
   - Fixed the adb shell quoting: the `%{http_code}` marker now rides as `HTTP:%{http_code}` (a newline in the argument was split by the device shell into a second command, rc 127), and the probe reads full stdout via `adb_shell` because `run()` keeps only the last 200 characters — which had truncated the JSON body.
4. **`Tests/test_lan_listener.py`** (new, 5 tests) — snapshot schema and field allowlist; `/` returns status rather than a listing; unknown path 404 and POST 405; `probe_status` rejects a non-Fabrica socket; `probe_status` reads its own listener.

## 3. Verification (real runs, 2026-12-29)

- Listener via task: `netstat` → `0.0.0.0:8791 LISTENING pid 12016`; `GET /status` → `mw/lan-status/v1 laptop | presence True PRESENCE_20261229T155533Z_5cb122 age 6443 | attest verified True age 159.4`; `GET /` → 200; `GET /attestation.json` → 404.
- From the phone over Wi-Fi through adb: `tcp_probe()` → **ok True, HTTP 200, 160 ms, schema mw/lan-status/v1, presence True, attestation verified True**.
- Pairwise matrix re-run `PAIRWISE_MATRIX_20261229T174339Z`: `laptop<->phone | phone_to_laptop_ping=ok 26.5 ms; phone_to_laptop_tcp=ok 200 | adb=ok`; `laptop->phone ok 4731 ms (ed25519_ok)`; `pi5<->phone ok`.
- `Tests/test_lan_listener.py`: **5 passed**.

## 4. Status of the open list after this increment

| Item | State |
|---|---|
| Persistent laptop listener on 8791 | **Done** (this increment) |
| Phone inbound listener (laptop→phone push) | Open — phone side; laptop→phone salient still rides adb/BLE |
| Phone `PHONE_NOT_CONNECTED` fragility (39/96 rounds) | Open — phone-free tier_local default already covers routine rounds |
| Presence visibility in the HUD / Obsidian note | Open — `/status` exposes it; HUD renderer not yet updated |
| Suite stamp and trace gap after this change | **Closed** — full suite 933 tests ok (stamp 12:55:42), `trace-gap --action run` → open_gaps 0 after `weave --action run` refreshed the stale projection (G06 weave_digest_drift was the expected post-edit state); refresher issued fresh attestation `2026-12-29T17:57:11Z`, verified True age 108 s; listener `/status` reports presence True and attestation True |

## 5. Files touched

- `engine_state/mw_lan_listener.py` (new)
- `engine_state/mutual_witness/MutualWitnessLanListener.task.xml` (new, UTF-16, registered)
- `engine_state/mw_pairwise_matrix.py` (persistent probe, schema check, adb quoting)
- `Tests/test_lan_listener.py` (new)
