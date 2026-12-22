"""What the owner's standing authorization covers, and what needs a grant.

Basis (Human Principal, 2026-12-22, live instruction through the local
portal, honored per SPARTAN_300_AGENTS.md):

  * Rights for self-governance come from his pre-existing authorization for
    the system to self-autonomize and self-actualize within his hierarchy of
    values and truth anchors, and inside SPARTAN's reversible
    self-management cycle.
  * Non-destructive work -- classifying, staging copies, synthesizing a new
    result from what already exists -- needs no further per-step permission.
  * Where an effect is protected, the software must recognize it, ask the
    owner for a scoped grant, and wait.

A "self-grant" here is NOT new authority. It is a delegated, effect-scoped
permission computed deterministically from his standing authorization and
recorded in the append-only ledger so it can be audited and revoked. It can
never widen the set below: this source file is the scope boundary, and
editing the grantable set is itself the protected effect ``widen.scope``.

DRAFT_HIERARCHY_OF_VALUES.md (a pending draft, not in force word-for-word)
forbids the software to "self-issue a grant ... or widen its own capabilities
or delegation scope". This module is written to be consistent with that draft
too: the software never issues authority and never widens scope. What it
derives is a recorded application of the owner's standing reversible
authorization to one enumerated reversible effect.
"""
from __future__ import annotations

import hashlib
import json

from Core.archaeology.ledger import Ledger

STANDING_AUTHORIZATION = "owner_standing_authorization_2026-12-22_non_destructive_self_actualization"

# Reversible effects inside the standing authorization. Applying one of these
# to one piece yields a delegated self-grant (recorded), not a new authority.
SELF_GRANTABLE_EFFECTS = frozenset({
    "recomposition.classify",
    "ledger.append_decision",
    "ledger.append_event",
    "repo.read",
    "repo.write_reversible",
    "repo.test",
    "repo.commit",
    "clone.disposable_stage",
    "assimilation.inert_text",
})

# Protected effects: never self-granted; each needs a scoped owner grant.
PROTECTED_EFFECTS = frozenset({
    "delete.any",
    "overwrite.recorded_bytes",
    "move.historical_custody",
    "apply.restoration_to_live",
    "execute.legacy_code",
    "modify.ledger_rows",
    "widen.scope",
    "amend.owner_constitution",
    "publish.external",
})

ACTOR = "recomposition"
OPEN_DISPOSITION = "owner_grant_requested"


class OwnerGrantRequired(PermissionError):
    """Raised when a protected effect is attempted without an owner grant."""

    def __init__(self, effect: str, subject: str, rationale: str = ""):
        super().__init__(f"owner grant required for protected effect {effect!r} on {subject!r}")
        self.effect = effect
        self.subject = subject
        self.rationale = rationale


def self_grant(effect: str, subject: str) -> dict:
    """Return the recorded-form grant for one reversible effect on one piece.

    Raises ``OwnerGrantRequired`` for anything not in
    ``SELF_GRANTABLE_EFFECTS`` (including every protected effect).
    """
    if effect in PROTECTED_EFFECTS or effect not in SELF_GRANTABLE_EFFECTS:
        raise OwnerGrantRequired(effect, subject)
    material = json.dumps(
        {"base": STANDING_AUTHORIZATION, "effect": effect, "subject": subject},
        sort_keys=True,
    )
    return {
        "grant_id": hashlib.sha256(material.encode("utf-8")).hexdigest()[:24],
        "kind": "delegated_self_grant",
        "base": STANDING_AUTHORIZATION,
        "effect": effect,
        "subject": subject,
        "widens_scope": False,
        "revocable_by": "owner_statement",
    }


def request_owner_grant(
    ledger: Ledger,
    *,
    subject: str,
    effect: str,
    rationale: str,
    requested_scope: str = "",
) -> int:
    """Record an open request for a scoped human grant; does not perform the effect."""
    if effect not in PROTECTED_EFFECTS:
        raise ValueError(f"{effect!r} is not a protected effect; use self_grant()")
    basis = {
        "kind": "owner_grant_request",
        "effect": effect,
        "rationale": rationale,
        "requested_scope": requested_scope,
        "status": "open",
        "authority_origin": "human_principal_only",
    }
    return ledger.add_decision(subject, OPEN_DISPOSITION, basis=basis, actor=ACTOR)


def open_grant_requests(ledger: Ledger) -> list[dict]:
    """Grant requests still awaiting an owner answer (no later decision for the subject)."""
    latest: dict[str, str] = {}
    rows: list[dict] = []
    for r in ledger._conn.execute(
        "SELECT id, subject, disposition, basis, ts FROM decision "
        "WHERE actor = ? ORDER BY id ASC",
        (ACTOR,),
    ).fetchall():
        latest[r["subject"]] = r["disposition"]
        if r["disposition"] == OPEN_DISPOSITION:
            try:
                basis = json.loads(r["basis"] or "{}")
            except ValueError:
                basis = {}
            rows.append({
                "decision_id": int(r["id"]),
                "subject": r["subject"],
                "effect": basis.get("effect"),
                "rationale": basis.get("rationale"),
                "requested_scope": basis.get("requested_scope"),
                "ts": float(r["ts"]),
            })
    return [row for row in rows if latest.get(row["subject"]) == OPEN_DISPOSITION]


def protected_summary() -> dict:
    return {
        "standing_authorization": STANDING_AUTHORIZATION,
        "self_grantable_effects": sorted(SELF_GRANTABLE_EFFECTS),
        "protected_effects": sorted(PROTECTED_EFFECTS),
        "scope_boundary": "Core/recomposition/authority.py (editing this table is widen.scope)",
    }
