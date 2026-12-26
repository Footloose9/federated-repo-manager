"""Deterministic answer check for a pinned fact bundle.

A local language model may only render facts that a deterministic layer supplies.
This module checks that every non-empty answer line is an exact line from the
pinned bundle (after whitespace/bullet normalisation) and that every required
fact appears.  Anything else is REJECTED; nothing is silently laundered.

Acceptance is rendering-only.  The check never creates truth, proof or authority:
records carry ``epistemic_state: EXACT_RENDERING_CHECK`` and
``authority_effect: NONE``.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from Core.recomposition import local_bridge

REPO = Path(__file__).resolve().parents[2]
CONTRACT = "FABRICA_ANSWER_CHECK_V1"
BUNDLE_CONTRACT = "FABRICA_FACT_BUNDLE_V1"
CHECK_STORE = REPO / "engine_state" / "answer_checks.jsonl"

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s+")


class BundleError(ValueError):
    """The fact bundle is missing, malformed or does not match its pin."""


def _norm(text: str) -> str:
    return " ".join(str(text).split())


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_bundle(path, expected_sha256: str) -> dict:
    """Read a fact bundle and verify its exact SHA-256 pin. Fail closed."""
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise BundleError(f"bundle_unreadable: {exc}") from exc
    pin = str(expected_sha256 or "")
    if not _HEX64.match(pin):
        raise BundleError("bundle_sha256_not_64_hex")
    actual = hashlib.sha256(raw).hexdigest()
    if actual.lower() != pin.lower():
        raise BundleError("bundle_digest_mismatch")
    try:
        bundle = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise BundleError(f"bundle_not_json: {exc}") from exc
    if not isinstance(bundle, dict):
        raise BundleError("bundle_not_object")
    if bundle.get("contract") != BUNDLE_CONTRACT:
        raise BundleError("bundle_contract_mismatch")
    facts = bundle.get("facts")
    if not isinstance(facts, list) or not facts:
        raise BundleError("bundle_facts_empty")
    ids = set()
    claims = set()
    required_count = 0
    for fact in facts:
        if not isinstance(fact, dict):
            raise BundleError("fact_not_object")
        fid = fact.get("id")
        claim = fact.get("claim")
        required = fact.get("required")
        if not isinstance(fid, str) or not fid.strip():
            raise BundleError("fact_id_missing")
        if fid in ids:
            raise BundleError(f"duplicate_fact_id: {fid}")
        if not isinstance(claim, str) or not _norm(claim):
            raise BundleError(f"fact_claim_empty: {fid}")
        if not isinstance(required, bool):
            raise BundleError(f"fact_required_not_bool: {fid}")
        norm = _norm(claim)
        if norm in claims:
            raise BundleError("duplicate_fact_claim")
        ids.add(fid)
        claims.add(norm)
        if required:
            required_count += 1
    if required_count < 1:
        raise BundleError("bundle_has_no_required_fact")
    out = dict(bundle)
    out["_sha256"] = actual
    out["_path"] = str(p)
    return out


def assess_response(bundle: dict, answer_text: str | None) -> dict:
    """Classify an answer as ACCEPT or REJECT against exact bundle lines."""
    facts = bundle["facts"]
    allowed = {}
    for fact in facts:
        allowed[_norm(fact["claim"])] = fact
    raw_lines = (answer_text or "").splitlines()
    lines = []
    for line in raw_lines:
        stripped = _BULLET.sub("", line).strip()
        if stripped:
            lines.append(_norm(stripped))
    covered = set()
    unsupported = []
    seen = {}
    for line in lines:
        seen[line] = seen.get(line, 0) + 1
        fact = allowed.get(line)
        if fact is None:
            unsupported.append(line)
        else:
            covered.add(fact["id"])
    duplicates = sorted([line for line, n in seen.items() if n > 1])
    missing = [f["id"] for f in facts if f["required"] and f["id"] not in covered]
    if not lines:
        outcome, reason = "REJECT", "EMPTY_ANSWER"
    else:
        reasons = []
        if unsupported:
            reasons.append("UNSUPPORTED_LINES")
        if duplicates:
            reasons.append("DUPLICATE_LINES")
        if missing:
            reasons.append("MISSING_REQUIRED_CLAIMS")
        if reasons:
            outcome, reason = "REJECT", "+".join(reasons)
        else:
            outcome, reason = "ACCEPT", "ALL_REQUIRED_EXACT_LINES_PRESENT"
    required_ids = [f["id"] for f in facts if f["required"]]
    return {
        "outcome": outcome,
        "reason": reason,
        "bundle_id": bundle.get("bundle_id"),
        "required_total": len(required_ids),
        "required_covered": len([i for i in required_ids if i in covered]),
        "covered_fact_ids": [f["id"] for f in facts if f["id"] in covered],
        "missing_fact_ids": missing,
        "unsupported_lines": unsupported,
        "duplicate_lines": duplicates,
        "answer_lines": len(lines),
    }


def _append(path, record: dict) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return p


def _verify_exchange_binding(bundle: dict, exchange: dict) -> str:
    """Refuse an exchange whose stored text or prompt does not match the bundle."""
    text = exchange.get("response_text")
    if not isinstance(text, str):
        raise ValueError("exchange_response_text_missing")
    response_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if response_sha != exchange.get("response_sha256"):
        raise ValueError("exchange_response_hash_mismatch")
    prompt = build_bundle_prompt(bundle)
    prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    if exchange.get("prompt") != prompt:
        raise ValueError("exchange_prompt_mismatch")
    if exchange.get("prompt_sha256") != prompt_sha:
        raise ValueError("exchange_prompt_hash_mismatch")
    return prompt_sha


def _record(bundle: dict, exchange_sha256: str, exchange: dict,
            assessment: dict) -> dict:
    return {
        "contract": CONTRACT,
        "checked_at": _now(),
        "bundle_id": bundle.get("bundle_id"),
        "bundle_sha256": bundle["_sha256"],
        "exchange_sha256": exchange_sha256,
        "response_sha256": exchange.get("response_sha256"),
        "prompt_sha256": exchange.get("prompt_sha256"),
        "provider": exchange.get("provider"),
        "model": exchange.get("model"),
        "outcome": assessment["outcome"],
        "reason": assessment["reason"],
        "required_total": assessment["required_total"],
        "required_covered": assessment["required_covered"],
        "covered_fact_ids": assessment["covered_fact_ids"],
        "missing_fact_ids": assessment["missing_fact_ids"],
        "unsupported_lines": assessment["unsupported_lines"],
        "duplicate_lines": assessment.get("duplicate_lines", []),
        "answer_lines": assessment["answer_lines"],
        "epistemic_state": "EXACT_RENDERING_CHECK",
        "authority_effect": "NONE",
        "interpretation": "deterministic exact-line check; acceptance is rendering-only, not truth and not authority",
    }


def build_bundle_prompt(bundle: dict) -> str:
    """Deterministic prompt listing the only lines the model may emit."""
    required = [_norm(f["claim"]) for f in bundle["facts"] if f["required"]]
    optional = [_norm(f["claim"]) for f in bundle["facts"] if not f["required"]]
    parts = [
        "You are a deterministic text renderer. Use only the pinned fact bundle below.",
        f"BUNDLE_ID: {bundle.get('bundle_id')}",
        f"BUNDLE_SHA256: {bundle['_sha256']}",
        "",
        "REQUIRED LINES (emit every one, exact wording):",
    ]
    parts.extend(required)
    if optional:
        parts.extend(["", "OPTIONAL LINES (may emit, exact wording):"])
        parts.extend(optional)
    if optional:
        parts.extend([
            "",
            "Reply with every REQUIRED line exactly as written, one per line, exactly once. "
            "You may also include OPTIONAL lines exactly as written, at most once each.",
            f"Emit all {len(required)} required line(s); no other lines are allowed.",
            "Do not remove, reword, repeat, reorder or explain anything. Use no bullets, numbering or quotes.",
        ])
    else:
        parts.extend([
            "",
            "Reply with each REQUIRED line exactly as written, one per line, exactly once.",
            f"Output exactly {len(required)} line(s).",
            "Do not add, remove, reword, repeat or explain anything. Use no bullets, numbering or quotes.",
        ])
    parts.append("Your reply is a hypothesis rendering, never proof or authority.")
    return "\n".join(parts) + "\n"


def check_exchange(repo=None, bundle_path=None, bundle_sha256: str = "",
                   exchange_sha256: str = "", checks_path=None,
                   exchange_store_path=None) -> dict:
    """Check a recorded model exchange against a pinned bundle; append a record."""
    bundle = load_bundle(bundle_path, bundle_sha256)
    rows = local_bridge.read_store(exchange_store_path)
    matches = [r for r in rows
               if r.get("response_sha256") == exchange_sha256
               and isinstance(r.get("response_text"), str)]
    if not matches:
        raise LookupError("exchange_not_found")
    texts = {r["response_text"] for r in matches}
    if len(texts) != 1:
        raise ValueError("ambiguous_exchange_response_text")
    exchange = matches[-1]
    _verify_exchange_binding(bundle, exchange)
    assessment = assess_response(bundle, exchange["response_text"])
    rec = _record(bundle, exchange_sha256, exchange, assessment)
    _append(checks_path or CHECK_STORE, rec)
    return rec


def verify_bundle(repo, bundle_path, bundle_sha256: str, model: str,
                  url: str = None, provider: str = "ollama",
                  timeout: float = 180.0, store_path=None,
                  checks_path=None) -> dict:
    """Ask the local model to render the pinned bundle, then check exact lines.

    Both the exchange and the check record are appended. The returned record is
    the check record plus ``exchange`` metadata; acceptance remains NONE-authority.
    """
    if url is None:
        url = local_bridge.RESIDENT_URL if provider == "llama_cpp" else local_bridge.DEFAULT_URL
    bundle = load_bundle(bundle_path, bundle_sha256)
    prompt = build_bundle_prompt(bundle)
    exchange = local_bridge.exchange(
        repo, model=model, store_path=store_path, url=url, timeout=timeout,
        provider=provider, prompt_override=prompt)
    _verify_exchange_binding(bundle, exchange)
    assessment = assess_response(bundle, exchange.get("response_text"))
    rec = _record(bundle, exchange.get("response_sha256") or "", exchange, assessment)
    _append(checks_path or CHECK_STORE, rec)
    out = dict(rec)
    out["exchange"] = {k: exchange.get(k) for k in
                       ("provider", "endpoint", "model", "provider_done", "response_sha256",
                        "response_text", "error", "elapsed_s", "prompt_sha256",
                        "epistemic_state", "authority_effect")}
    return out


def read_checks(path=None) -> list:
    p = Path(path) if path else CHECK_STORE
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
