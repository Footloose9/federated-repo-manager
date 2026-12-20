import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import traceback
from importlib.machinery import SourceFileLoader
from pathlib import Path

label, candidate_path, store_root, output_path = sys.argv[1:5]
candidate = Path(candidate_path)
live_path = Path("C:/Users/iamhu/FabricaUltima/Core/autonomous_integration.py")
checks = {}
details = {}

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def run_check(name, fn):
    try:
        value, info = fn()
        checks[name] = bool(value)
        if info is not None:
            details[name] = info
    except Exception as exc:
        checks[name] = False
        details[name] = {"error_type": type(exc).__name__, "error": str(exc), "traceback": traceback.format_exc()}

candidate_hash = sha(candidate) if candidate.exists() else None
run_check("candidate_present", lambda: (candidate.exists(), {"path": str(candidate), "sha256": candidate_hash}))
run_check("candidate_syntax", lambda: (__import__("ast").parse(candidate.read_text(encoding="utf-8"), filename=str(candidate)) is not None, {"bytes": candidate.stat().st_size}))

try:
    sys.path.insert(0, "C:/Users/iamhu/FabricaUltima")
    loader = SourceFileLoader("Core.autonomous_integration", str(candidate))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["Core.autonomous_integration"] = module
    loader.exec_module(module)

    from system import create_system
    from Core.content_store import ContentStore
    from Core.events import EventBus, EventKind
    from Core.semantics import Observation
    from Faculties.librarian import Librarian

    with contextlib.redirect_stdout(io.StringIO()):
        system = create_system(content_store_root=store_root).bootstrap()
    run_check("system_bootstrap", lambda: (system is not None and system.bus is not None, {"bus_type": type(system.bus).__name__}))
    engine = module.AutonomousReconciliationEngine(
        ["C:/Users/iamhu/FabricaUltima/Core", "C:/Users/iamhu/FabricaUltima/Faculties"],
        system.bus,
        ledger_path=str(Path(store_root) / "engine-ledger.jsonl"),
        native=system,
    )
    before = len(system.bus._subscribers[EventKind.INDEXED])
    first = engine.bind_activity()
    second = engine.bind_activity()
    after = len(system.bus._subscribers[EventKind.INDEXED])
    checks["activity_binding"] = first is engine and engine.activity_enabled
    details["activity_binding"] = {"before": before, "after": after, "idempotent": second is engine, "activity_enabled": engine.activity_enabled}
    checks["activity_binding_idempotent"] = second is engine and after == before + 1
    checks["indexed_subscriber_present"] = after >= 1

    from pathlib import Path as P
    obs = Observation(
        subject="god_mode_adversarial_probe",
        material={"claim": "native path challenge", "evidence_state": "OBSERVED", "nonce": label},
        source="spartan_adversarial_challenge",
        reporting={"scope": "quarantine"},
    )
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        tmp.write(json.dumps({"subject": obs.subject, "material": obs.material, "source": obs.source, "reporting": obs.reporting}).encode())
        temp_path = tmp.name
    try:
        key = system.content_store.put(temp_path)
    finally:
        try:
            P(temp_path).unlink()
        except OSError:
            pass
    librarian = Librarian(system.content_store, system.bus)
    entry = librarian.index_observation(obs, key, causal_stream="adversarial_challenge")
    retrieved = librarian.recover_by_subject(obs.subject)
    failure_events = [e for e in system.bus.history() if e.subject == "autonomous_activity_failure"]
    checks["librarian_indexed_real_observation"] = entry is not None and len(retrieved) == 1
    checks["indexed_event_consumed_without_failure"] = len(failure_events) == 0
    details["indexed_event_consumed_without_failure"] = {"history_events": len(system.bus.history()), "failure_events": len(failure_events)}
    restored = librarian.restore_observation(key)
    checks["same_process_content_restore"] = restored is not None and restored.subject == obs.subject

    cold_store = ContentStore(store_root)
    cold_bus = EventBus()
    cold_librarian = Librarian(cold_store, cold_bus)
    cold_restored = cold_librarian.restore_observation(key)
    cold_replay = cold_librarian.recover_index_from_history()
    cold_entries = cold_librarian.recover_by_subject(obs.subject)
    checks["cold_content_restore"] = cold_restored is not None and cold_restored.subject == obs.subject
    checks["cold_librarian_replay_is_durable"] = cold_replay.get("added", 0) > 0 and len(cold_entries) > 0
    details["cold_librarian_replay_is_durable"] = {"replay": cold_replay, "entries": len(cold_entries), "expected_open_gap": True}

except Exception as exc:
    checks["native_path_execution"] = False
    details["native_path_execution"] = {"error_type": type(exc).__name__, "error": str(exc), "traceback": traceback.format_exc()}

live_hash = sha(live_path) if live_path.exists() else None
live_text = live_path.read_text(encoding="utf-8", errors="replace") if live_path.exists() else ""
checks["live_source_matches_candidate"] = candidate_hash is not None and live_hash == candidate_hash
checks["live_source_has_activity_binding"] = "def bind_activity" in live_text
details["live_source"] = {"sha256": live_hash, "matches_candidate": checks["live_source_matches_candidate"], "has_bind_activity": checks["live_source_has_activity_binding"]}

passed = [k for k,v in checks.items() if v]
failed = [k for k,v in checks.items() if not v]
result = {
    "status": "NATIVE_PATH_CHALLENGE_PASS" if not failed else "NATIVE_PATH_CHALLENGE_OPEN_GATES",
    "candidate": label,
    "candidate_path": str(candidate),
    "candidate_sha256": candidate_hash,
    "checks": checks,
    "details": details,
    "passed_count": len(passed),
    "failed_count": len(failed),
    "failed_checks": failed,
    "scope": "Detached candidate plus actual system facade, EventBus, Librarian, ContentStore, and native candidate engine; quarantine store only.",
    "authority_effect": "NONE",
    "production_mutation": False,
}
Path(output_path).write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
