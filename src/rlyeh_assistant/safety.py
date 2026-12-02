import os
import ctypes as c
from ctypes import wintypes as w
import signal
import threading
import time
from contextlib import contextmanager
from pathlib import Path


class StopGuard:
    """F8 / stop file / Ctrl-C; hard deadline also covers native calls/destructors."""
    def __init__(self, root: Path, max_seconds=45, request_file=None, parent_pid=None, stop_signal=None):
        self.remote_stop = threading.Event()
        self.stop_signal = stop_signal
        self.deadline = time.monotonic() + max_seconds
        self.paused_seconds = 0.0
        self.deadline_suspended = False
        self.stop_file = root / "local" / "STOP"
        self.request_file = None
        if request_file is not None:
            candidate = Path(request_file).resolve()
            from .app_data import data_home
            if candidate.parent != (data_home(root)/'gui').resolve() or not candidate.name.endswith('.stop'):
                raise ValueError('invalid_gui_stop_file')
            self.request_file = candidate
        self.last_click = float("-inf")
        self.cleanup = None
        self._stop_lock = threading.Lock()
        kernel = c.WinDLL("kernel32", use_last_error=True)
        self.parent_handle = None
        self.kernel = kernel
        if parent_pid is not None:
            # Windows venv python.exe is a redirector: the GUI is an ancestor,
            # not necessarily os.getppid(). Keep a handle to the GUI PID supplied
            # by our launcher so PID reuse cannot keep an orphan worker alive.
            if parent_pid <= 0 or parent_pid == os.getpid():
                raise RuntimeError('invalid_gui_parent')
            kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD]
            kernel.OpenProcess.restype=w.HANDLE
            kernel.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD]
            self.parent_handle=kernel.OpenProcess(0x00100000,False,parent_pid)
            if not self.parent_handle:
                raise RuntimeError('gui_parent_unavailable')
        kernel.CreateMutexW.argtypes = [c.c_void_p, w.BOOL, w.LPCWSTR]
        kernel.CreateMutexW.restype = w.HANDLE
        self.mutex = kernel.CreateMutexW(None, False, "Local\\RlyehApocalypseAssistantPoC")
        if not self.mutex or c.get_last_error() == 183:
            raise RuntimeError("another_assistant_is_running")
        self.check()
        self.event = threading.Event()
        signal.signal(signal.SIGINT, self._hard_stop)
        threading.Thread(target=self._watch, daemon=True).start()

    def _hard_stop(self, *_):
        # The watcher and main thread may observe the same Stop simultaneously.
        # Serialize cleanup; a second caller waits here instead of sending two ups.
        with self._stop_lock:
            if self.cleanup:
                try:
                    self.cleanup()
                except Exception:
                    pass
            print("STOP: no further input (an already delivered click cannot be undone)", flush=True)
            os._exit(130)

    def _watch(self):
        from .window import u
        while not self.event.wait(0.025):
            if u.GetAsyncKeyState(0x77) & 0x8000 or self._stop_requested() or (not self.deadline_suspended and time.monotonic() > self.deadline):
                self._hard_stop()

    def check(self):
        if self._stop_requested() or (not self.deadline_suspended and time.monotonic() > self.deadline):
            self._hard_stop()

    @contextmanager
    def suspend_deadline(self):
        if self.deadline_suspended:
            raise RuntimeError('nested_pause')
        self.check()
        started = time.monotonic()
        self.deadline_suspended = True
        try:
            yield
        finally:
            elapsed = time.monotonic() - started
            self.deadline += elapsed
            self.paused_seconds += elapsed
            self.deadline_suspended = False

    def _stop_requested(self):
        parent_gone = self.parent_handle and self.kernel.WaitForSingleObject(self.parent_handle,0) != 258
        return (getattr(self,'remote_stop',None) is not None and self.remote_stop.is_set()) or (getattr(self,'stop_signal',None) is not None and self.stop_signal.is_set()) or bool(self.request_file and self.request_file.exists()) or parent_gone

    def reserve_click(self):
        while time.monotonic() - self.last_click < 1:
            self.check()
            time.sleep(.025)
        self.check()
        self.last_click = time.monotonic()

    def wait(self, job, seconds=8):
        deadline = time.monotonic() + seconds
        while not job.done:
            self.check()
            if time.monotonic() > deadline:
                raise RuntimeError("native_job_timeout")
            time.sleep(0.025)
        if not job.succeeded:
            raise RuntimeError("native_job_failed")
        return job
