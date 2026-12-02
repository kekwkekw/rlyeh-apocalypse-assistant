"""Development only: one reviewed normal UI action, with exact source recognition."""
import argparse,json,sys,time
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'src'))
from rlyeh_assistant.controller import Controller,initialize,save_image
from rlyeh_assistant.window import find_game
from rlyeh_assistant.safety import StopGuard
from rlyeh_assistant.recognizer import Recognizer,point_to_client
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--point',nargs=2,type=int,required=True);p.add_argument('--name',required=True);p.add_argument('--wait',type=float,default=2);p.add_argument('--input-method',choices=('SendMessageCursorLease','AnchoredTouch'),default='SendMessageCursorLease')
a=p.parse_args();sys.stdout.reconfigure(encoding='utf-8')
if not a.name.replace('_','').replace('-','').isalnum():raise ValueError('invalid name')
guard=StopGuard(root);initialize(root);ctrl=Controller(find_game(),guard,input_method=a.input_method)
profile=json.loads((root/'fixtures-private/profile.json').read_text());recog=Recognizer(root,ctrl,guard,profile)
for _ in range(2):
    before=recog.recognize(ctrl.screenshot(),ctrl.window['client'])
    if before.state != a.state or before.state in ('UNKNOWN','BLOCKED'):raise RuntimeError('precondition:'+before.state)
    time.sleep(.3)
save_image(root/'local/captures'/f'{a.name}-before.png',ctrl.screenshot())
focus=ctrl.click(*point_to_client(a.point,profile['reference_size'],ctrl.window['client']))
time.sleep(min(a.wait,15));img=ctrl.screenshot();path=root/'local/captures'/f'{a.name}-after.png';save_image(path,img)
row=dict(time=time.time(),source=a.state,point=a.point,focus=focus,next=recog.recognize(img,ctrl.window['client']).state,image=str(path),development_step=True)
with (root/'local/logs/development-steps.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row)+'\n')
print(json.dumps(row));ctrl.release_input()
