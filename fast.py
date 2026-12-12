"""One Fast run by default; finite or unlimited batches stop on every failure."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
from rlyeh_assistant.controller import Controller, initialize, save_image
from rlyeh_assistant.fast_runtime import FastRunner, run_batch
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.safety import StopGuard
from rlyeh_assistant.window import find_game, cursor_position, fit_game_client, window_plan
from rlyeh_assistant.vision import resource_file
from rlyeh_assistant.preflight import startup_checks, ScreenChecks, runtime_profile
from rlyeh_assistant.strategy import Strategy, DEFAULT_PRIORITY, DIFFICULTIES, DEFAULT_DIFFICULTY
from rlyeh_assistant.session_control import SessionControl
from rlyeh_assistant.app_data import data_home,diagnostic_home,BUILD,completion_count
from rlyeh_assistant.ipc import StopSignal


def fingerprint():
    files = [Path(__file__),ROOT/'gui.py'] + sorted((ROOT / 'src/rlyeh_assistant').glob('*.py'))
    images = sorted((ROOT / 'fixtures-private/image').glob('*.png'))
    return dict(profile_sha256=hashlib.sha256(resource_file(ROOT, 'profile.json').read_bytes()).hexdigest(),
                preflight_sha256=hashlib.sha256(resource_file(ROOT, 'preflight.json').read_bytes()).hexdigest(),
                strategy_sha256=hashlib.sha256(resource_file(ROOT, 'strategy.json').read_bytes()).hexdigest(),
                code_sha256={str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
                images_sha256=hashlib.sha256(b''.join(f.name.encode() + hashlib.sha256(f.read_bytes()).digest() for f in images)).hexdigest())


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--debug', action='store_true')
    parser.add_argument('--difficulty', choices=DIFFICULTIES, default=DEFAULT_DIFFICULTY)
    parser.add_argument('--priority', default=','.join(DEFAULT_PRIORITY))
    parser.add_argument('--event-position', choices=('top','bottom'), default='top')
    parser.add_argument('--blessing', choices=('left','middle','right'), default='left')
    parser.add_argument('--start', '--start-normal', dest='start_normal', action='store_true', help='Start a fresh run on the currently selected theme')
    parser.add_argument('--resume', action='store_true', help='Count the current partial run as the first requested completion')
    parser.add_argument('--no-skip-tickets', action='store_true')
    parser.add_argument('--input-method', choices=('AnchoredTouch', 'SendMessageCursorLease'),
                        default='AnchoredTouch', help='AnchoredTouch requires a background game window; no automatic fallback')
    parser.add_argument('--shop-wait', type=int, choices=(0,10,20,30,40,50,60), default=0)
    parser.add_argument('--control-file', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--preflight', action='store_true', help='Read-only startup checks; no game input')
    parser.add_argument('--stop-file', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--stop-signal',help=argparse.SUPPRESS)
    parser.add_argument('--parent-pid',type=int,help=argparse.SUPPRESS)
    parser.add_argument('--runs', type=completion_count, default=1, help='Positive completion count or unlimited; default 1')
    parser.add_argument('--max-seconds', type=int, help='Optional active run deadline in seconds')
    parser.add_argument('--max-actions', type=int, help='Optional diagnostic decision limit')
    args = parser.parse_args()
    if args.start_normal and args.resume:
        parser.error('--start and --resume are mutually exclusive')
    args.resume = not args.start_normal
    args.max_seconds = args.max_seconds if args.max_seconds is not None else float('inf')
    args.max_actions = args.max_actions if args.max_actions is not None else None
    if args.max_seconds <= 0 or (args.max_actions is not None and args.max_actions < 1):
        parser.error('counts and optional limits must be positive')
    if args.shop_wait and args.control_file is None:
        parser.error('--shop-wait requires GUI session controls')
    if args.control_file and (args.control_file.resolve().parent != (data_home(ROOT)/'gui').resolve() or not args.control_file.name.endswith('.control.json')):
        parser.error('invalid control file path')
    batch_id = f'fast-{time.time_ns()}'
    path = diagnostic_home(ROOT) / 'logs' / f'{batch_id}.jsonl'
    try:path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:pass
    status_path = data_home(ROOT) / 'fast-batch-status.json'
    status = dict(batch=batch_id, requested=args.runs, completed=0, active_run=0, status='starting')

    def write_status():
        try:
            status_path.write_text(json.dumps(status, indent=2), encoding='utf-8')
        except OSError:
            pass

    def log(event, **fields):
        row = dict(time=time.time(), event=event, run_index=status['active_run'], **fields)
        try:
            if not args.parent_pid:
                with path.open('a', encoding='utf-8') as f:
                    f.write(json.dumps(row) + '\n')
        except OSError:
            pass
        print(json.dumps(row), flush=True)
        if event == 'batch_progress':
            status['completed'] = fields['completed']
        if event in ('PAUSED','SHOP_ARRIVED','RESUMED','SHOP_WAIT_COMPLETE'):
            status['status'] = {'PAUSED':'paused','SHOP_ARRIVED':'shop_wait','RESUMED':'running','SHOP_WAIT_COMPLETE':'running'}[event]
        write_status()

    ctrl = None
    def interrupted():
        try:
            if ctrl is not None:
                ctrl.inactive()
        finally:
            status['status'] = 'interrupted'
            write_status()

    try:
        touch_runtime = initialize(ROOT, args.input_method)
        guard = StopGuard(ROOT, max_seconds=90 if args.preflight else (float('inf') if args.runs is None else args.runs * args.max_seconds + 5 * (args.runs - 1) + 60),
                          request_file=args.stop_file,parent_pid=args.parent_pid,
                          stop_signal=StopSignal(args.stop_signal,create=False) if args.stop_signal else None)
        guard.cleanup=interrupted
        batch_deadline = guard.deadline
        log('WORKER_READY',build=BUILD,data_dir=str(data_home(ROOT)))
        control = SessionControl(args.control_file)
        if args.parent_pid:control.read_pipe(sys.stdin,guard.remote_stop)
        window = find_game()
        if args.preflight:
            plan=window_plan(window)
            if plan['needed']:
                log('PREFLIGHT',passed=None,preparation_required=True,planned_client=plan['client'],state='not_checked')
                status['status']='preparation_required';write_status();return
        if args.execute and not args.preflight:
            fitted, resized = fit_game_client(window,check=guard.check)
            if resized:
                log('WINDOW_RESIZED', before=window['client'], after=fitted['client'])
            window.update(fitted)
        report = startup_checks(ROOT,window,cursor_position(),pending_allowed=args.resume,input_method=args.input_method)
        report['touch_runtime'] = touch_runtime
        ctrl = Controller(window,guard,input_method=args.input_method)
        ctrl.diagnostics = args.debug
        if args.parent_pid and args.input_method == 'AnchoredTouch':
            log('TOUCH_TARGET',hwnd=window['hwnd'],pid=window['pid'])
        guard.cleanup=interrupted
        profile = runtime_profile(json.loads(resource_file(ROOT, 'profile.json').read_text()), not args.no_skip_tickets)
        if profile['reference_size'] != [1281,670]:
            raise RuntimeError('unreviewed_fast_reference_geometry')
        checks = ScreenChecks(ROOT, use_skip_tickets=not args.no_skip_tickets)
        recog = Recognizer(ROOT,ctrl,guard,profile)
        hashes = fingerprint()
        log('RUNTIME_FILES', **hashes)
        runner = FastRunner(ROOT, ctrl, recog, guard, profile, log, execute=args.execute,
                            debug=args.debug, allow_start=True, screen_checks=checks,
                            strategy=Strategy(ROOT,args.difficulty,args.priority.split(','),args.blessing,args.event_position),
                            use_skip_tickets=not args.no_skip_tickets, control=control, shop_wait=args.shop_wait)
        runner.controls_enabled=bool(args.execute)
        log('PREPARING',stage='screen')
        state,image = runner.stable(time.monotonic()+15)
        report.update(state=state)
        try:
            preview = runner.plan(state, image)
            report.update(point=preview.point, difficulty=preview.difficulty,
                          adjustment=preview.adjustment, drag_to=preview.drag_to)
        except RuntimeError as exc:
            if not args.execute or args.preflight:
                raise
            # Execution still supports bounded observation and recovery via GUI.
            log('PREFLIGHT', passed=False, warning=str(exc), **report)
        else:
            log('PREFLIGHT', passed=True, **report)
        if args.preflight:
            status['status']='ready'
            write_status()
            return
    except Exception as exc:
        status['status']='preflight_failed'
        if ctrl is not None:
            try:save_image(diagnostic_home(ROOT)/'captures'/f'{batch_id}-PREFLIGHT-STOP.png',ctrl.screenshot())
            except Exception:pass
        log('PREFLIGHT',passed=False,reason=str(exc))
        raise SystemExit(2)
    finally:
        if ctrl is not None:
            ctrl.release_input()

    guard.cleanup = interrupted

    def one(index):
        guard.check()
        status.update(active_run=index, status='running')
        guard.deadline = min(batch_deadline + guard.paused_seconds, time.monotonic() + args.max_seconds)
        log('RUN_START', requested=args.runs)
        complete = runner.run_once(f'{batch_id}-r{index}', max_actions=args.max_actions,
                                   initial=(state, image) if index == 1 else None, require_fresh=index > 1)
        guard.deadline = batch_deadline + guard.paused_seconds
        return complete

    def between(index):
        guard.check()
        if control.poll():
            runner.manual_pause('ThemeSelect')

    try:
        log('configuration', runs=args.runs, per_run_seconds=args.max_seconds if args.max_seconds != float('inf') else None,
            input_method=args.input_method,
            difficulty=args.difficulty, priority=args.priority, blessing=args.blessing, event_position=args.event_position,
            skip_tickets=not args.no_skip_tickets, shop_wait=args.shop_wait, resume=args.resume,
            per_run_actions=args.max_actions)
        completed = run_batch(args.runs, one, between, log)
        status['status'] = 'complete' if completed else 'dry_run'
    except Exception as exc:
        status['status'] = 'stopped'
        log('BATCH_STOP', reason=str(exc), completed=status['completed'], requested=args.runs)
        raise SystemExit(2)
    finally:
        ctrl.inactive()
        write_status()


if __name__ == '__main__':
    main()
