"""Owned GUI commands; pausing never starts a new batch or changes its count."""
import json
import queue
import threading
from pathlib import Path


class SessionControl:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.sequence = 0
        self.paused = False
        self.reason = 'manual'
        self.commands=queue.Queue()
        self.options=None

    def read_pipe(self, stream, stop_event):
        def read():
            for line in stream:
                try:
                    row=json.loads(line)
                    if row.get('action')=='stop':stop_event.set()
                    else:self.commands.put(row)
                except (ValueError,TypeError):continue
        threading.Thread(target=read,daemon=True).start()

    def poll(self):
        rows=[]
        if self.path is not None and self.path.exists():
            try:rows.append(json.loads(self.path.read_text(encoding='utf-8')))
            except (OSError,ValueError):pass
        while True:
            try:rows.append(self.commands.get_nowait())
            except queue.Empty:break
        for row in sorted(rows,key=lambda r:r.get('sequence',0)):
            sequence=row.get('sequence',0)
            if not isinstance(sequence,int) or sequence<1 or row.get('action') not in ('pause','resume'):
                continue
            if sequence>self.sequence:
                self.sequence=sequence
                self.paused=row['action']=='pause'
                self.reason='manual'
                self.options=row.get('options')
        return self.paused

    def take_options(self):
        options=self.options;self.options=None
        return options

    def pause(self, reason):
        self.paused, self.reason = True, reason


def validate_resume(previous, current):
    # A manually finished/abandoned run is not evidence of our RunResult.
    theme = ('ThemeTop', 'ThemeSelect', 'DifficultySelect', 'ThemeTopResume')
    if current in ('UNKNOWN', 'BLOCKED'):
        raise RuntimeError('resume_state_unrecognized')


def user_at_game(window, *, allow_covered_cursor=False):
    from .window import check_identity, cursor_position, root_window_at
    info = check_identity(window)
    x, y = cursor_position()
    ox, oy = info['origin']; width, height = info['client']
    if info['foreground'] == info['hwnd']:
        return True
    inside = ox <= x < ox+width and oy <= y < oy+height
    from .window import u
    pressed = any(u.GetAsyncKeyState(key) & 0x8000 for key in (1,2))
    return bool(pressed) and inside and (not allow_covered_cursor or root_window_at((x,y)) == info['hwnd'])


def cursor_in_game(window, include_frame=False):
    from .window import check_identity, cursor_position
    info = check_identity(window)
    x,y = cursor_position(); ox,oy = info['origin']; width,height = info['client']
    if include_frame:
        ox,oy,right,bottom = info['outer']; width,height = right-ox,bottom-oy
    return ox <= x < ox+width and oy <= y < oy+height
