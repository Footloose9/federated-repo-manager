# Qwen3.5-4B with MTP on a Raspberry Pi 5 (8 GB)

Measured numbers for running a 4B model — **with Multi-Token Prediction** — on a
Raspberry Pi 5, and an honest account of what it can and cannot do.

Most "LLM on a Pi" writeups stop at *it runs*. This one is about **how fast, why
that fast, and what breaks** — including the tuning that backfired and the
benchmark the model failed.

## TL;DR

| | |
|---|---|
| Hardware | Raspberry Pi 5, **8 GB**, Cortex-A76 ×4, aarch64 |
| Model | Qwen3.5-4B, **Q4_K_M**, 2.6 GB, **MTP head included** |
| Runtime | llama.cpp tag **`b10154`**, built natively (`-mcpu=cortex-a76`) |
| Decode, short context | **5.6 – 5.8 tok/s** |
| Decode, ~16 k context | **2.58 tok/s** |
| Prefill, server idle | **~12 – 14 tok/s** |
| Prefill, a second request running | **5.86 tok/s** (why `-np 1` won) |
| MTP draft acceptance | **0.81 – 1.00**, mean draft length 3.4 – 4.0 |
| Tool calling | **works**, and does *not* need `--jinja` |
| RAM headroom | ~0.6–2 GB free with the model loaded (8 GB board) |

Three findings that cost real time to learn:

1. **Fewer threads are faster.** `-t 2` beats `-t 3` and `-t 4`. Decode is bound
   by memory bandwidth, not CPU, so extra threads just contend for it.
2. **Decode halves as the context fills** — 5.8 → 2.58 tok/s. Any projection
   built on the empty-context number will be roughly 2× optimistic.
3. **No public GGUF carries Qwen3.5's MTP head.** You have to convert it
   yourself, and verify it survived. [`scripts/build-qwen-mtp.sh`](scripts/build-qwen-mtp.sh) does both.

## Documentation

| Doc | Contents |
|---|---|
| [docs/BUILD.md](docs/BUILD.md) | Building llama.cpp natively and converting Qwen3.5 **with** its MTP head |
| [docs/TUNING.md](docs/TUNING.md) | Every flag, with the A/B measurement behind it — **including the ones that lost** |
| [docs/AGENTIC.md](docs/AGENTIC.md) | Tool calling, the real cost of an agent loop, where a 4B hits its ceiling, and the **client config** that makes or breaks it |
| [examples/opencode.json](examples/opencode.json) | A working opencode config for this endpoint — context, timeouts, and two agents |

## The serving configuration

```
llama-server \
  -m qwen35-4b-mtp-Q4_K_M.gguf \
  -c 32768 -np 1 -ctxcp 4 -cram 768 \
  -t 2 -tb 4 -fa on -ctk q8_0 -ctv q8_0 \
  --spec-type draft-mtp \
  -to 7200 \
  --host 127.0.0.1 --port 8089
```

Every one of those values is justified in [docs/TUNING.md](docs/TUNING.md).
The two that matter most:

- `-t 2 -tb 4` — 2 threads for decode (bandwidth-bound), 4 for batch/prefill
  (compute-bound). Splitting them is the single biggest easy win.
- `--spec-type draft-mtp` — turns on the MTP head. Useless unless your GGUF
  actually contains it, which public ones don't.

**`-c` is the TOTAL context shared by all slots.** With `-np 2` each request
got only 16 384 tokens — the limit that broke the agent runs in
[docs/AGENTIC.md](docs/AGENTIC.md). Going to `-np 1` gives the single slot the
whole 32 768 **for zero extra RAM**; reaching that with two slots would need
`-c 65536`, i.e. **+544 MB** of KV. Measured across the change, dropping the
second slot actually *freed* ~389 MB of per-slot compute buffers
(RSS 5 031 → 4 642 MB). The cost is that requests now queue — see
[docs/TUNING.md](docs/TUNING.md).

## What "5.8 tok/s" actually feels like

Roughly conversational reading speed for short answers, and genuinely slow for
anything long. Concrete, measured:

| Task | Wall time |
|---|---|
| Short chat reply (~64 tokens, no tools) | ~13 s |
| Same via an agent framework, **tools enabled** | **~11 min** |
| Trivial agent task (write one file, 2 steps) | **844 s** |

The gap between rows 1 and 2 is not the model getting slower — it is ~7 k tokens
of tool definitions being prefilled at ~10 tok/s before the model emits anything.
**On a Pi, the tool schema costs more than the work.**

## Honest limitations

- **This is not a coding assistant.** See the agentic benchmark results in
  [docs/AGENTIC.md](docs/AGENTIC.md): 1/5 on a pinned AIME subset that a 27B
  scored 5/5 on, taking 7.2 hours to do it.
- **Long contexts are punishing** — both prefill (linear) and decode (degrades).
- **8 GB is the real constraint.** With the model resident there is well under
  1 GB of slack; benchmarking carelessly has hard-locked this machine before.
- Numbers come from **one** Pi 5 with active cooling. Thermal behaviour varies;
  a 6–8 % drift was observed across long runs, which is why the measurements
  below bracket their reference runs.

## Reproducing

```bash
git clone https://github.com/marcofariasmx/raspberry-pi5-llm
cd raspberry-pi5-llm
./scripts/build-qwen-mtp.sh            # ~65 min, needs ~20 GB free disk
sudo cp scripts/llama-server.service /etc/systemd/system/
sudo cp scripts/tuned.conf.example \
        /etc/systemd/system/llama-server.service.d/tuned.conf
sudo systemctl daemon-reload && sudo systemctl enable --now llama-server
```

Scripts are parameterised through environment variables (`LLAMA_TAG`,
`MODEL_OUT`, `BIN_DIR`, `PORT`, …) — nothing is hardcoded to my machine.

## Licence

MIT. The measurements are free to reuse; please keep the caveats attached to
them, since a number without its conditions is worse than no number.
