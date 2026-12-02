"""Read-only verification of a completed bounded batch and its cover evidence."""
import argparse
import json
from pathlib import Path
import sys
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser()
parser.add_argument('--batch', required=True, help='Local log stem, e.g. fast-123')
parser.add_argument('--cover', required=True, help='Local cover log stem')
parser.add_argument('--runs', type=int, default=2)
args = parser.parse_args()
if not all(name.replace('-', '').isalnum() for name in (args.batch, args.cover)):
    parser.error('Invalid log stem')
if not 1 <= args.runs <= 5:
    parser.error('runs=1..5 required')

def read(stem):
    return [json.loads(line) for line in (ROOT / 'local/logs' / f'{stem}.jsonl').read_text().splitlines() if line]

rows, cover = read(args.batch), read(args.cover)
cfg = next(row for row in rows if row['event'] == 'configuration')
starts = [r for r in rows if r['event'] == 'RUN_START']
ends = [r for r in rows if r['event'] == 'RUN_COMPLETE']
batch_end = [r for r in rows if r['event'] == 'BATCH_COMPLETE']
inputs = [r for r in rows if r['event'] == 'input']
ready = next(r for r in cover if r['event'] == 'COVER_READY')
cover_start = next(r for r in cover if r['event'] == 'COVER_START')
samples = [r for r in cover if r['event'] == 'sample']
finished = batch_end[-1]['time'] if batch_end else rows[-1]['time']
expected_indices = list(range(1, args.runs + 1))
checks = {
    'requested_count': cfg['runs'] == args.runs,
    'exact_run_starts': [r['run_index'] for r in starts] == expected_indices,
    'exact_run_completions': [r['run_index'] for r in ends] == expected_indices,
    'one_batch_completion': len(batch_end) == 1 and batch_end[0]['completed'] == args.runs and batch_end[0]['requested'] == args.runs,
    'no_stop_or_resume': not any(r['event'] in ('STOP','BATCH_STOP','resume_after_observed_change') for r in rows),
    'no_input_after_completion': not any(r['time'] > finished for r in inputs),
    'background_established': ready['game_in_background'] and ready['foreground'] != cover_start['game'],
    'cover_spans_batch': bool(samples) and samples[0]['time'] <= cfg['time'] and samples[-1]['time'] >= finished + 10,
    'cover_conditions_maintained': bool(samples) and all(r['coverage'] == 1 and r['points_covered'] == 9 and r['foreground'] == ready['foreground'] and r['stray_clicks'] == 0 for r in samples),
    'input_preserved_background': bool(inputs) and all(r['foreground_before'] == ready['foreground'] == r['foreground_after'] for r in inputs),
    'cover_closed_normally': cover[-1]['event'] == 'COVER_COMPLETE' and not any(r['event'] == 'COVER_STOP' for r in cover),
}
gaps = [b['time']-a['time'] for a,b in zip(samples, samples[1:])]
checks['no_long_cover_sampling_gap'] = bool(gaps) and max(gaps) <= 3
run_results = []
for start, end in zip(starts, ends):
    index = start['run_index']
    actions = [r for r in inputs if r['run_index'] == index]
    run_results.append(dict(run=index, seconds=round(end['time']-start['time'],3), clicks=len(actions),
                            normal_skips=sum(r['state']=='NormalBattleDetail' for r in actions),
                            battle_victories=sum(r['state']=='BattleVictory' for r in actions),
                            ordinary_coin_repairs=sum(r['state']=='RepairOfferSelected' for r in actions)))
kst = timezone(timedelta(hours=9))
report = dict(batch=args.batch, cover=args.cover, passed=all(checks.values()), checks=checks,
              started_kst=datetime.fromtimestamp(cfg['time'],kst).isoformat(),
              ended_kst=datetime.fromtimestamp(finished,kst).isoformat(),
              seconds=round(finished-cfg['time'],3), runs=run_results,
              clicks=len(inputs), cover_samples=len(samples),
              max_cover_sample_gap=round(max(gaps,default=0),3))
out = ROOT / 'local' / f'{args.batch}-verification.json'
out.write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report,indent=2))
raise SystemExit(0 if report['passed'] else 2)
