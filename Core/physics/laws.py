"""Dimensionally checked physics laws.

Each law is a pure function returning a verdict dict.  A law passes only when
its dimensions balance and its exact rational example yields the expected value.
"""
from __future__ import annotations

from fractions import Fraction

from .dimensions import A, C, Dim, DimensionError, J, N, Pa, Quantity, V, W, kg, m, ohm, s


def newton_second():
    f = kg(2) * m(3) / (s(1) ** 2)
    return {"name": "F = m a", "dim_ok": f.dim == N(1).dim, "value_ok": f == N(6)}


def momentum():
    p = kg(2) * m(3) / s(1)
    return {"name": "p = m v", "dim_ok": p.dim == Dim.of(L=1, M=1, T=-1), "value_ok": p.value == 6}


def work():
    w = N(5) * m(4)
    return {"name": "W = F d", "dim_ok": w.dim == J(1).dim, "value_ok": w == J(20)}


def power():
    p = J(20) / s(2)
    return {"name": "P = E / t", "dim_ok": p.dim == W(1).dim, "value_ok": p.value == 10}


def energy_mass():
    c = m(3) / s(1)
    e = kg(2) * (c ** 2)
    return {"name": "E = m c^2", "dim_ok": e.dim == J(1).dim, "value_ok": e.value == 18}


def ohm_law():
    r = V(6) / A(2)
    return {"name": "V = I R", "dim_ok": r.dim == ohm(1).dim, "value_ok": r.value == 3}


def coulomb_force_dim():
    q = C(3)
    f = q * q / (m(1) ** 2)
    k = Dim.of(L=3, M=1, T=-4, I=-2)  # Coulomb constant N m^2 C^-2
    return {"name": "F = k q1 q2 / r^2",
            "dim_ok": (f.dim * k) == N(1).dim, "value_ok": f.value == 9}


def pressure():
    p = N(10) / (m(2) ** 2)
    return {"name": "P = F / A", "dim_ok": p.dim == Pa(1).dim, "value_ok": p.value == Fraction(5, 2)}


def addition_guard():
    try:
        kg(1) + m(1)
        return {"name": "incompatible dimensions refused", "dim_ok": False, "value_ok": False}
    except DimensionError:
        return {"name": "incompatible dimensions refused", "dim_ok": True, "value_ok": True}


LAWS = (newton_second, momentum, work, power, energy_mass, ohm_law, coulomb_force_dim, pressure, addition_guard)


def check_all():
    out = []
    for fn in LAWS:
        v = fn()
        v = dict(v, ok=bool(v.get("dim_ok") and v.get("value_ok")))
        out.append(v)
    return out
