"""R051 opt-in modern-discovery projection over the current R048 source.

This is a source-bound adapter, not a new transport or authority layer.  It
reuses the current committed R048/R033 candidate and changes only the modern
``server/discover`` envelope.  Legacy initialize, legacy discovery,
``tools/list`` and the 35-tool surface remain owned by the pinned candidate.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
BASE = HERE / "root_baton_r033_combined_candidate_r048.py"
BASE_SHA = "FD9AA7E6C99868091E364E26FF1DBE55FE5257B1447C41369FCA1967018EAF4C"
SELECTED_R043 = Path(
    r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases"
    r"\root-mcp-v035-r043-discovery-compat\server\root_mcp_stdio.py"
)
SELECTED_R043_SHA = "C27635E36C97473E315F42F971F46C8B1C192C470FBCC4610D563CAD082B7387"
SUPPORTED_MODERN = "2026-07-28"
EXPECTED_BASE35 = "F2ADB26C4CD978B4F41202587F100D7683683B2F7DCA00DE0705922D808FCD29"
MODERN_KEYS = frozenset(("resultType", "supportedVersions", "capabilities", "_meta"))
NO_EFFECT = "NONE"


def _need(ok: bool, reason: str) -> None:
    if not ok:
        raise RuntimeError(reason)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _pin(path: Path, digest: str, name: str) -> None:
    _need(path.is_file() and not path.is_symlink() and _sha(path) == digest,
          "R051_PINNED_SOURCE_DRIFT:" + name)


def _requested_protocol(request: dict[str, Any]) -> str | None:
    if request.get("method") != "server/discover":
        return None
    params = request.get("params")
    if not isinstance(params, dict):
        return None
    meta = params.get("_meta")
    if not isinstance(meta, dict):
        return None
    value = meta.get("io.modelcontextprotocol/protocolVersion")
    return value if isinstance(value, str) else None


def _strict_modern_projection(reply: Any) -> Any:
    _need(isinstance(reply, dict) and isinstance(reply.get("result"), dict),
          "R051_MODERN_DISCOVERY_RESULT_UNAVAILABLE")
    result = reply["result"]
    _need(MODERN_KEYS.issubset(result),
          "R051_MODERN_DISCOVERY_REQUIRED_KEYS_ABSENT")
    _need(result["resultType"] == "complete"
          and SUPPORTED_MODERN in result["supportedVersions"]
          and isinstance(result["capabilities"], dict),
          "R051_MODERN_DISCOVERY_NEGOTIATION_CHANGED")
    meta = result["_meta"]
    _need(isinstance(meta, dict)
          and isinstance(meta.get("io.modelcontextprotocol/serverInfo"), dict)
          and meta["io.modelcontextprotocol/serverInfo"].get("name")
          == "original-root-brain",
          "R051_MODERN_DISCOVERY_IDENTITY_UNQUALIFIED")
    return dict(reply, result={key: result[key] for key in MODERN_KEYS})


def main() -> int:
    _need(os.environ.get("ROOT_R051_MODERN_DISCOVERY_CANDIDATE") == "1",
          "R051_EXPLICIT_CANDIDATE_OPT_IN_REQUIRED")
    _pin(BASE, BASE_SHA, "R048_JOINED_35_TOOL_CANDIDATE")
    _pin(SELECTED_R043, SELECTED_R043_SHA, "SELECTED_R043_DISCOVERY_CONTRACT")
    spec = importlib.util.spec_from_file_location("r051_exact_existing_R048_35tool", BASE)
    _need(spec is not None and spec.loader is not None,
          "R051_EXISTING_R048_SOURCE_NOT_LOADABLE")
    candidate = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = candidate
    spec.loader.exec_module(candidate)
    _need(candidate.EXPECTED_35_FP == EXPECTED_BASE35
          and candidate.NO_EFFECT == NO_EFFECT,
          "R051_SOURCE_CANDIDATE_SCOPE_CHANGED")
    original_adapter = candidate._ExistingCandidateAdapter

    class ModernDiscoveryProjection(original_adapter):
        def handle(self, request, context, selected):
            reply = super().handle(request, context, selected)
            if _requested_protocol(request) == SUPPORTED_MODERN:
                return _strict_modern_projection(reply)
            return reply

    candidate._ExistingCandidateAdapter = ModernDiscoveryProjection
    return candidate.main()


if __name__ == "__main__":
    raise SystemExit(main())
