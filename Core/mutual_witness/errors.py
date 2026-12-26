"""Typed, closed error codes for the mutual-witness core (M1).

Every refusal is a typed exception with a stable machine code. No free-text
verdict strings (see R022 finding K3).
"""


class WitnessError(Exception):
    code = "WITNESS_ERROR"

    def __init__(self, detail=""):
        self.detail = str(detail)
        super().__init__(self.code + (":" + self.detail if self.detail else ""))


class CanonicalError(WitnessError):
    code = "CANONICAL_REFUSED"


class TypeValidationError(WitnessError):
    code = "TYPE_VALIDATION_REFUSED"


class SignatureInvalid(WitnessError):
    code = "SIGNATURE_INVALID"


class RegistryInvalid(WitnessError):
    code = "REGISTRY_INVALID"


class UnknownKey(WitnessError):
    code = "UNKNOWN_KEY"


class KeyWindowViolation(WitnessError):
    code = "KEY_WINDOW_VIOLATION"


class ChallengeMismatch(WitnessError):
    code = "CHALLENGE_MISMATCH"


class RollbackError(WitnessError):
    code = "ROLLBACK_DETECTED"


class ForkError(WitnessError):
    code = "FORK_DETECTED"


class DuplicateVertex(WitnessError):
    code = "DUPLICATE_VERTEX"


class CosignatureInvalid(WitnessError):
    code = "COSIGNATURE_INVALID"


class CosignatureMissing(WitnessError):
    code = "COSIGNATURE_MISSING"


class QuorumNotMet(WitnessError):
    code = "QUORUM_NOT_MET"


class DigestMismatch(WitnessError):
    code = "DIGEST_MISMATCH"


class StateInvalid(WitnessError):
    code = "STATE_INVALID"


class WrongVertex(WitnessError):
    code = "WRONG_VERTEX"


ALL_CODES = sorted(
    v.code for v in list(globals().values())
    if isinstance(v, type) and issubclass(v, WitnessError) and v is not WitnessError
)
