"""R243: justified transfer only from verified estate evidence.

A capability transfer may be born only when the estate itself states the
dependency and the result of the derivation. This module is the admission
rule for that derivation: it never invents parents or proofs, and it
returns no pairs for records that are unproven or dependency-free.
"""
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

PROVEN_STATUSES = frozenset({"proven", "verified", "verified_by"})


@dataclass(frozen=True)
class JustifiedTransfer:
    source: str
    target: str
    evidence: tuple[str, ...] = ()
    rule: str = "proven_dependency"


def justified_transfers(records: Iterable[Mapping[str, Any]],
                       *, require_verification: bool = True
                       ) -> list[JustifiedTransfer]:
    """Return dependency edges justified by an estate record.

    A record qualifies when its status is proven/verified and it declares at
    least one dependency. If require_verification is true, it must also carry
    verification evidence (verified_by entries or a non-empty proof).
    """
    out: list[JustifiedTransfer] = []
    for rec in records:
        if not isinstance(rec, Mapping):
            continue
        status = str(rec.get("status") or rec.get("verification") or "").lower()
        if status not in PROVEN_STATUSES:
            continue
        deps = [str(d) for d in (rec.get("dependencies") or [])
                if isinstance(d, (str, int))]
        evidence = tuple(str(v) for v in (rec.get("verified_by") or []) if v)
        proof = rec.get("proof")
        if require_verification and not evidence and not proof:
            continue
        target = str(rec.get("id") or rec.get("name") or "")
        if not target:
            continue
        for source in deps:
            if source == target:
                continue
            out.append(JustifiedTransfer(source=source, target=target,
                                         evidence=evidence))
    return out
