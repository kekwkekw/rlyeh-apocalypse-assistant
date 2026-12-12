"""Global hotkey and local tray notifications; no game input or keyboard hook."""
import ctypes as c
from ctypes import wintypes as w
import threading

HOTKEYS = {'F6': (0, 0x75), 'F7': (0, 0x76), 'F9': (0, 0x78), 'Ctrl+Alt+P': (3, 0x50), '없음': None}


class Hotkey:
    def __init__(self, label, callback):
        self.thread_id = None
        self.thread = None
        self.error = None
        self.ready = threading.Event()
        self.user = c.WinDLL('user32', use_last_error=True)
        self.user.RegisterHotKey.argtypes = [w.HWND, c.c_int, w.UINT, w.UINT]
        self.user.UnregisterHotKey.argtypes = [w.HWND, c.c_int]
        self.user.GetMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        self.user.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]
        # Fixed stop is deliberately absent from the configurable pause list.
        keys = (0, 0x77) if label == 'F8' else HOTKEYS[label]
        if keys is None:
            return
        def run():
            self.thread_id = c.WinDLL('kernel32').GetCurrentThreadId()
            message = w.MSG()
            self.user.PeekMessageW(c.byref(message), None, 0, 0, 0)
            if not self.user.RegisterHotKey(None, 1, keys[0] | 0x4000, keys[1]):
                self.error = '단축키가 사용 중입니다. 다른 키 또는 없음을 선택하세요: '+label
                self.ready.set()
                return
            self.ready.set()
            try:
                while self.user.GetMessageW(c.byref(message), None, 0, 0) > 0:
                    if message.message == 0x0312:
                        callback()
            finally:
                self.user.UnregisterHotKey(None, 1)
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        if not self.ready.wait(2):
            self.close()
            raise RuntimeError('단축키 등록 시간 초과')
        if self.error:
            self.close()
            raise RuntimeError(self.error)

    def close(self):
        if self.thread_id and self.thread and self.thread.is_alive():
            self.user.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
            self.thread.join(.75)


class GUID(c.Structure):
    _fields_ = [('Data1',w.DWORD),('Data2',w.WORD),('Data3',w.WORD),('Data4',c.c_byte*8)]


class NotifyData(c.Structure):
    _fields_ = [('cbSize',w.DWORD),('hWnd',w.HWND),('uID',w.UINT),('uFlags',w.UINT),
                ('uCallbackMessage',w.UINT),('hIcon',w.HICON),('szTip',w.WCHAR*128),
                ('dwState',w.DWORD),('dwStateMask',w.DWORD),('szInfo',w.WCHAR*256),
                ('uTimeoutOrVersion',w.UINT),('szInfoTitle',w.WCHAR*64),('dwInfoFlags',w.DWORD),
                ('guidItem',GUID),('hBalloonIcon',w.HICON)]


class Notifier:
    def __init__(self, hwnd):
        self.shell = c.WinDLL('shell32')
        self.shell.Shell_NotifyIconW.argtypes = [w.DWORD,c.POINTER(NotifyData)]
        self.shell.Shell_NotifyIconW.restype = w.BOOL
        user = c.WinDLL('user32')
        user.LoadIconW.argtypes = [w.HINSTANCE,c.c_void_p]
        user.LoadIconW.restype = w.HICON
        self.data = NotifyData()
        self.data.cbSize = c.sizeof(NotifyData)
        self.data.hWnd, self.data.uID = hwnd, 1
        self.data.uFlags = 2 | 4
        self.data.hIcon = user.LoadIconW(None,c.c_void_p(32516))
        self.data.szTip = 'Rlyeh Apocalypse Assistant'
        self.added = bool(self.shell.Shell_NotifyIconW(0,c.byref(self.data)))

    def shop(self, seconds, hotkey, sound=False):
        if not self.added:
            return False
        self.data.uFlags = 0x10
        self.data.szInfoTitle = '아포칼립스 · 숍 도착'
        self.data.szInfo = f'{seconds}초 뒤 자동 진행합니다. 게임으로 전환하면 계속 대기합니다.\n일시정지/재개: {hotkey}'
        self.data.dwInfoFlags = 1 | (0 if sound else 0x10)
        return bool(self.shell.Shell_NotifyIconW(1,c.byref(self.data)))

    def close(self):
        if self.added:
            self.shell.Shell_NotifyIconW(2,c.byref(self.data))
            self.added = False

class GuiInstance:
    """One GUI across portable copies; raise the existing window on duplicate launch."""
    def __init__(self,hwnd):
        self.kernel=c.WinDLL('kernel32',use_last_error=True)
        self.kernel.CreateMutexW.argtypes=[c.c_void_p,w.BOOL,w.LPCWSTR];self.kernel.CreateMutexW.restype=w.HANDLE
        self.kernel.CloseHandle.argtypes=[w.HANDLE]
        self.user=c.WinDLL('user32',use_last_error=True)
        self.user.GetAncestor.argtypes=[w.HWND,w.UINT];self.user.GetAncestor.restype=w.HWND
        self.user.SetPropW.argtypes=[w.HWND,w.LPCWSTR,w.HANDLE]
        self.user.GetPropW.argtypes=[w.HWND,w.LPCWSTR];self.user.GetPropW.restype=w.HANDLE
        self.user.RemovePropW.argtypes=[w.HWND,w.LPCWSTR]
        self.user.ShowWindow.argtypes=[w.HWND,c.c_int];self.user.SetForegroundWindow.argtypes=[w.HWND]
        self.hwnd=self.user.GetAncestor(hwnd,2) or hwnd
        self.handle=self.kernel.CreateMutexW(None,False,'Local\\RAA.DesktopGUI')
        self.duplicate=c.get_last_error()==183
        if self.duplicate:
            callback=c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
            def visit(candidate,_):
                if self.user.GetPropW(candidate,'RAA.DesktopGUI'):
                    self.user.ShowWindow(candidate,9);self.user.SetForegroundWindow(candidate)
                    return False
                return True
            self.user.EnumWindows(callback(visit),0)
        else:self.user.SetPropW(self.hwnd,'RAA.DesktopGUI',w.HANDLE(1))
    def close(self):
        if not self.duplicate:self.user.RemovePropW(self.hwnd,'RAA.DesktopGUI')
        if self.handle:self.kernel.CloseHandle(self.handle);self.handle=None
