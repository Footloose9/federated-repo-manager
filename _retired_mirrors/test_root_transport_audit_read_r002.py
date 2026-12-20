from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import root_transport_audit_read_r002 as r002

ROOT = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\R041_ROOT_PORTAL_NATIVE_IMPLEMENTATION_R002_ISOLATED\fixtures-run8\test_cross_process_cas_exactly0\control")
FIXTURE_PARENT = ROOT
DB = ROOT / "developer-grants.sqlite"
HEAD = ROOT / "state-head.json"
REPARSE_DB = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\R041_ROOT_PORTAL_NATIVE_IMPLEMENTATION_R002_ISOLATED\fixtures-run8\test_cross_process_cas_exactlycurrent\control\developer-grants.sqlite")
CALLER = {"connection": "connection-A", "session": "local-session-A", "subject": "human-fixture", "worker": "replaceable-worker-A"}


def source_events() -> list[dict]:
    connection = sqlite3.connect(f"file:{DB.resolve().as_posix()}?mode=ro", uri=True)
    try:
        return [json.loads(row[0]) for row in connection.execute("SELECT body FROM receipts ORDER BY seq")]
    finally:
        connection.close()


def write_receipts(path: Path, events: list[dict], *, link_terminals: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = "0" * 64
    intent_digests: dict[str, str] = {}
    rows = []
    for seq, original in enumerate(events, 1):
        event = json.loads(json.dumps(original))
        if link_terminals and event.get("event") in {"COMPLETED", "DENIED", "EFFECT_UNCERTAIN", "RECOVERED"} and event.get("operation") in intent_digests:
            event["intent"] = intent_digests[event["operation"]]
        event["previous"] = previous
        raw = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest = r002.sha256_bytes(raw.encode("utf-8"))
        rows.append((seq, raw, digest))
        if event.get("event") == "INTENT":
            intent_digests[event["operation"]] = digest
        previous = digest.lower()
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE receipts (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, digest TEXT NOT NULL)")
        connection.executemany("INSERT INTO receipts(seq,body,digest) VALUES (?,?,?)", rows)
        connection.commit()
    finally:
        connection.close()


class Row29R002Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="row29-r002-", dir=str(FIXTURE_PARENT))
        self.root = Path(self.temp.name)
        self.account = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
        self.secure_acl(self.root, directory=True)
        self.original = dict(r002.SOURCE_REGISTRY)
        self.addCleanup(self.cleanup)

    def secure_acl(self, path: Path, *, directory: bool = False):
        rights = "(OI)(CI)(F)" if directory else "(F)"
        command = [
            "icacls", str(path), "/inheritance:r",
            "/grant:r", f"{self.account}:{rights}",
            "/grant:r", f"NT AUTHORITY\\SYSTEM:{rights}",
            "/grant:r", f"BUILTIN\\Administrators:{rights}",
            "/remove:g", "OWNER RIGHTS",
        ]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)

    def cleanup(self):
        r002.SOURCE_REGISTRY.clear()
        r002.SOURCE_REGISTRY.update(self.original)
        self.temp.cleanup()

    def register(self, name: str, events: list[dict] | None = None, *, db: Path | None = None, head: Path | None = None, link_terminals: bool = True):
        db_path = db or (self.root / f"{name}.sqlite")
        if events is not None:
            write_receipts(db_path, events, link_terminals=link_terminals)
        else:
            shutil.copy2(DB, db_path)
        head_path = head or (self.root / f"{name}.head")
        shutil.copy2(HEAD, head_path)
        self.secure_acl(db_path)
        self.secure_acl(head_path)
        r002.SOURCE_REGISTRY[name] = {
            "db_path": db_path,
            "head_path": head_path,
            "expected_db_sha256": r002.sha256_file(db_path),
            "expected_head_sha256": r002.sha256_file(head_path),
        }
        return db_path

    def test_legacy_r041_denied_without_intent_reference_fails_closed(self):
        result = r002.read_recent_tool_calls(source_id="R041_FIXTURE_RUN8", caller_identity=CALLER, expected_source_generation=1)
        self.assertEqual(result["reason"], "TERMINAL_INTENT_REFERENCE_MISSING")

    def test_corrected_fixture_accepts_exact_binding_and_is_private(self):
        db = self.register("CORRECTED", source_events())
        first = r002.read_recent_tool_calls(source_id="CORRECTED", caller_identity=CALLER, expected_source_generation=1)
        second = r002.read_recent_tool_calls(source_id="CORRECTED", caller_identity=CALLER, expected_source_generation=1)
        self.assertEqual(first["status"], "OK")
        self.assertEqual(first["records"], second["records"])
        self.assertEqual(len(first["records"]), 4)
        self.assertTrue(first["source"]["immutable_read_snapshot"])
        self.assertTrue(all(isinstance(item["action"], str) for item in first["records"]))

    def test_wrong_intent_reference_or_orphan_resolution_refuses(self):
        events = source_events()
        events[-1]["intent"] = "F" * 64
        self.register("WRONG", events, link_terminals=False)
        self.assertEqual(r002.read_recent_tool_calls(source_id="WRONG", caller_identity=CALLER, expected_source_generation=1)["reason"], "RESOLUTION_INTENT_MISMATCH")
        orphan = source_events()
        orphan[-1]["operation"] = "orphan-operation"
        self.register("ORPHAN", orphan, link_terminals=False)
        self.assertEqual(r002.read_recent_tool_calls(source_id="ORPHAN", caller_identity=CALLER, expected_source_generation=1)["reason"], "ORPHAN_RESOLUTION")

    def test_nested_or_unknown_action_refuses(self):
        events = source_events()
        events[1]["action"] = {"private": "SYNTHETIC_PRIVATE_FIELD"}
        self.register("ACTION", events)
        self.assertEqual(r002.read_recent_tool_calls(source_id="ACTION", caller_identity=CALLER, expected_source_generation=1)["reason"], "ACTION_NOT_ALLOWLISTED")

    def test_reparse_alias_and_source_substitution_refuse(self):
        r002.SOURCE_REGISTRY["REPARSE"] = {
            "db_path": REPARSE_DB,
            "head_path": REPARSE_DB.parent / "state-head.json",
            "expected_db_sha256": r002.R041_DB_SHA256,
            "expected_head_sha256": r002.R041_HEAD_SHA256,
        }
        self.assertEqual(r002.read_recent_tool_calls(source_id="REPARSE", caller_identity=CALLER, expected_source_generation=1)["reason"], "AUDIT_SOURCE_REPARSE_REFUSED")
        substituted = self.register("SUBSTITUTED")
        with substituted.open("ab") as handle:
            handle.write(b"source-substitution")
        r002.SOURCE_REGISTRY["SUBSTITUTED"]["expected_db_sha256"] = r002.R041_DB_SHA256
        self.assertEqual(r002.read_recent_tool_calls(source_id="SUBSTITUTED", caller_identity=CALLER, expected_source_generation=1)["reason"], "AUDIT_SOURCE_IDENTITY_MISMATCH")

    def test_scope_generation_stale_and_resource_limits_refuse(self):
        self.assertEqual(r002.read_recent_tool_calls(source_id="R041_FIXTURE_RUN8", caller_identity=None, expected_source_generation=1)["reason"], "CALLER_SCOPE_REQUIRED")
        self.assertEqual(r002.read_recent_tool_calls(source_id="R041_FIXTURE_RUN8", caller_identity=CALLER, expected_source_generation=2)["reason"], "SOURCE_GENERATION_MISMATCH")
        self.assertEqual(r002.read_recent_tool_calls(source_id="R041_FIXTURE_RUN8", caller_identity=CALLER, expected_source_generation=1, limit=0)["reason"], "LIMIT_OUT_OF_RANGE")
        stale = self.register("STALE")
        os.utime(stale, (0, 1))
        self.assertEqual(r002.read_recent_tool_calls(source_id="STALE", caller_identity=CALLER, expected_source_generation=1, max_source_age_seconds=1)["reason"], "AUDIT_SOURCE_STALE")

    def test_handle_bound_snapshot_does_not_reopen_source_path(self):
        db = self.register("CORRECTED", source_events())
        original_connect = r002.sqlite3.connect
        calls = []

        def checked_connect(target, *args, **kwargs):
            calls.append(str(target))
            return original_connect(target, *args, **kwargs)

        r002.sqlite3.connect = checked_connect
        try:
            result = r002.read_recent_tool_calls(source_id="CORRECTED", caller_identity=CALLER, expected_source_generation=1)
        finally:
            r002.sqlite3.connect = original_connect
        self.assertEqual(result["status"], "OK")
        self.assertEqual(calls, [":memory:"])
        self.assertEqual(r002.sha256_file(db), r002.SOURCE_REGISTRY["CORRECTED"]["expected_db_sha256"])

    def test_cold_process_fails_closed_on_unbound_legacy_terminal(self):
        code = (
            "import json,sys; "
            f"sys.path.insert(0,{str(Path(__file__).resolve().parent)!r}); "
            "import root_transport_audit_read_r002 as m; "
            f"print(json.dumps(m.read_recent_tool_calls(source_id='R041_FIXTURE_RUN8', caller_identity={CALLER!r}, expected_source_generation=1), sort_keys=True))"
        )
        completed = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["reason"], "TERMINAL_INTENT_REFERENCE_MISSING")

    def test_source_pin_and_no_authority_effect(self):
        self.assertEqual(r002.source_identity()["r041_source_sha256"], r002.R041_SOURCE_SHA256)
        result = r002.read_recent_tool_calls(source_id="R041_FIXTURE_RUN8", caller_identity=CALLER, expected_source_generation=1)
        self.assertEqual(result["authority_effect"], "NONE")
        self.assertEqual(result["control_plane_effect"], "READ_ONLY")


if __name__ == "__main__":
    unittest.main(verbosity=2)
