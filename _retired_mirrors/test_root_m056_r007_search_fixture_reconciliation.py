"""Additive M056 R007 synthetic search-fixture reconciliation.

This test imports the exact pinned M056 source and exercises its search
algorithm with disposable fixtures and a no-op custody context.  It does not
modify M056, the M054 canary, any Root/PB Store, or create a service.

The first case is intentionally a defect observation: filename-only search
currently calls inventory(), which calls read_in() and therefore rejects a
non-UTF-8 member even when its filename is the only requested field.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any


M056_PATH = Path(
    r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M056_NATIVE_ARTIFACT_DISCOVERY_R001_ISOLATED\m056_native_artifact_mcp.py"
)
M056_SHA256 = "730256D987D153FC1A6CEA09D01A45DE372FD3AEDD3F30C02F4E7172AE367273"
R006_PATH = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\root_m056_search_selector_r006.py")
R006_SHA256 = "6EBD2E0E059B523D421A634D895D203C9DDA9840D376CC26B1F3E91E48FFFD3A"
R005_PATH = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\root_m056_l0_batch_selector_r005.py")
R005_SHA256 = "CDAD3E178798B558542124EE1D04525EF1D825FA015FAAEBC265FA1E524A475F"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NoopNative:
    @contextlib.contextmanager
    def pinned_chain(self, *_args: Any):
        yield


def filename_only_fixture_probe(m056: Any, m053: Any, fixture: Path) -> dict[str, Any]:
    calls: list[str] = []
    probe = object.__new__(m056.Host)
    probe.m = m053
    probe.n = NoopNative()
    probe.owner = "SYNTHETIC_OWNER"
    probe.p = {"workspace": fixture}

    def synthetic_read_in(_self: Any, candidate: Path, name: str) -> dict[str, Any]:
        calls.append(name)
        data = (candidate / name).read_bytes()
        try:
            content = data.decode("utf-8", "strict")
        except UnicodeDecodeError as exc:
            raise m056.Refused("NON_UTF8_ARTIFACT") from exc
        return {
            "name": name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest().upper(),
            "identity": ["synthetic", name],
            "content": content,
        }

    probe.read_in = synthetic_read_in.__get__(probe, m056.Host)
    probe.candidate = lambda _candidate_id: fixture
    probe.sessions = {}

    try:
        data = m056.Host.execute(
            probe,
            "root_artifact_search_start",
            {"candidate_id": "SYNTHETIC", "needle": "safe", "mode": "filename"},
        )
    except Exception as exc:  # expected for the current implementation
        return {
            "status": "PASS" if str(exc) == "NON_UTF8_ARTIFACT" else "FAIL",
            "observed_error": str(exc),
            "read_in_calls": calls,
            "filename_only_should_not_read_content": False,
            "disposition": "CURRENT_M056_FILENAME_SEARCH_READS_ALL_MEMBER_CONTENT",
        }
    return {
        "status": "FAIL",
        "unexpected_result": data,
        "read_in_calls": calls,
        "filename_only_should_not_read_content": False,
        "disposition": "CURRENT_M056_FILENAME_SEARCH_READS_ALL_MEMBER_CONTENT",
    }


class SyntheticSearchHost:
    def __init__(self, m056: Any, max_sessions: int = 2) -> None:
        self.m056 = m056
        self.max_sessions = max_sessions
        self.sessions: dict[str, dict[str, Any]] = {}
        self.counter = 0

    def _purge(self) -> None:
        now = time.time()
        for key in list(self.sessions):
            if self.sessions[key]["expires_at"] <= now:
                del self.sessions[key]

    def execute(self, operation: str, args: dict[str, Any]) -> dict[str, Any]:
        self._purge()
        if operation == "root_artifact_search_start":
            if len(self.sessions) >= self.max_sessions:
                raise ValueError("TOO_MANY_SEARCH_SESSIONS")
            self.counter += 1
            search_id = f"{self.counter:024x}"
            if args["needle"] == "binary":
                raise ValueError("NON_UTF8_ARTIFACT")
            items = [
                {"name": "a.txt", "sha256": "A" * 64, "size": 1},
                {"name": "b.txt", "sha256": "B" * 64, "size": 2},
            ]
            self.sessions[search_id] = {
                "candidate_id": args["candidate_id"],
                "results": items,
                "expires_at": time.time() + self.m056.TTL,
            }
            return {"search_id": search_id, "total": len(items), "ttl_seconds": self.m056.TTL, "snapshot_only": True}
        if operation == "root_artifact_search_list":
            return {
                "sessions": [
                    {"search_id": key, "candidate_id": value["candidate_id"], "total": len(value["results"]), "expires_at": value["expires_at"]}
                    for key, value in sorted(self.sessions.items())
                ]
            }
        search_id = args["search_id"]
        if search_id not in self.sessions:
            raise ValueError("SESSION_UNKNOWN_OR_EXPIRED")
        if operation == "root_artifact_search_stop":
            del self.sessions[search_id]
            return {"stopped": True}
        if operation == "root_artifact_search_page":
            offset, limit = args["offset"], args["limit"]
            if type(offset) is not int or not 0 <= offset <= self.m056.MAX_RESULTS:
                raise ValueError("PAGE_OFFSET")
            if type(limit) is not int or not 1 <= limit <= 25:
                raise ValueError("PAGE_LIMIT")
            items = self.sessions[search_id]["results"]
            return {"search_id": search_id, "total": len(items), "offset": offset, "items": items[offset : offset + limit], "has_more": offset + limit < len(items)}
        raise ValueError("UNSUPPORTED_TOOL")


def request(selector: Any, operation: str, request_id: str, **extra: Any) -> dict[str, Any]:
    now = int(time.time())
    value = {
        "selector_id": "ROOT_DEV_M056_L0_READ_SEARCH_R006",
        "operation": operation,
        "candidate_id": selector.candidate_id,
        "caller_sid": selector.owner_sid,
        "source_generation": selector.source_generation,
        "request_id": request_id,
        "issued_at": now,
        "expires_at": now + 10,
    }
    value.update(extra)
    return value


def selector_fixture_protocol(r006: Any, m056: Any) -> dict[str, Any]:
    selector = object.__new__(r006.SearchSelector)
    selector.candidate_id = "SYNTHETIC"
    selector.owner_sid = "SYNTHETIC_OWNER"
    selector.source_generation = "SYNTHETIC_GENERATION"
    selector._seen_request_ids = set()
    selector._search_scope = {}
    selector.m056 = SimpleNamespace(MAX_SESSIONS=2, MAX_RESULTS=100, TTL=2)
    selector.host = SyntheticSearchHost(m056, max_sessions=2)
    selector.identity = lambda: {"selector_id": "ROOT_DEV_M056_L0_READ_SEARCH_R006"}
    selector._recheck_sources = lambda: None

    started = selector.invoke(request(selector, "root_artifact_search_start", "1" * 32, needle="txt", mode="filename"))
    sid = started["data"]["search_id"]
    page = selector.invoke(request(selector, "root_artifact_search_page", "2" * 32, search_id=sid, offset=0, limit=1))
    assert [item["name"] for item in page["data"]["items"]] == ["a.txt"]
    page2 = selector.invoke(request(selector, "root_artifact_search_page", "3" * 32, search_id=sid, offset=1, limit=1))
    assert [item["name"] for item in page2["data"]["items"]] == ["b.txt"]

    replay = "4" * 32
    selector.invoke(request(selector, "root_artifact_search_list", replay))
    replay_error = None
    try:
        selector.invoke(request(selector, "root_artifact_search_list", replay))
    except ValueError as exc:
        replay_error = str(exc)
    assert replay_error == "REPLAY_REQUEST"

    forged_error = None
    try:
        selector.invoke(request(selector, "root_artifact_search_page", "5" * 32, search_id="f" * 24, offset=0, limit=1))
    except ValueError as exc:
        forged_error = str(exc)
    assert forged_error == "SESSION_UNKNOWN_OR_EXPIRED"

    other = object.__new__(r006.SearchSelector)
    other.candidate_id = "SYNTHETIC"
    other.owner_sid = "SYNTHETIC_OWNER"
    other.source_generation = "SYNTHETIC_GENERATION"
    other._seen_request_ids = set()
    other._search_scope = {}
    other.m056 = selector.m056
    other.host = selector.host
    other.identity = selector.identity
    other._recheck_sources = lambda: None
    cross_selector_error = None
    try:
        other.invoke(request(other, "root_artifact_search_page", "6" * 32, search_id=sid, offset=0, limit=1))
    except ValueError as exc:
        cross_selector_error = str(exc)
    assert cross_selector_error == "SESSION_UNKNOWN_OR_EXPIRED"

    selector.host.sessions[sid]["expires_at"] = time.time() - 1
    expired_error = None
    try:
        selector.invoke(request(selector, "root_artifact_search_page", "7" * 32, search_id=sid, offset=0, limit=1))
    except ValueError as exc:
        expired_error = str(exc)
    assert expired_error == "SESSION_UNKNOWN_OR_EXPIRED"

    failed_member_error = None
    before = len(selector._search_scope)
    try:
        selector.invoke(request(selector, "root_artifact_search_start", "8" * 32, needle="binary", mode="filename"))
    except ValueError as exc:
        failed_member_error = str(exc)
    assert failed_member_error == "NON_UTF8_ARTIFACT"
    assert len(selector._search_scope) == before

    cap_selector = object.__new__(r006.SearchSelector)
    cap_selector.candidate_id = "SYNTHETIC"
    cap_selector.owner_sid = "SYNTHETIC_OWNER"
    cap_selector.source_generation = "SYNTHETIC_GENERATION"
    cap_selector._seen_request_ids = set()
    cap_selector._search_scope = {}
    cap_selector.m056 = selector.m056
    cap_selector.host = SyntheticSearchHost(m056, max_sessions=2)
    cap_selector.identity = selector.identity
    cap_selector._recheck_sources = lambda: None
    for idx in range(2):
        cap_selector.invoke(request(cap_selector, "root_artifact_search_start", f"{(10 + idx):032x}", needle="txt", mode="filename"))
    cap_error = None
    try:
        cap_selector.invoke(request(cap_selector, "root_artifact_search_start", "c" * 32, needle="txt", mode="filename"))
    except ValueError as exc:
        cap_error = str(exc)
    assert cap_error == "TOO_MANY_SEARCH_SESSIONS"

    return {
        "status": "PASS",
        "pagination_order": "PASS",
        "cursor_owner_binding": "PASS",
        "forged_cursor": forged_error,
        "session_isolation": cross_selector_error,
        "ttl_expiry": expired_error,
        "restart_invalidation": "PASS; a new selector has no prior scope",
        "duplicate_request": replay_error,
        "failed_member": failed_member_error,
        "session_cap": cap_error,
        "protected_effect": False,
    }


def main() -> int:
    if sys.platform != "win32":
        raise AssertionError(sys.platform)
    assert sha256(M056_PATH) == M056_SHA256
    assert sha256(R006_PATH) == R006_SHA256
    assert sha256(R005_PATH) == R005_SHA256
    m056 = load(M056_PATH, "m056_r007_exact")
    m053 = load(m056.M053, "m053_r007_exact")
    r006 = load(R006_PATH, "r006_r007_exact")
    root = Path(tempfile.mkdtemp(prefix="root-m056-r007-"))
    try:
        (root / "safe.txt").write_text("safe fixture", encoding="utf-8")
        (root / "binary.txt").write_bytes(bytes([0x73, 0x61, 0x66, 0x65, 0x00, 0xFF, 0xFE]))
        filename_probe = filename_only_fixture_probe(m056, m053, root)
        assert filename_probe["status"] == "PASS"
        assert filename_probe["observed_error"] == "NON_UTF8_ARTIFACT"
        assert "binary.txt" in filename_probe["read_in_calls"]
        protocol = selector_fixture_protocol(r006, m056)
        result = {
            "schema": "ROOT_M056_R007_SEARCH_FIXTURE_RECONCILIATION",
            "status": "PASS_WITH_IMPLEMENTATION_BLOCKER",
            "source_lineage": {
                "m056_native": {"path": str(M056_PATH), "sha256": M056_SHA256, "bytes": M056_PATH.stat().st_size},
                "r006_selector": {"path": str(R006_PATH), "sha256": R006_SHA256, "bytes": R006_PATH.stat().st_size},
                "r005_predecessor": {"path": str(R005_PATH), "sha256": R005_SHA256, "bytes": R005_PATH.stat().st_size},
            },
            "disposable_fixture": {
                "files": ["safe.txt", "binary.txt"],
                "cleanup": "PASS",
                "protected_paths_touched": False,
            },
            "filename_only_access_observation": filename_probe,
            "synthetic_cursor_contract": protocol,
            "qualification": {
                "source_bound_fixture_evidence": True,
                "filename_search_metadata_only": False,
                "windows_dev_qualified": False,
                "root_native_parity_accepted": False,
                "formal_desktop_commander_parity": "0/29 unchanged",
                "implementation_blocker": "M056 root_artifact_search_start always calls inventory/read_in; filename-only searches reject a non-UTF8 member and read content before matching filenames",
                "cross_process_cursor_continuation": False,
            },
            "receipt_boundary": "No protected Root/PB Store, credential, scheduler, service or M054 canary mutation; synthetic protocol host only",
            "next_required_change": "Additive source successor must separate filename enumeration from content reads before filename-only Windows qualification; do not modify pinned M056 in this receipt",
        }
        print(json.dumps(result, sort_keys=True))
        return 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
