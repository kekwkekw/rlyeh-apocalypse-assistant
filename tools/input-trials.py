"""Bounded, recognized navigation trials; halt on the first failed transition."""
import argparse,json,sys,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'src'))
from rlyeh_assistant.controller import Controller,initialize,INPUTS
from rlyeh_assistant.window import find_game
from rlyeh_assistant.safety import StopGuard
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.machine import run_transition
p=argparse.ArgumentParser();p.add_argument('--input',choices=INPUTS,required=True);p.add_argument('--count',type=int,default=6)
a=p.parse_args();sys.stdout.reconfigure(encoding='utf-8')
guard=StopGuard(root,max_seconds=240);initialize(root)
controller=Controller(find_game(),guard,input_method=a.input)
profile=json.loads((root/'fixtures-private/profile.json').read_text())
recog=Recognizer(root,controller,guard,profile)
out=root/'local/logs'/f'input-trial-{time.time_ns()}.jsonl'
def log(event,**data):
    row=dict(time=time.time(),event=event,**data)
    with out.open('a',encoding='utf-8') as f:f.write(json.dumps(row)+'\n')
try:
    for i in range(min(a.count,20)):
        state=recog.recognize(controller.screenshot(),controller.window['client']).state
        transition={'ThemeTopResume':'back_from_resume','ThemeSelect':'open_resume_theme'}.get(state)
        if not transition:raise RuntimeError(f'unexpected_state:{state}')
        run_transition(controller,recog,profile,transition,log)
        print(json.dumps(dict(trial=i+1,input=a.input,result='PASS',transition=transition)),flush=True)
        time.sleep(0.6)
except Exception as e:
    log('STOP',reason=str(e));print(f'STOP: {e}',flush=True);raise SystemExit(2)
finally:
    controller.release_input()
    print(str(out),flush=True)
