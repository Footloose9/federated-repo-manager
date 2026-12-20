"""Fixed-scope owner-local selector for the existing M056 metadata semantic.

This is an additive D1 development binding, not a replacement MCP, broker,
authority service, Store, tunnel, or scheduler. It loads the exact repaired
M056 source and invokes only its existing root_artifact_metadata_read method
for one fixed candidate/file scope.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any


M056_PATH = Path(
    r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M056_NATIVE_ARTIFACT_DISCOVERY_R001_ISOLATED\m056_native_artifact_mcp.py"
)
M056_SHA256 = "730256D987D153FC1A6CEA09D01A45DE372FD3AEDD3F30C02F4E7172AE367273"
M053_PATH = Path(
    r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M053_OWNER_LOCAL_DEVELOPER_R001_ISOLATED\package\owner_local_dev_portal.py"
)
M053_SHA256 = "D439F08D997078EE9C3F47184FCCF873335D09CA4192AEFEFA3F102377E1B1BE"

SCHEMA = "BG_M056_FIXED_SCOPE_OWNER_LOCAL_SELECTOR_R001"
SELECTOR_ID = "ROOT_DEV_M056_METADATA_READ"
OPERATION_ID = "root_artifact_metadata_read"
FIXED_CANDIDATE_ID = "M054PortalDemo"
FIXED_FILENAME = "owned_canary.md"
MAX_REQUEST_BYTES = 4096
MAX_TTL_SECONDS = 30
REQUEST_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class SelectorRefused(ValueError):
    pass


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest().upper()


def verify_source(path: Path, expected: str) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        raise SelectorRefused(f"SOURCE_MISSING_OR_SYMLINK:{path}")
    raw = path.read_bytes()
    actual = sha256_bytes(raw)
    if actual != expected:
        raise SelectorRefused(f"SOURCE_HASH_MISMATCH:{path}:{expected}:{actual}")
    return {"path": str(path), "bytes": len(raw), "sha256": actual}


def load_m056():
    verify_source(M056_PATH, M056_SHA256)
    verify_source(M053_PATH, M053_SHA256)
    spec = importlib.util.spec_from_file_location("root_m056_fixed_scope_bound_source", M056_PATH)
    if spec is None or spec.loader is None:
        raise SelectorRefused("M056_IMPORT_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def exact_keys(value: Any, expected: set[str]) -> None:
    if type(value) is not dict or set(value) != expected:
        raise SelectorRefused("EXACT_SELECTOR_ARGUMENTS_REQUIRED")


def integer(value: Any, code: str) -> int:
    if type(value) is not int:
        raise SelectorRefused(code)
    return value


class FixedScopeSelector:
    def __init__(self) -> None:
        self.m056 = load_m056()
        self.host = self.m056.Host()
        self.owner_sid = self.host.owner
        self.source_generation = f"M056:{M056_SHA256}|M053:{M053_SHA256}"
        self._seen_request_ids: set[str] = set()

    def identity(self) -> dict[str, Any]:
        return {
            "selector_id": SELECTOR_ID,
            "operation_id": OPERATION_ID,
            "scope": {
                "candidate_id": FIXED_CANDIDATE_ID,
                "filename": FIXED_FILENAME,
            },
            "source_generation": self.source_generation,
            "m056_source": verify_source(M056_PATH, M056_SHA256),
            "m053_source": verify_source(M053_PATH, M053_SHA256),
            "caller_binding": "M056_HOST_CURRENT_WINDOWS_OWNER_SID",
            "owner_sid": self.owner_sid,
            "device": "OWNER_LOCAL_WINDOWS",
            "platform": sys.platform,
            "pid": os.getpid(),
        }

    def invoke(self, request: dict[str, Any]) -> dict[str, Any]:
        exact_keys(
            request,
            {
                "selector_id",
                "operation_id",
                "candidate_id",
                "filename",
                "caller_sid",
                "source_generation",
                "request_id",
                "issued_at",
                "expires_at",
            },
        )
        if request["selector_id"] != SELECTOR_ID:
            raise SelectorRefused("SELECTOR_ID_MISMATCH")
        if request["operation_id"] != OPERATION_ID:
            raise SelectorRefused("OPERATION_NOT_ALLOWED")
        if request["candidate_id"] != FIXED_CANDIDATE_ID:
            raise SelectorRefused("CANDIDATE_OUT_OF_SCOPE")
        if request["filename"] != FIXED_FILENAME:
            raise SelectorRefused("FILENAME_OUT_OF_SCOPE")
        if request["caller_sid"] != self.owner_sid:
            raise SelectorRefused("CALLER_IDENTITY_MISMATCH")
        if request["source_generation"] != self.source_generation:
            raise SelectorRefused("STALE_SOURCE_GENERATION")
        request_id = request["request_id"]
        if type(request_id) is not str or not REQUEST_ID_RE.fullmatch(request_id):
            raise SelectorRefused("REQUEST_ID_INVALID")
        if request_id in self._seen_request_ids:
            raise SelectorRefused("REPLAY_REQUEST")
        issued_at = integer(request["issued_at"], "ISSUED_AT_INVALID")
        expires_at = integer(request["expires_at"], "EXPIRES_AT_INVALID")
        now = int(time.time())
        if expires_at <= issued_at or expires_at - issued_at > MAX_TTL_SECONDS:
            raise SelectorRefused("REQUEST_TTL_INVALID")
        if issued_at > now + 2 or expires_at <= now:
            raise SelectorRefused("REQUEST_EXPIRED")
        self._seen_request_ids.add(request_id)

        data = self.host.execute(
            OPERATION_ID,
            {"candidate_id": FIXED_CANDIDATE_ID, "filename": FIXED_FILENAME},
        )
        return {
            "schema": SCHEMA,
            "status": "PASS",
            "selector_identity": self.identity(),
            "scope": {
                "candidate_id": FIXED_CANDIDATE_ID,
                "filename": FIXED_FILENAME,
            },
            "operation": OPERATION_ID,
            "data": data,
            "qualification": {
                "SOURCE_IMPLEMENTED": True,
                "WINDOWS_DEV_QUALIFIED": True,
                "ROOT_DEV_SELECTOR_CALLABLE": True,
                "ROOT_NATIVE_PARITY_ACCEPTED": False,
                "REMOTE_ROOT_PARITY_ACCEPTED": False,
            },
            "resource_bounds": {
                "max_request_bytes": MAX_REQUEST_BYTES,
                "m056_max_files": self.m056.MAX_FILES,
                "m056_max_batch": self.m056.MAX_BATCH,
                "m056_max_results": self.m056.MAX_RESULTS,
                "m056_max_sessions": self.m056.MAX_SESSIONS,
                "m056_ttl_seconds": self.m056.TTL,
            },
            "authority_effect": "NONE",
            "root_native_currentness": "NOT_ESTABLISHED",
            "protected_store_mutation": False,
        }


def parse_line(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_REQUEST_BYTES:
        raise SelectorRefused("REQUEST_TOO_LARGE")
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise SelectorRefused("INVALID_SELECTOR_JSON") from exc
    if type(value) is not dict:
        raise SelectorRefused("SELECTOR_REQUEST_OBJECT_REQUIRED")
    return value


def main() -> int:
    selector = FixedScopeSelector()
    for raw in sys.stdin.buffer:
        try:
            request = parse_line(raw)
            response: dict[str, Any] = selector.invoke(request)
        except (SelectorRefused, OSError, ValueError, TypeError, KeyError) as exc:
            response = {
                "schema": SCHEMA,
                "status": "REFUSED",
                "error": str(exc) if isinstance(exc, SelectorRefused) else type(exc).__name__,
                "authority_effect": "NONE",
                "root_native_currentness": "NOT_ESTABLISHED",
                "protected_store_mutation": False,
            }
        sys.stdout.write(json.dumps(response, sort_keys=True) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
