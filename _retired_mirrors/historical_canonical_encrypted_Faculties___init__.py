"""Faculties package for Fabrica Ultima.

Each faculty is a clean consumer/producer that operates through the
shared event bus and Core.semantics contracts. No faculty has authority
over another — they coordinate through observed events.
"""

# Import all faculty factories for easy access
from .librarian import create_librarian
from .cyclops import create_cyclops
from .gadfly import create_gadfly
from .ppd import create_ppd
from .bestiary import create_bestiary
from .executor import create_executor
from .ariadne import create_ariadne
from .anima import create_anima
from .treasury import create_treasury
from .governor import create_governor
from .scheduler import create_scheduler
from .mediator import create_mediator
from .registry import create_registry
from .mathematics import create_mathematics

__all__ = [
    "create_librarian",
    "create_cyclops",
    "create_gadfly",
    "create_ppd",
    "create_bestiary",
    "create_executor",
    "create_ariadne",
    "create_anima",
    "create_treasury",
    "create_governor",
    "create_scheduler",
    "create_mediator",
    "create_registry",
    "create_mathematics",
]
