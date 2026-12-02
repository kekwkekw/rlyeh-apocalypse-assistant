"""Controlled foreground window to measure occlusion and stray mouse input.

Only reviewed theme-list/top navigation is allowed. No run is created.
"""
import argparse
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import sys
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rlyeh_assistant.controller import Controller, initialize, save_image
from rlyeh_assistant.machine import run_transition
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.safety import StopGuard
from rlyeh_assistant.window import find_game, info, u


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['background', 'occluded'], required=True)
    parser.add_argument('--trials', type=int, choices=range(2, 13), default=6)
    args = parser.parse_args()
    if args.trials % 2:
        parser.error('Use an even count to return to the initial screen')
    sys.stdout.reconfigure(encoding='utf-8')
    initialize(ROOT)
    guard = StopGuard(ROOT, max_seconds=240)
    game = find_game()
    ctrl = Controller(game, guard, input_method='SendMessageCursorLease')
    profile = json.loads((ROOT / 'fixtures-private/profile.json').read_text())
    recog = Recognizer(ROOT, ctrl, guard, profile)
    run = f'background-{args.mode}-{time.time_ns()}'
    path = ROOT / 'local/logs' / f'{run}.jsonl'

    def log(event, **fields):
        row = dict(time=time.time(), event=event, **fields)
        with path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(row) + '\n')
        if event != 'recognition':
            print(json.dumps(row), flush=True)

    # Owned test surface, not an existing user application. Opaque and topmost.
    panel = tk.Tk()
    panel.title('Rlyeh input isolation test — F8 stops')
    panel.configure(bg='#143544')
    panel.overrideredirect(True)
    panel.attributes('-topmost', True)
    panel.attributes('-alpha', 1.0)
    x, y = game['origin']; width, height = game['client']
    geometry = f'{width + 20}x{height + 20}+{x - 10}+{y - 10}' if args.mode == 'occluded' else '350x200+1500+20'
    panel.geometry(geometry)
    label = tk.Label(panel, text=f'{args.mode.upper()} INPUT TEST\nF8: STOP\nOnly theme navigation; no resources used.',
                     fg='white', bg='#143544', font=('Segoe UI', 18))
    label.pack(expand=True)
    stray = []
    panel.bind_all('<ButtonPress>', lambda e: stray.append(dict(button=e.num, time=time.time())))
    panel.update()
    # Put the game above unrelated windows without activating it, then keep the
    # owned opaque panel above it. This makes the two conditions measurable.
    u.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
    if not u.SetWindowPos(game['hwnd'], 0, 0, 0, 0, 0, 0x0010 | 0x0001 | 0x0002):
        raise RuntimeError('test_z_order_setup_failed')
    u.GetAncestor.argtypes = [w.HWND, w.UINT]; u.GetAncestor.restype = w.HWND
    u.SetForegroundWindow.argtypes = [w.HWND]
    u.WindowFromPoint.argtypes = [w.POINT]; u.WindowFromPoint.restype = w.HWND
    panel_hwnd = int(u.GetAncestor(panel.winfo_id(), 2))
    u.SetForegroundWindow(panel_hwnd)
    panel.focus_force(); panel.update(); time.sleep(.5)

    def evidence():
        panel.update()
        current = info(game['hwnd'])
        if current['foreground'] != panel_hwnd:
            raise RuntimeError('test_panel_not_foreground')
        rect = info(panel_hwnd)['outer']
        gx, gy = current['origin']; gw, gh = current['client']
        intersection = max(0, min(gx + gw, rect[2]) - max(gx, rect[0])) * max(0, min(gy + gh, rect[3]) - max(gy, rect[1]))
        coverage = intersection / (gw * gh)
        roots = [int(u.GetAncestor(u.WindowFromPoint(w.POINT(gx + int(gw * px), gy + int(gh * py))), 2))
                 for px in (.05, .5, .95) for py in (.05, .5, .95)]
        if args.mode == 'occluded' and (coverage != 1 or any(h != panel_hwnd for h in roots)):
            raise RuntimeError('full_occlusion_not_established')
        if args.mode == 'background' and coverage != 0:
            raise RuntimeError('background_probe_overlaps_game')
        if args.mode == 'background' and any(h != game['hwnd'] for h in roots):
            raise RuntimeError('background_game_is_occluded')
        if stray:
            raise RuntimeError('stray_input_reached_test_panel')
        return dict(foreground=current['foreground'], panel=panel_hwnd, coverage=coverage,
                    sampled_top_windows=roots, stray_clicks=len(stray))

    try:
        log('condition', mode=args.mode, **evidence())
        for index in range(args.trials):
            evidence()
            image = ctrl.screenshot()
            state = recog.recognize(image, game['client']).state
            transition = {'ThemeSelect': 'open_theme', 'ThemeTop': 'back_to_themes'}.get(state)
            if transition is None:
                raise RuntimeError('unreviewed_navigation_source:' + state)
            save_image(ROOT / 'local/captures' / f'{run}-{index}-{state}.png', image)
            run_transition(ctrl, recog, profile, transition, log)
            log('trial_pass', index=index + 1, transition=transition, **evidence())
        log('PROBE_PASS', trials=args.trials, **evidence())
    except Exception as exc:
        log('STOP', reason=str(exc), stray_clicks=len(stray))
        raise SystemExit(2)
    finally:
        ctrl.release_input()
        panel.destroy()


if __name__ == '__main__':
    main()
