"""Scheduler — work scheduling and temporal coordination.

Manages when work should be executed. Does not execute work — only
schedules and tracks timing. No authority to execute — only to
schedule, defer, and track temporal constraints.
"""
from dataclasses import dataclass
from typing import Any
from datetime import datetime, timedelta
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class ScheduledWork:
    """A unit of scheduled work."""
    work_id: str
    subject: str
    scheduled_for: datetime
    priority: int
    metadata: dict | None = None


@dataclass(frozen=True, slots=True)
class ScheduleResult:
    """Result of a scheduling operation."""
    success: bool
    work_id: str
    scheduled_for: datetime
    conflict: str | None = None


class Scheduler:
    """Work scheduling faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus
        self._schedule: dict[str, ScheduledWork] = {}  # work_id -> ScheduledWork
        self._by_time: dict[str, list[str]] = {}  # ISO timestamp -> list of work_ids

    def schedule(self, work_id: str, subject: str, when: datetime,
                 priority: int = 0, metadata: dict | None = None) -> ScheduleResult:
        """Schedule work for execution at a specific time."""
        if work_id in self._schedule:
            return ScheduleResult(
                success=False,
                work_id=work_id,
                scheduled_for=when,
                conflict=f"Work {work_id} already scheduled",
            )

        work = ScheduledWork(work_id, subject, when, priority, metadata)
        self._schedule[work_id] = work

        time_key = when.isoformat()
        self._by_time.setdefault(time_key, []).append(work_id)

        return ScheduleResult(
            success=True,
            work_id=work_id,
            scheduled_for=when,
        )

    def schedule_after(self, work_id: str, subject: str, after: datetime,
                       delay: timedelta, priority: int = 0,
                       metadata: dict | None = None) -> ScheduleResult:
        """Schedule work to run after a given time plus delay."""
        return self.schedule(work_id, subject, after + delay, priority, metadata)

    def cancel(self, work_id: str) -> bool:
        """Cancel scheduled work."""
        work = self._schedule.pop(work_id, None)
        if work:
            time_key = work.scheduled_for.isoformat()
            if time_key in self._by_time:
                self._by_time[time_key].remove(work_id)
                if not self._by_time[time_key]:
                    del self._by_time[time_key]
            return True
        return False

    def reschedule(self, work_id: str, new_time: datetime) -> ScheduleResult:
        """Reschedule existing work to a new time."""
        work = self._schedule.get(work_id)
        if not work:
            return ScheduleResult(
                success=False,
                work_id=work_id,
                scheduled_for=new_time,
                conflict=f"Work {work_id} not found",
            )

        # Remove from old time bucket
        old_key = work.scheduled_for.isoformat()
        if old_key in self._by_time:
            self._by_time[old_key].remove(work_id)
            if not self._by_time[old_key]:
                del self._by_time[old_key]

        # Create new work with updated time
        new_work = ScheduledWork(
            work_id, work.subject, new_time, work.priority, work.metadata
        )
        self._schedule[work_id] = new_work

        new_key = new_time.isoformat()
        self._by_time.setdefault(new_key, []).append(work_id)

        return ScheduleResult(
            success=True,
            work_id=work_id,
            scheduled_for=new_time,
        )

    def due_now(self, as_of: datetime | None = None) -> list[ScheduledWork]:
        """Get all work due at or before the given time."""
        now = as_of or datetime.now()
        due = []
        for work in self._schedule.values():
            if work.scheduled_for <= now:
                due.append(work)
        # Sort by priority (higher first), then by scheduled time
        due.sort(key=lambda w: (-w.priority, w.scheduled_for))
        return due

    def upcoming(self, limit: int | None = None) -> list[ScheduledWork]:
        """Return the complete recorded schedule unless explicitly scoped."""
        upcoming = sorted(self._schedule.values(), key=lambda w: w.scheduled_for)
        return upcoming if limit is None else upcoming[:limit]

    def get(self, work_id: str) -> ScheduledWork | None:
        """Get scheduled work by ID."""
        return self._schedule.get(work_id)


def create_scheduler(event_bus: EventBus) -> Scheduler:
    """Factory for creating a Scheduler instance."""
    return Scheduler(event_bus)


__all__ = [
    "ScheduledWork",
    "ScheduleResult",
    "Scheduler",
    "create_scheduler",
]
