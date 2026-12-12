"""Restrict temporary topmost hit testing to the authorized touch corridor."""
import ctypes as c
from ctypes import wintypes as w
import os
import threading
import time
from .window import check_identity, u

g = c.WinDLL('gdi32', use_last_error=True)
g.CreateRectRgn.argtypes = [c.c_int]*4
g.CreateRectRgn.restype = w.HANDLE
g.DeleteObject.argtypes = [w.HANDLE]
u.GetWindowRgn.argtypes = [w.HWND, w.HANDLE]
u.SetWindowRgn.argtypes = [w.HWND, w.HANDLE, w.BOOL]
g.GetRgnBox.argtypes = [w.HANDLE, c.POINTER(w.RECT)]


def corridor(info, start, end, pad=12):
    dx, dy = (a-b for a,b in zip(info['origin'],info['outer']))
    return (dx+min(start[0],end[0])-pad, dy+min(start[1],end[1])-pad,
            dx+max(start[0],end[0])+pad+1, dy+max(start[1],end[1])+pad+1)


def current_region(hwnd):
    region = g.CreateRectRgn(0,0,0,0)
    if not region:
        raise RuntimeError('touch_region_allocation_failed')
    try:
        kind = u.GetWindowRgn(hwnd,region)
        if kind == 0:
            return None
        rect = w.RECT()
        if kind != 2 or g.GetRgnBox(region,c.byref(rect)) != 2:
            return ()
        return (rect.left,rect.top,rect.right,rect.bottom)
    finally:
        g.DeleteObject(region)


u.GetPropW.argtypes = u.RemovePropW.argtypes = [w.HWND,w.LPCWSTR]
u.GetPropW.restype = u.RemovePropW.restype = w.HANDLE
u.SetPropW.argtypes = [w.HWND,w.LPCWSTR,w.HANDLE]


def _name(rect):
    return 'RAA.Touch.' + '.'.join(map(str,rect))


def restore_orphan(target, owner):
    # A worker killed by Windows cannot execute finally. Only restore our
    # exact marker on the same game window, after that worker has exited.
    hwnd = target['hwnd']
    pid = w.DWORD()
    u.GetWindowThreadProcessId(hwnd,c.byref(pid))
    if pid.value != target['pid']:
        return False
    rect = current_region(hwnd)
    if not rect or u.GetPropW(hwnd,_name(rect)) != owner:
        return False
    if not u.SetWindowRgn(hwnd,None,True):
        raise RuntimeError('touch_region_restore_failed')
    u.RemovePropW(hwnd,_name(rect))
    return True


class TouchRegion:
    def __init__(self, window):
        self.window = window
        self.hwnd = window['hwnd']
        self.owned = None
        self.lock = threading.RLock()

    def begin(self, start, end):
        with self.lock:
            info = check_identity(self.window)
            if self.owned is not None or current_region(self.hwnd) is not None:
                raise RuntimeError('touch_region_busy')
            rect = corridor(info,start,end)
            region = g.CreateRectRgn(*rect)
            if not region:
                raise RuntimeError('touch_region_allocation_failed')
            if not u.SetPropW(self.hwnd,_name(rect),os.getpid()):
                g.DeleteObject(region)
                raise RuntimeError('touch_region_marker_failed')
            if not u.SetWindowRgn(self.hwnd,region,False):
                u.RemovePropW(self.hwnd,_name(rect))
                g.DeleteObject(region)
                raise RuntimeError('touch_region_set_failed')
            # Ownership of the GDI object has passed to Windows.
            self.owned = rect
            if current_region(self.hwnd) != rect:
                raise RuntimeError('touch_region_changed')
            return rect

    def restore(self):
        with self.lock:
            if self.owned is None:
                return
            for _ in range(4):
                pid = w.DWORD()
                u.GetWindowThreadProcessId(self.hwnd,c.byref(pid))
                if pid.value != self.window['pid'] or u.GetPropW(self.hwnd,_name(self.owned)) != os.getpid():
                    self.owned = None
                    return
                if current_region(self.hwnd) != self.owned or u.SetWindowRgn(self.hwnd,None,True):
                    u.RemovePropW(self.hwnd,_name(self.owned))
                    self.owned = None
                    return
                time.sleep(.025)
            raise RuntimeError('touch_region_restore_failed')
