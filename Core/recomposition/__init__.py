"""Recomposition: one-piece-at-a-time walk of the estate into the active runtime.

The estate is already recorded in ``engine_state/archaeology_ledger.db`` as
occurrence rows keyed by content hash. This package walks those pieces one at
a time, classifies each from recorded facts, and records the disposition and
the next action in the append-only ``decision`` table. It never deletes,
moves, overwrites, or executes anything.

Modules:
  anchors   -- the owner's encoded truth anchors, values and provenance
  authority -- what the owner's standing authorization covers, and what needs a grant
  loop      -- classify one piece, then the next, resumable and deterministic
  cli       -- ``python -B -m Core.recomposition status|step|run|anchors|grants``
"""
