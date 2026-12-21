"""R238: declarative, inspectable transfer specifications.

A persisted morphism carries a small data-only spec in its metadata.  The spec is
never code: compile_spec() only accepts a validated affine string template.
Legacy morphisms without a spec cannot be rehydrated into executable transforms.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

SCHEME = "fu-transfer-spec-v1"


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


def compile_spec(spec: Any) -> Optional[Callable[[Any], Any]]:
    if not isinstance(spec, dict):
        return None
    if spec.get("scheme") != SCHEME or spec.get("kind") != "template":
        return None
    prefix = spec.get("prefix")
    suffix = spec.get("suffix")
    if not isinstance(prefix, str) or not isinstance(suffix, str):
        return None
    if len(prefix) > 200 or len(suffix) > 200:
        return None
    return template_transform(prefix, suffix)
