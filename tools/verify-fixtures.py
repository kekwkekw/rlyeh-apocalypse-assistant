"""Local-only holdout recognition; never sends input."""
import json
import sys
from pathlib import Path
import cv2
import numpy as np
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
from rlyeh_assistant.controller import Controller, initialize
from rlyeh_assistant.recognizer import Recognizer
from offline_support import Guard, Controller
sys.stdout.reconfigure(encoding="utf-8")
guard = Guard()
initialize(root)
controller = Controller()
profile = json.loads((root / "fixtures-private/profile.json").read_text(encoding="utf-8"))
manifest = json.loads((root / "fixtures-private/manifest.json").read_text(encoding="utf-8-sig"))
recognizer = Recognizer(root, controller, guard, profile)
rows = []
for state, spec in manifest["states"].items():
    # Crop source is index 1. Only independently captured index 0/2 are holdouts.
    if '-FramePool-' not in spec['source']:
        continue
    prefix = spec["source"].rsplit('-', 1)[0]
    for source in sorted((root / 'local/captures').glob(prefix + '-*.png')):
        if source.name == spec["source"]:
            continue
        img = cv2.imread(str(source))
        actual = recognizer.recognize(img, profile["reference_size"]).state
        expected = 'BLOCKED' if spec.get('blocked') else state
        rows.append(dict(source=source.name, expected=expected, actual=actual, passed=expected==actual))
base = cv2.imread(str(root / 'local/captures/theme_top-FramePool-1.png'))
for name, img in [('black',np.zeros_like(base)), ('dim_overlay',(base * 0.45).astype(np.uint8))]:
    actual = recognizer.recognize(img, profile["reference_size"]).state
    rows.append(dict(source=name,expected='UNKNOWN',actual=actual,passed=actual=='UNKNOWN'))
(root / 'local/fixture-verification.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
for row in rows:
    print(json.dumps(row))
if not all(row['passed'] for row in rows):
    raise SystemExit(1)
print(f"PASS {len(rows)} local recognition cases; no clicks")
