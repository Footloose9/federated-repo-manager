"""R238/R239: declarative, inspectable transfer specifications.

A persisted morphism carries a small data-only spec in its metadata.  The spec is
never code: compile_spec() only accepts a validated affine string template or a
named unary operation from the whitelist.  Legacy morphisms without a spec cannot
be rehydrated into executable transforms.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

SCHEME = "fu-transfer-spec-v1"
# "term" is the lexicon's canonical-term normalizer (NFKC upper, underscore
# separators, 64-char cap). Unlike the four case/space trimmers it exists only
# because it is the convention the lexicon channel actually accepts; op_transform
# reuses Core.recomposition.lexicon.normalize_term rather than reimplementing it.
VALID_OPS = ("upper", "lower", "strip", "swapcase", "term")


def template_spec(prefix: str, suffix: str) -> dict[str, Any]:
    if not isinstance(prefix, str) or not isinstance(suffix, str):
        raise TypeError("template prefix and suffix must be strings")
    return {"scheme": SCHEME, "kind": "template", "prefix": prefix, "suffix": suffix}


def template_transform(prefix: str, suffix: str) -> Callable[[Any], str]:
    if not isinstance(prefix, str) or not isinstance(suffix, str):
        raise TypeError("template prefix and suffix must be strings")

    def transform(x: Any) -> str:
        return f"{prefix}{x}{suffix}"

    transform.__transfer_spec__ = template_spec(prefix, suffix)  # type: ignore[attr-defined]
    return transform


def template_bundle(prefix: str, suffix: str) -> tuple[Callable[[Any], str], dict[str, Any]]:
    fn = template_transform(prefix, suffix)
    return fn, template_spec(prefix, suffix)


def op_spec(op: str) -> dict[str, Any]:
    if op not in VALID_OPS:
        raise ValueError(f"unsupported transfer op: {op!r}")
    return {"scheme": SCHEME, "kind": "op", "op": op}


def op_transform(op: str) -> Callable[[Any], str]:
    if op not in VALID_OPS:
        raise ValueError(f"unsupported transfer op: {op!r}")

    if op == "term":
        # Reuse the estate's own deterministic normalizer: the transfer must be
        # the real lexicon convention, not a re-implementation of it.
        from Core.recomposition.lexicon import normalize_term

        def term_transform(x: Any) -> str:
            return normalize_term(str(x))

        term_transform.__transfer_spec__ = op_spec(op)  # type: ignore[attr-defined]
        return term_transform

    def transform(x: Any) -> str:
        s = str(x)
        if op == "upper":
            return s.upper()
        if op == "lower":
            return s.lower()
        if op == "strip":
            return s.strip()
        return s.swapcase()

    transform.__transfer_spec__ = op_spec(op)  # type: ignore[attr-defined]
    return transform


def op_bundle(op: str) -> tuple[Callable[[Any], str], dict[str, Any]]:
    return op_transform(op), op_spec(op)


MAX_CHAIN_STEPS = 16


def _spec_steps(spec: Any) -> list:
    """Flatten a chain spec into its ordered leaf specs (works for nested chains)."""
    if isinstance(spec, dict) and spec.get("kind") == "chain" and isinstance(spec.get("steps"), list):
        flat: list = []
        for step in spec["steps"]:
            flat.extend(_spec_steps(step))
        return flat
    return [spec]


def chain_specs(first: Any, second: Any) -> Optional[dict[str, Any]]:
    """Composed spec for first-then-second, or None when either side is un-spec'd.

    A composite is only describable when both parents are: an un-spec'd parent
    (a lambda with no declarative form) leaves the composite a hypothesis, as
    before. Step order matches CapabilityMorphism.compose: first runs first.
    """
    if compile_spec(first) is None or compile_spec(second) is None:
        return None
    steps = _spec_steps(first) + _spec_steps(second)
    if len(steps) > MAX_CHAIN_STEPS:
        return None
    return {"scheme": SCHEME, "kind": "chain", "steps": steps}


def compile_spec(spec: Any, _depth: int = 0) -> Optional[Callable[[Any], Any]]:
    if _depth > 4:
        return None
    if not isinstance(spec, dict) or spec.get("scheme") != SCHEME:
        return None
    kind = spec.get("kind")
    if kind == "template":
        prefix = spec.get("prefix")
        suffix = spec.get("suffix")
        if not isinstance(prefix, str) or not isinstance(suffix, str):
            return None
        if len(prefix) > 200 or len(suffix) > 200:
            return None
        return template_transform(prefix, suffix)
    if kind == "op":
        op = spec.get("op")
        if op not in VALID_OPS:
            return None
        return op_transform(op)
    if kind == "chain":
        steps = spec.get("steps")
        if not isinstance(steps, list) or not steps or len(steps) > MAX_CHAIN_STEPS:
            return None
        compiled = []
        for step in steps:
            fn = compile_spec(step, _depth + 1)
            if fn is None:
                return None
            compiled.append(fn)

        def chained(x: Any) -> Any:
            value = x
            for fn in compiled:
                value = fn(value)
            return value

        chained.__transfer_spec__ = spec  # type: ignore[attr-defined]
        return chained
    return None
