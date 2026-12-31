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
"""
from __future__ import annotations

from . import (baton_decomposition, batons, coordinator_leases,  # noqa: F401
               dispatch_coordination, driver_leases, hive, hive_capsule_executor,
               lease_liveness, local_hive_supervisor, portfolio_dispatch_broker,
               ready_dispatch, scope_leases, task_claims, work_field, worker_capacity,
               worker_check_in, worker_interface, worker_return_custody, worker_returns,
               workers)

__all__ = ["coordinator_leases", "lease_liveness", "task_claims", "driver_leases",
           "scope_leases", "dispatch_coordination", "baton_decomposition", "batons",
           "workers", "worker_capacity", "work_field", "ready_dispatch",
           "worker_return_custody", "worker_check_in", "portfolio_dispatch_broker",
           "worker_returns", "local_hive_supervisor", "hive_capsule_executor",
           "worker_interface", "hive"]
