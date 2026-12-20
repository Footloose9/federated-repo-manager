import json
import sys
import tempfile
from pathlib import Path

output = Path(sys.argv[1])
journal = Path("R:/FabricaUltima/quarantine/durable_replay_candidate_20261216_R001/events.jsonl")
store_root = Path("R:/FabricaUltima/quarantine/durable_replay_candidate_20261216_R001/content")
journal.parent.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, "C:/Users/iamhu/FabricaUltima")
from Core.events import Event, EventBus, EventKind
from Core.content_store import ContentStore
from Core.semantics import Observation
from Faculties.librarian import Librarian

original_init = EventBus.__init__
original_publish = EventBus.publish

def durable_init(self):
    original_init(self)
    self._durable_journal_path = journal
    if journal.exists():
        for line in journal.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw = json.loads(line)
            self._history.append(Event(
                kind=EventKind(raw["kind"]),
                subject=raw["subject"],
                payload=raw["payload"],
                source_faculty=raw["source_faculty"],
                timestamp=raw["timestamp"],
                event_id=raw["event_id"],
                causal_parent=raw.get("causal_parent"),
            ))

def durable_publish(self, event):
    original_publish(self, event)
    record = {
        "kind": event.kind.value,
        "subject": event.subject,
        "payload": event.payload,
        "source_faculty": event.source_faculty,
        "timestamp": event.timestamp,
        "event_id": event.event_id,
        "causal_parent": event.causal_parent,
    }
    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, sort_keys=True, default=str) + "\n")

EventBus.__init__ = durable_init
EventBus.publish = durable_publish

result = {
    "artifact": "SPARTAN_DURABLE_REPLAY_CANDIDATE_PROBE_20261216_R001",
    "authority_effect": "NONE",
    "production_mutation": False,
    "quarantine_only": True,
}
try:
    store = ContentStore(store_root)
    bus = EventBus()
    librarian = Librarian(store, bus)
    observation = Observation(
        subject="durable_replay_probe",
        material={"claim": "cold replay candidate", "evidence_state": "OBSERVED"},
        source="durable_replay_probe",
        reporting={"scope": "quarantine"},
    )
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        payload = {
            "subject": observation.subject,
            "material": observation.material,
            "source": observation.source,
            "reporting": observation.reporting,
        }
        tmp.write(json.dumps(payload).encode("utf-8"))
        temp_path = Path(tmp.name)
    try:
        key = store.put(temp_path)
    finally:
        temp_path.unlink(missing_ok=True)
    librarian.index_observation(observation, key, causal_stream="durable_replay_probe")
    warm_events = len(bus.history(kind=EventKind.INDEXED))
    cold_bus = EventBus()
    cold_librarian = Librarian(ContentStore(store_root), cold_bus)
    cold_restore = cold_librarian.restore_observation(key)
    replay = cold_librarian.recover_index_from_history()
    cold_entries = cold_librarian.recover_by_subject(observation.subject)
    journal_records = [json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines() if x.strip()]
    indexed_records = [x for x in journal_records if x["kind"] == EventKind.INDEXED.value]
    result.update({
        "status": "DURABLE_REPLAY_CANDIDATE_PASS" if replay.get("added", 0) > 0 and cold_entries else "DURABLE_REPLAY_CANDIDATE_OPEN_GATE",
        "warm_indexed_events": warm_events,
        "cold_loaded_events": len(cold_bus.history(kind=EventKind.INDEXED)),
        "cold_content_restore": cold_restore is not None and cold_restore.subject == observation.subject,
        "cold_replay": replay,
        "cold_entries": len(cold_entries),
        "journal_path": str(journal),
        "journal_records": len(journal_records),
        "indexed_journal_records": len(indexed_records),
        "content_key": {"sha256": key.sha256, "bytes": key.size},
        "interpretation": "This is a quarantine candidate only; it demonstrates that the existing INDEXED contract can be durably replayed without changing the observation or content schema.",
    })
except Exception as exc:
    result.update({"status": "DURABLE_REPLAY_CANDIDATE_ERROR", "error_type": type(exc).__name__, "error": str(exc)})
output.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
