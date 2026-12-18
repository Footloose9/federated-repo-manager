"""PPD — Prioritization, Protected, Deferred (work selection).

Selects eligible work from the frontier. Does not decide truth or priority
authoritatively — only filters and selects based on clean criteria.
Consumes Core.semantics contracts and the event bus.
"""
from dataclasses import dataclass
from typing import Any
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class WorkItem:
    """A unit of eligible work."""
    subject: str
    kind: str  # "protected", "eligible", "deferred"
    priority: int
    reason: str
    metadata: dict | None = None


@dataclass(frozen=True, slots=True)
class SelectionResult:
    """Result of work selection."""
    selected: list[WorkItem]
    deferred: list[WorkItem]
    protected: list[WorkItem]


class PPD:
    """Work selection faculty — Prioritize, Protected, Defer."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus


    def compare_effort_intervals(self, rows):
        """Assimilate R002 robust dominance using exact rational arithmetic.

        Compare only nonoverlapping benefit-per-effort bounds within the
        same declared mission band, unit and evidentiary basis. No invented
        values, execution permission, wall-clock gates or global rank.
        """
        from fractions import Fraction
        def interval(v,positive=False):
            if type(v) not in (list,tuple) or len(v)!=2 or any(type(x) not in (int,str) for x in v):
                raise ValueError("Exact interval endpoints required")
            lo,hi=map(Fraction,v)
            if lo>hi or lo<0 or (positive and lo==0):raise ValueError("Invalid interval")
            return lo,hi
        result={};priced={}
        for row in rows:
            ident=row["id"]
            if type(ident) is not str or not ident or ident in result:raise ValueError("Distinct work identity required")
            if row.get("value") is None or row.get("effort") is None or not all(type(row.get(k)) is str and row[k] for k in ("mission_band","value_unit","effort_unit","basis")):
                result[ident]={"ratio":None,"status":"INCOMPARABLE_MISSING_BOUNDS_OR_SCOPE"};continue
            lo,hi=interval(row["value"]);c,d=interval(row["effort"],True)
            ratio=(lo/d,hi/c)
            scope=tuple(row[k] for k in ("mission_band","value_unit","effort_unit","basis"))
            priced[ident]=(scope,ratio)
            result[ident]={"ratio":[str(x) for x in ratio],"status":"CONDITIONAL_INTERVAL_ONLY","scope":list(scope)}
        relations=[]
        for a,(scope,x) in sorted(priced.items()):
            for b,(other,y) in sorted(priced.items()):
                if a!=b and scope==other and x[0]>y[1]:
                    relations.append({"conditional_preferred":a,"conditional_dispreferred":b})
        return {"rows":result,"conditional_dominance":relations,"execution_rank":None,"authority_effect":"NONE"}

    def prioritize(self, frontier: list[str],
                   criteria: dict[str, Any] | None = None) -> list[WorkItem]:
        """Prioritize a frontier of subjects into work items."""
        items = []
        for i, subject in enumerate(frontier):
            # Simple prioritization: earlier = higher priority
            item = WorkItem(
                subject=subject,
                kind="eligible",
                priority=len(frontier) - i,
                reason="frontier_order",
            )
            items.append(item)
        return items


    def prioritize_inference_routes(self, observation, *, requested_context,
                                    required_capabilities=("completion",)):
        """Classify compatible resident routes, not launch or execution grants.

        Nonresident and growth routes remain discoverable and deferred to
        the incumbent adaptive planner. An installed model is not a proven
        fit, and free commit is not equivalent to physical RAM.
        """
        from Core.semantics import Observation
        if not isinstance(observation, Observation):
            raise TypeError("Native resource Observation required")
        if type(requested_context) is not int or requested_context <= 0:
            raise ValueError("Positive requested context required")
        if (not isinstance(required_capabilities, (list, tuple)) or
                "completion" not in required_capabilities or
                not all(type(x) is str and x for x in required_capabilities)):
            raise ValueError("Explicit generative completion capability required")
        # This is the Human Principal's standing floor, not a ceiling or
        # second context-growth planner.
        required = max(65536, requested_context)
        data = observation.material
        if (observation.subject != "local_inference_resources:ollama" or
                data.get("contract") != "local_inference_resource_observation_v1"):
            raise ValueError("Incorrect resource observation contract")
        memory = data.get("host_memory")
        rows = data["models"]
        items = []
        for model in rows:
            caps, native, resident = (model["capabilities"], model["native_context"],
                                      model["resident_context"])
            if not data["provider_snapshot_stable"]:
                reason = "provider_snapshot_unavailable_or_changed"
            elif model["resident_identity_conflict"]:
                reason = "resident_identity_unresolved"
            elif not model["resident"]:
                reason = "nonresident_requires_existing_launch_plan"
            elif caps is None or not set(required_capabilities).issubset(caps):
                reason = "required_capability_not_established"
            elif native is None or resident is None:
                reason = "context_capacity_or_allocation_unknown"
            elif native < required:
                reason = "native_context_below_requirement"
            elif resident < required:
                reason = "context_growth_requires_existing_plan"
            elif (not isinstance(memory, dict) or
                  type(memory.get("low_memory_notification")) is not bool or
                  type(memory.get("physical_available_bytes")) is not int or
                  type(memory.get("commit_available_bytes")) is not int):
                reason = "host_memory_observation_unavailable"
            elif (memory["low_memory_notification"] or
                  memory["physical_available_bytes"] <= 0 or
                  memory["commit_available_bytes"] <= 0):
                reason = "observed_host_memory_pressure"
            else:
                reason = "resident_route_compatible"
            compatible = reason == "resident_route_compatible"
            items.append(WorkItem(model["name"], "eligible" if compatible else "deferred",
                0, reason, {"scope": "route_compatibility_only",
                            "required_context": required,
                            "required_capabilities": sorted(set(required_capabilities)),
                            "resident_context": resident,
                            "native_context": native, "model_digest": model["digest"],
                            "observation_fingerprint": observation.material_fingerprint,
                            "incremental_workload_fit": "NOT_ESTABLISHED",
                            "invocation_authorized": False}))
        return items


    def choose_inference_route(self, selection, *, continuity_task=None,
                               recovered_experience=()):
        """Choose one compatible route for one request, without judging truth.

        Prefer exact same-task continuity when a recovered, completed result
        still matches the live provider identity and allocated context.
        No cross-task quality ranking, static model speed table or permanent
        exclusion. The caller verifies content and event joins.
        """
        available=selection.selected
        if not available:
            raise RuntimeError("No compatible resident route")
        candidates={r.subject:r for r in available}
        chosen=None
        prior=None
        if continuity_task is not None:
            for experience in reversed(recovered_experience):
                candidate=candidates.get(experience.get("model"))
                if (candidate is not None and
                    experience.get("task_identity")==continuity_task and
                    experience.get("model_digest")==candidate.metadata.get("model_digest") and
                    experience.get("resident_context")==candidate.metadata.get("resident_context")):
                    chosen=candidate
                    prior=experience
                    break
        if chosen is None:
            chosen=sorted(available,key=lambda x:(-x.metadata["resident_context"],x.subject))[0]
        reason=("exact_task_completed_route_continuity" if prior else
                "compatible_context_then_stable_name_no_comparable_experience")
        event=Event(EventKind.SELECTED,"local_inference_route_choice",
            {"model":chosen.subject,"reason":reason,"task_identity":continuity_task,
             "compatible_models":sorted(candidates),
             "previous_experience":prior,"scope":"one compatible resident route; not answer quality, workload fit or authorization"},
            "ppd")
        self._bus.publish(event)
        return {"model":chosen.subject,"reason":reason,"event_id":event.event_id,
                "previous_experience":prior}

    def prioritize_challenges(self, challenges: dict) -> list[WorkItem]:
        from Faculties.gadfly import ChallengeResult
        items = []
        events = {e.event_id: e for e in self._bus.history(kind=EventKind.CHALLENGED) if e.source_faculty == 'gadfly'}
        for subject, result in challenges.items():
            if not isinstance(result, ChallengeResult):
                raise TypeError('Native ChallengeResult required')
            evt = events.get(result.event_id)
            joined = (evt is not None and
                      evt.payload.get('applicable') is result.applicable and
                      evt.payload.get('supported') is result.supported and
                      evt.payload.get('content_ref') == result.content_ref and
                      evt.payload.get('reason') == result.reason and
                      evt.payload.get('hypothesis') == {
                          'claim': result.hypothesis.claim, 'scope': result.hypothesis.scope,
                          'claim_subject': result.hypothesis.claim_subject,
                          'predicted_state': result.hypothesis.predicted_state.name,
                          'rationale': result.hypothesis.rationale})
            matched = joined and result.applicable and result.supported
            reason = ('challenge_occurrence_unresolved' if not joined else
                      'challenge_unresolved' if not result.applicable else
                      'challenge_matches_prediction' if matched else 'challenge_prediction_mismatch')
            items.append(WorkItem(subject, 'deferred' if matched else 'eligible',
                                  0, reason, {'challenge_event_id': result.event_id,
                                  'content_ref': result.content_ref, 'scope': 'challenge_followup_only',
                                  'occurrence_joined': joined}))
        return items

    def select_challenge_followup(self, challenges: dict) -> SelectionResult:
        # All independent unresolved/mismatching challenges remain available.
        return self.select(self.prioritize_challenges(challenges), max_selected=None)

    def select(self, items: list[WorkItem],
               max_selected: int | None = None,
               protected_subjects: list[str] | None = None) -> SelectionResult:
        """Select eligible work, honoring reservations within capacity."""
        if max_selected is not None and (type(max_selected) is not int or max_selected < 0):
            raise ValueError("Nonnegative explicit selection capacity required")
        reserved = set(protected_subjects or [])
        blocked = {
            i.subject for i in items
            if i.kind == 'protected' or (i.metadata or {}).get('effect_scope') == 'PROTECTED_EFFECT'
        }
        held, reserved_items, remaining = [], [], []
        for item in items:
            if item.subject in blocked or item.kind == 'deferred':
                held.append(item)
            elif item.subject in reserved:
                reserved_items.append(item)
            else:
                remaining.append(item)
        remaining.sort(key=lambda i: i.priority, reverse=True)
        eligible = reserved_items + remaining
        selected = eligible[:max_selected]
        deferred = eligible[len(selected):] + held
        protected_items = [i for i in selected if i.subject in reserved]

        result = SelectionResult(
            selected=selected,
            deferred=deferred,
            protected=protected_items,
        )

        # Emit event
        evt = Event(
            kind=EventKind.SELECTED,
            subject="work_selection",
            payload={
                "selected": [dict(subject=s.subject, priority=s.priority, reason=s.reason, metadata=s.metadata) for s in selected],
                "deferred": [dict(subject=s.subject, priority=s.priority, reason=s.reason, metadata=s.metadata) for s in deferred],
                "protected": [dict(subject=s.subject, priority=s.priority, reason=s.reason, metadata=s.metadata) for s in protected_items],
            },
            source_faculty="ppd",
        )
        self._bus.publish(evt)

        return result

    def defer(self, items: list[WorkItem], reason: str) -> list[WorkItem]:
        """Mark items as deferred."""
        deferred = [
            WorkItem(
                subject=i.subject,
                kind="deferred",
                priority=i.priority,
                reason=reason,
                metadata=i.metadata,
            )
            for i in items
        ]
        return deferred


def create_ppd(event_bus: EventBus) -> PPD:
    """Factory for creating a PPD instance."""
    return PPD(event_bus)


__all__ = [
    "WorkItem",
    "SelectionResult",
    "PPD",
    "create_ppd",
]
