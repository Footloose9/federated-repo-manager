# INCR-038 — Real local provider registry (Ollama JSON-stdio adapter) and repair-guard confirmed live (2026-12-31)

## 1. `Scripts/ollama_hive_adapter.py` — a real local provider for hive capsules

Speaks the ported `JsonStdioProvider` protocol: one `PB_JSON_STDIO_PROVIDER_REQUEST_V1`
JSON on stdin → one `PB_JSON_STDIO_PROVIDER_RESPONSE_V1` JSON on stdout.  Sends the
request's `prompt` to the local Ollama server (`FU_OLLAMA_URL`, default
`http://127.0.0.1:11434/api/generate`) with model `FU_OLLAMA_MODEL` (default
`llama3.2:1b`), threads `FU_OLLAMA_THREADS` (4), GPU layers `FU_OLLAMA_GPU_LAYERS` (0);
returns `answer`, `provenance_refs` (the context items' `source_ids`), and
`model_metadata` (adapter, model, `eval_count`, `total_duration_ns`).  A missing prompt or
an unreachable server yields a well-formed `status: FAIL` response with a reason — the
adapter never crashes the exchange and never grants authority.

**Verified live** through `JsonStdioProvider.complete(...)`: prompt "Reply with exactly:
OK" → answer `"OK"`, `eval_count: 2`, adapter `fu_ollama_hive_adapter`, model
`llama3.2:1b` (≈21 s on CPU).  `Tests/test_ollama_hive_adapter.py` **2 passed** (fail
response for empty prompt; real answer through the stdio provider, skipped when Ollama is
not reachable).

## 2. Estate provider registry (`engine_state/providers.json`)

Registered with `provider_connection_manager.upsert_provider`:
`provider:ollama-local`, kind `STDIO_ADAPTER`, display name "Local Ollama (llama3.2:1b)",
`endpoint_ref` = `"<python>" -B "<abs>/Scripts/ollama_hive_adapter.py"`, timeout budget
120 s, enabled.  No secrets involved (local HTTP); nothing is written into the registry
beyond the command and policy.

## 3. Repair guard confirmed live with the registry present

`frontier_loop.run_once(".", limit=1)` with `providers.json` in place →
`provider.kind = registry_deferred`, `provider_id = provider:ollama-local`,
`reason = REPAIR_FRONTIER_ITEMS_NEED_STEWARD_EXECUTOR`, `repair_batons_open = 15`,
status **PLAN_ONLY** (0 executed).  The configured real provider can execute generic
(non-repair) work capsules (proved by the INCR-036 registry test), while the open
`FRONTIER_ITEM:*` repair batons stay for the steward executor — no repair is marked done
by a model answer.

## Verification

- `Tests/test_ollama_hive_adapter.py` → 2 passed (6.3 s).
- Live: adapter answered through `JsonStdioProvider`; `providers.json` upsert PASS;
  `frontier_loop.run_once` deferred 15 repair batons as designed.

## State of the frontier → hive → provider chain

frontier snapshot → ranked items (scheduler, ALLOW via `authority.self_grant`) →
`FRONTIER_ITEM` batons → estate catalog → local hive plan (hive slot presence ACTIVE) →
generic capsules execute on the configured Ollama provider; repair batons execute through
the steward action path; closure writes frontier events and the terminal reconciliation
resolves the store objects.
