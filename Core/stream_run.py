"""Progress-aware subprocess runner for long work.

Doctrine (`Knowledge/ARBITRARY_BOUNDS_RECONCILIATION_G6_5_20261220.md`): a bound on
work needs a causal justification.  A total wall-clock `timeout=` kills legitimate
work at an arbitrary mark; the justified mechanism is an IDLE bound: the child may
run as long as it keeps producing output (stdout or stderr), and is killed only when
no byte has arrived for `idle_timeout` seconds.  `idle_timeout=None` means no bound
at all (slay).

`run_stream()` returns a Completed-Like object: .returncode, .stdout, .stderr and
.stalled (True when the idle bound fired; returncode is then -9999).
"""
from __future__ import annotations

import os
import subprocess
import threading
import time


def child_cpu_seconds(pid):
    """Best-effort CPU seconds consumed by a child process, or None if unavailable."""
    try:
        import psutil  # noqa: PLC0415
        t = psutil.Process(int(pid)).cpu_times()
        return float(t.user + t.system)
    except Exception:
        pass
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, int(pid))
            if not h:
                return None
            try:
                c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
                if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e),
                                         ctypes.byref(kt), ctypes.byref(ut)):
                    return None

                def _ft(f):
                    return (f.dwHighDateTime << 32) + f.dwLowDateTime
                return (_ft(kt) + _ft(ut)) / 1e7
            finally:
                k.CloseHandle(h)
        except Exception:
            return None
    return None


class StreamResult:
    __slots__ = ("returncode", "stdout", "stderr", "stalled")

    def __init__(self, returncode, stdout, stderr, stalled):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.stalled = stalled


def run_stream(cmd, *, cwd=None, env=None, stdin_bytes=None, idle_timeout=300.0,
               text=False, encoding="utf-8"):
    """Run ``cmd`` streaming output; kill only after ``idle_timeout`` s with no output."""
    p = subprocess.Popen(
        cmd, cwd=cwd, env=env,
        stdin=subprocess.PIPE if stdin_bytes is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out_chunks, err_chunks = [], []
    last = [time.monotonic()]

    def _drain(stream, sink):
        try:
            while True:
                b = stream.read1(1 << 20)
                if not b:
                    break
                sink.append(b)
                last[0] = time.monotonic()
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _write():
        try:
            if stdin_bytes:
                p.stdin.write(stdin_bytes)
        except Exception:
            pass
        finally:
            try:
                p.stdin.close()
            except Exception:
                pass

    t_out = threading.Thread(target=_drain, args=(p.stdout, out_chunks), daemon=True)
    t_err = threading.Thread(target=_drain, args=(p.stderr, err_chunks), daemon=True)
    t_out.start()
    t_err.start()
    t_in = None
    if stdin_bytes is not None:
        t_in = threading.Thread(target=_write, daemon=True)
        t_in.start()
    stalled = False
    last_cpu = [None]
    try:
        while p.poll() is None:
            # CPU work counts as progress: a quiet test that is computing is not stalled
            cpu = child_cpu_seconds(p.pid)
            if cpu is not None and (last_cpu[0] is None or cpu > last_cpu[0] + 0.01):
                last_cpu[0] = cpu
                last[0] = time.monotonic()
            if idle_timeout is not None and time.monotonic() - last[0] > idle_timeout:
                stalled = True
                p.kill()
                p.wait()
                break
            time.sleep(0.25)
        t_out.join(timeout=60)
        t_err.join(timeout=60)
        if t_in is not None:
            t_in.join(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    rc = -9999 if stalled else p.wait()
    out = b"".join(out_chunks)
    err = b"".join(err_chunks)
    if text:
        out = out.decode(encoding, "replace")
        err = err.decode(encoding, "replace")
    return StreamResult(rc, out, err, stalled)
