"""Verify one completed GUI batch from private logs; no game input."""
import argparse
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

p=argparse.ArgumentParser();p.add_argument('--gui-log',required=True);p.add_argument('--batch',required=True);p.add_argument('--runs',type=int,default=2)
p.add_argument('--game-hwnd',type=int,help='Observed game HWND for an explicit background check')
p.add_argument('--allow-other-window-focus-changes',action='store_true',help='Test user switching between other apps; requires --game-hwnd. The game must remain background at every input endpoint.')
a=p.parse_args()
if not 1<=a.runs<=5 or any(not v.replace('-','').isalnum() for v in (a.gui_log,a.batch)):p.error('invalid log/count')
if a.allow_other_window_focus_changes and (a.game_hwnd is None or a.game_hwnd<=0):p.error('focus-switch test requires the observed positive game HWND')
def read(path):return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s]
gui=read(ROOT/'local/gui'/f'{a.gui_log}.jsonl');rows=read(ROOT/'local/logs'/f'{a.batch}.jsonl')
cfg=next(r for r in rows if r['event']=='configuration')
start=[r for r in rows if r['event']=='RUN_START'];end=[r for r in rows if r['event']=='RUN_COMPLETE']
done=[r for r in rows if r['event']=='BATCH_COMPLETE'];inputs=[r for r in rows if r['event']=='input']
worker=[r for r in gui if r['event']=='GUI_WORKER_START'];exits=[r for r in gui if r['event']=='GUI_WORKER_EXIT']
indices=list(range(1,a.runs+1))
checks={
 'gui_requested_count':len(worker)==1 and worker[0]['runs']==a.runs and not worker[0]['preflight'],
 'same_configuration':next(r for r in gui if r['event']=='configuration')['time']==cfg['time'],
 'exact_starts':[r['run_index'] for r in start]==indices,
 'exact_completions':[r['run_index'] for r in end]==indices,
 'one_batch_complete':len(done)==1 and done[0]['completed']==done[0]['requested']==a.runs,
 'no_failure_or_resume':not any(r['event'] in ('STOP','BATCH_STOP','resume_after_observed_change') for r in rows),
 'gui_exit_zero':len(exits)==1 and exits[0]['exit_code']==0 and bool(done) and exits[0]['gui_time']>done[0]['time'],
 'no_gui_stop':not any(r['event']=='GUI_STOP_REQUEST' for r in gui),
 'preflight_pass':any(r['event']=='PREFLIGHT' and r.get('passed') for r in rows),
 'no_input_after_complete':bool(done) and all(r['time']<done[0]['time'] for r in inputs),
}
gated=[]
for index,row in enumerate(rows):
 if row['event']=='input' and row['state'] in ('NormalBattleDetail','DeckSelect'):
  recent=rows[max(0,index-2):index]
  gated.append(any(r['event']=='screen_check' and r['state']==row['state'] and r['run_index']==row['run_index'] for r in recent))
checks['every_resource_or_party_click_gated']=bool(gated) and all(gated)
result=[]
for s,e in zip(start,end):
 i=s['run_index'];clicks=[r for r in inputs if r['run_index']==i]
 counters=[{k:r[k] for k in ('tickets','tickets_at_least','tickets_exact') if k in r}
           for r in rows if r['event']=='screen_check' and r['run_index']==i and ('tickets' in r or 'tickets_at_least' in r)]
 battle=[r for r in rows if r['event']=='screen_check' and r['run_index']==i and r['state']=='BattleAuto']
 result.append(dict(run=i,seconds=round(e['time']-s['time'],3),clicks=len(clicks),ticket_checks=counters,battle_setting_checks=len(battle)))
checks['battle_settings_checked_each_run']=len(result)==a.runs and all(r['battle_setting_checks']>=1 for r in result)
checks['background_preserved']=bool(inputs) and len({r['foreground_before'] for r in inputs})==1 and all(r['foreground_before']==r['foreground_after'] for r in inputs)
if a.allow_other_window_focus_changes:
 checks['background_preserved']=bool(inputs) and all(r['foreground_before']!=a.game_hwnd and r['foreground_after']!=a.game_hwnd for r in inputs)
if a.game_hwnd is not None:
 checks['game_stayed_background']=a.game_hwnd>0 and bool(inputs) and all(r['foreground_before']!=a.game_hwnd and r['foreground_after']!=a.game_hwnd for r in inputs)
kst=timezone(timedelta(hours=9))
report=dict(passed=all(checks.values()),batch=a.batch,gui_log=a.gui_log,checks=checks,runs=result,clicks=len(inputs),
            allow_other_window_focus_changes=a.allow_other_window_focus_changes,
            foreground_endpoint_changes=[{k:r[k] for k in ('time','state','foreground_before','foreground_after')} for r in inputs if r['foreground_before']!=r['foreground_after']],
            game_hwnd=a.game_hwnd,
            strategy={k:cfg.get(k) for k in ('difficulty','priority','blessing','event_position')},
            started_kst=datetime.fromtimestamp(cfg['time'],kst).isoformat(),ended_kst=datetime.fromtimestamp(done[-1]['time'],kst).isoformat() if done else None)
(ROOT/'local'/f'{a.batch}-gui-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2));raise SystemExit(0 if report['passed'] else 2)
