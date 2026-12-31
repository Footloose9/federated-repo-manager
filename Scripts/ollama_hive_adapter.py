#!/usr/bin/env python
"""FU local Ollama hive adapter — JSON stdio provider for generic work capsules.

Protocol: one ``PB_JSON_STDIO_PROVIDER_REQUEST_V1`` JSON object on stdin, one
``PB_JSON_STDIO_PROVIDER_RESPONSE_V1`` JSON object on stdout (see
``Core/coordination/json_stdio_provider.py``).  The prompt is sent to the local Ollama
server (``FU_OLLAMA_URL`` default ``http://127.0.0.1:11434/api/generate``) with the model
named by ``FU_OLLAMA_MODEL`` (default ``llama3.2:1b``), CPU threads ``FU_OLLAMA_THREADS``
(default 4), GPU layers ``FU_OLLAMA_GPU_LAYERS`` (default 0).

This adapter only returns reasoning text: it never grants claims, leases or mutation
authority; repair frontier batons are never sent here (``frontier_loop`` defers them to
the steward executor).  Exit code is 0 on a well-formed response (status PASS or FAIL).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

RESPONSE_SCHEMA = "PB_JSON_STDIO_PROVIDER_RESPONSE_V1"
DEFAULT_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_MODEL = "llama3.2:1b"


def _fail(reason: str, detail: str = "") -> dict:
    return {"schema": RESPONSE_SCHEMA, "status": "FAIL", "reason": reason,
            "answer": "", "provenance_refs": [],
            "model_metadata": {"adapter": "fu_ollama_hive_adapter",
                               "detail": (detail or "")[:200]}}


def complete(request: dict) -> dict:
    prompt = request.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return _fail("prompt_required")
    context = request.get("context") or {}
    refs = []
    if isinstance(context, dict):
        for item in (context.get("items") or []):
            if isinstance(item, dict):
                for sid in (item.get("source_ids") or []):
                    if isinstance(sid, str):
                        refs.append(sid)
    refs = sorted(set(refs))
    url = os.environ.get("FU_OLLAMA_URL") or DEFAULT_URL
    model = os.environ.get("FU_OLLAMA_MODEL") or DEFAULT_MODEL
    try:
        threads = int(os.environ.get("FU_OLLAMA_THREADS") or 4)
        gpu_layers = int(os.environ.get("FU_OLLAMA_GPU_LAYERS") or 0)
    except ValueError:
        threads, gpu_layers = 4, 0
    payload = json.dumps({
        "model": model, "prompt": prompt, "stream": False,
        "options": {"num_thread": threads, "num_gpu": gpu_layers}}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=95) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
        answer = str(body.get("response") or "").strip()
        if not answer:
            return _fail("empty_answer", json.dumps(body)[:160])
        return {"schema": RESPONSE_SCHEMA, "status": "PASS", "answer": answer[:8000],
                "provenance_refs": refs,
                "model_metadata": {"adapter": "fu_ollama_hive_adapter", "model": model,
                                   "eval_count": body.get("eval_count"),
                                   "total_duration_ns": body.get("total_duration")}}
    except urllib.error.URLError as exc:
        return _fail("ollama_unreachable", str(exc))
    except Exception as exc:  # noqa: BLE001 - adapter boundary: report, never crash the exchange
        return _fail("ollama_error", f"{type(exc).__name__}: {exc}")


def main() -> int:
    try:
        raw = sys.stdin.buffer.read()
        request = json.loads(raw.decode("utf-8", errors="replace") or "{}")
        if not isinstance(request, dict):
            raise ValueError("request not an object")
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(json.dumps(_fail("request_invalid", f"{type(exc).__name__}: {exc}")))
        return 1
    sys.stdout.write(json.dumps(complete(request)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
