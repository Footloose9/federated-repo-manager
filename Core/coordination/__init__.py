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

authority_effect: NONE — coordination only; SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

from . import (coordinator_leases, dispatch_coordination, driver_leases,  # noqa: F401
               lease_liveness, scope_leases, task_claims)

__all__ = ["coordinator_leases", "lease_liveness", "task_claims", "driver_leases",
           "scope_leases", "dispatch_coordination"]
