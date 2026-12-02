"""Live foreground refusal and pause/resume verification; no delivered game input."""
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant.controller import Controller, TouchRequiresBackground, initialize, save_image
from rlyeh_assistant.fast_runtime import FastRunner
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.safety import StopGuard
from rlyeh_assistant.session_control import SessionControl
from rlyeh_assistant.window import find_game, cursor_position, check_identity

sys.stdout.reconfigure(encoding='utf-8')
initialize(ROOT)
guard=StopGuard(ROOT,max_seconds=60)
window=find_game()
if window['foreground']!=window['hwnd']:
    raise RuntimeError('test_requires_foreground_game')
ctrl=Controller(window,guard,input_method='AnchoredTouch')
profile=json.loads((ROOT/'fixtures-private/profile.json').read_text())
recog=Recognizer(ROOT,ctrl,guard,profile)
name=f'touch-background-guard-{time.time_ns()}'
path=ROOT/'local/gui'/f'{name}.control.json'
output=ROOT/'local/logs'/f'{name}.jsonl'
def log(event,**fields):
    row=dict(time=time.time(),event=event,**fields)
    with output.open('a',encoding='utf-8') as file:file.write(json.dumps(row)+'\n')
    print(json.dumps(row),flush=True)

try:
    state='UNKNOWN'
    for _ in range(10):
        frame=ctrl.screenshot()
        state=recog.recognize(frame,window['client']).state
        if state in ('ThemeSelect','ThemeTop'):break
        time.sleep(.3)
    if state not in ('ThemeSelect','ThemeTop'):
        save_image(ROOT/'local/captures/touch-guard-precondition.png',frame)
        raise RuntimeError('test_requires_theme_menu:'+state)
    before=cursor_position()
    try:
        ctrl.click(*( (1072,510) if state=='ThemeSelect' else (34,25) ))
    except TouchRequiresBackground:
        log('INPUT_REFUSED',cursor_before=before,cursor_after=cursor_position(),
            foreground=check_identity(window)['foreground'])
    else:
        raise RuntimeError('foreground_refusal_failed')
    control=SessionControl(path)
    runner=FastRunner(ROOT,ctrl,recog,guard,profile,log,control=control)
    runner.controls_enabled=True
    log('CONTROL_READY',path=str(path))
    state,_=runner.stable(time.monotonic()+15)
    log('PASS',state=state,foreground=check_identity(window)['foreground'],cursor=cursor_position())
finally:
    ctrl.inactive()
    guard.event.set()
