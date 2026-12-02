"""Owned Windows event for Stop; independent of filesystem availability."""
import ctypes as c
from ctypes import wintypes as w

class StopSignal:
    def __init__(self,name,create=True):
        if not name.startswith('Local\\RAA.Stop.') or len(name)>120:raise ValueError('invalid_stop_signal')
        self.k=c.WinDLL('kernel32',use_last_error=True)
        self.k.CreateEventW.argtypes=[c.c_void_p,w.BOOL,w.BOOL,w.LPCWSTR];self.k.CreateEventW.restype=w.HANDLE
        self.k.OpenEventW.argtypes=[w.DWORD,w.BOOL,w.LPCWSTR];self.k.OpenEventW.restype=w.HANDLE
        self.k.SetEvent.argtypes=[w.HANDLE];self.k.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD];self.k.CloseHandle.argtypes=[w.HANDLE]
        self.handle=self.k.CreateEventW(None,True,False,name) if create else self.k.OpenEventW(0x00100002,False,name)
        if not self.handle:raise RuntimeError('stop_signal_unavailable')
        self.name=name
    def set(self):
        if not self.k.SetEvent(self.handle):raise RuntimeError('stop_signal_failed')
    def is_set(self):return self.k.WaitForSingleObject(self.handle,0)==0
    def close(self):
        if self.handle:self.k.CloseHandle(self.handle);self.handle=None
