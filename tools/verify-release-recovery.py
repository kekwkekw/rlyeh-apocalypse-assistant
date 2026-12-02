import sys,json,tempfile
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from maa.controller import CustomController
from maa.tasker import Tasker
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.preflight import runtime_profile
from rlyeh_assistant.image_io import read_image
class Memory(CustomController):
 def connect(self):return True
 def request_uuid(self):return 'offline-recovery'
 def screencap(self):raise AssertionError('no live capture')
 def click(self,*args):raise AssertionError('no live input')
class Guard:
 def check(self):pass
 def wait(self,job):job.wait();return job
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
 Tasker.set_log_dir(tmp)
 native=Memory();native.post_connection().wait()
 class Controller:pass
 ctrl=Controller();ctrl.native=native
 profile=runtime_profile(json.loads((ROOT/'fixtures-private/profile.json').read_text()))
 recog=Recognizer(ROOT,ctrl,Guard(),profile)
 manifest=json.loads((ROOT/'fixtures-private/manifest.json').read_text())
 source=ROOT/'local/captures'/manifest['states']['BattleVictory']['source']
 base=read_image(source);cases=[]
 for outcome,state in [('victory','BattleVictory'),('defeat','BattleDefeat')]:
  ref=read_image(ROOT/'local/captures'/f'localized-{outcome}-reference.png')
  composed=base.copy();composed[70:137,844:1145]=ref[70:137,844:1145]
  cases.append(('composed_apocalypse_'+outcome,composed,state))
 cases.append(('actual_common_resume',read_image(ROOT/'local/captures/usability-resume-top-FramePool-0.png'),'ThemeTopResume'))
 cases.append(('dimmed_common_resume',(read_image(ROOT/'local/captures/usability-resume-top-FramePool-0.png')*.45).astype(np.uint8),'UNKNOWN'))
 cases.append(('actual_apocalypse_victory',read_image(ROOT/'local/captures/live-20261120-victory.png'),'BattleVictory'))
 cases.append(('actual_localized_defeat',read_image(ROOT/'local/captures/localized-defeat-reference.png'),'BattleDefeat'))
 cases.append(('actual_hover',read_image(next((ROOT/'local/release-validation/v0.1.0-rc5').rglob('*PREFLIGHT-STOP.png'))),'ThemeTop'))
 for name,state in [('blocked-help-after.png','BLOCKED'),('unregistered-mission-after.png','UNKNOWN')]:
  cases.append((name,read_image(ROOT/'local/captures'/name),state))
 cases.append(('dimmed_defeat', (read_image(ROOT/'local/captures/localized-defeat-reference.png')*.45).astype(np.uint8),'UNKNOWN'))
 cases.append(('dimmed', (cases[0][1]*.45).astype(np.uint8),'UNKNOWN'))
 results=[]
 for label,im,expected in cases:
  recog.event_context=None
  actual=recog.recognize(im,[1281,670]).state
  results.append(dict(case=label,expected=expected,actual=actual,passed=actual==expected))
 print(json.dumps(results,indent=2))
 (ROOT/'local/recovery-image-verification.json').write_text(json.dumps(results,indent=2))
 if not all(r['passed'] for r in results):raise SystemExit(1)
