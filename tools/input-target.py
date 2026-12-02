"""Local mouse-event witness for the occluded-game input experiment."""
import json
import argparse
from pathlib import Path
import sys
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rlyeh_assistant.window import find_game

game = find_game()
parser = argparse.ArgumentParser()
parser.add_argument('--beside', action='store_true', help='Place this witness strictly outside the game rectangle')
args = parser.parse_args()
log = ROOT / 'local/logs' / f'mouse-witness-{time.time_ns()}.jsonl'
log.parent.mkdir(parents=True, exist_ok=True)
app = tk.Tk()
app.title('Rlyeh · 마우스 동시 사용 시험')
left, top, right, bottom = game['outer']
if args.beside:
    width = min(540, app.winfo_screenwidth()-right-35)
    if width < 300:
        raise RuntimeError('not_enough_space_beside_game')
    app.geometry(f'{width}x700+{right+18}+{max(0,top)}')
else:
    app.geometry(f'{right-left+40}x{bottom-top+40}+{max(0,left-10)}+{max(0,top-10)}')
canvas = tk.Canvas(app, background='#18384a', highlightthickness=0)
canvas.pack(fill='both', expand=True)
count = {'down': 0, 'up': 0, 'drag': 0, 'move': 0, 'key': 0}
heading = canvas.create_text(45, 50, anchor='nw', fill='white', font=('Malgun Gothic', 19),
                            text='마우스 동시 사용 시험\n클릭·드래그·키 입력 기록',width=440)
label = canvas.create_text(45, 150, anchor='nw', fill='#ffda82', font=('Malgun Gothic', 16), text=str(count),width=420)
canvas.create_rectangle(45, 230, 800, 450, fill='#245b6c', outline='#7bc6d8', width=3)
canvas.create_text(70, 260, anchor='nw', fill='white', font=('Malgun Gothic', 16),
                   text='시험 영역\n게임 기능·외부 전송 없음',width=380)

def event(kind, e):
    count[kind] += 1
    row = dict(time=time.time(), event=kind, x=e.x, y=e.y)
    if kind == 'key':
        row['key'] = e.keysym
    with log.open('a', encoding='utf-8') as file:
        file.write(json.dumps(row) + '\n')
    canvas.itemconfigure(label, text=str(count))

for binding, kind in (('<ButtonPress-1>', 'down'), ('<ButtonRelease-1>', 'up'),
                      ('<B1-Motion>', 'drag'), ('<Motion>', 'move'), ('<KeyPress>', 'key')):
    canvas.bind(binding, lambda e, kind=kind: event(kind, e))
canvas.focus_set()
app.mainloop()
