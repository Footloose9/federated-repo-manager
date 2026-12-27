"""Quorum verification for one round of the bifurcated mutual witness.

A round is accepted only if every one of these holds (fail-closed):
  1. each bundle's checkpoint verifies under its enrolled witness key at its
     own sequence number, and its payload digests to payload_digest;
  2. every checkpoint and cosignature carries the expected one-time challenge;
  3. no vertex appears twice in the round;
  4. each checkpoint extends the caller's stored head for that vertex
     (rollback / fork / replay refused);
  5. the bundles cover at least `threshold` distinct fault domains as
     recorded in the root-signed registry, and at least
     `min_hardware_domains` of those domains are all-hardware domains (a fault
     domain that mixes a hardware and a software key, e.g. the laptop's
     software key plus its TPM key, is ONE physical host and counts as a
     software domain only -- hardware is counted per physical host, never per
     key); when fewer than 3 hardware domains are present, the neutral vertex
     "pi5" must be one of them (`neutral_witness_required:pi5`) -- for the
     legacy single tier this applies when min_hardware_domains >= 2;
     with `tier="tier1"` (routine refresh) the registry's tier1_threshold /
     tier1_min_hardware_domains apply and the phone is optional;
     with `tier="tier2"` (high-risk protected effects) the main threshold
     applies and the owner phone MUST be present as a hardware-rooted witness
     (`phone_witness_required:tier2`);
     with `tier="tier_local"` (protected local effects) the same main
     threshold and hardware floor apply, but the owner phone is optional; the
     neutral pi5 witness still anchors hardware when fewer than 3 hardware
     domains are present, so the laptop and Pi enforce without the phone;
  6. every bundle is cosigned in this round by another bundle's vertex from
     a different fault domain, and the cosignature names this exact signed
     checkpoint (digest, vertex, seq) and that cosigner's own seq this round.
     Cosignatures from the same fault domain are ignored, never counted.
  7. when policy.require_hw_endorsement is true, every hardware-rooted
     checkpoint and every counted hardware-rooted cosignature must carry a
     verified hardware endorsement.

`state` is only mutated when the whole round is approved and `commit=True`.
"""
from dataclasses import dataclass

from .canonical import digest
from .checkpoint import (checkpoint_digest, is_challenge, verify_checkpoint,
                         verify_cosignature)
from .errors import (ChallengeMismatch, CosignatureInvalid, CosignatureMissing,
                     DuplicateVertex, QuorumNotMet, TypeValidationError)

BUNDLE_KEYS = {"checkpoint", "payload", "cosignatures"}
NEUTRAL_VERTEX = "pi5"


@dataclass(frozen=True)
class QuorumRound:
    challenge: str
    approved: bool
    vertices: tuple
    domains: tuple
    hardware_domains: tuple
    round_digest: str
    tier: str = None


TIERS = (None, "tier1", "tier2", "tier_local")


def verify_quorum(reg, challenge, bundles, state=None, commit=False, tier=None) -> QuorumRound:
    if not is_challenge(challenge):
        raise TypeValidationError("round_challenge")
    if type(bundles) not in (list, tuple) or not bundles:
        raise TypeValidationError("round_bundles")
    if commit and state is None:
        raise TypeValidationError("commit_without_state")
    if tier not in TIERS:
        raise TypeValidationError("round_tier")

    views = {}
    digests = {}
    pairs = []
    for b in bundles:
        if type(b) is not dict or set(b) != BUNDLE_KEYS:
            raise TypeValidationError("bundle_fields")
        if type(b["cosignatures"]) not in (list, tuple):
            raise TypeValidationError("bundle_cosignatures")
        view = verify_checkpoint(reg, b["checkpoint"], b["payload"])
        if view.challenge != challenge:
            raise ChallengeMismatch(view.vertex)
        if view.vertex in views:
            raise DuplicateVertex(view.vertex)
        if state is not None:
            state.check_extends(view.vertex, b["checkpoint"], view.digest)
        views[view.vertex] = view
        digests[view.vertex] = view.digest
        pairs.append((b, view))

    domains = {}
    for v, view in views.items():
        domains.setdefault(view.fault_domain, []).append(v)
    hw_domains = sorted(d for d in domains if reg.domain_root_type(d) == "hardware")

    thr, min_hw, phone_required = reg.policy.tier_limits(tier)
    if len(domains) < thr:
        raise QuorumNotMet("domains=%d<threshold=%d" % (len(domains), thr))
    if len(hw_domains) < min_hw:
        raise QuorumNotMet("hardware_domains=%d<required=%d" % (
            len(hw_domains), min_hw))
    if phone_required:
        pv = views.get("phone")
        if pv is None or pv.root_type != "hardware" or pv.fault_domain != "phone":
            raise QuorumNotMet("phone_witness_required:tier2")
    if (tier is not None or min_hw >= 2) and len(hw_domains) < 3:
        hw_vertices = {v for d in hw_domains for v in domains[d]}
        if NEUTRAL_VERTEX not in hw_vertices:
            raise QuorumNotMet("neutral_witness_required:" + NEUTRAL_VERTEX)
    if reg.policy.require_hw_endorsement:
        missing = sorted(v for v, view in views.items()
                         if view.root_type == "hardware" and not view.hardware_endorsed)
        if missing:
            raise QuorumNotMet("hardware_endorsement_missing:" + ",".join(missing))

    for b, view in pairs:
        seen = {}
        for cs in b["cosignatures"]:
            cv = verify_cosignature(reg, cs, challenge)
            if cv.vertex == view.vertex:
                raise CosignatureInvalid("self_cosignature:" + cv.vertex)
            if cv.target_digest != view.digest or cv.target_vertex != view.vertex \
                    or cv.target_seq != view.seq:
                raise CosignatureInvalid("target_mismatch:" + cv.vertex)
            other = views.get(cv.vertex)
            if other is None:
                raise CosignatureInvalid("cosigner_not_in_round:" + cv.vertex)
            if cv.seq != other.seq:
                raise CosignatureInvalid("cosigner_seq_mismatch:" + cv.vertex)
            if cv.fault_domain == view.fault_domain:
                # Co-located witnesses cannot vouch for each other: the
                # cosignature is well-formed but proves nothing, so it is
                # ignored rather than counted.
                continue
            if (reg.policy.require_hw_endorsement and cv.root_type == "hardware"
                    and not cv.hardware_endorsed):
                raise QuorumNotMet("cosig_hardware_endorsement_missing:" + cv.vertex)
            if seen.setdefault(cv.vertex, cv.target_digest) != cv.target_digest:
                raise CosignatureInvalid("ambiguous_cosignature:" + cv.vertex)
        if not seen:
            raise CosignatureMissing(view.vertex)

    round_body = {
        "challenge": challenge,
        "vertices": [{"vertex": v, "seq": views[v].seq, "digest": views[v].digest}
                     for v in sorted(views)],
    }
    round_digest = digest(round_body)

    if commit and state is not None:
        for b, view in pairs:
            state.commit(view.vertex, b["checkpoint"], view.digest)

    return QuorumRound(
        challenge=challenge, approved=True, vertices=tuple(sorted(views)),
        domains=tuple(sorted(domains)), hardware_domains=tuple(hw_domains),
        round_digest=round_digest, tier=tier)


def make_bundle(checkpoint: dict, payload, cosignatures) -> dict:
    return {"checkpoint": checkpoint, "payload": payload,
            "cosignatures": list(cosignatures)}
