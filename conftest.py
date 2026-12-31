"""Pytest bootstrap: keep the temp base writable when the default one is stale.

pytest's ``tmp_path`` factory writes under ``<tempdir>/pytest-of-<user>``. If that
directory is left locked by a dead process (Windows keeps the name reserved until
the handle closes), every test that asks for a temp path errors out with
PermissionError. Probe the default root at import time and, when it cannot be
written, point pytest at a fresh writable root through PYTEST_DEBUG_TEMPROOT.

Unittest discovery (the recorded ``Core.recomposition suite`` runner) never loads
this file, so the canonical suite is unaffected. No authority effect.
"""
from __future__ import annotations

import getpass
import os
import tempfile
from pathlib import Path


def _writable(dirpath: Path) -> bool:
    try:
        dirpath.mkdir(parents=True, exist_ok=True)
        probe = dirpath / f".write-probe-{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _ensure_temproot() -> None:
    if os.environ.get("PYTEST_DEBUG_TEMPROOT"):
        return
    base = Path(tempfile.gettempdir())
    try:
        user = getpass.getuser()
    except Exception:
        user = "unknown"
    if _writable(base / f"pytest-of-{user}"):
        return
    alt = base / "pytest-temproot"
    if _writable(alt / f"pytest-of-{user}"):
        os.environ["PYTEST_DEBUG_TEMPROOT"] = str(alt)


_ensure_temproot()

# Brains/artifacts/** are verbatim custody copies of historical lineage material (some of
# them historical test scripts); they are evidence, not this repository's tests.
collect_ignore_glob = ["Brains/artifacts/*"]
