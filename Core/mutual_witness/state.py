"""LedgerState: the anti-rollback memory, held outside the rolled-back medium.

For every witness vertex the state stores the last accepted (seq, digest).
A new checkpoint for that vertex must have seq strictly greater and its
`prev` must equal the stored digest; anything lower is a rollback, anything
equal with a different digest is a fork (R021 W2, R022 S3/S4).

This object is pure data + checks; persistence is an atomic local file
write of a strict schema.
"""
import json
import os
import tempfile
from dataclasses import dataclass

from . import crypto
from .errors import ForkError, RollbackError, StateInvalid, TypeValidationError

STATE_SCHEMA = "mw/state/v1"


@dataclass
class _Head:
    seq: int = 0
    digest: object = None  # str | None

    def to_dict(self):
        return {"seq": self.seq, "digest": self.digest}


class LedgerState:
    def __init__(self, heads=None):
        self.heads = dict(heads or {})
        for h in self.heads.values():
            _check_head(h)

    def head(self, vertex: str) -> _Head:
        return self.heads.get(vertex, _Head())

    def check_extends(self, vertex: str, cp: dict, cp_digest: str) -> None:
        """Refuse rollback/fork; does not mutate."""
        if type(cp) is not dict or type(cp.get("seq")) is not int:
            raise TypeValidationError("state_checkpoint")
        h = self.head(vertex)
        seq = cp["seq"]
        if seq < h.seq:
            raise RollbackError("%s:%d<%d" % (vertex, seq, h.seq))
        if seq == h.seq:
            if h.digest is not None and cp_digest == h.digest:
                raise RollbackError("%s:replayed_seq_%d" % (vertex, seq))
            if h.seq != 0:
                raise ForkError("%s:same_seq_%d_different_digest" % (vertex, seq))
            raise RollbackError("%s:seq_0" % vertex)
        if cp.get("prev") != h.digest:
            raise ForkError("%s:prev_%r!=%r" % (vertex, cp.get("prev"), h.digest))

    def commit(self, vertex: str, cp: dict, cp_digest: str) -> None:
        self.check_extends(vertex, cp, cp_digest)
        self.heads[vertex] = _Head(int(cp["seq"]), cp_digest)

    # -- strict serialisation ---------------------------------------------
    def to_dict(self) -> dict:
        return {"schema": STATE_SCHEMA,
                "heads": {v: h.to_dict() for v, h in sorted(self.heads.items())}}

    @classmethod
    def from_dict(cls, obj) -> "LedgerState":
        if type(obj) is not dict or set(obj) != {"schema", "heads"}:
            raise StateInvalid("fields")
        if obj["schema"] != STATE_SCHEMA:
            raise StateInvalid("schema")
        if type(obj["heads"]) is not dict:
            raise StateInvalid("heads")
        heads = {}
        for k, v in obj["heads"].items():
            if type(k) is not str or not k or not k.isascii():
                raise StateInvalid("head_vertex")
            if type(v) is not dict or set(v) != {"seq", "digest"}:
                raise StateInvalid("head_fields")
            if type(v["seq"]) is not int or v["seq"] < 1:
                raise StateInvalid("head_seq")
            if not crypto.is_hex(v["digest"], 64):
                raise StateInvalid("head_digest")
            heads[k] = _Head(v["seq"], v["digest"])
        return cls(heads)

    def save_atomic(self, path) -> None:
        path = os.fspath(path)
        directory = os.path.dirname(os.path.abspath(path))
        data = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        fd, tmp = tempfile.mkstemp(prefix=".mwstate-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    @classmethod
    def load(cls, path) -> "LedgerState":
        with open(os.fspath(path), "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        return cls.from_dict(raw)


def _check_head(h) -> None:
    if not isinstance(h, _Head):
        raise StateInvalid("head_type")
    if type(h.seq) is not int or h.seq < 0:
        raise StateInvalid("head_seq")
    if h.seq == 0 and h.digest is not None:
        raise StateInvalid("genesis_digest")
    if h.seq > 0 and not crypto.is_hex(h.digest, 64):
        raise StateInvalid("head_digest")
