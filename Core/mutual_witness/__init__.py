"""Bifurcated mutual witness — M1 clean core (no I/O, no hardware, no network).

Public surface:
    canonical   -> RFC 8785-subset canonical JSON + digests
    crypto      -> Ed25519 with domain separation, strict hex
    registry    -> root-signed enrolment of vertices, fault domains, key windows
    checkpoint  -> signed checkpoints, cosignatures, strict verification
    state       -> LedgerState anti-rollback memory (+ atomic file save)
    quorum      -> verify_quorum: k domains, hardware floor, mutual cosigning
    errors      -> closed typed error codes
"""
from .canonical import canonical_bytes, canonical_str, digest, digest_bytes  # noqa: F401
from .checkpoint import (CheckpointView, CosigView, checkpoint_digest,  # noqa: F401
                         make_checkpoint, make_cosignature, verify_checkpoint,
                         verify_cosignature)
from .crypto import Signer, key_id, verify_object  # noqa: F401
from .errors import WitnessError  # noqa: F401
from .quorum import QuorumRound, make_bundle, verify_quorum  # noqa: F401
from .registry import Registry, build_registry, parse_registry  # noqa: F401
from .state import LedgerState  # noqa: F401
from .safeio import (EvidenceRefused, parse_os_release, safe_read,  # noqa: F401
                     open_pinned_tool, run_pinned_tool)
from .bootconfig import parse_boot_config  # noqa: F401
from .evidence import (collect_readonly_evidence, verify_evidence_bundle,  # noqa: F401
                       evidence_bundle_digest)
from .receipts import (make_receipt, verify_receipt,  # noqa: F401
                       collector_implementation_digest,
                       make_milestone_receipt, verify_milestone_receipt)
from .c2sp import (c2sp_checkpoint_body, parse_c2sp_checkpoint,  # noqa: F401
                   make_c2sp_cosignature, make_c2sp_note, verify_c2sp_note,
                   c2sp_vkey, c2sp_key_id)
from .pairing import (enroll_pair, build_pair_bundles, commit_pair_round,  # noqa: F401
                      pair_round, emit_pair_c2sp)

__all__ = [
    "canonical_bytes", "canonical_str", "digest", "digest_bytes",
    "Signer", "key_id", "verify_object",
    "build_registry", "parse_registry", "Registry",
    "make_checkpoint", "verify_checkpoint", "make_cosignature",
    "verify_cosignature", "checkpoint_digest", "CheckpointView", "CosigView",
    "LedgerState", "make_bundle", "verify_quorum", "QuorumRound",
    "WitnessError",
    "EvidenceRefused", "parse_os_release", "safe_read", "open_pinned_tool",
    "run_pinned_tool", "parse_boot_config",
    "collect_readonly_evidence", "verify_evidence_bundle",
    "evidence_bundle_digest",
    "make_receipt", "verify_receipt", "collector_implementation_digest",
    "make_milestone_receipt", "verify_milestone_receipt",
    "c2sp_checkpoint_body", "parse_c2sp_checkpoint", "make_c2sp_cosignature",
    "make_c2sp_note", "verify_c2sp_note", "c2sp_vkey", "c2sp_key_id",
    "enroll_pair", "build_pair_bundles", "commit_pair_round", "pair_round",
    "emit_pair_c2sp",
]
