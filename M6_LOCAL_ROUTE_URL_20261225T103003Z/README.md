# R268 — Local route URL + provider-aware discovery (live against the Pi resident model)

- **Authority:** NONE
- **Date:** 2026-12-25
- **Contract:** `FABRICA_LOCAL_ROUTE_V1` (record keys `url`, `bridge_provider`; route discovery provider-aware)

## What this evidence proves

1. **CLI surface** (`Core/recomposition/cli.py`): `self-challenge` accepts `--local-url URL` and `--local-provider {ollama,llama_cpp}` (default `None` = auto-detect) and forwards both to `self_challenge.run(local_models=..., url=..., local_provider=...)`. Covered by mocked forwarding tests.
2. **Provider-aware discovery** (`Core/recomposition/self_challenge.py`): `_routes_with_provider(url, provider)` reads Ollama `/api/tags` by default, falls back to llama.cpp `/v1/models` (`id` + `meta.size`/`meta.ftype`, digest `meta:<size>:<ftype>`), skips embedders (`embed` in name, family `nomic-bert`), de-dupes by digest, and refuses unknown providers with `ValueError("unknown provider: ...")`. `local_routes(url)` still fails closed (returns `[]` on any listing error).
3. **Live route discovery through the tunnel** (`http://127.0.0.1:18080`, Pi resident `g2-infer-resident.service`, exactly one model `g2-1b`):

| Run | Code path | Listing | Local-participant status | Answers | Verdict |
|---|---|---|---|---|---|
| `self_challenge_local_live.json` | pre-R268 (Ollama `/api/tags` only) | empty | `NO_RESIDENT_MODELS` | 0 | `ok true`, review `CLEAN` |
| `self_challenge_local_live_v2.json` | R268 (`--local-url ... --local-provider llama_cpp`) | `g2-1b` via `/v1/models` fallback | `INSUFFICIENT_DISTINCT_ROUTES` | 0 | `ok true`, review `CLEAN` |

The R268 live run discovered the resident model by URL and refused to stage a two-model contest from a single distinct route — fail-closed, no invented second route, no answer gate bypass, no authority. The local-bridge path was already verified live against the same resident model in R264/R266 (exact pinned rendering ACCEPT, reworded/duplicated REFUSED).

## Files

- `live_models.json`, `live_models_v2.json`, `live_models_v2.err` — raw `/v1/models` listing through the tunnel (HTTP 200, 649 B).
- `self_challenge_local_live.json` / `.err` — pre-R268 live run (control).
- `self_challenge_local_live_v2.json` / `.err` — R268 live run with `--local-url` + `--local-provider llama_cpp`, rc 0, stderr empty.
- `LIVE_V2_SUMMARY.json` — extracted fields (`ok true`, review `CLEAN`, status `INSUFFICIENT_DISTINCT_ROUTES`, routes `[g2-1b]`, gate counts 0/0/0).
- `lexicon_reattest_rev6.json` — `SELF_CHALLENGE_LOOP` revision 6, `DERIVED / CORE_ATTESTED`, generator sha256 `f171fb83…a061`, `verify_ok true`.
- `suite_run_r268.json`, `suite_run_r268_retry.json`, `suite_run_r268_final.json` — three full-suite runs (600 tests each). The first two returned rc 1 on two different unrelated environment-sensitive tests (`test_custodian` temp-junction `PermissionError`; `test_godmode` read-only mtime race). Both tests pass standalone (`test_custodian` 26 OK; `test_godmode` 6 OK). The third run after closing the background SSH tunnel: **rc 0, ok true, 600 tests, ts 2026-12-25T11:09:05Z**.
- Targeted tests: 33 tests OK in 2.115 s (`Tests.test_self_challenge Tests.test_answer_check Tests.test_local_bridge`).

- `closure/` — six closure outputs: `continuation.json` (NOW.md 4,818 B), `anchor.json` (seq 35, owner_ed25519, digest `2d59989b…`, receipts_verified 8), `witness_status.json` (chain_ok true, records 35, last_utc 2026-12-25T11:10:13Z), `steward_run.json` (rc 0, converged true, actions_ok 276 / failed 110), `steward_status.json` (ok true, fresh true, converged true, log_rows 434), `godmode.json` (achieved true, 28/28 PASS).

## Notes

- `g2-infer-resident.service` serves one model (`g2-1b`) over `127.0.0.1:18080`; per the M6 gate-5 keep/remove decision no 3B service is exposed or auto-started, so the two-distinct-model participant stage correctly stays withheld on the Pi today.
- Tunnel process (SSH `-N -L 127.0.0.1:18080:127.0.0.1:18080`) was closed with `Stop-Process` after the live runs.
- No lexicon definition wording was edited; only source pins re-measured.
- Authority remains NONE.
