"""Content-addressed archival payloads, separate from logical identity.

A single immutable payload per exact byte sequence in one storage domain.
Names, roles, lineage, and original paths belong in the existing receipt
ledger. This module never deletes source files or grants authority.
"""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import os
import shutil
import stat
import tempfile


class ContentMismatch(ValueError):
    """A source changed or the expected content does not match."""


@dataclass(frozen=True, slots=True)
class ContentKey:
    sha256: str
    size: int

    def __post_init__(self):
        if (type(self.sha256) is not str or len(self.sha256) != 64
                or any(c not in "0123456789abcdef" for c in self.sha256)
                or type(self.size) is not int or self.size < 0):
            raise ValueError("Invalid content key")


def _snapshot(path):
    info = Path(path).lstat()
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Expected a regular file, not a link or reparse point")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def fingerprint(path):
    path = Path(path)
    before = _snapshot(path)
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    if _snapshot(path) != before or size != before[2]:
        raise ContentMismatch("File changed while fingerprinting")
    return ContentKey(digest.hexdigest(), size)


def same_bytes(left, right):
    left, right = Path(left), Path(right)
    a, b = _snapshot(left), _snapshot(right)
    if a[2] != b[2]:
        return False
    with left.open("rb") as first, right.open("rb") as second:
        while True:
            x, y = first.read(1024 * 1024), second.read(1024 * 1024)
            if x != y:
                return False
            if not x:
                break
    if _snapshot(left) != a or _snapshot(right) != b:
        raise ContentMismatch("File changed while comparing")
    return True


def _publish(temp, destination):
    """Publish complete bytes without replacing an existing destination."""
    if os.name == "nt":
        os.rename(temp, destination)
    else:
        os.link(temp, destination)


def _stage_copy(source, destination, key):
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".pending-", dir=destination.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as out, Path(source).open("rb") as stream:
            shutil.copyfileobj(stream, out, length=1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        if fingerprint(temp) != key or not same_bytes(source, temp):
            raise ContentMismatch("Source changed before publication")
        _publish(temp, destination)
    finally:
        if temp.exists():
            temp.unlink()


class ContentStore:
    def __init__(self, root):
        self.root = Path(root)

    def path_for(self, key):
        if not isinstance(key, ContentKey):
            raise TypeError("ContentKey required")
        return (self.root / "sha256" / key.sha256[:2]
                / f"{key.sha256}-{key.size}.blob")

    def verify(self, key):
        path = self.path_for(key)
        if fingerprint(path) != key:
            raise ContentMismatch("Stored payload fails exact fingerprint")
        return path

    def put(self, source):
        """Reuse an existing object, or publish one complete object.

        Equal digest and size only select a candidate; byte comparison is
        required before returning success. Conflicts never overwrite data.
        Concurrent publication uses an atomic non-replacing operation.
        """
        source = Path(source)
        key = fingerprint(source)
        target = self.path_for(key)
        if not os.path.lexists(target):
            try:
                _stage_copy(source, target, key)
            except FileExistsError:
                pass  # Another writer published; independently verify it.
        self.verify(key)
        if not same_bytes(source, target):
            raise ContentMismatch("Fingerprint collision or changed source")
        return key

    def restore(self, key, destination):
        """Recover exact bytes to an absent path, never overwrite a file."""
        source = self.verify(key)
        destination = Path(destination)
        if os.path.lexists(destination):
            raise FileExistsError(str(destination))
        _stage_copy(source, destination, key)
        if fingerprint(destination) != key or not same_bytes(source, destination):
            raise ContentMismatch("Restored payload fails readback")
        return destination
