"""R231 test harness: redirect default engine persistence into a temp state base.

Tests must never read or write the live checkout's engine_state. Importing this
module (once) patches PersistenceManager.__init__ so a default construction
uses a per-process temporary base; explicit base_path arguments are preserved.
"""
import atexit
import os
import shutil
import tempfile

from Core import persistence_manager as _pm

TEST_STATE_BASE = tempfile.mkdtemp(prefix="fabrica_test_state_")
atexit.register(shutil.rmtree, TEST_STATE_BASE, ignore_errors=True)
os.environ.setdefault("FABRICA_TEST_STATE_BASE", TEST_STATE_BASE)

_ORIG_INIT = _pm.PersistenceManager.__init__


def _isolated_init(self, base_path=None, *args, **kwargs):
    if base_path is None:
        base_path = TEST_STATE_BASE
    return _ORIG_INIT(self, base_path, *args, **kwargs)


_pm.PersistenceManager.__init__ = _isolated_init
