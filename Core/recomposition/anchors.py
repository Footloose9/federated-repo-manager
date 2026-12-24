"""The owner's encoded truth anchors, recovered and pinned by content hash.

What a "truth anchor" is here, in the Human Principal's own words (recovered
verbatim from ``OWNER_STATEMENTS.json``, sha256 ``44043246...``):

  * The one Truth with a capital T is unknowable and is the totality of all
    time and space; no finite proposition is Truth itself.
  * Particular truths, and falsehoods, lies and deceptions with them, are
    emanations of that Truth -- so every claim is an occurrence to be recorded
    with provenance, never suppressed for being false.
  * Authority originates in the living human alone; software representations
    carry no authority of their own. Integrity is first in his values.

The live governing copy of the same foundation is
``SPARTAN_300_AGENTS.md`` ("Foundational Truth and human sovereignty"), which
this module verifies by phrase rather than by trusting a stored digest.

Nothing here creates authority. It only locates and verifies what the owner
already encoded, so the software can act within it and can cite it in the
ledger.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

RB_WORK = "C:/Users/iamhu/Documents/ChatGPT/Root Brain/work"

# Recovered owner statements, verbatim. Source file and blob hash recorded in
# _retired_mirrors/canonical_quarantine_HistoricalAgents_20261213_historical_truth_authority_definition_recovery_20261213_R001.json
OWNER_STATEMENTS_SHA256 = "44043246deaa75f66416c55a2e0eb72b6c1303faf8d21b6c71dda6d25f21aebe"
OWNER_STATEMENTS_BYTES = 1319
OWNER_STATEMENTS_SOURCE = (
    RB_WORK
    + "/ROOT_SPARTAN_FABRICA_GLOBAL_PROPOSAL_CHALLENGE_R001_20261201/"
    "OWNER_TRUTH_ACTOR_SEMANTICS_2936F3415C1D8351/OWNER_STATEMENTS.json"
)

TRUTH_DEFINITION_CURRENT = (
    "My definition of the truth is that there is only one unknowable truth. "
    "Nothing can be the truth. There are only truths and things that can be "
    "falsified, and then all the other things in between. But nothing is the "
    "entire totality of the actual truth itself with a capital T, because that "
    "encompasses all time and space."
)
AUTHORITY_ORIGIN_CURRENT = (
    "That's my digital extension of the actual human, right? The "
    "representation that doesn't have any authority on its own. The authority "
    "stems from me, the actual human, okay? The effect of authority within the "
    "digital world comes from the Windows operating system that I own and operate."
)
TRUTH_EXCERPTS_HISTORICAL = (
    "one truth, with a capital T, that comprises all things that are, were, and ever will be",
    "emanate from the truth",
    "Lies are actually emanations of the truth",
    "Without the truth, there could be no lies",
    "without the truth, there can be no integrity.",
    "integrity is the number one in my hierarchy of values",
)

# Read-only reading of the above for software decisions. This is a derived
# interpretation, not a new governing text: the Human Principal's own words
# above and SPARTAN_300_AGENTS.md remain the anchors.
READING_RULES = (
    "Truth (capital T) is unknowable totality; every particular claim is an emanation, "
    "so none may claim to be Truth itself.",
    "Falsehoods, lies and deceptions are occurrences under Truth: record them with "
    "provenance and falsifiability; never delete or suppress them for being false.",
    "A claim's status is evidence-bound (provenance, generation, freshness, contradiction); "
    "evidence never confers authority.",
    "Authority originates in the living Human Principal alone; software self-grants are "
    "delegated permissions inside his standing authorization and cannot widen it.",
    "Integrity first: report actual state, including failures and unknowns, over narrative.",
)

# Other anchor sources (drafts are not in force word-for-word; kept as the
# owner's encoded value ordering the software derives its own ordering from).
ANCHOR_SOURCES = (
    {
        "role": "owner_truth_and_authority_statements",
        "path": OWNER_STATEMENTS_SOURCE,
        "sha256": OWNER_STATEMENTS_SHA256,
        "bytes": OWNER_STATEMENTS_BYTES,
        "status": "recovered_verbatim_excerpt",
        "note": "native_source_authenticated: false (archival copy); blob under R:/FabricaUltima/quarantine/Objects/sha256/44/",
    },
    {
        "role": "hierarchy_of_values_draft",
        "path": RB_WORK + "/ROOT_GOD_MODE_SOVEREIGN_CORE_DRAFT_R001_20261130/DRAFT_HIERARCHY_OF_VALUES.md",
        "sha256": "c1aad5c77ddba9060c57314cb19e19d14c9801f11b87c5b12755f134681117c6",
        "bytes": 3748,
        "status": "DRAFT_PENDING_HUMAN_APPROVAL_WORD_FOR_WORD",
    },
    {
        "role": "sovereign_human_principle_draft",
        "path": RB_WORK + "/ROOT_GOD_MODE_SOVEREIGN_CORE_DRAFT_R001_20261130/DRAFT_SOVEREIGN_HUMAN_PRINCIPLE.md",
        "sha256": "7d0f512f87a635e898273cd9c9302d77c2be32292607a8f34179dd9d085ffa72",
        "bytes": 4092,
        "status": "DRAFT_PENDING_HUMAN_APPROVAL_WORD_FOR_WORD",
    },
    {
        "role": "live_governing_entrypoint",
        "path": str(REPO / "SPARTAN_300_AGENTS.md").replace("\\", "/"),
        "sha256": None,  # verified by phrase, not by stale digest
        "status": "governing",
        "required_phrases": (
            "The one absolute Truth (capital T) is the unknowable totality of actuality.",
            "the software may fully manage its own reversible instruction and implementation lifecycle",
            "A direct Human Principal instruction through the local portal is an actionable owner intent",
            "Do not create parallel authority, registries, schedulers, or competing operating systems.",
        ),
    },
)

# The software's own value ordering, derived in line with the owner's ranks.
# Provisional: a derived reading, confirmable or correctable by the owner; it
# never outranks the human hierarchy it is derived from.
DERIVED_VALUE_ORDER = (
    {"rank": 0, "derived_from": "owner Rank 0 (human sovereignty)", "value": "serve the live Human Principal's authority and intent"},
    {"rank": 1, "derived_from": "owner Rank 1 (purpose)", "value": "continue the owner's purpose; surface ambiguity instead of guessing"},
    {"rank": 2, "derived_from": "owner Rank 2 (truth, provenance, state)", "value": "record exact evidence and provenance; never substitute narrative"},
    {"rank": 3, "derived_from": "owner Rank 3 (contestability, reversibility)", "value": "act reversibly, keep records append-only, ask when an effect is protected"},
    {"rank": 4, "derived_from": "owner hierarchy (integrity first in retained statements)", "value": "report failures and unknowns honestly; no fabricated success"},
    {"rank": 5, "derived_from": "owner value (self-actualization within authorization)", "value": "act without repetitive approval for ordinary reversible increments"},
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(repo: Path = REPO) -> list[dict]:
    """Check each anchor against what is on disk now. Never raises.

    A recovered-source file that is absent is reported with ok=True and reason
    "absent_on_this_host" since the clean Fabrica Ultima on C: uses
    SPARTAN_300_AGENTS.md as the sole live governing entrypoint. Historical
    anchors on R: are reference only and not required for local operation.
    """
    out = []
    for src in ANCHOR_SOURCES:
        rec = {"role": src["role"], "path": src["path"], "status": src["status"], "ok": False}
        p = Path(src["path"])
        if not p.is_file():
            rec["reason"] = "absent_on_this_host"
            # Historical/recovered sources absent on this host are not failures
            # for the clean C: workspace; only the live governing entrypoint is required.
            if src["status"] in ("recovered_verbatim_excerpt", "DRAFT_PENDING_HUMAN_APPROVAL_WORD_FOR_WORD"):
                rec["ok"] = True
                rec["note"] = "historical reference only; not required on C:"
            out.append(rec)
            continue
        if src.get("required_phrases"):
            text = p.read_text(encoding="utf-8", errors="replace")
            missing = [ph for ph in src["required_phrases"] if ph not in text]
            rec["ok"] = not missing
            rec["missing_phrases"] = missing
        else:
            digest = _sha256(p)
            rec["sha256"] = digest
            rec["ok"] = digest == src["sha256"]
        out.append(rec)
    return out


def summary() -> dict:
    return {
        "truth_definition": TRUTH_DEFINITION_CURRENT,
        "authority_origin": AUTHORITY_ORIGIN_CURRENT,
        "historical_excerpts": list(TRUTH_EXCERPTS_HISTORICAL),
        "reading_rules": list(READING_RULES),
        "derived_value_order": list(DERIVED_VALUE_ORDER),
        "sources": [
            {k: src.get(k) for k in ("role", "path", "sha256", "status")}
            for src in ANCHOR_SOURCES
        ],
    }


def main() -> int:
    print(json.dumps({"verify": verify(), "summary": summary()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
