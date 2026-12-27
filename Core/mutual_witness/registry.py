"""Root-signed registry: the single source of truth for which witness key
belongs to which vertex, which fault domain that vertex lives in, and what
kind of root of trust that domain has.

Closes R021 W1 and R022 S1/S2/S5:
  * the verifier passes the root public key out of band (`root_pub_raw`);
    the registry never names its own trust anchor,
  * `fault_domain` and `root_type` exist only inside the root signature;
    checkpoints carry no domain field to forge,
  * witness keys are bound to a window of that witness's own sequence
    numbers, and a rotation must be countersigned by the outgoing key.
"""
from dataclasses import dataclass

from . import crypto
from .canonical import digest
from .errors import KeyWindowViolation, RegistryInvalid, SignatureInvalid

REGISTRY_SCHEMA = "mw/registry/v1"
REGISTRY_V2_SCHEMA = "mw/registry/v2"
ROOT_TYPES = ("hardware", "software")

_TOP = {"schema", "policy", "witnesses", "sig"}
_TOP_V2 = {"schema", "epoch", "policy", "witnesses", "root_sigs"}
_POLICY = {"threshold", "min_hardware_domains", "require_hw_endorsement"}
# Tier declarations (P1): Tier-2 is the protected-action barrier and requires the
# owner phone; Tier-1 is routine refresh and may run laptop + pi5 without it.
_TIER_KEYS = {"tier1_threshold", "tier1_min_hardware_domains", "tier2_require_phone"}
_POLICY_TIERED = _POLICY | _TIER_KEYS


@dataclass(frozen=True)
class RootAnchor:
    """Out-of-band trust anchor: authorized root keys and signing threshold.

    In v2 a registry is valid only when at least ``threshold`` distinct keys
    from ``pub_raws`` sign the exact unsigned registry.  The anchor is supplied
    by the verifier, never named by the registry itself.
    """
    pub_raws: tuple
    threshold: int

    def __post_init__(self):
        if type(self.pub_raws) is not tuple or not self.pub_raws:
            raise RegistryInvalid("root_anchor_keys")
        if any(type(k) is not bytes or len(k) != 32 for k in self.pub_raws):
            raise RegistryInvalid("root_anchor_key_format")
        if len(set(self.pub_raws)) != len(self.pub_raws):
            raise RegistryInvalid("root_anchor_duplicate_key")
        if type(self.threshold) is not int or not 1 <= self.threshold <= len(self.pub_raws):
            raise RegistryInvalid("root_anchor_threshold")

    def key_ids(self):
        return {crypto.key_id(k) for k in self.pub_raws}
_WITNESS_LEGACY = {"key_id", "pub", "vertex", "fault_domain", "root_type",
                   "evidence_digest", "valid_seq_from", "valid_seq_to",
                   "supersedes", "prev_sig"}
_WITNESS = _WITNESS_LEGACY | {"hw_pub", "hw_alg", "hw_enforced_from_seq"}
HW_ALGS = ("p256-sha256",)


def _hw_fields(w):
    if len(w) == len(_WITNESS_LEGACY):
        return None, None, None
    return w["hw_pub"], w["hw_alg"], w["hw_enforced_from_seq"]


def _is_int(v):
    return type(v) is int


def _is_text(v, limit=64):
    return type(v) is str and 0 < len(v) <= limit and v.isascii() and v.isprintable()


@dataclass(frozen=True)
class WitnessRecord:
    key_id: str
    pub_raw: bytes
    vertex: str
    fault_domain: str
    root_type: str
    evidence_digest: object  # str | None
    valid_seq_from: int
    valid_seq_to: object  # int | None
    supersedes: object  # str | None
    prev_sig: object  # str | None
    hw_pub: object = None  # SEC1 uncompressed P-256 hex | None
    hw_alg: object = None  # "p256-sha256" | None
    hw_enforced_from_seq: object = None  # int | None

    def covers(self, seq: int) -> bool:
        return self.valid_seq_from <= seq and (self.valid_seq_to is None or seq <= self.valid_seq_to)

    def hw_required(self, seq: int) -> bool:
        return (self.hw_pub is not None and self.hw_enforced_from_seq is not None
                and seq >= self.hw_enforced_from_seq)


@dataclass(frozen=True)
class Policy:
    threshold: int
    min_hardware_domains: int
    require_hw_endorsement: bool = False
    tier1_threshold: int = None
    tier1_min_hardware_domains: int = None
    tier2_require_phone: bool = None

    def tier_limits(self, tier):
        """Return (threshold, min_hardware_domains, phone_required) for a tier.

        tier None keeps the historical single-tier reading of the policy.
        """
        if tier == "tier1":
            thr = self.tier1_threshold if self.tier1_threshold is not None else self.threshold
            hw = self.tier1_min_hardware_domains
            if hw is None:
                hw = min(1, self.min_hardware_domains)
            return thr, hw, False
        if tier == "tier2":
            return self.threshold, self.min_hardware_domains, True
        if tier == "tier_local":
            # Non-phone protected-local tier: same main threshold and hardware
            # floor as tier2, but the owner phone is not required. The neutral
            # pi5 witness remains mandatory when fewer than 3 hardware domains
            # are present, so laptop + Pi enforce protected local effects.
            return self.threshold, self.min_hardware_domains, False
        return self.threshold, self.min_hardware_domains, False


class Registry:
    def __init__(self, unsigned: dict, records, policy, epoch: int = 0):
        self.unsigned = unsigned
        self.digest = digest(unsigned)
        self.records = tuple(records)
        self.policy = policy
        self.epoch = epoch
        self.by_key_id = {r.key_id: r for r in records}
        self.by_vertex = {}
        for r in records:
            self.by_vertex.setdefault(r.vertex, []).append(r)
        for v in self.by_vertex:
            self.by_vertex[v].sort(key=lambda r: r.valid_seq_from)

    # -- lookups -----------------------------------------------------------
    def witness_for(self, vertex: str, key_id: str, seq: int) -> WitnessRecord:
        rec = self.by_key_id.get(key_id)
        if rec is None:
            from .errors import UnknownKey
            raise UnknownKey(key_id)
        if rec.vertex != vertex:
            raise RegistryInvalid("key_vertex_mismatch")
        if not rec.covers(seq):
            raise KeyWindowViolation("%s@%s not in [%s,%s]" % (
                vertex, seq, rec.valid_seq_from, rec.valid_seq_to))
        return rec

    def domain_of(self, vertex: str) -> str:
        return self.by_vertex[vertex][0].fault_domain

    def root_type_of(self, vertex: str) -> str:
        return self.by_vertex[vertex][0].root_type

    def vertices(self):
        return sorted(self.by_vertex)

    def domains(self):
        return sorted({r.fault_domain for r in self.records})

    def domain_root_type(self, domain: str) -> str:
        """A fault domain is a hardware domain only if every record in it is
        hardware-rooted.  A domain that mixes a hardware key with a software
        key (the laptop: software vertex + TPM vertex) is one physical host and
        counts as a single software domain, never as hardware."""
        kinds = {r.root_type for r in self.records if r.fault_domain == domain}
        return "hardware" if kinds == {"hardware"} else "software"

    def hardware_domains(self):
        return sorted(d for d in self.domains() if self.domain_root_type(d) == "hardware")


def _validate_record(w, by_key_id, seen_vertices, require_hw_endorsement=False):
    if type(w) is not dict or set(w) not in (_WITNESS, _WITNESS_LEGACY):
        raise RegistryInvalid("witness_fields")
    if not crypto.is_hex(w["key_id"], 32) or not crypto.is_hex(w["pub"], 64):
        raise RegistryInvalid("witness_hex")
    if crypto.key_id(bytes.fromhex(w["pub"])) != w["key_id"]:
        raise RegistryInvalid("key_id_mismatch")
    if not _is_text(w["vertex"]) or not _is_text(w["fault_domain"]):
        raise RegistryInvalid("witness_text")
    if w["root_type"] not in ROOT_TYPES:
        raise RegistryInvalid("root_type")
    if w["root_type"] == "hardware" and not crypto.is_hex(w["evidence_digest"], 64):
        raise RegistryInvalid("hardware_evidence_digest_required")
    if w["evidence_digest"] is not None and not crypto.is_hex(w["evidence_digest"], 64):
        raise RegistryInvalid("evidence_digest_hex")
    if not _is_int(w["valid_seq_from"]) or w["valid_seq_from"] < 1:
        raise RegistryInvalid("valid_seq_from")
    if w["valid_seq_to"] is not None and (
            not _is_int(w["valid_seq_to"]) or w["valid_seq_to"] < w["valid_seq_from"]):
        raise RegistryInvalid("valid_seq_to")
    hw_pub, hw_alg, hw_from = _hw_fields(w)
    if require_hw_endorsement and w["root_type"] == "hardware" and hw_pub is None:
        raise RegistryInvalid("hardware_root_requires_hw_pub")
    if hw_pub is not None or hw_alg is not None or hw_from is not None:
        if hw_pub is None or hw_alg is None or hw_from is None:
            raise RegistryInvalid("hw_fields_partial")
        if w["root_type"] != "hardware":
            raise RegistryInvalid("hw_requires_hardware_root")
        if hw_alg not in HW_ALGS or not crypto.valid_p256_pub(hw_pub):
            raise RegistryInvalid("hw_pub_or_alg")
        if not _is_int(hw_from) or hw_from < w["valid_seq_from"]:
            raise RegistryInvalid("hw_enforced_from_seq")
        if w["valid_seq_to"] is not None and hw_from > w["valid_seq_to"]:
            raise RegistryInvalid("hw_enforced_after_window")
    if w["supersedes"] is None:
        if w["prev_sig"] is not None:
            raise RegistryInvalid("prev_sig_without_supersedes")
    else:
        if not crypto.is_hex(w["supersedes"], 32) or not crypto.is_hex(w["prev_sig"], 128):
            raise RegistryInvalid("rotation_fields")
        old = by_key_id.get(w["supersedes"])
        if old is None:
            raise RegistryInvalid("supersedes_unknown")
        if old.vertex != w["vertex"]:
            raise RegistryInvalid("rotation_crosses_vertex")
        unsigned = {k: v for k, v in w.items() if k != "prev_sig"}
        try:
            crypto.verify_object(old.pub_raw, "key-rotation", unsigned, w["prev_sig"])
        except SignatureInvalid:
            raise RegistryInvalid("rotation_not_countersigned_by_outgoing_key")

    # sequence windows of one vertex must tile 1..N without gaps or overlaps
    chain = seen_vertices.setdefault(w["vertex"], [])
    chain.append(w)


def _verify_root_authorization(reg, root_pub_raw, root_anchor):
    if reg["schema"] == REGISTRY_SCHEMA:
        if type(reg) is not dict or set(reg) != _TOP:
            raise RegistryInvalid("top_level_fields")
        if type(root_pub_raw) is not bytes or len(root_pub_raw) != 32:
            raise RegistryInvalid("root_pub")
        unsigned = {k: v for k, v in reg.items() if k != "sig"}
        try:
            crypto.verify_object(root_pub_raw, "registry", unsigned, reg["sig"])
        except SignatureInvalid:
            raise RegistryInvalid("root_signature")
        return unsigned, 0
    if reg["schema"] == REGISTRY_V2_SCHEMA:
        if type(reg) is not dict or set(reg) != _TOP_V2:
            raise RegistryInvalid("top_level_fields")
        if not isinstance(root_anchor, RootAnchor):
            raise RegistryInvalid("root_anchor_required")
        if type(reg["epoch"]) is not int or reg["epoch"] < 0:
            raise RegistryInvalid("registry_epoch")
        sigs = reg["root_sigs"]
        if type(sigs) is not list or not sigs:
            raise RegistryInvalid("root_sigs")
        allowed = root_anchor.key_ids()
        seen = set()
        for item in sigs:
            if type(item) is not dict or set(item) != {"key_id", "sig"}:
                raise RegistryInvalid("root_sigs_fields")
            if not crypto.is_hex(item["key_id"], 32) or not crypto.is_hex(item["sig"], 128):
                raise RegistryInvalid("root_sigs_format")
            if item["key_id"] in seen:
                raise RegistryInvalid("root_sig_duplicate")
            if item["key_id"] not in allowed:
                raise RegistryInvalid("root_sig_unknown_key")
            seen.add(item["key_id"])
        if len(seen) < root_anchor.threshold:
            raise RegistryInvalid("root_threshold_not_met")
        unsigned = {k: v for k, v in reg.items() if k != "root_sigs"}
        key_by_id = {crypto.key_id(k): k for k in root_anchor.pub_raws}
        for item in sigs:
            try:
                crypto.verify_object(key_by_id[item["key_id"]], "registry", unsigned, item["sig"])
            except SignatureInvalid:
                raise RegistryInvalid("root_signature")
        return unsigned, reg["epoch"]
    raise RegistryInvalid("schema")


def parse_registry(reg, root_pub_raw: bytes = None, *,
                   root_anchor: RootAnchor = None,
                   minimum_epoch: int = None,
                   minimum_hw_domains: int = None,
                   require_hw_endorsement: bool = None,
                   minimum_tier1_domains: int = None,
                   minimum_tier1_hw_domains: int = None,
                   require_phone_for_tier2: bool = None) -> Registry:
    """Verify a registry under an out-of-band root anchor and policy floor.

    ``minimum_epoch`` and the two policy floor arguments model the verifier's
    ratchet state: once a newer registry or stricter policy has been observed,
    an older or weaker document is rejected even if validly root-signed.  A
    threshold of distinct v2 root keys is required to author a v2 registry, so
    one compromised custodian cannot lower the enforcement floor.
    """
    if type(reg) is not dict or reg.get("schema") not in (REGISTRY_SCHEMA, REGISTRY_V2_SCHEMA):
        raise RegistryInvalid("schema")
    unsigned, epoch = _verify_root_authorization(reg, root_pub_raw, root_anchor)

    pol = reg["policy"]
    if type(pol) is not dict or set(pol) not in (
            _POLICY - {"require_hw_endorsement"}, _POLICY, _POLICY_TIERED):
        raise RegistryInvalid("policy_fields")
    tiered = set(pol) == _POLICY_TIERED
    req = pol.get("require_hw_endorsement", False)
    if type(req) is not bool:
        raise RegistryInvalid("policy_types")
    if not (_is_int(pol["threshold"]) and _is_int(pol["min_hardware_domains"])):
        raise RegistryInvalid("policy_types")
    threshold, hw = pol["threshold"], pol["min_hardware_domains"]
    if threshold < 1 or hw < 0 or hw > threshold:
        raise RegistryInvalid("policy_range")
    t1thr = t1hw = t2phone = None
    if tiered:
        t1thr, t1hw = pol["tier1_threshold"], pol["tier1_min_hardware_domains"]
        t2phone = pol["tier2_require_phone"]
        if type(t2phone) is not bool:
            raise RegistryInvalid("policy_types")
        if not (_is_int(t1thr) and _is_int(t1hw)):
            raise RegistryInvalid("policy_types")
        if not (1 <= t1thr <= threshold) or not (0 <= t1hw <= min(t1thr, hw)):
            raise RegistryInvalid("policy_range_tier1")

    # Verifier-pinned floors: the registry cannot lower these by its own sig.
    if minimum_epoch is not None:
        if type(minimum_epoch) is not int or minimum_epoch < 0:
            raise RegistryInvalid("minimum_epoch_argument")
        if epoch < minimum_epoch:
            raise RegistryInvalid("registry_epoch_below_floor")
    if minimum_hw_domains is not None:
        if type(minimum_hw_domains) is not int or minimum_hw_domains < 0:
            raise RegistryInvalid("minimum_hw_domains_argument")
        if hw < minimum_hw_domains:
            raise RegistryInvalid("policy_ratchet_min_hardware_domains")
    if require_hw_endorsement is not None:
        if type(require_hw_endorsement) is not bool:
            raise RegistryInvalid("require_hw_endorsement_argument")
        if require_hw_endorsement and not req:
            raise RegistryInvalid("policy_ratchet_require_hw_endorsement")
    if require_phone_for_tier2 is not None:
        if type(require_phone_for_tier2) is not bool:
            raise RegistryInvalid("require_phone_for_tier2_argument")
        if require_phone_for_tier2 and not tiered:
            raise RegistryInvalid("policy_ratchet_require_phone_for_tier2")
        if require_phone_for_tier2 and not t2phone:
            raise RegistryInvalid("policy_ratchet_require_phone_for_tier2")
    if tiered:
        # Cannot lower the tier floors once any tiered registry is observed.
        if minimum_tier1_domains is not None:
            if type(minimum_tier1_domains) is not int or minimum_tier1_domains < 0:
                raise RegistryInvalid("minimum_tier1_domains_argument")
            if t1thr < minimum_tier1_domains:
                raise RegistryInvalid("policy_ratchet_tier1_threshold")
        if minimum_tier1_hw_domains is not None:
            if type(minimum_tier1_hw_domains) is not int or minimum_tier1_hw_domains < 0:
                raise RegistryInvalid("minimum_tier1_hw_domains_argument")
            if t1hw < minimum_tier1_hw_domains:
                raise RegistryInvalid("policy_ratchet_tier1_hw_domains")

    ws = reg["witnesses"]
    if type(ws) is not list or not ws:
        raise RegistryInvalid("witnesses_list")
    records = []
    by_key_id = {}
    chains = {}
    for w in ws:
        _validate_record(w, by_key_id, chains, require_hw_endorsement=req)
        if w["key_id"] in by_key_id:
            raise RegistryInvalid("duplicate_key_id")
        rec = WitnessRecord(
            key_id=w["key_id"], pub_raw=bytes.fromhex(w["pub"]), vertex=w["vertex"],
            fault_domain=w["fault_domain"], root_type=w["root_type"],
            evidence_digest=w["evidence_digest"], valid_seq_from=w["valid_seq_from"],
            valid_seq_to=w["valid_seq_to"], supersedes=w["supersedes"],
            prev_sig=w["prev_sig"],
            hw_pub=_hw_fields(w)[0], hw_alg=_hw_fields(w)[1],
            hw_enforced_from_seq=_hw_fields(w)[2])
        records.append(rec)
        by_key_id[rec.key_id] = rec

    for vertex, chain in chains.items():
        chain.sort(key=lambda w: w["valid_seq_from"])
        if chain[0]["valid_seq_from"] != 1 or chain[0]["supersedes"] is not None:
            raise RegistryInvalid("chain_start:" + vertex)
        for prev, nxt in zip(chain, chain[1:]):
            if prev["valid_seq_to"] is None or nxt["valid_seq_from"] != prev["valid_seq_to"] + 1:
                raise RegistryInvalid("chain_window_gap:" + vertex)
            if nxt["supersedes"] != prev["key_id"]:
                raise RegistryInvalid("chain_supersedes:" + vertex)
        if chain[-1]["valid_seq_to"] is not None:
            # A closed final window means the vertex can no longer sign; legal.
            pass
        if len(chain) > 1 and chain[-1]["valid_seq_to"] is None and chain[-2]["valid_seq_to"] is None:
            raise RegistryInvalid("chain_overlap:" + vertex)

    # A tiered registry may place several vertices of one physical host in one
    # fault domain (laptop software key + laptop TPM key).  Mixed domains are
    # software-only for hardware counting: only an all-hardware domain counts
    # as a hardware domain.  Legacy registries stay strict.
    kinds = {}
    for r in records:
        kinds.setdefault(r.fault_domain, set()).add(r.root_type)
    if not tiered:
        for d, k in kinds.items():
            if len(k) > 1:
                raise RegistryInvalid("domain_root_type_mixed:" + d)
    hw_domains = {d for d, k in kinds.items() if k == {"hardware"}}

    domains = set(kinds)
    if threshold > len(domains):
        raise RegistryInvalid("threshold_exceeds_domains")
    if hw > len(hw_domains):
        raise RegistryInvalid("hardware_domains_insufficient")
    if tiered and t1thr > len(domains):
        raise RegistryInvalid("tier1_threshold_exceeds_domains")

    return Registry(unsigned, records,
                    Policy(threshold, hw, req, t1thr, t1hw, t2phone), epoch=epoch)


def build_registry(root_signer, policy: dict, entries) -> dict:
    """Owner-side helper: sign a registry from python entries.

    entries: iterable of dicts with keys
      signer, vertex, fault_domain, root_type, evidence_digest (or None),
      valid_seq_from, valid_seq_to, supersedes, prev_signer (or None)
    """
    witnesses = []
    for e in entries:
        signer = e["signer"]
        rec = {
            "key_id": signer.key_id,
            "pub": signer.pub_hex,
            "vertex": e["vertex"],
            "fault_domain": e["fault_domain"],
            "root_type": e["root_type"],
            "evidence_digest": e.get("evidence_digest"),
            "valid_seq_from": e["valid_seq_from"],
            "valid_seq_to": e.get("valid_seq_to"),
            "supersedes": e.get("supersedes"),
            "prev_sig": None,
            "hw_pub": e.get("hw_pub"),
            "hw_alg": e.get("hw_alg"),
            "hw_enforced_from_seq": e.get("hw_enforced_from_seq"),
        }
        if e.get("supersedes") is not None:
            prev_signer = e["prev_signer"]
            if prev_signer.key_id != e["supersedes"]:
                raise RegistryInvalid("prev_signer_mismatch")
            rec["prev_sig"] = prev_signer.sign_object(
                "key-rotation", {k: v for k, v in rec.items() if k != "prev_sig"})
        witnesses.append(rec)
    unsigned = {
        "schema": REGISTRY_SCHEMA,
        "policy": {k: v for k, v in (
            ("threshold", policy["threshold"]),
            ("min_hardware_domains", policy["min_hardware_domains"]),
            ("require_hw_endorsement", policy.get("require_hw_endorsement")),
            ("tier1_threshold", policy.get("tier1_threshold")),
            ("tier1_min_hardware_domains", policy.get("tier1_min_hardware_domains")),
            ("tier2_require_phone", policy.get("tier2_require_phone")),
        ) if v is not None},
        "witnesses": witnesses,
    }
    out = dict(unsigned)
    out["sig"] = root_signer.sign_object("registry", unsigned)
    return out


def _build_witness_entries(entries):
    witnesses = []
    for e in entries:
        signer = e["signer"]
        rec = {
            "key_id": signer.key_id,
            "pub": signer.pub_hex,
            "vertex": e["vertex"],
            "fault_domain": e["fault_domain"],
            "root_type": e["root_type"],
            "evidence_digest": e.get("evidence_digest"),
            "valid_seq_from": e["valid_seq_from"],
            "valid_seq_to": e.get("valid_seq_to"),
            "supersedes": e.get("supersedes"),
            "prev_sig": None,
            "hw_pub": e.get("hw_pub"),
            "hw_alg": e.get("hw_alg"),
            "hw_enforced_from_seq": e.get("hw_enforced_from_seq"),
        }
        if e.get("supersedes") is not None:
            prev_signer = e["prev_signer"]
            if prev_signer.key_id != e["supersedes"]:
                raise RegistryInvalid("prev_signer_mismatch")
            rec["prev_sig"] = prev_signer.sign_object(
                "key-rotation", {k: v for k, v in rec.items() if k != "prev_sig"})
        witnesses.append(rec)
    return witnesses


def build_threshold_registry(root_signers, root_threshold: int, epoch: int,
                              policy: dict, entries) -> dict:
    """Author a v2 registry requiring ``root_threshold`` of the root keys.

    This is a multi-signature threshold (k distinct custodial keys over the
    exact unsigned registry), not a Shamir-split single key.  Losing fewer than
    k custodians never blocks rotation; losing k is the assumed break point.
    """
    if type(root_signers) not in (list, tuple) or not root_signers:
        raise RegistryInvalid("root_signers")
    if type(root_threshold) is not int or not 1 <= root_threshold <= len(root_signers):
        raise RegistryInvalid("root_threshold")
    if type(epoch) is not int or epoch < 0:
        raise RegistryInvalid("registry_epoch")
    unsigned = {
        "schema": REGISTRY_V2_SCHEMA,
        "epoch": epoch,
        "policy": {k: v for k, v in (
            ("threshold", policy["threshold"]),
            ("min_hardware_domains", policy["min_hardware_domains"]),
            ("require_hw_endorsement", policy.get("require_hw_endorsement")),
            ("tier1_threshold", policy.get("tier1_threshold")),
            ("tier1_min_hardware_domains", policy.get("tier1_min_hardware_domains")),
            ("tier2_require_phone", policy.get("tier2_require_phone")),
        ) if v is not None},
        "witnesses": _build_witness_entries(entries),
    }
    sigs = [{"key_id": s.key_id, "sig": s.sign_object("registry", unsigned)}
            for s in root_signers[:root_threshold]]
    out = dict(unsigned)
    out["root_sigs"] = sorted(sigs, key=lambda x: x["key_id"])
    return out
