"""One recognized menu navigation only; experimental input, no run/reward actions."""
import argparse
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rlyeh_assistant.controller import Controller, initialize, save_image
from rlyeh_assistant.machine import run_transition
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.safety import StopGuard
from rlyeh_assistant.window import check_identity, cursor_position, find_game, u


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('transition', choices=('back_to_themes', 'open_theme'))
    parser.add_argument('--delay', type=float, default=2)
    parser.add_argument('--hold', type=float, default=0,
                        help='Diagnostic hold, up to 30 seconds; default uses normal click')
    parser.add_argument('--stop-after', type=float, help='Request Stop during the diagnostic hold')
    args = parser.parse_args()
    if not 0 <= args.delay <= 10 or not 0 <= args.hold <= 30:
        parser.error('delay=0..10 and hold=0..30 required')
    if args.stop_after is not None and not 0 < args.stop_after < args.hold:
        parser.error('stop-after must be inside the diagnostic hold')
    initialize(ROOT)
    name = f'touch-trial-{time.time_ns()}'
    stop_file = ROOT / 'local/gui' / (name + '.stop')
    stop_file.parent.mkdir(parents=True, exist_ok=True)
    guard = StopGuard(ROOT, max_seconds=60, request_file=stop_file)
    output = ROOT / 'local/logs' / (name + '.jsonl')
    window = find_game()
    u.WindowFromPoint.argtypes = [w.POINT]
    u.WindowFromPoint.restype = w.HWND

    def snapshot():
        current = check_identity(window)
        cursor = cursor_position()
        return dict(cursor=cursor, cursor_window=int(u.WindowFromPoint(w.POINT(*cursor)) or 0),
                    foreground=current['foreground'], outer=current['outer'],
                    style=u.GetWindowLongPtrW(window['hwnd'], -16),
                    exstyle=u.GetWindowLongPtrW(window['hwnd'], -20))

    def log(event, **data):
        row = dict(time=time.time(), event=event, **data)
        with output.open('a', encoding='utf-8') as file:
            file.write(json.dumps(row) + '\n')
        if event != 'recognition':
            print(json.dumps(row), flush=True)

    class TrialController(Controller):
        def click(self, x, y):
            if not args.hold:
                return super().click(x, y)
            before = check_identity(self.window)
            self.guard.reserve_click()
            try:
                self.held = True
                self.guard.wait(self.native.post_touch_down(x, y))
                log('TOUCH_HELD', seconds=args.hold, **snapshot())
                if args.stop_after is not None:
                    timer = threading.Timer(args.stop_after, lambda: stop_file.write_text('test_stop'))
                    timer.daemon = True
                    timer.start()
                deadline = time.monotonic() + args.hold
                while time.monotonic() < deadline:
                    self.guard.check()
                    time.sleep(.02)
                self.guard.wait(self.native.post_touch_up())
                self.held = False
            finally:
                self.release_input()
            return dict(foreground_before=before['foreground'],
                        foreground_after=check_identity(self.window)['foreground'])

    controller = TrialController(window, guard, input_method='AnchoredTouch')
    def cleanup():
        try:
            controller.inactive()
        finally:
            log('CLEANUP', **snapshot())
    guard.cleanup = cleanup
    profile = json.loads((ROOT / 'fixtures-private/profile.json').read_text())
    recognizer = Recognizer(ROOT, controller, guard, profile)
    try:
        log('BEFORE', **snapshot())
        time.sleep(args.delay)
        save_image(ROOT / 'local/captures' / (name + '-before.png'), controller.screenshot())
        run_transition(controller, recognizer, profile, args.transition, log)
        save_image(ROOT / 'local/captures' / (name + '-after.png'), controller.screenshot())
        log('AFTER', **snapshot())
    except Exception as exc:
        log('STOP', reason=str(exc), **snapshot())
        raise SystemExit(2)
    finally:
        cleanup()
        guard.event.set()
        print(str(output), flush=True)


if __name__ == '__main__':
    main()
