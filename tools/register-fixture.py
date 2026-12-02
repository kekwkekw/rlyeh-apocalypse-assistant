"""Register a locally reviewed screen; never derives actions from unknown images."""
import argparse, json, subprocess, sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('state'); p.add_argument('source'); p.add_argument('crops', help='JSON list of [x,y,w,h]')
p.add_argument('--blocked', action='store_true')
p.add_argument('--suppresses', nargs='*', default=[])
p.add_argument('--colors', default='[]', help='Reviewed HSV color conditions')
p.add_argument('--threshold',type=float,default=.94)
a = p.parse_args()
if not a.state.isidentifier(): raise ValueError('invalid state name')
if not .85 <= a.threshold <= 1: raise ValueError('threshold outside reviewed range')
manifest = root/'fixtures-private/manifest.json'
data = json.loads(manifest.read_text(encoding='utf-8-sig'))
data['states'][a.state] = dict(source=a.source,crops=json.loads(a.crops),blocked=a.blocked,suppresses=a.suppresses,colors=json.loads(a.colors),threshold=a.threshold)
manifest.write_text(json.dumps(data,indent=2),encoding='utf-8')
subprocess.run([sys.executable,str(root/'tools/build-fixtures.py'),str(manifest)],check=True)
