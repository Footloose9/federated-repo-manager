"""Self-challenge loop (L4) — AlphaGo-style self-play over the estate's own definitions.

Assimilates, without importing or executing any legacy module:

* the **Professor / independent Students / post-commit Cheaters** protocol proven in the
  retired Anima R002 mirror: the Professor seals an oracle commitment *before* students
  answer, students answer independently, the oracle is then revealed, and a reviewer
  audits the commitment and the answer/reveal order;
* the **Gadfly** challenge faculty (``Faculties/gadfly.py``) driven live over an
  ``EventBus``: it compares an asserted evidence polarity against an observation and
  never decides — it only challenges;
* **dogfooding**: every task is generated from the estate's own live lexicon pins, proof
  and bridge snapshots, so the system consumes its own capability and tests itself
  against itself;
* the **R013 frozen-oracle response-format contract** (retired Anima R002, assimilated not
  imported): answer field types are declared before inference, the oracle is frozen in a
  content-addressed store before any student answers, and every student answer is checked
  for exact keys and scalar types independently of provider decoding — a malformed answer
  is scored ``UNSCORABLE_FORMAT`` and never counted correct;
* an **optional local-model participant route** (``Core.recomposition.local_bridge``,
  loopback only): comparative work requires at least two distinct resident model digests
  (aliases sharing a digest collapse to one identity), each model answers a bounded,
  deterministic sample of tasks with the frozen JSON response format, and every such
  answer is recorded as ``HYPOTHESIS`` with ``authority_effect NONE``.  A route that is
  unavailable, insufficient or malformed is recorded honestly and never silently retried
  or promoted.

Deterministic and offline by default.  Writes append-only
``engine_state/self_challenge.jsonl``, append-only content-addressed
``engine_state/self_challenge_oracle_store.jsonl``, persistent
``engine_state/self_challenge_elo.json`` and snapshot
``engine_state/self_challenge.json``.  Read-only over every input; never edits the
lexicon, never repairs anything.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from . import answer_check
from . import witness as _witness

REPO = Path(__file__).resolve().parents[2]
ENGINE = "SELF_CHALLENGE_LOOP_R002"
# SELF_CHALLENGE_LOOP — anchored lexicon term this module implements
SNAP_NAME = "self_challenge.json"
LEDGER_NAME = "self_challenge.jsonl"
ELO_NAME = "self_challenge_elo.json"

STUDENTS = ("pin_existence", "pin_size", "pin_digest")
ROUNDS = ("live_round", "falsification_round")
# R013 frozen answer-shape contract: scalar answer field types, frozen before inference.
ANSWER_FIELD_TYPES = {"pin_current": "boolean"}
RESPONSE_FORMAT = {"type": "object",
                   "properties": {"pin_current": {"type": "boolean"}},
                   "required": ["pin_current"], "additionalProperties": False}
SUPPORTED_FIELD_TYPES = ("integer", "boolean", "string")
ORACLE_STORE_NAME = "self_challenge_oracle_store.jsonl"
LOCAL_PREFIX = "local:"
LOCAL_MAX_MODELS = 2
LOCAL_MAX_TASKS = 4
LOCAL_NUM_PREDICT = 48
# Freshness inputs of the challenge loop.  ``engine_state/trace_gap.json`` is
# deliberately NOT here: the trace-gap snapshot is a verification OUTPUT that
# itself reads this loop's freshness (godmode ``self_challenge_loop`` ->
# ``self_challenge.status()['fresh']``).  Hashing it here made every trace-gap
# run that changed its snapshot invalidate the very loop freshness that the
# run had just verified (self_challenge -> trace_gap -> self_challenge churn).
# The loop actually consumes the lexicon (definition pins); proof / math /
# physics snapshots stay as upstream estate inputs.
INPUTS = ("engine_state/lexicon.jsonl", "engine_state/proof.json",
          "engine_state/math_bridge.json", "engine_state/physics_surface.json")
# (path, role in this loop) — every one is a real estate artifact consumed by the loop
ASSETS = (
    ("Core/recomposition/self_challenge.py", "loop engine (professor/students/playoff/cheater)"),
    ("Faculties/gadfly.py", "Gadfly challenge faculty, driven live through EventBus"),
    ("Core/gadfly_counterexamples.py", "structural counterexample suite (reference pattern only)"),
    ("_retired_mirrors/Anima_Recovery_20261214_R001_spartan_deterministic_neural_facade_candidate_20261214_R002.py",
     "retired Professor/Students/Cheaters protocol — assimilated, never imported"),
    ("Core/recomposition/consume.py", "dogfooding: self-consumption of own modules"),
    ("Core/recomposition/trace_gap.py", "self-check target: falsifiable snapshots"),
    ("engine_state/lexicon.jsonl", "task source: live definition pins"),
    ("engine_state/proof.json", "self-check target: proof engine snapshot"),
)


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _commit(oracle) -> str:
    return hashlib.sha256(_canon(oracle).encode("utf-8")).hexdigest()


def _bytes_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha(path: Path) -> str | None:
    try:
        return _bytes_sha(path.read_bytes())
    except OSError:
        return None


def _ts() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def inputs_sha(base: Path) -> str:
    parts = []
    for rel in INPUTS:
        parts.append(rel + ":" + (_file_sha(base / rel) or "absent"))
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _load_rows(base: Path) -> list:
    p = base / "engine_state" / "lexicon.jsonl"
    if not p.is_file():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def live_definitions(base: Path) -> dict:
    """Latest non-superseded row per term (append-only supersession chain)."""
    rows = _load_rows(base)
    live = {}
    for row in rows:
        if row.get("kind") == "definition":
            live[row["term"]] = row
        elif row.get("kind") == "edge":
            sup = row.get("supersedes")
            if sup:
                live.pop("edge:" + str(sup), None)
            live["edge:" + str(row.get("fingerprint", ""))] = row
    return {k: v for k, v in live.items() if not k.startswith("edge:")}


def collect_pins(base: Path) -> list:
    """One pin per live definition source, newest source first, deterministic order."""
    pins = []
    for term, row in sorted(live_definitions(base).items()):
        srcs = row.get("sources") or []
        for s in srcs:
            loc = s.get("locator", "")
            p = Path(loc)
            if not p.is_absolute():
                p = base / loc
            pins.append({"term": term, "locator": loc,
                         "sha256": s.get("sha256"), "bytes": s.get("bytes"),
                         "_path": p})
    return pins


def _answer(strategy: str, pin: dict, data: bytes | None) -> dict:
    """Three independent student strategies over the same sealed task."""
    if strategy == "pin_existence":
        current = data is not None
    elif strategy == "pin_size":
        current = data is not None and pin.get("bytes") == len(data)
    elif strategy == "pin_digest":
        current = (data is not None and pin.get("bytes") == len(data)
                   and pin.get("sha256") == _bytes_sha(data))
    else:
        raise ValueError("unknown student: " + strategy)
    return {"pin_current": bool(current)}


def _oracle(pin: dict, data: bytes | None) -> dict:
    return {"pin_current": bool(data is not None and pin.get("bytes") == len(data)
                                and pin.get("sha256") == _bytes_sha(data))}


def response_format(field_types: dict) -> dict:
    """Frozen response shape declared at the provider boundary (R013).  No silent coercion."""
    if (type(field_types) is not dict or not field_types or
            any(type(k) is not str or not k or type(v) is not str or v not in SUPPORTED_FIELD_TYPES
                for k, v in field_types.items())):
        raise ValueError("explicit supported answer field types required")
    return {"type": "object",
            "properties": {k: {"type": v} for k, v in sorted(field_types.items())},
            "required": sorted(field_types), "additionalProperties": False}


def answer_conforms(answer, field_types: dict) -> bool:
    """Exact keys and scalar types, checked independently of any provider's decoding."""
    expected = {"integer": int, "boolean": bool, "string": str}
    return (type(answer) is dict and set(answer) == set(field_types) and
            all(type(answer[k]) is expected.get(v) for k, v in field_types.items()))


def parse_answer(text) -> dict | None:
    """Strict JSON parse: object only, no duplicate keys, no non-finite numbers."""
    if type(text) is not str:
        return None
    try:
        def pairs(items):
            out = {}
            for k, v in items:
                if k in out:
                    raise ValueError("duplicate field")
                out[k] = v
            return out
        val = json.loads(text, object_pairs_hook=pairs,
                         parse_constant=lambda _x: (_ for _ in ()).throw(ValueError("nonfinite")))
        return val if type(val) is dict else None
    except (ValueError, TypeError):
        return None


def _store_oracle(path: Path, task_id: str, oracle: dict) -> dict:
    """Content-addressed oracle store: the frozen oracle is retained before inference."""
    canon = _canon(oracle)
    raw = canon.encode("utf-8")
    ref = {"sha256": _bytes_sha(raw), "bytes": len(raw)}
    rec = {"sha256": ref["sha256"], "bytes": ref["bytes"], "task_id": task_id, "oracle": oracle}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(_canon(rec) + "\n")
    return ref


def _verify_oracle(path: Path, ref: dict) -> bool:
    """Recompute the frozen oracle bytes from the store and compare with the reference."""
    if not ref or not path.is_file():
        return False
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except (ValueError, TypeError):
            continue
        if rec.get("sha256") == ref.get("sha256") and rec.get("bytes") == ref.get("bytes"):
            raw = _canon(rec.get("oracle")).encode("utf-8")
            return _bytes_sha(raw) == ref["sha256"] and len(raw) == ref["bytes"]
    return False


class LocalRouteError(ValueError):
    """Explicit routing failure: unreachable/non-loopback endpoint, missing model or duplicate digest."""


def _routes_with_provider(url=None, provider=None, strict=False, dedupe=True):
    """Resident models plus the bridge provider that served the listing.

    Non-strict mode is the historical probe: an unavailable endpoint yields an
    empty list.  Strict mode is for explicit route requests: an invalid or
    unreachable endpoint raises LocalRouteError instead of silently degrading
    to a baseline run with no local participants.
    """
    from Core.recomposition import local_bridge
    u = local_bridge.DEFAULT_URL if url is None else url
    if provider not in (None, "ollama", "llama_cpp"):
        raise ValueError("unknown provider: " + str(provider))
    if strict:
        try:
            u = local_bridge._check_url(u)
        except Exception as exc:
            raise LocalRouteError(
                "local endpoint must be loopback http: %r (%s)" % (u, exc)) from exc
    ollama_exc = None
    if provider in (None, "ollama"):
        try:
            d = local_bridge._get(u, "/api/tags", timeout=5)
            seen, routes = set(), []
            for m in sorted(d.get("models", []), key=lambda x: str(x.get("name", ""))):
                name = m.get("name") or ""
                digest = m.get("digest") or ""
                fam = (m.get("details") or {}).get("family") or ""
                if not name or not digest or "embed" in name or fam == "nomic-bert":
                    continue
                if dedupe and digest in seen:
                    continue
                seen.add(digest)
                routes.append({"name": name, "digest": digest, "family": fam, "bytes": m.get("size")})
            if strict or routes or provider == "ollama":
                return routes, "ollama"
        except Exception as exc:
            if provider == "ollama":
                if strict:
                    raise LocalRouteError(
                        "unreachable local endpoint %s (provider ollama): %s: %s"
                        % (u, type(exc).__name__, exc)) from exc
                return [], "ollama"
            if strict:
                ollama_exc = exc
    # llama.cpp server: OpenAI-style listing with a hybrid "data"/"models" body.
    try:
        d = local_bridge._get(u, "/v1/models", timeout=5)
    except Exception as exc:
        if strict:
            detail = "(%s: %s)" % (type(exc).__name__, exc)
            if provider is None and ollama_exc is not None:
                detail += "; ollama probe: %s: %s" % (
                    type(ollama_exc).__name__, ollama_exc)
            raise LocalRouteError(
                "unreachable local endpoint %s: %s" % (u, detail)) from exc
        return [], "llama_cpp"
    seen, routes = set(), []
    for m in d.get("data") or []:
        name = m.get("id") or ""
        meta = m.get("meta") or {}
        size = meta.get("size")
        ftype = meta.get("ftype") or ""
        digest = "meta:%s:%s" % (size, ftype) if size else name
        if not name or "embed" in name:
            continue
        if dedupe and digest in seen:
            continue
        seen.add(digest)
        routes.append({"name": name, "digest": digest, "family": ftype, "bytes": size})
    return routes, "llama_cpp"


def local_routes(url: str | None = None, provider: str | None = None) -> list:
    """Resident local-provider models with distinct digests; aliases collapse to one identity."""
    return _routes_with_provider(url, provider)[0]


def parse_local_route(spec: str) -> dict:
    """Parse ``URL[,provider[,model]]`` into an explicit local-route request."""
    parts = [p.strip() for p in str(spec).split(",")]
    if not 1 <= len(parts) <= 3 or not parts[0]:
        raise LocalRouteError("--local-route must be URL[,provider[,model]]; got %r" % (spec,))
    url = parts[0]
    provider = parts[1] if len(parts) > 1 and parts[1] else None
    model = parts[2] if len(parts) > 2 and parts[2] else None
    if provider not in (None, "ollama", "llama_cpp"):
        raise LocalRouteError("unknown provider in --local-route: %r" % (provider,))
    return {"url": url, "provider": provider, "model": model}


def _checked_route_listing(url, provider, dedupe=True):
    """Strict listing for an explicit endpoint; returns (normalized_url, provider, routes)."""
    from Core.recomposition import local_bridge
    u = local_bridge.DEFAULT_URL if url is None else url
    rs, prov = _routes_with_provider(u, provider, strict=True, dedupe=dedupe)
    return local_bridge._check_url(u), prov, rs


def resolve_local_endpoints(endpoints, max_models: int = LOCAL_MAX_MODELS) -> list:
    """Resolve every explicit endpoint spec through its own model listing.

    Route identity is the provider digest, never the model-name string.  A
    digest seen twice across specs is an explicit error (aliases and repeated
    endpoints cannot masquerade as independent routes).
    """
    routes, seen_digests, seen_names = [], {}, {}
    for i, ep in enumerate(endpoints or []):
        if not isinstance(ep, dict) or not ep.get("url"):
            raise LocalRouteError("local route #%d has no endpoint URL" % (i + 1))
        u, prov, listed = _checked_route_listing(
            ep["url"], ep.get("provider"), dedupe=not ep.get("model"))
        target = ep.get("model")
        if target:
            listed = [r for r in listed if r["name"] == target]
            if not listed:
                raise LocalRouteError(
                    "local model %r is not resident at %s (provider %s)" % (target, u, prov))
        if not listed:
            raise LocalRouteError(
                "no resident local models at %s (provider %s)" % (u, prov))
        for r in listed:
            r = dict(r, url=u, provider=prov)
            dig = r.get("digest") or r["name"]
            if dig in seen_digests:
                raise LocalRouteError(
                    "duplicate local route digest %s: %s (%s) and %s (%s)"
                    % (dig, seen_digests[dig]["name"], seen_digests[dig]["url"], r["name"], u))
            if r["name"] in seen_names:
                raise LocalRouteError(
                    "duplicate local route name %r across endpoints %s and %s"
                    % (r["name"], seen_names[r["name"]], u))
            seen_digests[dig] = r
            seen_names[r["name"]] = u
            routes.append(r)
    return routes[:max_models]


def resolve_local_names(models, url=None, provider=None) -> tuple:
    """Resolve explicit --local-model names through the endpoint listing.

    Returns (normalized_url, provider, routes).  Names sharing a provider digest
    are rejected so two aliases of one resident model cannot satisfy the
    two-distinct-route requirement.  Unknown names are explicit errors.
    """
    u, prov, listed = _checked_route_listing(url, provider, dedupe=False)
    by_name = {r["name"]: r for r in listed}
    routes, seen_digests = [], {}
    for name in models:
        if name not in by_name:
            raise LocalRouteError("local model %r is not resident at %s (provider %s)"
                                  % (name, u, prov))
        r = dict(by_name[name], url=u, provider=prov)
        dig = r.get("digest") or r["name"]
        if dig in seen_digests:
            raise LocalRouteError(
                "duplicate local route digest %s: %r and %r are aliases of one resident model"
                % (dig, seen_digests[dig], name))
        seen_digests[dig] = name
        routes.append(r)
    return u, prov, routes


_VERDICT_IDS = ("verdict_true", "verdict_false")
_VERDICT_CLAIMS = {"verdict_true": '{"pin_current": true}',
                   "verdict_false": '{"pin_current": false}'}
_CRITERION = ("The recorded source pin is current only if the pinned bytes exist "
              "and their size and sha256 equal the recorded values.")


def _render_bundle(task: dict) -> dict:
    """Deterministic fact bundle: observed premise + rule required; both verdicts optional.

    The model may only render pinned lines.  The observation and rule are required
    (exact copying), the two candidate verdict lines are optional and the caller
    requires exactly one of them to be covered; choosing the wrong one is still a
    conforming rendering and is scored against the frozen oracle, never coerced.
    """
    from . import answer_check
    pin, data = task["pin"], task["data"]
    obs = ("the pinned file does not exist" if data is None else
           f"present, bytes {len(data)}, sha256 {_bytes_sha(data)}")
    premise = (f"Term {pin['term']}; locator {pin['locator']}; recorded bytes {pin['bytes']}; "
               f"recorded sha256 {pin['sha256']}; observed now: {obs}.")
    facts = [
        {"id": "premise", "claim": premise, "required": True},
        {"id": "criterion", "claim": _CRITERION, "required": True},
        {"id": "verdict_true", "claim": _VERDICT_CLAIMS["verdict_true"], "required": False},
        {"id": "verdict_false", "claim": _VERDICT_CLAIMS["verdict_false"], "required": False},
    ]
    bundle = {"contract": answer_check.BUNDLE_CONTRACT,
              "bundle_id": "SELF_CHALLENGE:" + str(task["id"]), "facts": facts}
    bundle["_sha256"] = hashlib.sha256(_canon(bundle).encode("utf-8")).hexdigest()
    return bundle


def _gated_local_answer(ask_fn, model: str, task: dict) -> dict:
    """One local-model answer forced through the deterministic R264 answer gate.

    The exchange is bound to its deterministic prompt and pinned bundle; the only
    accepted answer is a rendering of the pinned lines covering exactly one verdict
    candidate.  Anything else is refused (fail closed) and never scored.
    """
    from . import answer_check
    bundle = _render_bundle(task)
    prompt = answer_check.build_bundle_prompt(bundle)
    prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    res = ask_fn(model, prompt) or {}
    resp = res.get("response")
    text = resp.get("response") if isinstance(resp, dict) else None
    err = res.get("error")
    if isinstance(text, str):
        text = text.rsplit("</think>", 1)[-1].strip()
    raw_sha = hashlib.sha256((text or "").encode("utf-8")).hexdigest()
    gate = {"contract": answer_check.CONTRACT, "bundle_sha256": bundle["_sha256"],
            "bundle_id": bundle["bundle_id"], "prompt_sha256": prompt_sha,
            "response_sha256": raw_sha, "outcome": None, "reason": None,
            "covered_fact_ids": [], "missing_fact_ids": [],
            "unsupported_lines": [], "chosen_verdict": None}
    parsed, conforms = None, False
    if err is None and isinstance(text, str) and text:
        a = answer_check.assess_response(bundle, text)
        gate.update({"outcome": a["outcome"], "reason": a["reason"],
                     "covered_fact_ids": a["covered_fact_ids"],
                     "missing_fact_ids": a["missing_fact_ids"],
                     "unsupported_lines": a["unsupported_lines"]})
        chosen = [i for i in _VERDICT_IDS if i in a["covered_fact_ids"]]
        if a["outcome"] == "ACCEPT" and len(chosen) == 1:
            gate["chosen_verdict"] = chosen[0]
            parsed = parse_answer(_VERDICT_CLAIMS[chosen[0]])
            conforms = bool(parsed is not None and answer_conforms(parsed, ANSWER_FIELD_TYPES))
            status = "COMMITTED" if conforms else "REJECTED_BY_ANSWER_GATE"
            if not conforms:
                gate["reason"] = (gate["reason"] + "+" if gate["reason"] else "") + "VERDICT_PARSE_FAILED"
        else:
            status = "REJECTED_BY_ANSWER_GATE"
            if a["outcome"] == "ACCEPT":
                gate["reason"] = "VERDICT_LINE_COUNT_" + str(len(chosen))
    else:
        status = "UNRESOLVED_NO_AUTOMATIC_RETRY"
    return {"status": status, "raw_text": text, "parsed": parsed, "conforms": conforms,
            "error": err, "gate": gate}


def _tasks(base: Path) -> tuple[list, list]:
    """Live tasks (unmutated data) and falsification tasks (content mutated by one byte)."""
    pins = collect_pins(base)
    live, mutated = [], []
    for i, pin in enumerate(pins):
        try:
            data = pin["_path"].read_bytes()
        except OSError:
            data = None
        live.append({"id": f"live:{pin['term']}:{i}",
                     "pin": {k: pin[k] for k in ("term", "locator", "sha256", "bytes")},
                     "case": "live", "data": data})
        if data is not None and len(mutated) < 4:
            mutated.append({"id": f"mut:{pin['term']}:{i}",
                            "pin": {k: pin[k] for k in ("term", "locator", "sha256", "bytes")},
                            "case": "mutated", "data": data + b"!"})
    return live, mutated


def _load_elo(path: Path, known=None) -> dict:
    """Persistent ratings for deterministic students and any recorded local participants."""
    known = tuple(STUDENTS) if known is None else tuple(known)
    stored = {}
    if path.is_file():
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                stored = {k: float(v) for k, v in d.items()
                          if k in STUDENTS or k.startswith(LOCAL_PREFIX)}
        except Exception:
            stored = {}
    elo = {s: stored.get(s, 1000.0) for s in known}
    for k, v in stored.items():
        elo.setdefault(k, v)
    return elo


def _update_elo(elo: dict, scores: dict, k: float = 32.0) -> dict:
    """One round: each scored participant against the mean rating of the others."""
    out = dict(elo)
    names = sorted(elo)
    for s in sorted(scores):
        if s not in elo:
            continue
        others = [elo[o] for o in names if o != s]
        if not others:
            continue
        avg = sum(others) / len(others)
        expected = 1.0 / (1.0 + 10.0 ** ((avg - elo[s]) / 400.0))
        out[s] = round(elo[s] + k * (float(scores.get(s, 0.0)) - expected), 3)
    return out


def _faculty_challenge(base: Path, pin: dict, data: bytes | None) -> dict:
    """Dogfood the live Gadfly faculty on a claim about this loop's own rule."""
    try:
        from Faculties.gadfly import Gadfly
        from Core.events import EventBus
        from Core.semantics import EvidenceState, Observation
        bus = EventBus()
        gadfly = Gadfly(bus)
        claim_txt = "a source pin is current whenever its recorded file exists"
        scope = {"term": pin["term"], "locator": pin["locator"]}
        obs = Observation("pin_rule:" + pin["term"], {
            "claim": claim_txt, "scope": scope, "claim_subject": pin["term"],
            "evidence_state": "support_only",
            "supporting": [{"pin_sha256": pin["sha256"], "recorded_bytes": pin["bytes"]}],
            "opposing": [],
        }, source="Core/recomposition/self_challenge.py")
        hyp = gadfly.generate_hypothesis(obs, EvidenceState.SUPPORT_ONLY,
                                         "hold that the existence rule is supported by the live pin")
        res = gadfly.challenge(obs, hyp)
        return {"ok": True, "faculty": "Faculties.gadfly.Gadfly", "event_id": res.event_id,
                "applicable": bool(res.applicable), "supported": bool(res.supported),
                "reason": res.reason, "claim": claim_txt}
    except Exception as exc:  # pragma: no cover - reported, never hidden
        return {"ok": False, "faculty": "Faculties.gadfly.Gadfly",
                "error": type(exc).__name__ + ": " + str(exc)}


def run(repo=None, local_models=None, local_ask=None, url=None, local_provider=None,
        local_max_tasks: int = LOCAL_MAX_TASKS, local_num_predict: int = LOCAL_NUM_PREDICT,
        local_endpoints=None) -> dict:
    base = Path(repo) if repo else REPO
    od = base / "engine_state"
    od.mkdir(parents=True, exist_ok=True)
    ledger_path = od / LEDGER_NAME
    oracle_store_path = od / ORACLE_STORE_NAME
    seq = sum(1 for l in ledger_path.read_text(encoding="utf-8").splitlines() if l.strip()) if ledger_path.is_file() else 0
    emitted: list = []

    def emit(row: dict) -> dict:
        nonlocal seq
        seq += 1
        row = dict(row, seq=seq, ts=_ts(), engine=ENGINE)
        with open(ledger_path, "a", encoding="utf-8") as fh:
            fh.write(_canon(row) + "\n")
        emitted.append(row)
        return row

    live, mutated = _tasks(base)
    round_tasks = {"live_round": live, "falsification_round": mutated}

    # --- Optional local-model participant route (R013 comparative route).
    route_status = "NOT_REQUESTED"
    routes_detail = []
    local_list = list(local_models) if local_models is not None else []
    bridge_url = None
    bridge_provider = local_provider or "ollama"
    if local_models is not None or local_ask is not None or local_endpoints is not None:
        from Core.recomposition import local_bridge
        if local_endpoints is not None and local_ask is None:
            if local_list:
                raise LocalRouteError("local_endpoints cannot be combined with explicit local_models")
            routes_detail = resolve_local_endpoints(local_endpoints)
            local_list = [r["name"] for r in routes_detail]
            bridge_url = routes_detail[0]["url"] if routes_detail else None
            provs = {r["provider"] for r in routes_detail}
            bridge_provider = next(iter(provs)) if len(provs) == 1 else ("mixed" if provs else "ollama")
            if routes_detail:
                by_name = {r["name"]: r for r in routes_detail}

                def _ask(m, p, _by=by_name):
                    r = _by[m]
                    return local_bridge.ask(m, p, url=r["url"], num_predict=local_num_predict,
                                            provider=r["provider"])
                local_ask = _ask
        elif local_ask is None and local_list:
            # Explicit model names must be resolved through the endpoint's own
            # listing; route identity is the provider digest, not the string.
            u, bridge_provider, rs = resolve_local_names(local_list, url, local_provider)
            bridge_url = u
            routes_detail = rs
            local_list = [r["name"] for r in routes_detail]
            local_ask = lambda m, p: local_bridge.ask(m, p, url=u, num_predict=local_num_predict,
                                                      provider=bridge_provider)
        elif not local_list and not routes_detail:
            # Auto-discover models from bridge; use native Ollama URL (without /v1)
            u = local_bridge.DEFAULT_URL if url is None else url
            # If URL ends with /v1 and provider is ollama, strip /v1 for native API
            if local_provider == "ollama" and u.endswith("/v1"):
                u = u[:-3]
            bridge_url = u
            rs, bridge_provider = _routes_with_provider(u, local_provider)
            rs = sorted(rs, key=lambda r: (r.get("bytes") or 0, r["name"]))
            local_list = [r["name"] for r in rs[:LOCAL_MAX_MODELS]]
            routes_detail = rs[:LOCAL_MAX_MODELS]
            if local_ask is None:
                local_ask = lambda m, p: local_bridge.ask(m, p, url=u, num_predict=local_num_predict,
                                                          provider=bridge_provider)
        elif not routes_detail:
            routes_detail = [{"name": m} for m in local_list]
        identity = {r.get("digest") or r["name"] for r in routes_detail}
        if len(identity) >= 2:
            route_status = "SELECTED"
        elif local_list:
            route_status = "INSUFFICIENT_DISTINCT_ROUTES"
        else:
            route_status = "NO_RESIDENT_MODELS"

    # --- Deterministic Local Inference Gate (SCM → Proof Engine → Custody Gate → Local Model) ---
    deterministic_local_gate = {"allowed": False, "reason": "not_checked", "details": {}}
    if (route_status in ("SELECTED", "INSUFFICIENT_DISTINCT_ROUTES")
            and (base / "engine_state" / "deterministic_local_inference.py").is_file()):
        try:
            # Evaluate the gate from the same estate under test. Isolated fixture
            # estates intentionally omit this optional production router.
            import sys
            engine_state_path = str(base / "engine_state")
            if engine_state_path not in sys.path:
                sys.path.insert(0, engine_state_path)
            from deterministic_local_inference import get_local_router
            local_router = get_local_router()
            local_status = local_router.status()
            deterministic_local_gate = {
                "allowed": local_status.get("local_inference_enabled", False),
                "reason": "deterministic_gate",
                "details": {
                    "scm_synced": local_status.get("scm", {}).get("synced", False),
                    "proof_verified": local_status.get("proof_engine", {}).get("verified", False),
                    "ollama_available": local_status.get("ollama", {}).get("available", False),
                    "selected_model": local_status.get("ollama", {}).get("selected", "none"),
                    "generate_test": local_status.get("ollama", {}).get("generate_test", False),
                    "custody_gate": local_status.get("custody_gate", [False, ""]),
                    "estate_digest": local_status.get("estate_digest", ""),
                }
            }
            # If deterministic gate blocks, override route status
            if not deterministic_local_gate["allowed"]:
                route_status = "DETERMINISTIC_GATE_BLOCKED"
                local_list = []  # Clear local models
                local_ids = []
            else:
                # Gate passed: use router's selected model for local participation
                router_model = local_status.get("ollama", {}).get("selected")
                if router_model and router_model in local_list:
                    # Move router's selected model to front of list
                    local_list = [router_model] + [m for m in local_list if m != router_model]
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(f"[DETERMINISTIC_GATE_ERROR] {type(e).__name__}: {e}", file=sys.stderr)
            print(tb, file=sys.stderr)
            deterministic_local_gate = {
                "allowed": False,
                "reason": f"deterministic_gate_error: {type(e).__name__}: {e}",
                "details": {"traceback": tb}
            }
            route_status = "DETERMINISTIC_GATE_ERROR"
            local_list = []
            local_ids = []
    else:
        deterministic_local_gate = {"allowed": False, "reason": "no_local_route_requested", "details": {}}
    local_ids = [LOCAL_PREFIX + m for m in local_list] if route_status == "SELECTED" else []
    sample_per_round = max(1, int(local_max_tasks) // len(ROUNDS))
    sampled_ids = {f"{r}/{t['id']}" for r in ROUNDS for t in round_tasks[r][:sample_per_round]} if local_ids else set()
    emit({"kind": "local_route", "status": route_status, "models": list(local_list),
          "routes": routes_detail, "min_distinct_models": 2,
          "provider": "loopback local provider (Core.recomposition.local_bridge)",
          "bridge_provider": bridge_provider, "url": bridge_url,
          "sampled_tasks": sorted(sampled_ids),
          "deterministic_gate": deterministic_local_gate,
          "note": "local model answers are HYPOTHESIS with authority_effect NONE; aliases sharing a digest collapse to one identity"})

    elo = _load_elo(od / ELO_NAME, tuple(STUDENTS) + tuple(local_ids))
    rounds_out = []
    commit_ok_all = True
    freeze_ok_all = True
    scores_by_round = {}

    for rname in ROUNDS:
        tasks = round_tasks[rname]
        correct = {s: 0 for s in STUDENTS}
        attempted = {s: 0 for s in STUDENTS}
        for t in tasks:
            task_id = f"{rname}/{t['id']}"
            oracle_truth = _oracle(t["pin"], t["data"])
            commitment = _commit(oracle_truth)
            oref = _store_oracle(oracle_store_path, task_id, oracle_truth)
            oracle_ok = bool(answer_conforms(oracle_truth, ANSWER_FIELD_TYPES) and RESPONSE_FORMAT.get("additionalProperties") is False)
            freeze_ok = bool(oracle_ok and _verify_oracle(oracle_store_path, oref))
            freeze_ok_all = freeze_ok_all and freeze_ok
            prompt = {"task_id": task_id, "term": t["pin"]["term"], "case": t["case"],
                      "question": "is the recorded source pin current for this term?",
                      "criteria": "pin_current is true iff the pinned bytes exist and their size and sha256 equal the recorded values",
                      "strategies": list(STUDENTS),
                      "answer_field_types": dict(ANSWER_FIELD_TYPES),
                      "response_format": RESPONSE_FORMAT}
            emit({"kind": "oracle_freeze", "task_id": task_id, "oracle_commitment": commitment,
                  "oracle_ref": oref, "answer_field_types": dict(ANSWER_FIELD_TYPES),
                  "response_format": RESPONSE_FORMAT, "frozen_before_inference": True})
            emit({"kind": "assignment", "task_id": task_id, "professor": "Core/recomposition/self_challenge.py",
                  "question": prompt["question"], "prompt_sha": _commit(prompt),
                  "oracle_commitment": commitment, "oracle_ref": oref,
                  "answer_field_types": dict(ANSWER_FIELD_TYPES), "response_format": RESPONSE_FORMAT})
            answers = {}
            conforms = {}
            for s in STUDENTS:
                ans = _answer(s, t["pin"], t["data"])
                cf = answer_conforms(ans, ANSWER_FIELD_TYPES)
                answers[s], conforms[s] = ans, cf
                attempted[s] += 1
                emit({"kind": "student_answer", "task_id": task_id, "student": s, "answer": ans,
                      "conforms": cf, "source": "deterministic_strategy",
                      "assessment": ("MATCHED_DECLARED_ORACLE" if ans == oracle_truth
                                     else "DIFFERS_FROM_DECLARED_ORACLE") if cf else "UNSCORABLE_FORMAT"})
            if route_status == "SELECTED" and task_id in sampled_ids:
                bundle = _render_bundle(t)
                lp = answer_check.build_bundle_prompt(bundle)
                lp_sha = hashlib.sha256(lp.encode("utf-8")).hexdigest()
                for lm in local_list:
                    sid = LOCAL_PREFIX + lm
                    try:
                        lr = _gated_local_answer(local_ask, lm, t)
                    except Exception as exc:  # transport failure recorded, never fatal
                        lr = {"status": "UNRESOLVED_NO_AUTOMATIC_RETRY", "raw_text": None,
                              "parsed": None, "conforms": False,
                              "error": type(exc).__name__ + ": " + str(exc)[:160],
                              "gate": {"contract": answer_check.CONTRACT,
                                       "bundle_sha256": bundle["_sha256"],
                                       "bundle_id": bundle["bundle_id"],
                                       "prompt_sha256": lp_sha, "outcome": None,
                                       "reason": None}}
                    attempted[sid] = attempted.get(sid, 0) + 1
                    cf = bool(lr["conforms"])
                    ans = lr["parsed"] if cf else None
                    if cf:
                        answers[sid] = ans
                        conforms[sid] = True
                        assessment = ("MATCHED_DECLARED_ORACLE" if ans == oracle_truth
                                      else "DIFFERS_FROM_DECLARED_ORACLE")
                        correct[sid] = correct.get(sid, 0) + (1 if ans == oracle_truth else 0)
                    else:
                        assessment = ("UNSCORABLE_FORMAT"
                                      if lr["status"] in ("COMMITTED", "REJECTED_BY_ANSWER_GATE")
                                      else "UNRESOLVED")
                    raw = lr.get("raw_text") or ""
                    gate = lr.get("gate") or {}
                    emit({"kind": "student_answer", "task_id": task_id, "student": sid,
                          "answer": ans, "raw_text": raw if ans is None else None,
                          "conforms": cf, "source": "local_model", "model": lm,
                          "prompt_sha256": lp_sha,
                          "response_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                          "bundle_sha256": gate.get("bundle_sha256"),
                          "answer_check_contract": gate.get("contract"),
                          "gate_outcome": gate.get("outcome"),
                          "gate_reason": gate.get("reason"),
                          "gate_chosen_verdict": gate.get("chosen_verdict"),
                          "status": lr["status"], "assessment": assessment,
                          "error": lr.get("error"), "epistemic_state": "HYPOTHESIS",
                          "authority_effect": "NONE"})
            commit_ok = _commit(oracle_truth) == commitment
            ref_ok = _verify_oracle(oracle_store_path, oref)
            commit_ok_all = commit_ok_all and commit_ok and ref_ok and oracle_ok
            emit({"kind": "reveal", "task_id": task_id, "oracle": oracle_truth,
                  "commitment_ok": commit_ok, "answers": answers,
                  "oracle_ref_verified": ref_ok, "oracle_conforms": oracle_ok})
            for s in STUDENTS:
                if conforms.get(s) and answers.get(s) == oracle_truth:
                    correct[s] += 1
        n = len(tasks) or 1
        scores = {s: round(correct[s] / n, 4) for s in STUDENTS}
        scored = list(STUDENTS)
        for sid in local_ids:
            att = attempted.get(sid, 0)
            if att:
                scores[sid] = round(correct.get(sid, 0) / att, 4)
                scored.append(sid)
        elo = _update_elo(elo, scores)
        winner = max(scored, key=lambda s: (scores[s], elo.get(s, 1000.0), s))
        scores_by_round[rname] = scores
        emit({"kind": "playoff_round", "round": rname, "tasks": len(tasks),
              "scores": scores, "winner": winner, "elo": dict(elo), "participants": scored})
        rounds_out.append({"round": rname, "tasks": len(tasks), "scores": scores,
                           "winner": winner})

    # --- Corrections: the naive existence rule is falsified by a counterexample and corrected.
    counter_pin = dict(live[0]["pin"]) if live else {"term": "SYNTHETIC", "locator": "synthetic", "sha256": "0" * 64, "bytes": 0}
    counter_data = b"counterexample-content"
    counter_pin.update({"sha256": _bytes_sha(b"original"), "bytes": 8})
    naive_before = _answer("pin_existence", counter_pin, counter_data)["pin_current"]
    corrected_after = _answer("pin_digest", counter_pin, counter_data)["pin_current"]
    truth_counter = _oracle(counter_pin, counter_data)["pin_current"]
    challenge_internal = {
        "challenge": "pin_currency_rule",
        "hypothesis": "a source pin is current whenever its recorded file exists",
        "counterexample": {"pin": counter_pin, "data_sha256": _bytes_sha(counter_data),
                           "data_bytes": len(counter_data)},
        "naive_prediction": naive_before, "oracle": truth_counter,
        "verdict": "OPPOSED" if (naive_before and not truth_counter) else "NOT_OPPOSED",
    }
    emit({"kind": "gadfly_challenge", "source": "self_challenge_internal",
          "challenge": challenge_internal["challenge"],
          "hypothesis": challenge_internal["hypothesis"],
          "counterexample_sha": hashlib.sha256(_canon(challenge_internal["counterexample"]).encode("utf-8")).hexdigest(),
          "naive_prediction": naive_before, "oracle": truth_counter,
          "verdict": challenge_internal["verdict"]})

    correction = {
        "kind": "correction", "target": "pin_currency_rule",
        "before": "a source pin is current whenever its recorded file exists",
        "after": "a source pin is current only when the recorded byte count and sha256 equal the recomputed values",
        "evidence": {"counterexample_sha": challenge_internal["counterexample"]["data_sha256"]},
        "status": "RECORDED",
    }
    emit(correction)
    # re-test the corrected rule: on every live pin it must hold; on the counterexample it must reject.
    strict_live = {}
    for t in live:
        strict_live[t["id"]] = _answer("pin_digest", t["pin"], t["data"])["pin_current"]
    live_ok = bool(live) and all(strict_live.values())
    counter_detected = (corrected_after is False) and (truth_counter is False)
    retest = {"kind": "retest", "target": "pin_currency_rule",
              "live_pins": len(live), "live_all_current": live_ok,
              "counterexample_rejected": bool(counter_detected),
              "status": "PASS" if (live_ok and counter_detected) else "FAIL"}
    emit(retest)

    # --- Dogfood live Gadfly faculty on the same claim.
    fac = _faculty_challenge(base, live[0]["pin"] if live else counter_pin,
                             live[0]["data"] if live else counter_data)
    emit({"kind": "gadfly_challenge", "source": "Faculties.gadfly.Gadfly", "faculty_ok": fac.get("ok"),
          "applicable": fac.get("applicable"), "supported": fac.get("supported"),
          "event_id": fac.get("event_id"), "reason": fac.get("reason")})

    # --- Post-commit Cheater review: order, commitments, contract and expected falsification.
    fals_addr = scores_by_round.get("falsification_round", {})
    naive_falsified = fals_addr.get("pin_existence", 1.0) < 1.0 and fals_addr.get("pin_digest", 0.0) == 1.0
    freeze_seqs = {r["task_id"]: r["seq"] for r in emitted if r.get("kind") == "oracle_freeze"}
    assign_seqs = {r["task_id"]: r["seq"] for r in emitted if r.get("kind") == "assignment"}
    reveal_seq = {r["task_id"]: r["seq"] for r in emitted if r.get("kind") == "reveal"}
    student_rows = [r for r in emitted if r.get("kind") == "student_answer"]
    local_answers = [r for r in student_rows if r.get("source") == "local_model"]
    reveal_rows = [r for r in emitted if r.get("kind") == "reveal"]
    freeze_order_ok = bool(freeze_seqs) and bool(assign_seqs) and all(
        tid in freeze_seqs and freeze_seqs[tid] < aseq for tid, aseq in assign_seqs.items())
    answer_order_ok = bool(student_rows) and all(
        assign_seqs.get(r["task_id"], 10 ** 9) < r["seq"] < reveal_seq.get(r["task_id"], -1)
        for r in student_rows)
    reveal_contract_ok = bool(reveal_rows) and all(
        r.get("commitment_ok") and r.get("oracle_ref_verified") and r.get("oracle_conforms")
        for r in reveal_rows)
    answers_assessed_ok = all(
        r.get("conforms") or r.get("assessment") in ("UNSCORABLE_FORMAT", "UNRESOLVED") for r in student_rows)
    review_checks = {
        "oracle_commitments_verified": bool(commit_ok_all),
        "students_at_least_two": len(STUDENTS) >= 2,
        "all_answers_precede_reveal": bool(answer_order_ok),
        "falsification_round_falsifies_naive": bool(naive_falsified),
        "faculty_gadfly_ran": bool(fac.get("ok") and fac.get("applicable")),
        "oracle_frozen_before_inference": bool(freeze_order_ok and freeze_ok_all and reveal_contract_ok),
        "response_format_declared": bool(RESPONSE_FORMAT.get("additionalProperties") is False
                                         and sorted(RESPONSE_FORMAT.get("required") or []) == sorted(ANSWER_FIELD_TYPES)),
        "answers_conform_or_explicitly_unscorable": bool(answers_assessed_ok),
    }
    review = {"kind": "review", "reviewer": "post_commit_cheater",
              "checks": review_checks, "verdict": "CLEAN" if all(review_checks.values()) else "FLAGGED"}
    emit(review)

    # --- aggregate
    totals = {s: sum(scores_by_round[r].get(s, 0.0) for r in ROUNDS) for s in STUDENTS}
    for sid in local_ids:
        totals[sid] = sum(scores_by_round[r][sid] for r in ROUNDS if sid in scores_by_round[r])
    champion = max(STUDENTS, key=lambda s: (totals[s], elo[s], s))
    local_summary = {
        "status": route_status, "models": list(local_ids), "routes": routes_detail,
        "sampled_tasks": sorted(sampled_ids), "answers": len(local_answers),
        "scored": {sid: [scores_by_round[r][sid] for r in ROUNDS if sid in scores_by_round[r]] for sid in local_ids},
        "assessments": {a: sum(1 for r in local_answers if r.get("assessment") == a)
                        for a in ("MATCHED_DECLARED_ORACLE", "DIFFERS_FROM_DECLARED_ORACLE",
                                  "UNSCORABLE_FORMAT", "UNRESOLVED")},
        "answer_gate": {
            "contract": answer_check.CONTRACT,
            "accepted": sum(1 for r in local_answers
                            if r.get("gate_outcome") == "ACCEPT" and r.get("status") == "COMMITTED"),
            "rejected": sum(1 for r in local_answers
                            if r.get("status") == "REJECTED_BY_ANSWER_GATE"),
            "unresolved": sum(1 for r in local_answers
                              if r.get("status") == "UNRESOLVED_NO_AUTOMATIC_RETRY"),
            "reject_reasons": sorted({str(r.get("gate_reason")) for r in local_answers
                                      if r.get("status") == "REJECTED_BY_ANSWER_GATE"}),
        },
        "epistemic_state": "HYPOTHESIS", "authority_effect": "NONE",
    }
    challenges = [{"source": "self_challenge_internal", "verdict": challenge_internal["verdict"]},
                  {"source": "Faculties.gadfly.Gadfly", "ok": bool(fac.get("ok")),
                   "supported": bool(fac.get("supported")), "event_id": fac.get("event_id")}]
    assets = [{"path": rel, "role": role, "sha256": _file_sha(base / rel)} for rel, role in ASSETS]
    ok = bool(live and mutated and commit_ok_all and review["verdict"] == "CLEAN"
              and naive_falsified and challenge_internal["verdict"] == "OPPOSED"
              and retest["status"] == "PASS" and fac.get("ok") and fac.get("applicable"))
    lsha = _file_sha(od / "lexicon.jsonl")
    # One operating system: the loop consumes the mutual-witness layer's own
    # verdict rather than operating blind to whether the control plane is anchored.
    wa = _witness.anchor_status(repo_root=base)
    witness_state = {
        "anchored": wa.get("anchored"), "chain_ok": wa.get("chain_ok"),
        "records": wa.get("records"), "last_seq": wa.get("last_seq"),
        "signed": wa.get("signed"), "tier": wa.get("tier"),
        "material_digest": wa.get("material_digest"),
    }
    payload = {"engine": ENGINE, "rounds": rounds_out, "students": list(STUDENTS) + list(local_ids),
               "tasks": {"live": len(live), "falsification": len(mutated)},
               "champion": champion, "elo": elo, "challenges": challenges,
               "correction": correction, "retests": [retest], "review": review,
               "answer_field_types": dict(ANSWER_FIELD_TYPES), "response_format": RESPONSE_FORMAT,
               "local_participants": local_summary,
               "assets": assets, "witness_anchor": witness_state,
               "lexicon_sha": lsha, "inputs_sha": inputs_sha(base),
               "note": "AlphaGo-style self-play under the R013 frozen-oracle contract: tasks are the estate's own live pins; answer field types and oracle are frozen before any student answers; deterministic strategies and any local-model participants answer independently; Gadfly tries to falsify; post-commit review audits the transcript"}
    digest = _commit(payload)
    emit({"kind": "run", "digest": digest, "ok": ok, "champion": champion,
          "tasks_live": len(live), "tasks_falsification": len(mutated),
          "elo": elo, "authority": "self-test only; no lexicon definition edited"})
    (od / ELO_NAME).write_text(json.dumps(elo, indent=1, sort_keys=True), encoding="utf-8")
    snap = dict(payload, present=True, ok=ok, digest=digest, ts=_ts())
    (od / SNAP_NAME).write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    return snap


def status(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    sp = base / "engine_state" / SNAP_NAME
    if not sp.is_file():
        return {"present": False, "engine": ENGINE, "fresh": False,
                "note": "run `python -B -m Core.recomposition self-challenge --action run`"}
    snap = json.loads(sp.read_text(encoding="utf-8"))
    snap["fresh"] = bool(snap.get("ok") and snap.get("inputs_sha") == inputs_sha(base))
    return snap
