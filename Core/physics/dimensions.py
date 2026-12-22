"""Physical dimension algebra (SI base exponents, exact rational arithmetic).

No floating point, no external constants: a Dim is a tuple of Fractions over the
seven SI base dimensions (L, M, T, I, Theta, N, J).  Quantity carries an exact
Fraction magnitude and a Dim; arithmetic that would mix incompatible
dimensions raises DimensionError.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

BASE = ("L", "M", "T", "I", "Theta", "N", "J")


class DimensionError(ValueError):
    pass


@dataclass(frozen=True)
class Dim:
    exps: tuple = (Fraction(0),) * 7

    def __mul__(self, other: "Dim") -> "Dim":
        return Dim(tuple(a + b for a, b in zip(self.exps, other.exps)))

    def __truediv__(self, other: "Dim") -> "Dim":
        return Dim(tuple(a - b for a, b in zip(self.exps, other.exps)))

    def __pow__(self, k) -> "Dim":
        k = Fraction(k)
        return Dim(tuple(a * k for a in self.exps))

    def __str__(self):
        parts = []
        for name, e in zip(BASE, self.exps):
            if e:
                parts.append(name if e == 1 else f"{name}^{e}")
        return ".".join(parts) if parts else "1"

    @classmethod
    def of(cls, **kw) -> "Dim":
        idx = {n: i for i, n in enumerate(BASE)}
        ex = [Fraction(0)] * 7
        for k, v in kw.items():
            ex[idx[k]] = Fraction(v)
        return cls(tuple(ex))


DIM = {name: Dim.of(**{name: 1}) for name in BASE}


@dataclass(frozen=True)
class Quantity:
    value: Fraction
    dim: Dim

    def _v(self, other):
        if isinstance(other, (int, float, Fraction)):
            return Fraction(other)
        if isinstance(other, Quantity):
            return other.value
        raise TypeError(type(other))

    def __mul__(self, other):
        if isinstance(other, Quantity):
            return Quantity(self.value * other.value, self.dim * other.dim)
        return Quantity(self.value * self._v(other), self.dim)

    __rmul__ = __mul__

    def __truediv__(self, other):
        if isinstance(other, Quantity):
            return Quantity(self.value / other.value, self.dim / other.dim)
        return Quantity(self.value / self._v(other), self.dim)

    def __add__(self, other):
        if not isinstance(other, Quantity) or self.dim != other.dim:
            raise DimensionError("cannot add incompatible dimensions")
        return Quantity(self.value + other.value, self.dim)

    def __sub__(self, other):
        if not isinstance(other, Quantity) or self.dim != other.dim:
            raise DimensionError("cannot subtract incompatible dimensions")
        return Quantity(self.value - other.value, self.dim)

    def __pow__(self, k):
        return Quantity(self.value ** Fraction(k), self.dim ** k)

    def __eq__(self, other):
        return isinstance(other, Quantity) and self.value == other.value and self.dim == other.dim


def kg(v): return Quantity(Fraction(v), DIM["M"])
def m(v): return Quantity(Fraction(v), DIM["L"])
def s(v): return Quantity(Fraction(v), DIM["T"])
def A(v): return Quantity(Fraction(v), DIM["I"])
def K(v): return Quantity(Fraction(v), DIM["Theta"])
def mol(v): return Quantity(Fraction(v), DIM["N"])
def cd(v): return Quantity(Fraction(v), DIM["J"])
def N(v): return Quantity(Fraction(v), Dim.of(L=1, M=1, T=-2))
def J(v): return Quantity(Fraction(v), Dim.of(L=2, M=1, T=-2))
def W(v): return Quantity(Fraction(v), Dim.of(L=2, M=1, T=-3))
def Pa(v): return Quantity(Fraction(v), Dim.of(L=-1, M=1, T=-2))
def C(v): return Quantity(Fraction(v), Dim.of(T=1, I=1))
def V(v): return Quantity(Fraction(v), Dim.of(L=2, M=1, T=-3, I=-1))
def ohm(v): return Quantity(Fraction(v), Dim.of(L=2, M=1, T=-3, I=-2))
