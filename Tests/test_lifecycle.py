import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from Core.events import EventBus

import god_mode as gm
from Core import event_daemon as ed

def boundary(evt):
    assert evt.wait(8), "fixture did not reach expected causal boundary"

class ControlledDaemon:
    def __init__(self, *, block_start=False, fail_start=False, finish_gate=None, fail_stop=False):
        self.entered=threading.Event()
        self.release_start=threading.Event()
        self.stopped=threading.Event()
        self.finished=threading.Event()
        self.block_start=block_start
        self.fail_start=fail_start
        self.finish_gate=finish_gate
        self.fail_stop=fail_stop
        self.runs=0
        self.stops=0
    def run_forever(self, *, on_started=None):
        self.runs+=1
        self.entered.set()
        if self.block_start:
            boundary(self.release_start)
        if self.fail_start:
            raise RuntimeError("native start failed")
        if on_started is not None:
            on_started()
        boundary(self.stopped)
        if self.finish_gate is not None:
            boundary(self.finish_gate)
        self.finished.set()
    def stop(self):
        self.stops+=1
        self.stopped.set()
        if self.fail_stop:
            raise OSError("native stop failed")

def wrapper(daemon):
    g=object.__new__(gm.GodMode)
    g.daemon=daemon
    g.state=gm.GodModeState()
    g._running=False
    g._daemon_thread=None
    g._lifecycle_lock=threading.RLock()
    g._shutdown_lock=threading.RLock()
    g._start_finished=threading.Event()
    g._stop_requested=threading.Event()
    g._started_ok=False
    g._runner_failure=None
    g._shutdown_event=threading.Event()
    g.saved=[]
    g.save_state=lambda:g.saved.append("committed")
    return g

def test_shutdown_during_startup_is_not_premature():
    fake=ControlledDaemon(block_start=True)
    g=wrapper(fake)
    g.start_daemon()
    boundary(fake.entered)
    complete=threading.Event()
    errors=[]
    def stop():
        try:
            assert g.shutdown() is True
        except BaseException as exc:
            errors.append(exc)
        finally:
            complete.set()
    t=threading.Thread(target=stop,daemon=True)
    t.start()
    boundary(g._stop_requested)
    assert not complete.is_set()
    assert not g.saved
    fake.release_start.set()
    boundary(complete)
    t.join()
    assert not errors and fake.stops>=1
    assert fake.finished.is_set() and not g._daemon_thread.is_alive()
    assert g.saved==["committed"]

def test_duplicate_start_does_not_spawn_second_runner():
    fake=ControlledDaemon()
    g=wrapper(fake)
    g.start_daemon()
    boundary(fake.entered)
    g.start_daemon()
    assert fake.runs==1
    assert g.shutdown() is True
    assert fake.finished.is_set()
    assert not g._daemon_thread.is_alive()

def test_shutdown_waits_for_actual_runner_settlement():
    finish_gate=threading.Event()
    fake=ControlledDaemon(finish_gate=finish_gate)
    g=wrapper(fake)
    g.start_daemon()
    boundary(g._start_finished)
    complete=threading.Event()
    stop_thread=threading.Thread(target=lambda:(g.shutdown(),complete.set()),daemon=True)
    stop_thread.start()
    boundary(fake.stopped)
    assert not complete.is_set() and not g.saved
    finish_gate.set()
    boundary(complete)
    stop_thread.join()
    assert fake.finished.is_set() and g.saved==["committed"]

def test_failed_start_is_not_reported_as_success():
    fake=ControlledDaemon(fail_start=True)
    g=wrapper(fake)
    g.start_daemon()
    boundary(g._shutdown_event)
    with pytest.raises(RuntimeError,match="generation failed"):
        g.shutdown()
    assert not g.saved
    assert not g._daemon_thread.is_alive()
    assert any("native start failed" in x for x in g.state.errors)

def test_failed_stop_is_not_reported_as_success():
    fake=ControlledDaemon(fail_stop=True)
    g=wrapper(fake)
    g.start_daemon()
    boundary(g._start_finished)
    with pytest.raises(RuntimeError,match="did not settle cleanly"):
        g.shutdown()
    assert not g.saved and not g._daemon_thread.is_alive()
    assert any("native stop failed" in x for x in g.state.errors)

def test_foreground_self_shutdown_before_started_is_nonblocking():
    g=wrapper(None)
    class SelfRequest(ControlledDaemon):
        def run_forever(self, *, on_started=None):
            self.entered.set()
            assert g.shutdown() is False
            assert not g.saved
            on_started()
            assert self.stopped.is_set()
            self.finished.set()
    fake=SelfRequest()
    g.daemon=fake
    g.start_daemon(background=False)
    assert fake.finished.is_set() and not g._running
    assert not g.saved
    assert g.shutdown() is True
    assert g.saved==["committed"]

def test_clean_restart_after_settlement():
    fake=ControlledDaemon()
    g=wrapper(fake)
    g.start_daemon()
    boundary(g._start_finished)
    assert g.shutdown() is True
    second=ControlledDaemon()
    g.daemon=second
    g.start_daemon()
    boundary(g._start_finished)
    assert second.runs==1 and g._running
    assert g.shutdown() is True
    assert g.saved==["committed","committed"]

class ObserverFixture:
    def __init__(self):
        self.ident=None
        self.stopped=False
        self.joined=False
    def schedule(self,handler,root,recursive):
        pass
    def start(self):
        self.ident=1
    def stop(self):
        self.stopped=True
    def join(self):
        self.joined=True

def test_real_native_lifecycle_callback_only_after_successful_start(tmp_path):
    class Engine:
        activity_enabled=True
        event_bus=EventBus()
    with patch.object(ed,"Observer",ObserverFixture),patch.object(ed,"WATCHDOG_AVAILABLE",True):
        daemon=ed.EventDrivenDaemon(Engine(),[str(tmp_path)],startup_scan=False)
        g=wrapper(daemon)
        g.start_daemon()
        boundary(g._start_finished)
        assert g._started_ok and daemon._observer.ident is not None
        assert g.shutdown() is True
        assert daemon._observer.stopped and daemon._observer.joined
        assert not g._daemon_thread.is_alive()
