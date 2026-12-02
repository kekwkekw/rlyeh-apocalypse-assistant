"""One reviewed UI input using a raw Maa controller, isolated from RAA input.

No game hooks or automatic retry. Optional activation notification and cursor
parking are explicit diagnostic controls; parking never moves to the click target.
Private evidence only. Existing Fast pending state is deliberately preserved.
"""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
bootstrap = argparse.ArgumentParser(add_help=False)
bootstrap.add_argument('--sdk', type=Path)
early, _ = bootstrap.parse_known_args()
if early.sdk:
    sdk = early.sdk.resolve()
    if not sdk.is_relative_to(ROOT/'local') or not (sdk/'maa').is_dir():
        raise ValueError('isolated SDK must be under local/')
    sys.path.insert(0,str(sdk))
from maa.controller import Win32Controller
from maa.define import MaaWin32ScreencapMethodEnum as Capture, MaaWin32InputMethodEnum as Input
from rlyeh_assistant.controller import initialize, save_image
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.preflight import ScreenChecks
from rlyeh_assistant.safety import StopGuard
from rlyeh_assistant.window import find_game, check_identity, cursor_position, set_cursor_position, root_window_at, u


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--sdk', type=Path)
    p.add_argument('--state', choices=('NormalBattleDetail','RelicReward','EventDetail','DeckSelect','RestDetail','EventNext'),default='NormalBattleDetail')
    p.add_argument('--occlusion', choices=('covered','uncovered'), help='Require the reviewed input point to have this hit-test condition')
    p.add_argument('--hold', type=float, default=.16)
    p.add_argument('--keyboard', choices=('AnchoredTouch', 'Null', 'SendMessage'), default='AnchoredTouch')
    p.add_argument('--foreground', action='store_true', help='Require game foreground; does not activate it')
    p.add_argument('--observe-only', action='store_true')
    p.add_argument('--no-held-captures', action='store_true', help='Use an exact hold sleep like MAA, without capture overhead')
    p.add_argument('--activate-hint', action='store_true', help='Send Maa WM_ACTIVATE via empty text then wait --settle; no foreground switch')
    p.add_argument('--activate-after-down', action='store_true', help='Repeat activation notification after synthetic contact delivery')
    p.add_argument('--pre-activation-styles', action='store_true', help='Diagnostic: apply Maa activation-suppression bits before activation notification, restore only owned bits')
    p.add_argument('--pre-layered', action='store_true', help='Diagnostic: prepare an opaque layered window; no hiding, raising or foreground switch')
    p.add_argument('--settle',type=float,default=.5)
    p.add_argument('--baseline-seconds',type=float,default=1,help='Capture interval before activation; zero matches production timing more closely')
    p.add_argument('--early-recognition',action='store_true',help='Run existing recognizer .16s after release, as Fast does')
    p.add_argument('--park-cursor', action='store_true', help='Diagnostic setup only: park outside before samples, never at the click target')
    args = p.parse_args()
    if not .05 <= args.hold <= 3:
        p.error('hold must be .05..3 seconds')
    if not 0<=args.settle<=1:
        p.error('settle must be 0..1 seconds')
    if not 0<=args.baseline_seconds<=2:
        p.error('baseline-seconds must be 0..2')
    sys.stdout.reconfigure(encoding='utf-8')
    initialize(ROOT)
    guard = StopGuard(ROOT, max_seconds=35)
    window = find_game()
    if args.park_cursor:
        set_cursor_position((window['outer'][2]+60,500))
    native = Win32Controller(window['hwnd'], Capture.FramePool, Input.AnchoredTouch, getattr(Input,args.keyboard))
    held = False
    owned_styles = 0
    setter = u.SetWindowLongPtrW
    setter.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_ssize_t]
    setter.restype=ctypes.c_ssize_t
    def set_style(value):
        ctypes.set_last_error(0)
        previous=setter(window['hwnd'],-20,value)
        error=ctypes.get_last_error()
        if previous==0 and error:raise ctypes.WinError(error)
    def cleanup():
        nonlocal held,owned_styles
        try:
            jobs=[]
            if held:jobs.append(native.post_touch_up());held=False
            jobs.append(native.post_inactive())
            for job in jobs:
                deadline=time.monotonic()+3
                while not job.done and time.monotonic()<deadline:time.sleep(.01)
                if not job.done or not job.succeeded:raise RuntimeError('diagnostic_cleanup_failed')
        finally:
            if owned_styles and u.IsWindow(window['hwnd']):
                set_style(u.GetWindowLongPtrW(window['hwnd'],-20)&~owned_styles)
                owned_styles=0
    guard.cleanup = cleanup
    native.set_screenshot_use_raw_size(True)
    guard.wait(native.post_connection())
    ctrl = SimpleNamespace(native=native, window=window)
    profile = json.loads((ROOT/'fixtures-private/profile.json').read_text())
    recog = Recognizer(ROOT, ctrl, guard, profile)
    name = f'touch-isolation-{time.time_ns()}'
    evidence = ROOT/'local/captures'/name
    evidence.mkdir(parents=True,exist_ok=True)
    rows=[]
    def snap(label):
        info=check_identity(window)
        img=guard.wait(native.post_screencap()).get()
        rows.append(dict(time=time.time(),phase=label,foreground=info['foreground'],cursor=cursor_position(),
                         sha=hashlib.sha256(img.tobytes()).hexdigest()))
        save_image(evidence/f'{len(rows):03}-{label}.png',img)
        return img
    def wait_capture(seconds,label):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            guard.check();snap(label);time.sleep(.08)
    try:
        for _ in range(2):
            img=snap('before')
            state=recog.recognize(img,window['client']).state
            if state!=args.state:raise RuntimeError('precondition:'+state)
            time.sleep(.3)
        ScreenChecks(ROOT).check(state,img)
        before=check_identity(window)
        point = {'NormalBattleDetail':(1180,552),'RelicReward':(410,335),'EventDetail':(1179,554),'DeckSelect':(1169,620),'RestDetail':(1179,554),'EventNext':(1152,553)}[state]
        screen_point=(before['origin'][0]+point[0],before['origin'][1]+point[1])
        hit=root_window_at(screen_point)
        rows.append(dict(time=time.time(),phase='input-precondition',point=point,screen_point=screen_point,
                         hit=hit,foreground=before['foreground'],cursor=cursor_position()))
        if args.occlusion and ((hit != window['hwnd']) != (args.occlusion=='covered')):
            raise RuntimeError('occlusion_precondition')
        if (before['foreground']==window['hwnd']) != args.foreground:
            raise RuntimeError('foreground_precondition')
        x,y=cursor_position();left,top,right,bottom=before['outer']
        if left<=x<right and top<=y<bottom:raise RuntimeError('cursor_inside_game')
        wait_capture(args.baseline_seconds,'baseline')
        if args.pre_layered:
            current=u.GetWindowLongPtrW(window['hwnd'],-20)
            if current & 0x80000:raise RuntimeError('already_layered')
            owned_styles|=0x80000
            set_style(current|0x80000)
            alpha=u.SetLayeredWindowAttributes
            alpha.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_ubyte,ctypes.c_uint32]
            alpha.restype=ctypes.c_int
            if not alpha(window['hwnd'],0,255,2):raise ctypes.WinError(ctypes.get_last_error())
            rows.append(dict(time=time.time(),phase='pre-layered-opaque',before=current))
        if args.pre_activation_styles:
            if args.foreground:raise ValueError('pre-activation styles are background-only')
            current=u.GetWindowLongPtrW(window['hwnd'],-20)
            added=0x08040000 & ~current
            owned_styles|=added
            set_style(current|added)
            rows.append(dict(time=time.time(),phase='pre-activation-styles',before=current,added=added))
        if args.activate_hint:
            if args.keyboard!='SendMessage':raise ValueError('activation hint needs SendMessage keyboard')
            guard.wait(native.post_input_text(''))
            if args.no_held_captures:time.sleep(args.settle)
            else:wait_capture(args.settle,'activation-settle')
        if not args.observe_only:
            guard.reserve_click()
            held=True
            guard.wait(native.post_touch_down(*point))
            if args.activate_after_down:
                if args.keyboard!='SendMessage':raise ValueError('activation hint needs SendMessage keyboard')
                guard.wait(native.post_input_text(''))
            if args.no_held_captures:
                time.sleep(args.hold)
            else:
                wait_capture(args.hold,'down')
            guard.wait(native.post_touch_up());held=False
            if args.early_recognition:
                time.sleep(.16)
                early_state=recog.recognize(snap('early-recognition'),window['client']).state
                rows.append(dict(time=time.time(),phase='early-result',state=early_state,
                                 foreground=check_identity(window)['foreground'],cursor=cursor_position()))
        # No Tasker operation / inactive / controller destruction in this interval.
        wait_capture(4,'after')
        img=snap('final');after=recog.recognize(img,window['client']).state
        rows.append(dict(time=time.time(),phase='outcome',state_before=state,state_after=after))
        print(json.dumps(dict(name=name,state_before=state,state_after=after,hold=args.hold,keyboard=args.keyboard,
                              foreground=args.foreground,changed_frames=sum(a.get('sha')!=b.get('sha') for a,b in zip(rows,rows[1:]) if 'sha' in a and 'sha' in b))))
    finally:
        try:
            cleanup()
            time.sleep(.2)
            info=check_identity(window)
            rows.append(dict(time=time.time(),phase='cleanup',foreground=info['foreground'],cursor=cursor_position()))
        finally:
            (ROOT/'local/logs'/f'{name}.json').write_text(json.dumps(dict(args=vars(args),samples=rows),indent=2,default=str))
            guard.event.set()


if __name__=='__main__':
    main()
