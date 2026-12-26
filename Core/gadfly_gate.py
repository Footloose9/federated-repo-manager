#!/usr/bin/env python3
"""Gadfly gate for the assimilation write path.

The gadfly's job is to try to break a candidate transfer function with cheap,
concrete inputs *before* the engine marks it accepted/proven.  Hard
counterexamples (exception, non-total ``None`` output, nondeterminism) block
acceptance.  Soft counterexamples (identity collapse, constant/empty output)
are recorded but do not block, because the independent acceptance check has
already judged the morphism's measured fidelity.

Every counterexample is appended as one JSON line to
``engine_state/gadfly_counterexamples.jsonl`` (override with the GADFLY_LOG
environment variable) so failures are machine-readable and survive restarts.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

DEFAULT_LOG = Path(__file__).resolve().parent.parent / "engine_state" / "gadfly_counterexamples.jsonl"

PROBES: List[str] = [
    "",
    " ",
    "A" * 256,
    "0" * 1024,
    "\u00fcn\u00efc\u00f6d\u20ac \u2713",
    "multi\nline\ntext",
    "\x00null-byte",
    "quote'\"backslash\\percent%s",
]

_HARD = ("raised", "returned_none", "nondeterministic")


def _log_path() -> Path:
    override = os.environ.get("GADFLY_LOG")
    return Path(override) if override else DEFAULT_LOG


_SEEN = set()


def _rec(record: Dict[str, Any]) -> None:
    """Append one record; never raise (the gate must not break assimilation).

    Identical counterexample sets (same label and same kinds/probes) are
    written once per process, so a candidate re-exercised every cycle does not
    flood the log.
    """
    try:
        key = (record.get("label"),
               tuple(sorted((h.get("kind"), h.get("probe_sha256", ""), h.get("detail", ""))
                            for h in record.get("hard", []))),
               tuple(sorted(s.get("kind", "") for s in record.get("soft", []))))
        if key in _SEEN:
            return
        if len(_SEEN) < 50000:
            _SEEN.add(key)
        p = _log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    except Exception:
        pass


def challenge(fn: Callable[[str], Any], *, label: str = "", probes: Optional[List[str]] = None) -> Dict[str, Any]:
    """Adversarially probe ``fn`` and return a verdict dict.

    Verdict keys: ok (bool), hard (list), soft (list), probes (int), label.
    """
    probes = PROBES if probes is None else probes
    hard: List[Dict[str, Any]] = []
    soft: List[Dict[str, Any]] = []
    outputs: List[str] = []

    for probe in probes:
        digest = hashlib.sha256(probe.encode("utf-8", "surrogatepass")).hexdigest()[:16]
        try:
            out = fn(probe)
        except Exception as exc:  # noqa: BLE001 - gadfly wants every failure
            hard.append({"kind": "raised", "probe_sha256": digest,
                         "probe_len": len(probe), "detail": f"{type(exc).__name__}: {exc}"[:200]})
            continue
        if out is None:
            hard.append({"kind": "returned_none", "probe_sha256": digest, "probe_len": len(probe)})
            continue
        try:
            again = fn(probe)
        except Exception as exc:  # noqa: BLE001
            hard.append({"kind": "raised", "probe_sha256": digest, "probe_len": len(probe),
                         "detail": f"second call: {type(exc).__name__}: {exc}"[:200]})
            continue
        if again != out:
            hard.append({"kind": "nondeterministic", "probe_sha256": digest, "probe_len": len(probe)})
            continue
        outputs.append(repr(out))

    # Soft signals: a function that returns its input untouched, or only empty
    # strings, says nothing was transformed; worth recording, not blocking.
    try:
        identity = all(fn(p) == p for p in probes)
    except Exception:  # noqa: BLE001
        identity = False
    if identity:
        soft.append({"kind": "identity_collapse"})
    elif outputs and all(o.strip() == "''" for o in outputs):
        soft.append({"kind": "empty_output"})
    elif len(set(outputs)) == 1:
        soft.append({"kind": "constant_output"})

    ok = not any(h["kind"] in _HARD for h in hard)
    verdict = {"ok": ok, "hard": hard, "soft": soft, "probes": len(probes), "label": label}
    if hard or soft:
        _rec({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "label": label, "ok": ok, "hard": hard, "soft": soft})
    return verdict
