"""Archaeology fabric — occurrence ledger, event stream, identity resolver,
honest capability inventory and disposition/retirement planning.

One subordinate evidence stage of the existing runtime lifecycle:

  observe (Core.assimilation)  ->  occurrence + event ledger
  resolve (identity, copies)   ->  lineage, modifications, loss candidates
  inventory (capabilities)     ->  evidence vs executable capability split
  plan (disposition)           ->  plan only, human application required

It never applies a restoration, never mutates an observed source and never
creates a second scheduler: the existing engine cycle drives it.
"""
from Core.archaeology.ledger import Ledger, default_ledger_path, SCHEMA_VERSION
from Core.archaeology.observer import ArchaeologyObserver

__all__ = ["Ledger", "default_ledger_path", "SCHEMA_VERSION", "ArchaeologyObserver"]
