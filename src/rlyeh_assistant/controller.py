from pathlib import Path
import time
import cv2
from maa.controller import Win32Controller
from maa.define import MaaWin32ScreencapMethodEnum as Capture, MaaWin32InputMethodEnum as Input
from maa.tasker import Tasker
from maa.toolkit import Toolkit
from .window import check_identity, cursor_position, set_cursor_position, root_window_at
from .image_io import write_image
from .app_data import diagnostic_home

CAPTURES = ("GDI", "FramePool", "DXGI_DesktopDup", "DXGI_DesktopDup_Window")
INPUTS = ("SendMessage", "PostMessage", "Seize", "SendMessageWithCursorPos", "PostMessageWithCursorPos", "SendMessageCursorLease", "AnchoredTouch")
# Keep the tested background hold interval; window preparation is handled by
# the isolated compatibility runtime. A longer hold alone did not fix focus loss.
TOUCH_HOLD_SECONDS = .36


class TouchRequiresBackground(RuntimeError):
    """Raised before touch delivery; safe to discard the prepared pending action."""


def initialize(root, input_method=None):
    runtime = None
    if input_method == 'AnchoredTouch':
        from .touch_runtime import configure
        runtime = configure(root)
    directory=diagnostic_home(root)
    directory.mkdir(parents=True,exist_ok=True)
    Toolkit.init_option(directory)
    Tasker.set_log_dir(directory / "logs")
    Tasker.set_save_draw(False)
    Tasker.set_save_on_error(False)
    Tasker.set_debug_mode(False)
    return runtime


class Controller:
    def __init__(self, window, guard, capture="FramePool", input_method="PostMessage"):
        self.window, self.guard = window, guard
        self.capture_method, self.input_method = capture, input_method
        check_identity(window)
        native_input = "SendMessage" if input_method == "SendMessageCursorLease" else input_method
        # AnchoredTouch handles pointer contacts, not keyboard events.
        keyboard_input = "SendMessage" if input_method == "AnchoredTouch" else native_input
        self.native = Win32Controller(window["hwnd"], getattr(Capture, capture),
                                      getattr(Input, native_input), getattr(Input, keyboard_input))
        self.diagnostics = False
        if input_method == 'AnchoredTouch':
            from .touch_region import TouchRegion
            self.touch_region = TouchRegion(window)
        self.held = False
        self.lease = None
        guard.cleanup = self.inactive if input_method == 'AnchoredTouch' else self.release_input
        if not self.native.set_screenshot_use_raw_size(True):
            raise RuntimeError("raw_size_option_failed")
        guard.wait(self.native.post_connection())

    def screenshot(self):
        # Capture only: retries never resend a game action.
        error='empty_capture'
        for attempt in range(3):
            check_identity(self.window)
            try:
                if attempt==2:self.guard.wait(self.native.post_connection())
                img=self.guard.wait(self.native.post_screencap()).get()
                if img is None or img.size==0:raise RuntimeError('empty_capture')
                if [img.shape[1],img.shape[0]]!=self.window['client']:
                    raise RuntimeError('capture_not_client_sized')
                return img
            except RuntimeError as exc:
                error=str(exc)
                if not error.startswith(('empty_capture','capture_not_client_sized','native_job_')):raise
                self.guard.check()
                time.sleep(.15)
        raise RuntimeError('capture_unavailable:'+error)

    def _authorize(self, before_contact):
        if before_contact is None:
            return
        before_contact()
        if self.input_method == 'AnchoredTouch':
            self._require_touch_background()
        else:
            check_identity(self.window)
            if self.lease and cursor_position() != self.lease[1]:
                raise RuntimeError('cursor_moved_before_contact')
        self.guard.check()

    def click(self, x, y, *, before_contact=None):
        before = check_identity(self.window)
        touch_details = {}
        self.guard.check()
        if not (0 <= x < self.window["client"][0] and 0 <= y < self.window["client"][1]):
            raise RuntimeError("click_outside_client")
        self.guard.reserve_click()
        if self.input_method == "SendMessageCursorLease":
            original = cursor_position()
            target = (before["origin"][0] + x, before["origin"][1] + y)
            self.lease = (original, target)
            try:
                set_cursor_position(target)
                self._hold_cursor(target, 0.12, phase='before_down')
                check_identity(self.window)
                self._authorize(before_contact)
                self.held = True
                self.guard.wait(self.native.post_touch_down(x,y))
                self._hold_cursor(target, 0.16, phase='pressed')
                self.guard.wait(self.native.post_touch_up())
                self.held = False
                self._hold_cursor(target, 0.16, phase='released')  # Keep release over target across Unity frames.
            finally:
                self.release_input()
        elif self.input_method == 'AnchoredTouch':
            touch_details['cursor_before'] = self._diagnostic_cursor()
            touch_details['activation_notified'] = self._prepare_touch()
            self._record_touch_target(touch_details, x, y)
            touch_details['hold_ms'] = round(TOUCH_HOLD_SECONDS * 1000)
            try:
                self._authorize(before_contact)
                self._scope_touch(touch_details, (x,y), (x,y))
                self.held = True
                touch_details['touch_started'] = time.time()
                self.guard.wait(self.native.post_touch_down(x, y))
                self._touch_pause(TOUCH_HOLD_SECONDS)
                self.guard.wait(self.native.post_touch_up())
                touch_details['touch_released'] = time.time()
                self.held = False
                if self.touch_region is not None:
                    self.touch_region.restore()
                self._touch_pause(.16)
                touch_details['cursor_after'] = self._diagnostic_cursor()
            finally:
                self.release_input()
        else:
            self._authorize(before_contact)
            self.guard.wait(self.native.post_click(x, y))
        after = check_identity(self.window)
        return {"foreground_before": before["foreground"], "foreground_after": after["foreground"], **touch_details}

    def _hold_cursor(self, target, seconds, phase='unknown'):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.guard.check()
            actual = cursor_position()
            if actual != target:
                # Position change alone does not prove who moved the cursor.
                raise RuntimeError(f"cursor_interference:phase={phase}:expected={target}:actual={actual}")
            time.sleep(0.02)

    def drag(self, x, y, end_x, end_y, *, before_contact=None):
        before = check_identity(self.window)
        width, height = self.window['client']
        if not all(0 <= px < width and 0 <= py < height for px, py in ((x,y),(end_x,end_y))):
            raise RuntimeError('drag_outside_client')
        self.guard.reserve_click()
        if self.input_method == 'AnchoredTouch':
            touch_details = {'cursor_before': self._diagnostic_cursor()}
            touch_details['activation_notified'] = self._prepare_touch()
            self._record_touch_target(touch_details, x, y)
            try:
                self._authorize(before_contact)
                self._scope_touch(touch_details, (x,y), (end_x,end_y))
                self.held = True
                touch_details['touch_started'] = time.time()
                self.guard.wait(self.native.post_touch_down(x, y))
                for step in range(1, 13):
                    self._touch_pause(.025)
                    cx, cy = round(x+(end_x-x)*step/12), round(y+(end_y-y)*step/12)
                    self.guard.wait(self.native.post_touch_move(cx, cy))
                self.guard.wait(self.native.post_touch_up())
                touch_details['touch_released'] = time.time()
                self.held = False
                if self.touch_region is not None:
                    self.touch_region.restore()
                self._touch_pause(.16)
                touch_details['cursor_after'] = self._diagnostic_cursor()
            finally:
                self.release_input()
            return {'foreground_before': before['foreground'],
                    'foreground_after': check_identity(self.window)['foreground'], **touch_details}
        target = (before['origin'][0]+x, before['origin'][1]+y)
        self.lease = (cursor_position(), target)
        try:
            set_cursor_position(target)
            self._hold_cursor(target,.12)
            self._authorize(before_contact)
            self.held = True
            self.guard.wait(self.native.post_touch_down(x,y))
            for step in range(1,13):
                self._hold_cursor(target,.025)
                cx = round(x+(end_x-x)*step/12)
                cy = round(y+(end_y-y)*step/12)
                target = (before['origin'][0]+cx,before['origin'][1]+cy)
                self.lease = (self.lease[0],target)
                set_cursor_position(target)
                self.guard.wait(self.native.post_touch_move(cx,cy))
            self.guard.wait(self.native.post_touch_up())
            self.held = False
            self._hold_cursor(target,.16)
        finally:
            self.release_input()
        return {'foreground_before':before['foreground'],
                'foreground_after':check_identity(self.window)['foreground']}

    def _diagnostic_cursor(self):
        if not getattr(self,'diagnostics',True):
            return None
        try:
            return cursor_position()
        except RuntimeError:
            return None

    def _record_touch_target(self, details, x, y):
        if not getattr(self,'diagnostics',True):
            return
        current = check_identity(self.window)
        point = (current['origin'][0] + x, current['origin'][1] + y)
        hit = root_window_at(point)
        details.update(target_screen=point, target_window_before=hit,
                       target_occluded_before=hit != self.window['hwnd'])

    def _prepare_touch(self):
        self._require_touch_background()
        # Maa 5.16 SendMessage input_text always sends WM_ACTIVATE first;
        # an empty string sends no WM_CHAR, mouse input or foreground request.
        # Refresh for every contact because the user may switch focus between
        # recognized screens. This does not bypass the game's UI callbacks.
        self.guard.wait(self.native.post_input_text(''))
        notified = time.time()
        # Give background Unity frames time to process activation. A 50ms
        # candidate missed EventDetail; retain the isolated successful timing.
        self._touch_pause(.5)
        self._yield_to_mouse()
        self._require_touch_background()
        return notified

    touch_region = None

    def _scope_touch(self, details, start, end):
        if self.touch_region is not None:
            rect = self.touch_region.begin(start, end)
            if self.diagnostics:
                details['touch_region'] = rect
            self._require_touch_background()
            self.guard.check()

    def _yield_to_mouse(self):
        # Let a physical click finish BEFORE re-reading and authorizing the UI.
        # A long drag in another app must not starve the runner.
        from .window import u
        for _ in range(25):
            if not any(u.GetAsyncKeyState(key) & 0x8000 for key in (1, 2, 4)):
                return
            self._touch_pause(.012)

    def _require_touch_background(self):
        if check_identity(self.window)['foreground'] == self.window['hwnd']:
            raise TouchRequiresBackground('touch_requires_background')

    def _touch_pause(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.guard.check()
            time.sleep(min(.01, max(0, deadline-time.monotonic())))

    def release_input(self):
        try:
            self._release_input()
        finally:
            if self.touch_region is not None:
                self.touch_region.restore()

    def _release_input(self):
        if self.held:
            job = self.native.post_touch_up()
            deadline = time.monotonic()+0.5
            while not job.done and time.monotonic()<deadline:
                time.sleep(0.01)
            self.held = False
        if self.lease:
            original,target = self.lease
            self.lease = None
            if cursor_position() == target:
                set_cursor_position(original)

    def inactive(self):
        """Bounded cleanup also usable after Stop; do not re-enter guard.check()."""
        try:
            self.release_input()
        finally:
            job = self.native.post_inactive()
            deadline = time.monotonic() + 3
            while not job.done and time.monotonic() < deadline:
                time.sleep(.01)
            if not job.done or not job.succeeded:
                raise RuntimeError('controller_cleanup_failed')


def save_image(path: Path, image):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return write_image(path, image)
    except (OSError, cv2.error):
        return False
