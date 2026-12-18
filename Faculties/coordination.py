"""Faculty coordination: the clean integration loop.

This is not a controller, orchestrator, or planner. It is a pure function
that chains the clean lifecycle stages using the shared event bus and
capability registry. Each stage is a consumer of the clean semantic contract;
the loop merely connects compatible producers to consumers through observed
events, not authority.

Lifecycle: OBSERVE -> RECOVER -> UNDERSTAND -> CHALLENGE -> SELECT -> QUALIFY
           -> APPLY -> VERIFY -> RETAIN -> CONTINUE
"""
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from Core.semantics import Observation, EvidenceState, Change
from Core.content_store import ContentStore, ContentKey
from Core.events import (
    Event, EventKind, EventBus, Capability, CapabilityRegistry,
    event_bus, capability_registry,
)
from Faculties.pneuma_continuity import observe as pneuma_observe, Continuation
from Faculties.scm_slm import (
    detect_contradiction, learn_from_transition, Resolution, resolve,
)


@dataclass(frozen=True, slots=True)
class IntegrationContext:
    """Immutable context passed through the integration loop."""
    content_store: ContentStore
    event_bus: EventBus
    capability_registry: CapabilityRegistry
    state: dict[str, Any]


def _observation_to_bytes(obs: Observation) -> bytes:
    """Serialize an observation for content store."""
    return json.dumps({
        "subject": obs.subject,
        "source": obs.source,
        "material": obs.material,
        "reporting": obs.reporting,
    }, sort_keys=True).encode()


def _observation_fingerprint(obs: Observation) -> str:
    """Get content fingerprint for an observation."""
    import hashlib
    return hashlib.sha256(_observation_to_bytes(obs)).hexdigest()


def _store_observation(store: ContentStore, obs: Observation) -> ContentKey:
    """Store an observation in the content store."""
    with tempfile.NamedTemporaryFile(mode="wb", delete=False) as f:
        f.write(_observation_to_bytes(obs))
        temp_path = Path(f.name)
    try:
        return store.put(temp_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


# ---- Stage 1: OBSERVE -------------------------------------------------------

def stage_observe(ctx: IntegrationContext, observation: Observation) -> Event:
    """Record a new observation as an event."""
    key = _store_observation(ctx.content_store, observation)
    event = Event(
        kind=EventKind.OBSERVED,
        subject=str(key),
        payload={"key": str(key), "fingerprint": _observation_fingerprint(observation)},
        source_faculty="core",
    )
    ctx.event_bus.publish(event)
    return event


# ---- Stage 2: RECOVER -------------------------------------------------------

def stage_recover(ctx: IntegrationContext, subject: str) -> list[Event]:
    """Recover historical observations for a subject."""
    events = ctx.event_bus.history(kind=EventKind.OBSERVED, subject=subject)
    recovered = []
    for evt in events:
        if evt.kind == EventKind.OBSERVED:
            recover_event = Event(
                kind=EventKind.RECOVERED,
                subject=evt.subject,
                payload={"recovered_event_id": evt.event_id, "original_timestamp": evt.timestamp},
                source_faculty="librarian",
            )
            ctx.event_bus.publish(recover_event)
            recovered.append(recover_event)
    return recovered


# ---- Stage 3: UNDERSTAND ----------------------------------------------------

def stage_understand(ctx: IntegrationContext, current: Observation,
                     previous: Observation | None) -> tuple[Continuation, Event]:
    """Pneuma continuity observation: understand if something materially changed."""
    # Pneuma compare requires same subject
    if previous is not None and previous.subject != current.subject:
        from Core.semantics import Observation as Obs
        previous = Obs(current.subject, previous.material)
    continuation = pneuma_observe(previous, current)
    event = Event(
        kind=EventKind.UNDERSTOOD,
        subject=current.material_fingerprint,
        payload={
            "change": continuation.change.name,
            "evaluation_needed": continuation.evaluation_needed,
            "previous_fingerprint": continuation.previous_fingerprint,
            "current_fingerprint": continuation.current_fingerprint,
        },
        source_faculty="pneuma",
    )
    ctx.event_bus.publish(event)
    return continuation, event


# ---- Stage 4: CHALLENGE -----------------------------------------------------

def stage_challenge(ctx: IntegrationContext, current: Observation,
                    previous: Observation | None) -> list[Event]:
    """Challenge observations through contradiction detection."""
    events = []
    if previous is not None:
        # Contradiction detection requires same claim_fingerprint
        # Ensure same subject for comparison
        if previous.subject != current.subject:
            from Core.semantics import Observation as Obs
            previous = Obs(current.subject, previous.material)
        contradiction = detect_contradiction(previous, current)
        if contradiction:
            event = Event(
                kind=EventKind.CHALLENGED,
                subject=current.material_fingerprint,
                payload={
                    "claim_fingerprint": contradiction.claim_fingerprint,
                    "scope": contradiction.scope,
                    "claim_subject": contradiction.claim_subject,
                    "first_state": contradiction.first_state.name,
                    "second_state": contradiction.second_state.name,
                    "is_material": contradiction.is_material,
                },
                source_faculty="scm_slm",
            )
            ctx.event_bus.publish(event)
            events.append(event)
    return events


# ---- Stage 5: SELECT --------------------------------------------------------

def stage_select(ctx: IntegrationContext, eligible_subjects: list[str]) -> Event:
    """Select eligible work (PPD — Prioritization/Protected/Deferred)."""
    event = Event(
        kind=EventKind.SELECTED,
        subject="work_selection",
        payload={"eligible": eligible_subjects, "selected": list(dict.fromkeys(eligible_subjects))},
        source_faculty="ppd",
    )
    ctx.event_bus.publish(event)
    return event


# ---- Stage 6: QUALIFY -------------------------------------------------------

def stage_qualify(ctx: IntegrationContext, subject: str, test_results: dict) -> Event:
    """Qualify a successor through verification."""
    event = Event(
        kind=EventKind.QUALIFIED,
        subject=subject,
        payload={"test_results": test_results, "passed": all(test_results.values())},
        source_faculty="bestiary",
    )
    ctx.event_bus.publish(event)
    return event


# ---- Stage 7: APPLY ---------------------------------------------------------

def stage_apply(ctx: IntegrationContext, subject: str, change: dict) -> Event:
    """Apply a change through the authorized interface (Executor/Commander)."""
    event = Event(
        kind=EventKind.APPLIED,
        subject=subject,
        payload={"change": change},
        source_faculty="executor",
    )
    ctx.event_bus.publish(event)
    return event


# ---- Stage 8: VERIFY --------------------------------------------------------

def stage_verify(ctx: IntegrationContext, subject: str, expected: dict,
                 actual: dict) -> Event:
    """Independent cold readback verification."""
    verified = expected == actual
    event = Event(
        kind=EventKind.VERIFIED,
        subject=subject,
        payload={"expected": expected, "actual": actual, "verified": verified},
        source_faculty="cyclops",
    )
    ctx.event_bus.publish(event)
    return event


# ---- Stage 9: RETAIN --------------------------------------------------------

def stage_retain(ctx: IntegrationContext, learning_step) -> Event:
    """Assimilate learning into contracts (SCM/SLM resolution)."""
    event = Event(
        kind=EventKind.RETAINED,
        subject=learning_step.claim_fingerprint,
        payload={
            "transition": learning_step.transition_type,
            "claim_subject": learning_step.claim_subject,
            "previous_state": learning_step.previous_state.name,
            "current_state": learning_step.current_state.name,
        },
        source_faculty="scm_slm",
    )
    ctx.event_bus.publish(event)
    return event


# ---- Stage 10: CONTINUE -----------------------------------------------------

def stage_continue(ctx: IntegrationContext, frontier: list[str]) -> Event:
    """Derive the next frontier from retained learning."""
    event = Event(
        kind=EventKind.CONTINUED,
        subject="frontier",
        payload={"next_subjects": frontier},
        source_faculty="ariadne",
    )
    ctx.event_bus.publish(event)
    return event


# ---- Full Integration Loop --------------------------------------------------

def run_integration_loop(ctx: IntegrationContext,
                         observations: list[Observation],
                         eligible_work: list[str] | None = None) -> list[Event]:
    """Execute the full clean lifecycle for a batch of observations.

    This is a pure function that chains all stages. It does not decide
    truth, priority, or eligibility — it only connects compatible producers
    and consumers through the shared event bus and capability registry.
    """
    all_events = []
    previous_obs = None

    for current_obs in observations:
        # 1. OBSERVE
        evt = stage_observe(ctx, current_obs)
        all_events.append(evt)

        # 2. RECOVER (historical context)
        recovered = stage_recover(ctx, current_obs.material_fingerprint)
        all_events.extend(recovered)

        # 3. UNDERSTAND (continuity)
        continuation, evt = stage_understand(ctx, current_obs, previous_obs)
        all_events.append(evt)

        # 4. CHALLENGE (contradiction detection)
        challenge_events = stage_challenge(ctx, current_obs, previous_obs)
        all_events.extend(challenge_events)

        # 5. If contradiction, learn and retain
        if challenge_events:
            learning = learn_from_transition(previous_obs, current_obs)
            if learning:
                evt = stage_retain(ctx, learning)
                all_events.append(evt)

        # 6. SELECT (if eligible work provided)
        if eligible_work:
            evt = stage_select(ctx, eligible_work)
            all_events.append(evt)

        previous_obs = current_obs

    # 10. CONTINUE (derive next frontier)
    if observations:
        frontier = list(dict.fromkeys(obs.material_fingerprint for obs in observations))
        evt = stage_continue(ctx, frontier)
        all_events.append(evt)

    return all_events


# ---- Capability Registration ------------------------------------------------

def register_core_capabilities() -> None:
    """Register core faculty capabilities in the global registry."""
    capability_registry.register(Capability(
        name="observe",
        faculty="core",
        input_contract="raw_data",
        output_contract="Observation",
        description="Record raw observation into content store",
    ))
    capability_registry.register(Capability(
        name="restore",
        faculty="core",
        input_contract="ContentKey",
        output_contract="Observation",
        description="Restore exact bytes from content store",
    ))

    capability_registry.register(Capability(
        name="continuity",
        faculty="pneuma",
        input_contract="Observation",
        output_contract="Continuation",
        description="Compare observations for material continuity",
    ))

    capability_registry.register(Capability(
        name="detect_contradiction",
        faculty="scm_slm",
        input_contract="Observation",
        output_contract="Contradiction | None",
        description="Detect contradiction between evidence observations",
    ))
    capability_registry.register(Capability(
        name="learn_from_transition",
        faculty="scm_slm",
        input_contract="Observation",
        output_contract="LearningStep | None",
        description="Learn from evidence state transition",
    ))
    capability_registry.register(Capability(
        name="resolve",
        faculty="scm_slm",
        input_contract="LearningStep",
        output_contract="Resolution",
        description="Resolve contradiction with strategy",
    ))

    # Placeholder registrations for future faculties
    for faculty, caps in [
        ("librarian", ["index", "recover", "query"]),
        ("cyclops", ["verify", "readback"]),
        ("gadfly", ["challenge", "hypothesize"]),
        ("ppd", ["prioritize", "select", "defer"]),
        ("bestiary", ["qualify", "defect_classify"]),
        ("executor", ["apply", "transact"]),
        ("ariadne", ["lineage", "frontier"]),
        ("anima", ["value", "evaluate"]),
        ("treasury", ["account", "allocate"]),
    ]:
        for cap in caps:
            capability_registry.register(Capability(
                name=cap,
                faculty=faculty,
                input_contract="TBD",
                output_contract="TBD",
                description=f"Future {faculty}.{cap} capability",
            ))


# Auto-register on import
register_core_capabilities()
