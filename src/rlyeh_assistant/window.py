"""Win32 identity/geometry and explicit start-time window fitting. Game input and capture belong to MaaFramework."""
import time
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path

u = c.WinDLL("user32", use_last_error=True)
k = c.WinDLL("kernel32", use_last_error=True)
u.SetProcessDpiAwarenessContext.argtypes = [c.c_void_p]
u.SetProcessDpiAwarenessContext(c.c_void_p(-4))  # Per-monitor v2, before any HWND work.
u.GetForegroundWindow.restype = w.HWND
u.IsWindow.argtypes = [w.HWND]
u.IsIconic.argtypes = [w.HWND]
u.GetClientRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
u.GetWindowRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
u.ClientToScreen.argtypes = [w.HWND, c.POINTER(w.POINT)]
u.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
u.GetDpiForWindow.argtypes = [w.HWND]
u.GetWindowLongPtrW.argtypes = [w.HWND, c.c_int]
u.GetWindowLongPtrW.restype = c.c_ssize_t
u.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
u.SetWindowPos.restype = w.BOOL
u.GetAsyncKeyState.argtypes = [c.c_int]
u.GetCursorPos.argtypes = [c.POINTER(w.POINT)]
u.SetCursorPos.argtypes = [c.c_int, c.c_int]
u.WindowFromPoint.argtypes = [w.POINT]
u.WindowFromPoint.restype = w.HWND
u.GetAncestor.argtypes = [w.HWND, w.UINT]
u.GetAncestor.restype = w.HWND


def root_window_at(point):
    hwnd = u.WindowFromPoint(w.POINT(*point))
    return int(u.GetAncestor(hwnd, 2) or hwnd or 0)  # GA_ROOT, includes child controls.


def cursor_position():
    point = w.POINT()
    if not u.GetCursorPos(c.byref(point)):
        raise RuntimeError("cursor_position_unavailable")
    return point.x, point.y


def set_cursor_position(point):
    if not u.SetCursorPos(*point):
        raise RuntimeError("cursor_position_failed")
k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
k.OpenProcess.restype = w.HANDLE
k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)]
k.CloseHandle.argtypes = [w.HANDLE]


def info(hwnd):
    if not u.IsWindow(hwnd):
        raise RuntimeError("window_lost")
    pid, rect, outer, origin = w.DWORD(), w.RECT(), w.RECT(), w.POINT()
    u.GetWindowThreadProcessId(hwnd, c.byref(pid))
    handle = k.OpenProcess(0x1000, False, pid.value)
    if not handle:
        raise RuntimeError("process_identity_unavailable")
    try:
        size, buf = w.DWORD(32768), c.create_unicode_buffer(32768)
        if not k.QueryFullProcessImageNameW(handle, 0, buf, c.byref(size)):
            raise RuntimeError("process_path_unavailable")
        path = buf.value
    finally:
        k.CloseHandle(handle)
    if not u.GetClientRect(hwnd, c.byref(rect)) or not u.GetWindowRect(hwnd, c.byref(outer)):
        raise RuntimeError("geometry_unavailable")
    u.ClientToScreen(hwnd, c.byref(origin))
    return dict(hwnd=int(hwnd), pid=pid.value, executable=path,
                client=[rect.right, rect.bottom], origin=[origin.x, origin.y],
                outer=[outer.left, outer.top, outer.right, outer.bottom],
                dpi=u.GetDpiForWindow(hwnd), iconic=bool(u.IsIconic(hwnd)),
                foreground=int(u.GetForegroundWindow() or 0),
                has_caption=bool(u.GetWindowLongPtrW(hwnd, -16) & 0x00C00000))


def find_game():
    from maa.toolkit import Toolkit
    matches = []
    for win in Toolkit.find_desktop_windows():
        if win.class_name != "UnityWndClass":
            continue
        try:
            item = info(win.hwnd)
        except RuntimeError:
            continue
        if Path(item["executable"]).name.lower() == "rlyehshoujotaix_cl.exe":
            item.update(title=win.window_name, class_name=win.class_name)
            matches.append(item)
    if len(matches) != 1:
        raise RuntimeError(f"expected_one_game_window: found {len(matches)}")
    return matches[0]


class MONITORINFO(c.Structure):
    _fields_ = [('cbSize',w.DWORD),('rcMonitor',w.RECT),('rcWork',w.RECT),('dwFlags',w.DWORD)]

u.MonitorFromWindow.argtypes = [w.HWND,w.DWORD]
u.MonitorFromWindow.restype = w.HANDLE
u.GetMonitorInfoW.argtypes = [w.HANDLE,c.POINTER(MONITORINFO)]
u.ShowWindow.argtypes = [w.HWND,c.c_int]
u.SetForegroundWindow.argtypes = [w.HWND]
u.IsZoomed.argtypes = [w.HWND]


def work_area(hwnd):
    monitor = MONITORINFO(); monitor.cbSize = c.sizeof(monitor)
    if not u.GetMonitorInfoW(u.MonitorFromWindow(hwnd,2),c.byref(monitor)):
        raise RuntimeError('monitor_unavailable')
    r=monitor.rcWork
    return [r.left,r.top,r.right,r.bottom]


def fit_plan(window, area, reference=(1281,670)):
    """Pure geometry planning in physical pixels; keep a usable compatible client."""
    cw,ch=window['client']; left,top,right,bottom=window['outer']
    fw=max(0,right-left-cw); fh=max(0,bottom-top-ch)
    if window.get('iconic') or fw>100 or fh>150:
        fw,fh=18,47
    aw,ah=area[2]-area[0]-fw,area[3]-area[1]-fh
    if min(aw,ah)<=0:raise RuntimeError('work_area_unavailable')
    compatible=min(cw,ch)>0 and abs(cw/ch-reference[0]/reference[1])<=.01
    desired=(cw,ch) if compatible and not window.get('iconic') and not window.get('maximized') else reference
    scale=min(1,aw/desired[0],ah/desired[1])
    size=[max(1,round(desired[0]*scale)),max(1,round(desired[1]*scale))]
    outer=[size[0]+fw,size[1]+fh]
    x=max(area[0],min(left,area[2]-outer[0])); y=max(area[1],min(top,area[3]-outer[1]))
    return dict(client=size,position=[x,y],outer=outer,
                needed=bool(window.get('iconic') or window.get('maximized') or [cw,ch]!=size or [left,top]!=[x,y]))


def window_plan(window,reference=(1281,670)):
    current=dict(window,maximized=bool(u.IsZoomed(window['hwnd'])))
    return fit_plan(current,work_area(window['hwnd']),reference)


def fit_game_client(window, reference=(1281,670), check=None):
    """Shared Start/Resume preparation, preserving the previous foreground app."""
    def read():
        if check:check()
        current=info(window['hwnd'])
        if any(current[k]!=window[k] for k in ('pid','executable')):
            raise RuntimeError('window_changed:identity')
        return current
    before=read(); current=before
    restored=bool(before['iconic'] or u.IsZoomed(window['hwnd']))
    if restored:
        # SW_SHOWNOACTIVATE restores normal placement without stealing focus.
        # SW_RESTORE + SetForegroundWindow raced Unity activation on minimize.
        u.ShowWindow(window['hwnd'],4)
        deadline=time.monotonic()+2
        while True:
            current=read()
            if not current['iconic'] and not u.IsZoomed(window['hwnd']):break
            if time.monotonic()>=deadline:raise RuntimeError('window_restore_failed')
            time.sleep(.05)
    plan=window_plan(current,reference)
    if not plan['needed']:return current,restored
    # No activation, no z-order/owner changes. Position is clamped to this monitor.
    if not u.SetWindowPos(window['hwnd'],None,*plan['position'],*plan['outer'],0x214):
        raise RuntimeError('window_resize_failed')
    deadline=time.monotonic()+2.5
    matches=0
    while time.monotonic()<deadline:
        current=read()
        matches=matches+1 if current['client']==plan['client'] else 0
        if matches>=2:return current,True
        time.sleep(.05)
    raise RuntimeError('window_resize_unconfirmed:'+str(current['client']))


def check_identity(original):
    current = info(original["hwnd"])
    for key in ("pid", "executable", "client"):
        if current[key] != original[key]:
            raise RuntimeError(f"window_changed:{key}")
    if current["iconic"] or min(current["client"]) <= 0:
        raise RuntimeError("window_minimized_or_empty")
    return current
