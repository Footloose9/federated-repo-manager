"""Fabrica Ultima coordination primitives — S1 lease kernel.

Ported from the Project Brain control plane (HEAD 82268637) so the estate's own drivers
and future workers share one deterministic, non-colliding lease model:

* ``coordinator_leases`` — HF_COORDINATOR_LEASE_STATE_V1 state machine (acquire / heartbeat
  / release / recover; MASTER_WRITER / WORK_ITEM / REVIEW; conflicts & baselines).
* ``lease_liveness`` — PB_BRAIN_NATIVE_LEASE_LIVENESS_V1 liveness evaluation and the
  explicit STALE reconciliation (STALE lease is never silent free work).
* ``task_claims`` — HF_TASK_CLAIM_STATE_V1 durable claim/advance machine.
* ``driver_leases`` — the runtime binding: one engine_state ledger behind the existing
  pid locks (weave refresh, suite, steward, cycle) with TTL, holder lease and recorded
  dead-holder recovery (replaces ad-hoc "is that pid alive" reasoning with a lease).
* ``scope_leases`` (S2) — path-scope claims as WORK_ITEM leases on their own ledger
  (``scope_lease_state.json``), prefix-overlap conflicts, explicit recovery, release.
* ``dispatch_coordination`` (S2, prototype port) — cross-session collision constraints:
  denied collision scopes derived from a coordination projection (built by
  ``Core/recomposition/scope_intents.constraints``).
* ``baton_decomposition`` (S3, prototype port) — deterministic fork/join plan:
  ``PB_WORK_BATON_V1`` → child batons + ``PB_BATON_JOIN_BARRIER_V1``, ``evaluate_baton_join``.
* ``batons`` (S3) — the baton ledger (``engine_state/baton_state.json``) and the
  checkpoint / release-for-handoff / resume / complete continuity transitions; records the
  ported fork/join over stored batons.
* ``workers`` (S4) — worker presence ledger (``engine_state/worker_state.json``:
  register/refresh, evaluate, mark stale + coordination event, registry) with capacity
  via the ported ``worker_capacity``; plus verbatim prototype ports ``work_field``,
  ``ready_dispatch``, ``worker_return_custody`` and ``worker_check_in``.
* ``portfolio_dispatch_broker`` (S4, prototype port) — portfolio-level generic-worker
  dispatch offer composing Ready Work + check-in + coordination constraints.
* ``worker_returns`` (S4) — typed worker return flow bound to the baton ledger and the
  presence ledger (optional custody view runs the ported exact custody evaluator).
* ``local_hive_supervisor`` (S5, prototype port) — deterministic multi-slot non-colliding
  local hive plan (``plan_local_hive``); ``hive_capsule_executor`` + ``worker_interface``
  (prototype ports) execute one capsule over a model provider; ``hive`` (FU glue) derives
  planner slots from the presence ledger and the coordination projection from the scope
  intent ledger.

authority_effect: NONE — coordination only; SPARTAN_300_AGENTS.md governs.
* S6 (INCR-026) — the frontier/source-currentness chain and durable hive execution layer
  ported from Project Brain: ``sqlite_store``, ``dependencies``, ``frontier_authority``,
  ``ready_work_source``, ``current_source_state_bundle``, ``hive_catalog_source_guard``,
  ``runtime_epoch_attachment_projection``, ``session_clerical_projection``,
  ``local_coordination_bridge``, ``worker_presence_sidecar``, ``provider_connection_manager``,
  ``json_stdio_provider``, ``configured_hive_provider``, ``work_intent_presence_binding``,
  ``worker_presence_enforcement``, ``frontier_evaluation_result``, ``local_hive_service``,
  ``local_hive_execution_loop``, ``persistent_hive_execution``, ``worker_return``,
  ``worker_presence`` (prototype store version), ``task_lease_frontier``,
  ``work_replenishment``, ``knowledge_frontier``, ``authorization``,
  ``completion_replenishment_driver``, ``portfolio_intent_liveness``,
  ``universal_worker_presence``, ``windows_host_resources``.
"""
from __future__ import annotations

from . import (  # noqa: F401
    bounded, bounded_context, control, domain_module, frontier_event_processor, frontier_persistence, frontier_projection, frontier_result_reconciliation, frontier_scheduler, frontier_specialist_bridge, frontier_terminal_reconciliation, goals, projection,
    authorization,     baton_decomposition,     batons,     completion_replenishment_driver,     configured_hive_provider,     coordinator_leases,     current_source_state_bundle,     dependencies,     dispatch_coordination,     driver_leases,     frontier_authority,     frontier_evaluation_result,     hive,     hive_capsule_executor,     hive_catalog_source_guard,     json_stdio_provider,     knowledge_frontier,     lease_liveness,     local_coordination_bridge,     local_hive_execution_loop,     local_hive_service,     local_hive_supervisor,     persistent_hive_execution,     portfolio_dispatch_broker,     portfolio_intent_liveness,     provider_connection_manager,     ready_dispatch,     ready_work_source,     runtime_epoch_attachment_projection,     scope_leases,     session_clerical_projection,     sqlite_store,     task_claims,     task_lease_frontier,     universal_worker_presence,     windows_host_resources,     work_field,     work_intent_presence_binding,     work_replenishment,     worker_capacity,     worker_check_in,     worker_interface,     worker_presence,     worker_presence_enforcement,     worker_presence_sidecar,     worker_return,     worker_return_custody,     worker_returns,     workers, 
)

__all__ = [
    "authorization",
    "baton_decomposition",
    "batons",
    "completion_replenishment_driver",
    "configured_hive_provider",
    "coordinator_leases",
    "current_source_state_bundle",
    "dependencies",
    "dispatch_coordination",
    "driver_leases",
    "estate_catalog",
    "frontier_authority",
    "frontier_evaluation_result",
    "hive",
    "hive_capsule_executor",
    "hive_catalog_source_guard",
    "hive_cycle",
    "json_stdio_provider",
    "knowledge_frontier",
    "lease_liveness",
    "lease_reconcile",
    "local_coordination_bridge",
    "local_hive_execution_loop",
    "local_hive_service",
    "local_hive_supervisor",
    "persistent_hive_execution",
    "portfolio_dispatch_broker",
    "portfolio_intent_liveness",
    "provider_connection_manager",
    "ready_dispatch",
    "ready_work_source",
    "runtime_epoch_attachment_projection",
    "scope_leases",
    "session_clerical_projection",
    "sqlite_store",
    "task_claims",
    "task_lease_frontier",
    "universal_worker_presence",
    "windows_host_resources",
    "work_field",
    "work_intent_presence_binding",
    "work_replenishment",
    "worker_capacity",
    "worker_check_in",
    "worker_interface",
    "worker_presence",
    "worker_presence_enforcement",
    "worker_presence_sidecar",
    "worker_return",
    "worker_return_custody",
    "worker_returns",
    "workers",
    "bounded",
    "bounded_context",
    "control",
    "domain_module",
    "frontier_event_processor",
    "frontier_persistence",
    "frontier_projection",
    "frontier_result_reconciliation",
    "frontier_scheduler",
    "frontier_specialist_bridge",
    "frontier_terminal_reconciliation",
    "goals",
    "projection",
]
