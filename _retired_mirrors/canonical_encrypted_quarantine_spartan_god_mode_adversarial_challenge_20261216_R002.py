import ast
import contextlib
import hashlib
import importlib.util
from importlib.machinery import SourceFileLoader
import io
import json
import sys
import traceback
from pathlib import Path

label, candidate_path, store_root, output_path = sys.argv[1:5]
candidate = Path(candidate_path)
live_path = Path("C:/Users/iamhu/FabricaUltima/Core/autonomous_integration.py")
handoff_path = Path("R:/FabricaUltima/quarantine/spartan_god_mode_nematron_handoff_20261215_R001.json")
knowledge_root = Path("C:/Users/iamhu/FabricaUltima/Knowledge/Anima_Recovery_20261214_R001")
checks = {}
details = {}

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def record(name, fn):
    try:
        value, info = fn()
        checks[name] = bool(value)
        if info is not None:
            details[name] = info
    except Exception as exc:
        checks[name] = False
        details[name] = {"error_type": type(exc).__name__, "error": str(exc), "traceback": traceback.format_exc()}

def handoff_check():
    handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
    rows = []
    for item in handoff.get("input_artifacts", []):
        p = Path(item["path"])
        actual = sha(p) if p.exists() else None
        rows.append({"path": str(p), "expected": item["sha256"].lower(), "actual": actual, "match": actual == item["sha256"].lower()})
    return all(r["match"] for r in rows), {"results": rows}

record("handoff_artifact_hashes", handoff_check)
record("candidate_present", lambda: (candidate.exists(), {"path": str(candidate)}))
candidate_hash = None
if candidate.exists():
    candidate_hash = sha(candidate)
    record("candidate_syntax", lambda: (ast.parse(candidate.read_text(encoding="utf-8"), filename=str(candidate)) is not None, {"sha256": candidate_hash, "bytes": candidate.stat().st_size}))

try:
    sys.path.insert(0, "C:/Users/iamhu/FabricaUltima")
    loader = SourceFileLoader("Core.autonomous_integration", str(candidate))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["Core.autonomous_integration"] = module
    loader.exec_module(module)

    from god_mode import GodMode
    from Core.content_store import ContentStore
    from Core.events import EventBus, EventKind
    from Faculties.librarian import Librarian

    god = GodMode(
        estate_roots=["C:/Users/iamhu/FabricaUltima/Core", "C:/Users/iamhu/FabricaUltima/Faculties"],
        content_store_root=store_root,
        startup_scan=False,
    )
    with contextlib.redirect_stdout(io.StringIO()):
        god.bootstrap()
    checks["godmode_bootstrap"] = god.system is not None and god.daemon is not None
    details["godmode_bootstrap"] = {"activity_enabled": bool(god.engine.activity_enabled), "daemon_running": bool(god.daemon._running)}
    checks["shared_system_bus"] = god.bus is god.system.bus and god.engine.event_bus is god.system.bus
    first_engine = god.engine
    with contextlib.redirect_stdout(io.StringIO()):
        second_engine = god.engine.bind_activity()
    checks["idempotent_activity_binding"] = second_engine is first_engine and god.engine.activity_enabled
    details["idempotent_activity_binding"] = {"subscriber_count": len(god.bus._subscribers[EventKind.INDEXED])}
    checks["indexed_subscriber_present"] = len(god.bus._subscribers[EventKind.INDEXED]) >= 1

    knowledge_files = sorted(knowledge_root.glob("*.json"))
    sample = knowledge_files[0]
    data = json.loads(sample.read_text(encoding="utf-8"))
    subject = sample.stem
    for suffix in ("_20261214_R001", "_20261214_R002"):
        subject = subject.replace(suffix, "")
    with contextlib.redirect_stdout(io.StringIO()):
        key = god._index_knowledge(subject, data, "anima_recovery")
    entries = god.system.librarian.recover_by_subject(subject)
    indexed = god.bus.history(kind=EventKind.INDEXED)
    failures = [e for e in god.bus.history() if e.subject == "autonomous_activity_failure"]
    checks["real_knowledge_indexed"] = key is not None and len(entries) >= 1
    details["real_knowledge_indexed"] = {"subject": subject, "entries": len(entries), "key": str(key)}
    checks["indexed_event_emitted"] = len(indexed) >= 1
    checks["indexed_activity_consumed"] = len(failures) == 0
    details["indexed_activity_consumed"] = {"failure_events": len(failures)}
    restored = god.system.librarian.restore_observation(key) if key else None
    checks["same_process_content_restore"] = restored is not None and restored.subject == subject

    cold_store = ContentStore(store_root)
    cold_bus = EventBus()
    cold_librarian = Librarian(cold_store, cold_bus)
    cold_restored = cold_librarian.restore_observation(key) if key else None
    rebuilt = cold_librarian.recover_index_from_history()
    cold_entries = cold_librarian.recover_by_subject(subject)
    checks["cold_content_restore"] = cold_restored is not None and cold_restored.subject == subject
    checks["cold_librarian_replay"] = rebuilt.get("added", 0) > 0 and len(cold_entries) > 0
    details["cold_librarian_replay"] = {"rebuilt": rebuilt, "entries": len(cold_entries)}

    checks["godmode_registered_in_system"] = hasattr(god.system, "god_mode")
    import Faculties
    checks["godmode_factory_exported"] = hasattr(Faculties, "create_god_mode")

except Exception as exc:
    checks["candidate_execution"] = False
    details["candidate_execution"] = {"error_type": type(exc).__name__, "error": str(exc), "traceback": traceback.format_exc()}

live_hash = sha(live_path) if live_path.exists() else None
live_text = live_path.read_text(encoding="utf-8", errors="replace") if live_path.exists() else ""
checks["live_source_matches_candidate"] = candidate_hash is not None and live_hash == candidate_hash
details["live_source_matches_candidate"] = {"live_hash": live_hash, "candidate_hash": candidate_hash}
checks["live_source_has_activity_binding"] = "def bind_activity" in live_text
details["live_source_has_activity_binding"] = {"live_hash": live_hash}

passed = [k for k, v in checks.items() if v]
failed = [k for k, v in checks.items() if not v]
result = {
    "status": "CHALLENGE_COMPLETE_PASS" if not failed else "CHALLENGE_COMPLETE_OPEN_GATES",
    "candidate": label,
    "candidate_path": str(candidate),
    "candidate_sha256": candidate_hash,
    "checks": checks,
    "details": details,
    "passed_count": len(passed),
    "failed_count": len(failed),
    "failed_checks": failed,
    "scope": "Detached hash-pinned candidate, Core/Faculties roots, one real Knowledge JSON, quarantine content store; daemon constructed but not started.",
    "authority_effect": "NONE",
    "production_mutation": False,
    "negative_control_interpretation": "Failures are retained as evidence and do not authorize source overwrite or deletion.",
}
Path(output_path).write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
