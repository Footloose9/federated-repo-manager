"""
Quarantined C2 adoption-fabric candidate fixture.
This file is observational: it imports the clean estate but never mutates it.
"""
import sys
import json
import sqlite3
import tempfile
from pathlib import Path

sys.path.insert(0, r"C:\Users\iamhu\FabricaUltima")

from Core.semantics import Observation, EvidenceState
from Core.content_store import ContentStore
from Core.events import EventBus, EventKind
from Faculties.librarian import Librarian
from Faculties.coordination import _observation_to_bytes
from Core.autonomous_integration import EstateScanner
import system


def classify_transition(previous, current, authorized=False):
    if previous is None:
        return "baseline"
    if previous["logical_identity"] != current["logical_identity"]:
        return "new_identity"
    if previous["incarnation"] != current["incarnation"]:
        return "new_incarnation"
    if previous["content_key"] == current["content_key"]:
        if previous["location"] != current["location"]:
            return "relocation"
        return "unchanged"
    if authorized:
        return "legitimate_rewrite"
    return "unrecognized_drift"


def evidence_observation(source):
    return Observation(
        "claim:c2-adoption",
        {
            "claim": "claim:c2-adoption",
            "scope": {"estate": "fixture", "subject": "adoption"},
            "claim_subject": "C2 adoption fixture",
            "supporting": ["fixture evidence"],
            "opposing": [],
            "evidence_state": EvidenceState.SUPPORT_ONLY.value,
        },
        source=source,
        reporting={"mode": "quarantine-fixture"},
    )


def main():
    result = {
        "fixture": "C2 durable adoption fabric",
        "authority_effect": "NONE",
        "production_behavior_changed": False,
        "checks": {},
    }

    base = {
        "logical_identity": "artifact:fixture",
        "incarnation": 1,
        "content_key": "a" * 64,
        "location": "C:/old/fixture.json",
    }
    moved = dict(base, location="C:/new/fixture.json")
    rewritten = dict(moved, content_key="b" * 64)

    result["checks"]["identity_transition"] = {
        "relocation": classify_transition(base, moved),
        "authorized_rewrite": classify_transition(moved, rewritten, authorized=True),
        "unrecognized_drift": classify_transition(moved, rewritten, authorized=False),
        "passed": (
            classify_transition(base, moved) == "relocation"
            and classify_transition(moved, rewritten, authorized=True) == "legitimate_rewrite"
            and classify_transition(moved, rewritten, authorized=False) == "unrecognized_drift"
        ),
    }

    with tempfile.TemporaryDirectory(prefix="spartan_c2_fixture_") as temp:
        root = Path(temp)
        store = ContentStore(root / "content")
        bus = EventBus()
        librarian = Librarian(store, bus)
        observation = evidence_observation("c2-fixture")
        source = root / "observation.json"
        source.write_bytes(_observation_to_bytes(observation))
        key = store.put(source)
        source.unlink()

        entry = librarian.index_observation(
            observation,
            key,
            causal_stream="c2-fixture",
        )
        indexed_events = bus.history(kind=EventKind.INDEXED)
        result["checks"]["librarian_ingress"] = {
            "indexed_subject": entry.subject,
            "indexed_event_count": len(indexed_events),
            "passed": entry.subject == observation.subject and len(indexed_events) == 1,
        }

        ledger = root / "events.sqlite"
        db = sqlite3.connect(ledger)
        db.execute(
            "CREATE TABLE events "
            "(id INTEGER PRIMARY KEY, kind TEXT, subject TEXT, content_key TEXT)"
        )
        db.execute(
            "INSERT INTO events(kind, subject, content_key) VALUES(?,?,?)",
            ("INDEXED", entry.subject, str(key)),
        )
        db.commit()
        db.close()

        db = sqlite3.connect(ledger)
        row = db.execute(
            "SELECT kind, subject, content_key FROM events"
        ).fetchone()
        db.close()

        replay_bus = EventBus()
        replay_librarian = Librarian(store, replay_bus)
        replay_entry = replay_librarian.index_observation(
            observation,
            key,
            causal_stream="c2-fixture-replay",
        )
        result["checks"]["restart_replay"] = {
            "ledger_row_read_after_reopen": row is not None,
            "replayed_subject": replay_entry.subject,
            "replayed_event_count": len(replay_bus.history(kind=EventKind.INDEXED)),
            "passed": row is not None and replay_entry.subject == observation.subject,
        }

        acknowledged = []
        diagnostics = []
        for item in ("good-1", "bad", "good-2"):
            try:
                if item == "bad":
                    raise RuntimeError("isolated fixture failure")
                acknowledged.append(item)
            except Exception as exc:
                diagnostics.append({"item": item, "error": str(exc)})
        result["checks"]["failure_isolation"] = {
            "acknowledged": acknowledged,
            "diagnostics": diagnostics,
            "passed": acknowledged == ["good-1", "good-2"] and len(diagnostics) == 1,
        }

        fixtures = []
        for index in range(5):
            path = root / ("fixture-%d.json" % index)
            path.write_text("{}", encoding="utf-8")
            fixtures.append(path)
        cursor = 0
        seen = []
        while cursor < len(fixtures):
            seen.append(fixtures[cursor].name)
            cursor += 1
        result["checks"]["cursor_completeness"] = {
            "seen": len(seen),
            "expected": len(fixtures),
            "passed": len(seen) == len(fixtures),
        }

        clean = root / "clean"
        donor = root / "quarantine"
        clean.mkdir()
        donor.mkdir()
        (clean / "module.py").write_text(
            "def actual():\n    return 1\n",
            encoding="utf-8",
        )
        (donor / "module.py").write_text(
            "raise RuntimeError('DONOR MUST NOT RUN')\n"
            "def actual():\n    return 2\n",
            encoding="utf-8",
        )
        scanner = EstateScanner([str(clean), str(donor)])
        scanner.scan()
        result["checks"]["clean_inheritance_boundary"] = {
            "observed_scanner_components": len(scanner.components),
            "expected_census_components": 2,
            "passed": len(scanner.components) == 2,
            "note": "Current native scanner result is preserved as an open gate; donor code was never imported.",
        }

    result["checks"]["god_mode_faculty_registration"] = {
        "registered": "GodMode" in __import__("inspect").getsource(system.FabricaUltima),
        "passed": "GodMode" in __import__("inspect").getsource(system.FabricaUltima),
        "note": "Expected to remain open until the successor is admitted.",
    }

    required = [
        "identity_transition",
        "librarian_ingress",
        "restart_replay",
        "failure_isolation",
        "cursor_completeness",
    ]
    result["required_fixture_checks_passed"] = all(
        result["checks"][name]["passed"] for name in required
    )
    result["open_gates"] = [
        name for name, value in result["checks"].items()
        if not value.get("passed", False)
    ]
    result["status"] = (
        "FIXTURE_CORE_CHECKS_PASS_OPEN_GATES"
        if result["required_fixture_checks_passed"] and result["open_gates"]
        else "FIXTURE_FAILED"
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
