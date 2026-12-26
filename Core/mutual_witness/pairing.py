"""M4: wire the two witnesses (Pi 5 + TPM, laptop) as enrolled fault domains.

Builds the owner-signed registry for the pair, produces a mutually cosigned
round at the next sequence numbers, verifies it against every side's
anti-rollback state before committing anywhere, and emits the C2SP wire
notes for the same round.  No hardware or network access happens here.
"""
from . import crypto
from .c2sp import emit_c2sp_round
from .checkpoint import checkpoint_digest, make_checkpoint, make_cosignature
from .errors import TypeValidationError, WitnessError
from .quorum import make_bundle, verify_quorum
from .registry import build_registry, parse_registry

PAIR_VERTICES = ("pi5", "laptop")
PAIR_POLICY = {"threshold": 2, "min_hardware_domains": 1}
DOMAINS = {"pi5": "pi5-tpm", "laptop": "laptop-host"}


class PairError(WitnessError):
    code = "PAIR_INVALID"


def _refuse(detail):
    raise PairError(detail)


def enroll_pair(root_signer, pi_signer, laptop_signer, *,
                pi_evidence_digest, laptop_evidence_digest=None,
                laptop_root_type="software", policy=None):
    """Sign and parse the two-domain registry.

    Pi 5 is always a hardware-rooted domain. The laptop may be
    "hardware" (then laptop_evidence_digest is mandatory) or "software".
    """
    if laptop_root_type not in ("hardware", "software"):
        _refuse("laptop_root_type")
    if policy is None:
        policy = dict(PAIR_POLICY)
    entries = [{
        "signer": pi_signer, "vertex": "pi5",
        "fault_domain": DOMAINS["pi5"], "root_type": "hardware",
        "evidence_digest": pi_evidence_digest,
        "valid_seq_from": 1, "valid_seq_to": None,
    }, {
        "signer": laptop_signer, "vertex": "laptop",
        "fault_domain": DOMAINS["laptop"], "root_type": laptop_root_type,
        "evidence_digest": laptop_evidence_digest,
        "valid_seq_from": 1, "valid_seq_to": None,
    }]
    reg = build_registry(root_signer, policy, entries)
    parsed = parse_registry(reg, root_signer.pub_raw)
    return reg, parsed


def _next(state, vertex):
    head = state.head(vertex)
    return head.seq + 1, head.digest


def build_pair_bundles(reg, pi_signer, laptop_signer, state, challenge,
                       pi_payload, laptop_payload, issued_utc):
    """Create next-seq checkpoints and mutual cosignatures (no commit)."""
    pi_seq, pi_prev = _next(state, "pi5")
    lap_seq, lap_prev = _next(state, "laptop")
    cp_pi = make_checkpoint(pi_signer, "pi5", pi_seq, pi_prev, pi_payload,
                            challenge, issued_utc)
    cp_lap = make_checkpoint(laptop_signer, "laptop", lap_seq, lap_prev,
                             laptop_payload, challenge, issued_utc)
    cs_lap_for_pi = make_cosignature(laptop_signer, "laptop", lap_seq, cp_pi,
                                     challenge, issued_utc)
    cs_pi_for_lap = make_cosignature(pi_signer, "pi5", pi_seq, cp_lap,
                                     challenge, issued_utc)
    bundles = [
        make_bundle(cp_pi, pi_payload, [cs_lap_for_pi]),
        make_bundle(cp_lap, laptop_payload, [cs_pi_for_lap]),
    ]
    round_view = verify_quorum(reg, challenge, bundles, state=state, commit=False)
    return {"bundles": bundles, "round": round_view}


def commit_pair_round(reg, challenge, bundles, states):
    """Verify against every state, then commit only if all sides approve."""
    if type(states) not in (list, tuple) or not states:
        raise TypeValidationError("pair_states")
    views = []
    for state in states:
        views.append(verify_quorum(reg, challenge, bundles, state=state,
                                   commit=False))
    for state in states:
        for bundle in bundles:
            cp = bundle["checkpoint"]
            state.commit(cp["vertex"], cp, checkpoint_digest(cp))
    return views[0]


def pair_round(reg, pi_signer, laptop_signer, state, challenge,
               pi_payload, laptop_payload, issued_utc):
    built = build_pair_bundles(reg, pi_signer, laptop_signer, state, challenge,
                               pi_payload, laptop_payload, issued_utc)
    round_view = commit_pair_round(reg, challenge, built["bundles"], [state])
    return {"bundles": built["bundles"], "round": round_view}


def emit_pair_c2sp(bundles, pi_signer, laptop_signer, *, timestamp,
                   pi_name="pi5.root-m001.invalid",
                   laptop_name="laptop.root-m001.invalid"):
    signers = {"pi5": pi_signer, "laptop": laptop_signer}
    names = {"pi5": pi_name, "laptop": laptop_name}
    return emit_c2sp_round(bundles, signers, names, timestamp)
