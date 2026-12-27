"""Local language-model bridge (owner-local, loopback only).

Hands the anchored lexicon's machine form to a local language model running
under Ollama on this machine and records the exchange verbatim.

Rules baked in:
  * transport is loopback only (127.0.0.1 / localhost); any other host is refused.
  * the lexicon is the vocabulary.  Nothing from a model response enters the
    lexicon, the ledger or any definition: ``authority_effect`` is always NONE
    and a response is recorded as a HYPOTHESIS (model assertion, not proof).
  * one exchange per call; each exchange appends one line to
    ``engine_state/local_lm_exchanges.jsonl`` and is never rewritten.
  * deterministic request: same model, same machine form, temperature 0,
    fixed seed, no streaming, so a repeated call is comparable.

Owner direction of 2026-12-22: the system communicates with local language
models; this module is the speaking end, not a new authority.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from Core.recomposition import lexicon

REPO = Path(__file__).resolve().parents[2]
STORE = REPO / "engine_state" / "local_lm_exchanges.jsonl"
DEFAULT_URL = "http://127.0.0.1:11434"
RESIDENT_URL = "http://127.0.0.1:18080"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
CONTRACT = "FABRICA_LOCAL_LM_EXCHANGE_V1"
DEFAULT_MODEL = "llama3.2:1b"
RESIDENT_MODEL = "g2-1b"
PROVIDERS = ("ollama", "llama_cpp")


class NotLoopback(ValueError):
    """Raised when a non-loopback endpoint is requested."""


def _check_url(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    if u.scheme != "http" or (u.hostname or "") not in LOOPBACK:
        raise NotLoopback(url)
    return url.rstrip("/")


def _opener():
    # never route localhost through a system proxy
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get(url: str, path: str, timeout: float = 10.0) -> dict:
    base = _check_url(url)
    with _opener().open(base + path, timeout=timeout) as r:
        return json.loads(r.read(2_000_000))


def _post(url: str, path: str, payload: dict, timeout: float = 180.0) -> dict:
    base = _check_url(url)
    req = urllib.request.Request(base + path, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with _opener().open(req, timeout=timeout) as r:
        return json.loads(r.read(4_000_000))


def live_models(url: str = DEFAULT_URL, provider: str = "ollama") -> list:
    """Model names the local provider reports installed, sorted."""
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider: {provider}")
    try:
        if provider == "llama_cpp":
            d = _get(url, "/v1/models", timeout=5)
            return sorted(m.get("id", "") for m in d.get("data", []) if m.get("id"))
        d = _get(url, "/api/tags", timeout=5)
    except Exception:
        return []
    return sorted(m.get("name", "") for m in d.get("models", []) if m.get("name"))


def available(url: str = DEFAULT_URL, model: str = DEFAULT_MODEL,
              provider: str = "ollama") -> bool:
    return model in live_models(url, provider=provider)


def machine_form(store: lexicon.Store, terms=None) -> dict:
    """Lexicon machine form for the named terms (default: every definition)."""
    names = sorted(store.definitions) if not terms else [lexicon.normalize_term(t) for t in terms]
    return {t: lexicon.to_machine(store, t) for t in names}


def build_prompt(machine: dict, question: str | None = None, statements: dict | None = None) -> str:
    """Deterministic text prompt carrying the machine form verbatim."""
    blocks = []
    for term in sorted(machine):
        m = machine[term]
        if m.get("status") != "CANDIDATE_INTERPRETATION":
            continue
        blocks.append(
            f"TERM {term} | fingerprint {m['fingerprint']} | revision {m['revision']} | state {m['state']}\n"
            + (f"  statement: {(statements or {}).get(term)}\n" if (statements or {}).get(term) else "")
            + f"  predicates: {', '.join(m.get('predicates') or []) or '(none)'}\n"
            f"  refs: {', '.join(m.get('refs') or []) or '(none)'}")
    q = question or ("For each TERM above, restate in one plain sentence what the machine record asserts, "
                     "and mark anything the record does not support as UNSUPPORTED.")
    return ("You are reading machine-readable records emitted by a deterministic definition core. "
            "Do not invent definitions and do not treat your answer as proof. "
            "If a record is insufficient, say UNSUPPORTED.\n\n"
            + "\n".join(blocks) + "\n\nTASK: " + q + "\n")


def ask(model: str, prompt: str, url: str = DEFAULT_URL, timeout: float = 180.0,
        num_predict: int = 160, provider: str = "ollama") -> dict:
    """One deterministic generation request against the local provider."""
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider: {provider}")
    if provider == "llama_cpp":
        payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
                   "stream": False, "temperature": 0, "seed": 0,
                   "max_tokens": num_predict}
        path = "/v1/chat/completions"
    else:
        payload = {"model": model, "prompt": prompt, "stream": False,
                   "options": {"temperature": 0, "seed": 0, "num_predict": num_predict}}
        path = "/api/generate"
    _check_url(url)  # refuses non-loopback before any transport attempt
    t0 = time.time()
    try:
        resp = _post(url, path, payload, timeout=timeout)
        err = None
    except Exception as exc:  # recorded, not raised
        resp, err = None, f"{type(exc).__name__}: {str(exc)[:200]}"
    return {"request": payload, "response": resp, "error": err,
            "elapsed_s": round(time.time() - t0, 3)}


def _response_text(resp, provider: str):
    if not isinstance(resp, dict):
        return None, False
    if provider == "llama_cpp":
        choices = resp.get("choices") or []
        if not choices:
            return None, False
        ch = choices[0] if isinstance(choices[0], dict) else {}
        msg = ch.get("message") if isinstance(ch.get("message"), dict) else {}
        text = msg.get("content")
        done = ch.get("finish_reason") in ("stop", "length")
        return text, bool(done)
    return resp.get("response"), resp.get("done") is True


def exchange(repo, model: str = DEFAULT_MODEL, terms=None, question: str | None = None,
             store_path=None, url: str = DEFAULT_URL, timeout: float = 180.0,
             provider: str = "ollama", prompt_override: str | None = None) -> dict:
    """Send the machine form to a local LM and append one exchange record."""
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider: {provider}")
    repo = Path(repo)
    if prompt_override is None:
        lex = lexicon.Store(repo / "engine_state" / "lexicon.jsonl", create=False)
        mf = machine_form(lex, terms)
        statements = {t: lex.definitions[t]["statement"] for t in mf if t in lex.definitions}
        prompt = build_prompt(mf, question, statements)
    else:
        mf = {}
        prompt = prompt_override
    res = ask(model, prompt, url=url, timeout=timeout, provider=provider)
    resp = res["response"] or {}
    text, done = _response_text(resp, provider)
    rec = {
        "contract": CONTRACT,
        "provider": provider,
        "endpoint": url,
        "model": model,
        "model_digest": resp.get("model") if isinstance(resp, dict) else None,
        "provider_done": done,
        "prompt": prompt,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "terms": sorted(mf),
        "response_text": text,
        "response_sha256": hashlib.sha256((text or "").encode("utf-8")).hexdigest() if text is not None else None,
        "error": res["error"],
        "elapsed_s": res["elapsed_s"],
        "epistemic_state": "HYPOTHESIS",
        "authority_effect": "NONE",
        "interpretation": "model assertion, not proof and not a definition",
    }
    path = Path(store_path) if store_path else STORE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_store(path=None) -> list:
    p = Path(path) if path else STORE
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def status(repo=None, store_path=None, url: str = DEFAULT_URL,
           provider: str = "ollama") -> dict:
    rows = read_store(store_path)
    ok = [r for r in rows if r.get("provider_done") and not r.get("error")]
    return {
        "contract": CONTRACT,
        "provider": provider,
        "endpoint": url,
        "store": str(Path(store_path) if store_path else STORE),
        "exchanges": len(rows),
        "completed": len(ok),
        "models_answered": sorted({r.get("model") for r in ok if r.get("model")}),
        "provider_up": bool(live_models(url, provider=provider)),
        "order": "authority_effect NONE; responses are HYPOTHESIS",
    }


if __name__ == "__main__":
    print(json.dumps(status(), indent=1))
