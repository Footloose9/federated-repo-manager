from pathlib import Path
from threading import Event, Lock
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from Core.events import EventBus

from Core import event_daemon as m

def evt(root, name):
    return SimpleNamespace(is_directory=False, src_path=str(root / name))

def wait(event):
    # Test watchdog only, not runtime policy.
    assert event.wait(15), "fixture never reached its causal boundary"

def result():
    return SimpleNamespace(cycle=1,assessment="fixture",components_scanned=0,
                           capabilities_extracted=0,morphisms_created=0,evidence={})

def test_continuous_arrival_delivers_without_timer_and_serializes(tmp_path):
    entered, release = Event(), Event()
    seen=[]
    active=0
    peak=0
    lock=Lock()
    def consume(paths):
        nonlocal active, peak
        with lock:
            active+=1
            peak=max(active,peak)
            seen.append(set(paths))
            first=len(seen)==1
        if first:
            entered.set()
            wait(release)
        with lock:
            active-=1
    h=m.EstateEventHandler(consume,[str(tmp_path)])
    with patch.object(m.threading,"Timer",side_effect=AssertionError("production timer called")):
        h.start()
        try:
            h.on_any_event(evt(tmp_path,"initial.py"))
            wait(entered)
            for i in range(40):
                h.on_any_event(evt(tmp_path,f"change_{i}.py"))
            h.on_any_event(evt(tmp_path,"initial.py"))
            assert len(seen)==1
        finally:
            release.set()
            h.close()
    assert peak==1
    assert seen[0]=={str(tmp_path/"initial.py")}
    assert seen[1]=={str(tmp_path/f"change_{i}.py") for i in range(40)}|{str(tmp_path/"initial.py")}
    assert len(seen)==2

def test_prestart_admission_filter_and_postclose(tmp_path):
    seen=[]
    h=m.EstateEventHandler(lambda p:seen.append(set(p)),[str(tmp_path)])
    h.on_any_event(evt(tmp_path,"before.py"))
    h.on_any_event(evt(tmp_path,"ignored.log"))
    h.on_any_event(evt(tmp_path.parent,"outside.py"))
    h.start()
    h.close()
    h.on_any_event(evt(tmp_path,"after.py"))
    assert seen==[{str(tmp_path/"before.py")}]

def test_failure_preserves_inflight_and_pending_without_blind_retry(tmp_path):
    entered,release=Event(),Event()
    seen=[]
    reported=[]
    def consume(paths):
        seen.append(set(paths))
        entered.set()
        wait(release)
        raise OSError("deliberate fixture failure")
    h=m.EstateEventHandler(consume,[str(tmp_path)],on_failure=lambda *a:reported.append(a))
    h.start()
    try:
        h.on_any_event(evt(tmp_path,"failed.py"))
        wait(entered)
        h.on_any_event(evt(tmp_path,"pending.py"))
    finally:
        release.set()
        with pytest.raises(m.EstateDeliveryError) as info:
            h.close()
    assert info.value.failed_paths=={str(tmp_path/"failed.py")}
    assert info.value.pending_paths=={str(tmp_path/"pending.py")}
    assert isinstance(info.value.__cause__,OSError)
    assert len(seen)==len(reported)==1

class ObserverFixture:
    def __init__(self):
        self.handler=None
        self.stopped=False
        self.joined=False
        self.ident=None
    def schedule(self,handler,root,recursive):
        self.handler=handler
        self.root=Path(root)
    def start(self):
        self.ident=1
        self.handler.on_any_event(evt(self.root,"during-start.py"))
    def stop(self):
        self.stopped=True
    def join(self):
        self.joined=True

def test_startup_scan_precedes_watcher_delivery(tmp_path):
    history=[]
    class Engine:
        activity_enabled=True
        event_bus=EventBus()
        def run_cycle(self,trigger_event):
            history.append(trigger_event.subject)
            return result()
    with patch.object(m,"Observer",ObserverFixture),patch.object(m,"WATCHDOG_AVAILABLE",True):
        d=m.EventDrivenDaemon(Engine(),[str(tmp_path)])
        d.start()
        d.stop()
    assert history==["estate_startup_scan","estate_file_change"]
    assert d._observer.stopped and d._observer.joined

def test_startup_failure_retains_admitted_paths(tmp_path):
    class Engine:
        activity_enabled=True
        event_bus=EventBus()
        def run_cycle(self,trigger_event):
            raise ValueError("startup fault")
    with patch.object(m,"Observer",ObserverFixture),patch.object(m,"WATCHDOG_AVAILABLE",True):
        d=m.EventDrivenDaemon(Engine(),[str(tmp_path)])
        with pytest.raises(BaseExceptionGroup) as info:
            d.start()
    errors=info.value.exceptions
    assert isinstance(errors[0],ValueError)
    assert isinstance(errors[1],m.EstateDeliveryError)
    assert errors[1].pending_paths=={str(tmp_path/"during-start.py")}
    assert d._observer.stopped and d._observer.joined

def test_native_watchdog_delivers_and_settles(tmp_path):
    if not m.WATCHDOG_AVAILABLE:
        pytest.skip("watchdog unavailable")
    received=Event()
    seen=[]
    class Engine:
        activity_enabled=True
        event_bus=EventBus()
        def run_cycle(self,trigger_event):
            seen.extend(trigger_event.payload.get("changed_paths",[]))
            if str(tmp_path/"actual.py") in seen:
                received.set()
            return result()
    d=m.EventDrivenDaemon(Engine(),[str(tmp_path)],startup_scan=False)
    d.start()
    try:
        (tmp_path/"actual.py").write_text("fixture",encoding="utf-8")
        wait(received)
    finally:
        d.stop()
    assert str(tmp_path/"actual.py") in seen
    assert not d._observer.is_alive()
    assert not d._handler._worker.is_alive()

def test_legacy_debounce_is_explicitly_obsolete(tmp_path):
    with pytest.warns(UserWarning,match="obsolete"):
        h=m.EstateEventHandler(lambda paths:None,[str(tmp_path)],debounce_seconds=2)
    h.start()
    h.close()


def test_daemon_failure_wakes_run_forever_and_exposes_exact_receipt(tmp_path):
    class Engine:
        activity_enabled=True
        event_bus=EventBus()
        def run_cycle(self,trigger_event):
            raise RuntimeError("actual callback failure")
    with patch.object(m,"Observer",ObserverFixture),patch.object(m,"WATCHDOG_AVAILABLE",True):
        d=m.EventDrivenDaemon(Engine(),[str(tmp_path)],startup_scan=False)
        with pytest.raises(m.EstateDeliveryError) as info:
            d.run_forever()
    assert info.value.failed_paths=={str(tmp_path/"during-start.py")}
    events=d.engine.event_bus.history(subject="estate_delivery_unresolved")
    assert len(events)==1
    assert events[0].payload["failed_paths"]==[str(tmp_path/"during-start.py")]
    assert d._observer.stopped and d._observer.joined

def test_observer_start_failure_settles_without_unstarted_join(tmp_path):
    class FailedObserver(ObserverFixture):
        def start(self):
            raise OSError("observer failed before start")
    engine=SimpleNamespace(activity_enabled=True,event_bus=EventBus())
    with patch.object(m,"Observer",FailedObserver),patch.object(m,"WATCHDOG_AVAILABLE",True):
        d=m.EventDrivenDaemon(engine,[str(tmp_path)],startup_scan=False)
        with pytest.raises(OSError,match="observer failed"):
            d.start()
    assert d._observer.stopped and not d._observer.joined
    assert not d._running
