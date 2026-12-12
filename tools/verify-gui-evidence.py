"""Check a completed finite GUI run. This command never controls the game."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify(rows, count, hwnd=None, switching=False):
    """Each GUI owns one JSONL containing its worker events in arrival order."""
    def events(name):
        return [r for r in rows if r['event'] == name]

    indices = list(range(1, count+1))
    ends = events('RUN_COMPLETE')
    request, exits = events('GUI_WORKER_START'), events('GUI_WORKER_EXIT')
    cfg, done, inputs = events('configuration'), events('BATCH_COMPLETE'), events('input')
    milestones = [(r['event'], r.get('run_index')) for r in rows
                  if r['event'] in ('RUN_START','RUN_COMPLETE','batch_progress')]
    phases = ['RUN_START','RUN_COMPLETE','batch_progress']
    checks = {
        'gui_requested_count': len(request)==1 and request[0]['runs']==count and not request[0]['preflight'],
        'configuration_count': len(cfg)==1 and cfg[0]['runs']==count,
        'preflight_pass': len(events('PREFLIGHT'))==1 and events('PREFLIGHT')[0]['passed'] is True,
        'ordered_runs': milestones == [(phase, i) for i in indices for phase in phases],
        'progress': [r['completed'] for r in events('batch_progress')]==indices,
        'one_batch_complete': len(done)==1 and done[0]['completed']==done[0]['requested']==count,
        'no_failure_or_stop': not any(events(k) for k in ('STOP','BATCH_STOP','GUI_STOP_REQUEST','resume_after_observed_change')),
        'gui_exit_zero': len(exits)==1 and exits[0]['exit_code']==0 and rows[-1] is exits[0],
        'input_present': bool(inputs),
    }
    checks['completion_order'] = (len(done)==1 and len(ends)==count and len(exits)==1 and
        rows.index(ends[-1]) < rows.index(done[0]) < rows.index(exits[0]))
    checks['no_input_after_complete'] = (len(done)==1 and
        not any(r['event']=='input' for r in rows[rows.index(done[0])+1:]))
    checks['input_matches_decision'] = all(
        i>0 and rows[i-1]['event']=='decision' and rows[i-1]['state']==r['state']
        and rows[i-1]['run_index']==r['run_index'] and rows[i-1]['point'] is not None
        and not rows[i-1]['dry_run'] and r['run_index'] in indices
        for i,r in enumerate(rows) if r['event']=='input')
    checks['foreground_preserved'] = bool(inputs) and (
        (not switching and len({r['foreground_before'] for r in inputs})==1 and
         all(r['foreground_before']==r['foreground_after'] for r in inputs))
        or (switching and hwnd is not None and hwnd>0))
    if hwnd is not None:
        checks['game_stayed_background'] = hwnd>0 and all(
            hwnd not in (r['foreground_before'],r['foreground_after']) for r in inputs)

    result = []
    for index in indices:
        group = [r for r in rows if r.get('run_index')==index]
        transitions = [r['state'] for r in group if r['event']=='transition_confirmed']
        first = next((i for i,r in enumerate(group) if r['event']=='RUN_START'),None)
        end = next((i for i,r in enumerate(group) if r['event']=='RUN_COMPLETE'),None)
        returned = False
        if first is not None and end is not None and first<end:
            path = [r['state'] for r in group[first+1:end] if r['event']=='transition_confirmed']
            returned = (len(path)>1 and path[-1] in ('ThemeTop','ThemeSelect') and
                        'RunResult' in path[:-1] and group[end]['result']=='observed_result_and_return')
        checks[f'run_{index}_result_then_theme'] = returned
        controls = [r for r in group if r['event']=='input']
        checks[f'run_{index}_input_in_bounds'] = bool(controls) and first is not None and end is not None and all(
            first<i<end for i,r in enumerate(group) if r['event']=='input')
        result.append(dict(run=index, inputs=len(controls), stage_entries=transitions.count('StageIntro'),
                           battle_decisions=sum(r['event']=='decision' and r['state']=='BattleAuto' for r in group),
                           seconds=round(group[end]['time']-group[first]['time'],2)
                           if first is not None and end is not None else None))
    # The worker does not log individual screen-check readings. A decision
    # is not evidence of a specific ticket count or speed setting.
    return dict(passed=all(checks.values()),checks=checks,runs=result,clicks=len(inputs),
                pauses=len(events('PAUSED')),resource_readings='not recorded in GUI logs')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path,default=ROOT/'local')
    parser.add_argument('--gui-log',required=True,help='GUI log stem without .jsonl')
    parser.add_argument('--batch',help='Optionally compare the latest fast-batch-status.json')
    parser.add_argument('--runs',type=int,default=2)
    parser.add_argument('--game-hwnd',type=int)
    parser.add_argument('--allow-other-window-focus-changes',action='store_true')
    a=parser.parse_args()
    if a.runs<1 or not a.gui_log.replace('-','').isalnum():
        parser.error('invalid log/count')
    if a.allow_other_window_focus_changes and not (a.game_hwnd and a.game_hwnd>0):
        parser.error('focus-switch test requires a positive game HWND')
    log=a.data_dir/'gui'/f'{a.gui_log}.jsonl'
    rows=[json.loads(line) for line in log.read_text(encoding='utf-8-sig').splitlines() if line]
    report=verify(rows,a.runs,a.game_hwnd,a.allow_other_window_focus_changes)
    if a.batch:
        status=json.loads((a.data_dir/'fast-batch-status.json').read_text(encoding='utf-8'))
        report['checks']['latest_status_matches']=(status['batch']==a.batch and status['status']=='complete'
            and status['completed']==status['requested']==a.runs)
        report['passed']=all(report['checks'].values())
    report['gui_log']=a.gui_log
    print(json.dumps(report,indent=2))
    return 0 if report['passed'] else 2


if __name__=='__main__':
    raise SystemExit(main())
