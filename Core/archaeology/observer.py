"""Observer: turns ingest observations into occurrences and events.

Attached to the existing engine cycle (``AutonomousReconciliationEngine``) and
fed by ``Core.assimilation.assimilate``. Nothing here decides anything: it
records what was seen, where, and when it was seen. Time is observation time;
no file mtime is ever promoted to event time.
"""
from __future__ import annotations

import ntpath
import time
from typing import Iterable, Optional

from Core.archaeology.ledger import Ledger


def _norm(path: str) -> str:
    return str(path).replace("\\", "/")


def _volume(path: str) -> str:
    drive, _ = ntpath.splitdrive(str(path))
    return drive.upper() if drive else ""


def _under(path: str, root: str) -> bool:
    p = path.lower().rstrip("/")
    r = root.lower().rstrip("/")
    return p == r or p.startswith(r + "/")


class ArchaeologyObserver:
    """Buffered occurrence/event observer. One flush per ingest pass."""

    def __init__(self, ledger: Optional[Ledger] = None, roots: Optional[Iterable[str]] = None,
                 actor: str = "runtime"):
        self.ledger = ledger if ledger is not None else Ledger()
        self.roots: list[str] = []
        if roots:
            self.set_roots(roots)
        self.actor = actor
        self._buf: list[dict] = []

    def set_roots(self, roots: Iterable[str]) -> None:
        self.roots = sorted({_norm(r).rstrip("/") for r in roots if r}, key=len, reverse=True)

    def root_for(self, path: str) -> str:
        p = _norm(path)
        for root in self.roots:
            if _under(p, root):
                return root
        return ""

    def note(self, path: str, sha256: Optional[str], *, size: Optional[int] = None,
             mtime_ns: Optional[int] = None, outcome: str = "",
             root: Optional[str] = None) -> None:
        if not sha256:
            return
        p = _norm(path)
        self._buf.append({
            "path": p,
            "sha256": str(sha256),
            "size": int(size) if size is not None else None,
            "mtime_ns": int(mtime_ns) if mtime_ns is not None else None,
            "outcome": str(outcome or ""),
            "root": root if root is not None else self.root_for(p),
            "volume": _volume(p),
        })

    def flush(self, *, ts: Optional[float] = None) -> dict:
        """Persist the buffer. Returns counts: noted/new/modified/redundant."""
        if not self._buf:
            return {"noted": 0, "new": 0, "modified": 0, "duplicate": 0}
        now = float(ts if ts is not None else time.time())
        # Collapse repeated path sightings within one pass (last sighting wins).
        latest: dict[str, dict] = {}
        noted = len(self._buf)
        for item in self._buf:
            latest[item["path"]] = item
        self._buf = []
        new = modified = duplicate = 0
        for path, item in latest.items():
            prev = self.ledger.current_for_path(path)
            res = self.ledger.record_occurrence(
                item["sha256"], path, root=item["root"], volume=item["volume"],
                size=item["size"], mtime_ns=item["mtime_ns"], outcome=item["outcome"],
                ts=now, commit=False,
            )
            if res["new"]:
                new += 1
                self.ledger.add_event(
                    "occurrence.new", item["sha256"], ts=now, actor=self.actor,
                    detail={"path": path, "root": item["root"], "volume": item["volume"],
                            "size": item["size"], "outcome": item["outcome"]},
                    commit=False,
                )
                if prev is not None and prev["content_sha256"] != item["sha256"]:
                    modified += 1
                    self.ledger.add_event(
                        "occurrence.modified", path, ts=now, actor=self.actor,
                        detail={"previous_sha256": prev["content_sha256"],
                                "content_sha256": item["sha256"]},
                        commit=False,
                    )
            else:
                duplicate += 1
        self.ledger._conn.commit()  # one durable commit per ingest pass
        return {"noted": noted, "new": new, "modified": modified, "duplicate": duplicate}

    def observe_cycle(self, cycle: int, summary: dict, *, ts: Optional[float] = None) -> int:
        """Record one cycle boundary. Cycle time is observation time."""
        return self.ledger.add_event(
            "cycle.complete", f"cycle:{cycle}", ts=ts, actor=self.actor,
            detail=dict(summary, cycle=int(cycle)),
        )

    def close(self) -> None:
        self.flush()
        self.ledger.close()
