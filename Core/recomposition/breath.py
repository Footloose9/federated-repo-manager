"""R328 breath — the original breath pieces formalized: Pneuma (observe) + Anima (preserve).

Pneuma is the breath's inhale: one `Observation` of the estate's material state is compared with
the previous breath's observation through `Faculties.pneuma_continuity.observe`, yielding a
`Continuation` (BASELINE/CHANGED/UNCHANGED + evaluation_needed). Unchanged material needs no new
evaluation — the breath rests instead of re-doing work.

Anima is the breath's preservation: each breath publishes one CONTINUED `Event` on the shared
`EventBus`, then persists a checkpoint through `Anima.persist_snapshot` into a `ContentStore`
(`engine_state/anima_breath_store`), and writes the latest checkpoint key + previous observation
to `engine_state/breathe_state.json`. A later session restores the chain with
`Anima.restore_checkpoint` before breathing again.

No new authority, no new store concept: Pneuma's Observation contract and Anima's session
checkpoint do the work; this module only binds them to the estate breath.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

from Core.content_store import ContentKey, ContentStore
from Core.events import Event, EventBus, EventKind
from Core.semantics import Observation
from Faculties import pneuma_continuity
from Faculties.anima import Anima

REPO = Path(__file__).resolve().parents[2]
SUBJECT = "fu.estate.breath"
SOURCE = "Core.recomposition.breath"
SESSION_ID = "fu.breath.session"


def _line_count(path: Path) -> Optional[int]:
    try:
        with path.open("rb") as fh:
            n = sum(1 for _ in fh)
        return max(n - 1, 0)  # header row
    except OSError:
        return None


def _json_field(path: Path, key: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError):
        return None


def material_snapshot(state_dir: Path, lib_dir: Path) -> dict:
    """Deterministic material facts of the estate as of now (no clocks, no paths)."""
    lib = Path(lib_dir)
    return {
        "library_content_rows": _line_count(lib / "_content.csv"),
        "library_provenance_rows": _line_count(lib / "_provenance.csv"),
        "library_deleted_rows": _line_count(lib / "_deleted.csv"),
        "media_deleted_rows": _line_count(lib / "_media_dedup.csv"),
        "chunks_done": _line_count(lib / "_chunks.jsonl"),
        "assimilation_registered": _json_field(
            state_dir / "estate_assimilation_progress_batch3_estate_library.json", "registered_total"),
        "assimilation_cursor": _json_field(
            state_dir / "estate_assimilation_progress_batch3_estate_library.json", "cursor"),
    }


class BreathSession:
    """One continuous breath chain: Pneuma observation + Anima checkpoint."""

    def __init__(self, state_dir=None, lib_dir=None):
        self.state_dir = Path(state_dir) if state_dir else REPO / "engine_state"
        self.lib_dir = Path(lib_dir) if lib_dir else REPO / "EstateLibrary"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.state_dir / "breathe_state.json"
        self.store = ContentStore(self.state_dir / "anima_breath_store")
        self.bus = EventBus()
        self.anima = Anima(self.bus)
        self.state = self._load_state()
        self.restored_events = 0
        ck = self.state.get("checkpoint")
        if isinstance(ck, dict) and "sha256" in ck and "size" in ck:
            try:
                res = self.anima.restore_checkpoint(self.store, ContentKey(ck["sha256"], int(ck["size"])))
                self.restored_events = res.restored_events if res.success else 0
            except Exception:
                self.restored_events = 0
        prev = self.state.get("observation")
        self.previous = None
        if isinstance(prev, dict) and isinstance(prev.get("material"), dict):
            self.previous = Observation(SUBJECT, prev["material"], source=prev.get("source") or SOURCE)
        self.cycle = int(self.state.get("cycle") or 0)

    def _load_state(self) -> dict:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def observe(self):
        """Pneuma inhale: compare current estate material with the previous observation."""
        current = Observation(SUBJECT, material_snapshot(self.state_dir, self.lib_dir), source=SOURCE)
        cont = pneuma_continuity.observe(self.previous, current)
        return cont, current

    def _last_event_id(self) -> Optional[str]:
        hist = self.bus.history()
        return hist[-1].event_id if hist else None

    def commit(self, continuation, current: Observation, extra: Optional[dict] = None) -> dict:
        """Anima exhale: publish the CONTINUED event and persist a session checkpoint."""
        self.cycle += 1
        payload = {
            "cycle": self.cycle,
            "change": continuation.change.value,
            "evaluation_needed": continuation.evaluation_needed,
            "previous_fingerprint": continuation.previous_fingerprint,
            "current_fingerprint": continuation.current_fingerprint,
        }
        if extra:
            payload["work"] = extra
        event = Event(kind=EventKind.CONTINUED, subject=SUBJECT, payload=payload,
                      source_faculty="pneuma", causal_parent=self._last_event_id())
        self.bus.publish(event)
        key = self.anima.persist_snapshot(self.store, SESSION_ID,
                                          metadata={"cycle": self.cycle, "restored_events": self.restored_events})
        state = {
            "cycle": self.cycle,
            "observation": {"material": current.material, "source": current.source},
            "checkpoint": {"sha256": key.sha256, "size": key.size},
            "last_fingerprint": continuation.current_fingerprint,
            "last_change": continuation.change.value,
        }
        if extra and "pending_after" in extra:
            state["pending_after"] = extra["pending_after"]
        tmp = self.state_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.state_file)
        self.previous = current
        return {"cycle": self.cycle, "change": continuation.change.value,
                "evaluation_needed": continuation.evaluation_needed,
                "checkpoint": {"sha256": key.sha256, "size": key.size},
                "events": len(self.bus.history()),
                "restored_events": self.restored_events}


__all__ = ["BreathSession", "material_snapshot", "SUBJECT", "SOURCE"]
