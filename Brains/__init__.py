"""The composite brains inside the one root brain (Fabrica Ultima).

Each module declares one composite brain: its identity, the custody locations that hold
its lineage, and the authoritative artifact set materialised into this tree (copied,
never moved) by ``python -B -m Core.recomposition brains --action run``.

``Core.recomposition.one_root`` reads ``BRAINS`` from here, so the one-root declaration
and these modules cannot disagree about which composite brains exist or where they sit.
"""
from __future__ import annotations

from . import blueprint_genesis as _blueprint_genesis
from . import project_brain as _project_brain
from . import root_brain_work as _root_brain_work

BRAINS = (_project_brain.BRAIN, _blueprint_genesis.BRAIN, _root_brain_work.BRAIN)
BY_ID = {b.id: b for b in BRAINS}

__all__ = ["BRAINS", "BY_ID"]
