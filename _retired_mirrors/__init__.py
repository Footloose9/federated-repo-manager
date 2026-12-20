"""SCM/SLM — Semantic Contradiction Management & Semantic Learning Management.

Consumes the clean Core.semantics contracts to detect contradictions between
evidence observations and manage learning from evidence state transitions.
No new authority, registry, scheduler, or dispatcher.
"""

from .contradiction import Contradiction, detect_contradiction
from .learning import LearningStep, learn_from_transition
from .resolution import Resolution, resolve

__all__ = [
    "Contradiction",
    "detect_contradiction",
    "LearningStep",
    "learn_from_transition",
    "Resolution",
    "resolve",
]
