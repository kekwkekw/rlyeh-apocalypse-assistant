"""Actual private captures plus explicit fault injection. Native input disconnected."""
import json
from pathlib import Path
import sys
import tempfile
import cv2

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant.controller import initialize,Controller
from offline_support import Guard, Controller
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.preflight import ScreenChecks,TICKET_BOX,runtime_profile
from rlyeh_assistant.fast_runtime import FastRunner,run_batch

initialize(ROOT);guard=Guard()
native=Controller()
profile=runtime_profile(json.loads((ROOT/'fixtures-private/profile.json').read_text()))
checks=ScreenChecks(ROOT)

def read(name):
    im=cv2.imread(str(ROOT/'local/captures'/name))
    if im is None:raise FileNotFoundError(name)
    return im

labels=json.loads((ROOT/'local/ticket-reviewed-labels.json').read_text())
for name,label in labels:assert checks.tickets(read(name))==int(label)
base=read(labels[0][0]);zero=base.copy();blank=base.copy()
x,y,w,h=TICKET_BOX
zero[y:y+h,x:x+w]=(20,25,25);blank[y:y+h,x:x+w]=(20,25,25)
zero[575:587,1221:1229]=base[575:587,1221:1229]
help_image=read('blocked-help-after.png');mission=read('unregistered-mission-after.png')
deck=read('fast-1794557747359133700-r1-5-DeckSelect.png');changed_party=deck.copy()
changed_party[200:288,290:376]=deck[310:398,290:376]
# The current contract preserves the user's party instead of pinning portraits.
assert checks.check('DeckSelect',changed_party)=={'depart_button':'matched'}
unavailable_depart=deck.copy();unavailable_depart[606:635,1147:1198]=0
try:checks.check('DeckSelect',unavailable_depart)
except RuntimeError as exc:assert str(exc).startswith('depart_unavailable')
else:raise AssertionError('unavailable depart accepted')
battle=read('legion-battle-FramePool-0.png');slow=battle.copy();slow[21:46,1065:1089]=0

class Replay:
    def __init__(self,image,after=None):
        self.native,self.window=native.native,native.window
        self.image,self.after=image,after
        self.input_method='Offline'
        self.clicks=0
    def screenshot(self):return self.image.copy()
    def click(self,*_):
        self.clicks+=1
        if self.after is None:raise AssertionError('UNEXPECTED_REPLAY_CLICK')
        self.image=self.after
        return {}
    def release_input(self):pass

cases=[('zero_before_skip',zero,None,'tickets_exhausted',0),
       ('unreadable_before_skip',blank,None,'ticket_count_unreadable',0),
       ('unavailable_depart',unavailable_depart,None,'depart_unavailable',0),
       ('unregistered_popup',mission,None,'startup_screen_unrecognized',0),
       ('registered_blocked_popup',help_image,None,'blocked_screen',0),
       ('popup_after_skip',base,mission,'next_state_timeout',1)]
results=[]
for name,im,after,reason,max_clicks in cases:
    replay=Replay(im,after);recog=Recognizer(ROOT,replay,guard,profile)
    observed=recog.recognize(im,replay.window['client']).state
    with tempfile.TemporaryDirectory(dir=ROOT/'local',prefix='preflight-replay-') as tmp:
        root=Path(tmp);(root/'local').mkdir()
        runner=FastRunner(root,replay,recog,guard,profile,lambda *_a,**_k:None,
                          execute=True,allow_start=True,screen_checks=checks)
        starts=[]
        def once(i):starts.append(i);return runner.run_once(name)
        try:run_batch(2,once,lambda _:None,lambda *_a,**_k:None);actual='DID_NOT_STOP'
        except RuntimeError as exc:actual=str(exc)
        row=dict(case=name,kind='injected' if name not in ('unregistered_popup','registered_blocked_popup') else 'real_capture_replay',
                 recognition=observed,reason=actual,attempted_clicks=replay.clicks,
                 starts=starts,pending=runner.pending.exists())
        row['passed']=actual.startswith(reason) and replay.clicks==max_clicks and starts==[1] and not runner.pending.exists()
        results.append(row);print(json.dumps(row),flush=True)
    if name in ('zero_before_skip','unreadable_before_skip'):
        cv2.imwrite(str(ROOT/'local/captures'/f'injected-{name}.png'),im)
for name,box in [('speed',(1065,21,24,25)),('auto',(1137,19,29,26))]:
    changed=battle.copy();x,y,w,h=box;changed[y:y+h,x:x+w]=0
    replay=Replay(changed,battle);recog=Recognizer(ROOT,replay,guard,profile)
    observed=recog.recognize(changed,replay.window['client']).state
    runner=FastRunner(ROOT,replay,recog,guard,profile,lambda *_a,**_k:None,execute=True,screen_checks=checks)
    action,_=runner.prepare_action(observed);replay.click(*action.point)
    verified,_=runner.prepare_action('BattleAuto')
    row=dict(case='repair_'+name,kind='injected_repair',passed=action.point==(x+w//2,y+h//2) and verified.point is None,attempted_clicks=replay.clicks)
    results.append(row);print(json.dumps(row),flush=True)
trained={name for name,_ in checks.spec['ticket_sources']}
(ROOT/'local/preflight-replay-verification.json').write_text(json.dumps({'ticket_captures':len(labels),'ticket_training':sum(name in trained for name,_ in labels),'ticket_holdouts':sum(name not in trained for name,_ in labels),'changed_party_depart_check':'passed','cases':results},indent=2))
raise SystemExit(0 if all(r['passed'] for r in results) else 2)
