"""Opaque owned test window for a long background batch; never clicks the game.

Create local/CLOSE-COVER after the batch ends. Escape, changed foreground,
geometry changes or stray clicks create the shared STOP latch. Evidence is local.
"""
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import sys
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rlyeh_assistant.window import find_game, info, check_identity, u

finish = ROOT / 'local/CLOSE-COVER'
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('--stop-file',type=Path,required=True,help='Owned worker session stop file')
stop=parser.parse_args().stop_file.resolve()
if stop.parent != (ROOT/'local/gui').resolve() or stop.suffix != '.stop':
    raise ValueError('expected owned session stop file')
if finish.exists() or stop.exists():
    raise RuntimeError('existing_cover_or_stop_latch')
game = find_game()
panel = tk.Tk()
panel.title('Rlyeh covered batch validation')
panel.attributes('-topmost', True)
panel.attributes('-alpha', 1.0)
panel.configure(bg='#143544')
x,y = game['origin']; width,height = game['client']
panel.geometry(f'{width+20}x{height+20}+{x-10}+{y-10}')
tk.Label(panel, text='Rlyeh: fully covered batch validation\nF8 stops Fast. Escape stops and closes this cover.\nNo click should reach this test window.',
         bg='#143544', fg='white', font=('Segoe UI',20)).pack(expand=True)
panel.update()
u.GetAncestor.argtypes = [w.HWND,w.UINT]; u.GetAncestor.restype = w.HWND
u.WindowFromPoint.argtypes = [w.POINT]; u.WindowFromPoint.restype = w.HWND
hwnd = int(u.GetAncestor(panel.winfo_id(),2))
started = time.monotonic()
path = ROOT / 'local/logs' / f'cover-{time.time_ns()}.jsonl'
samples, clicks = 0, 0
expected_foreground = None

def record(event, **fields):
    row = dict(time=time.time(),event=event,**fields)
    with path.open('a',encoding='utf-8') as f:
        f.write(json.dumps(row)+'\n')
    if event != 'sample':
        print(json.dumps(row),flush=True)

def abort(reason):
    if not stop.exists():
        stop.write_text('cover validation stopped: '+reason,encoding='utf-8')
    record('COVER_STOP',reason=reason,samples=samples,stray_clicks=clicks)
    panel.destroy()

def stray(_event):
    global clicks
    clicks += 1
    abort('stray_click')

panel.bind_all('<ButtonPress>',stray)
panel.bind_all('<Escape>',lambda _e:abort('escape'))
panel.protocol('WM_DELETE_WINDOW', lambda: abort('test_window_closed'))

def tick():
    global samples, expected_foreground
    if finish.exists():
        record('COVER_COMPLETE',samples=samples,stray_clicks=clicks,duration=time.monotonic()-started)
        panel.destroy()
        return
    try:
        current = check_identity(game)
        rect = info(hwnd)['outer']
        gx,gy = current['origin']; gw,gh = current['client']
        coverage = max(0,min(gx+gw,rect[2])-max(gx,rect[0])) * max(0,min(gy+gh,rect[3])-max(gy,rect[1])) / (gw*gh)
        roots = [int(u.GetAncestor(u.WindowFromPoint(w.POINT(gx+int(gw*px),gy+int(gh*py))),2))
                 for px in (.05,.5,.95) for py in (.05,.5,.95)]
        if (coverage != 1 or any(h != hwnd for h in roots)
                or current['foreground'] == game['hwnd']
                or (expected_foreground is not None and current['foreground'] != expected_foreground)):
            if samples == 0 and time.monotonic()-started < 30:
                record('waiting_for_test_focus',foreground=current['foreground'],panel=hwnd,coverage=coverage,top_windows=roots)
                panel.after(1000,tick)
                return
            raise RuntimeError('coverage_or_foreground_changed')
        if time.monotonic()-started > 4000:
            raise RuntimeError('cover_deadline')
        if samples == 0:
            expected_foreground = current['foreground']
            record('COVER_READY',hwnd=hwnd,coverage=coverage,foreground=expected_foreground,
                   game_in_background=expected_foreground != game['hwnd'])
        samples += 1
        record('sample',foreground=current['foreground'],coverage=coverage,points_covered=9,stray_clicks=clicks)
    except Exception as exc:
        abort(str(exc))
        return
    panel.after(1000,tick)

record('COVER_START',hwnd=hwnd,game=game['hwnd'],log=str(path))
panel.after(300,tick)
panel.mainloop()
