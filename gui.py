"""Desktop controls for current-screen Fast runs."""
from pathlib import Path
import itertools,json,os,queue,subprocess,sys,tkinter as tk
from tkinter import ttk
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant import window as _dpi
from rlyeh_assistant.gui_process import Worker,status_text
from rlyeh_assistant.desktop_controls import Hotkey,Notifier,HOTKEYS,GuiInstance
from rlyeh_assistant.app_data import BUILD,data_home,load_settings,save_settings,positive_count,prune_diagnostics

DIFFICULTY_LABELS={'노멀':'normal','하드':'hard','엘드리치':'eldritch','해방된 최고 난이도':'highest'}
INPUT_LABELS={'터치 · 배경 실행 · 다른 작업 가능':'AnchoredTouch','기존 방식 · 마우스 동시 사용 불가':'SendMessageCursorLease'}
NODE_LABELS={'special':'스페셜','normal':'일반','event':'이벤트','exceed':'익시드'}
PRIORITY_LABELS={' > '.join(NODE_LABELS[k] for k in order):order for order in itertools.permutations(NODE_LABELS)}

class App:
    def __init__(self,window,instance=None):
        self.window,self.instance=window,instance
        self.worker=Worker(ROOT);self.closing=False;self.busy=False;self.mode=None
        self.finished=False;self.paused=False;self.hotkey=None;self.notifier=None
        self.hotkey_events=queue.Queue();self.vars={};self.mutable=[];self.fixed=[]
        self.saved=load_settings(ROOT)
        manifest=ROOT/'PACKAGE_MANIFEST.json'
        release=json.loads(manifest.read_text(encoding='utf-8')) if manifest.is_file() else {}
        label=('v'+release['version']+('-'+release['candidate'] if release.get('candidate') else '')) if release else '개발본'
        window.title(f'Rlyeh Apocalypse Assistant · {label} · {BUILD}')
        area=_dpi.work_area(window.winfo_id());width=min(720,area[2]-area[0]-24);height=min(840,area[3]-area[1]-48)
        window.geometry(f'{width}x{height}+{max(area[0],area[2]-width-16)}+{area[1]+12}')
        window.minsize(min(520,width),min(460,height))
        style=ttk.Style(window);style.configure('TLabel',font=('Malgun Gothic',10));style.configure('TButton',font=('Malgun Gothic',10),padding=5)
        header=ttk.Frame(window,padding=(16,10));header.pack(fill='x')
        ttk.Label(header,text='아포칼립스 · Fast',font=('Malgun Gothic',17,'bold')).pack(anchor='w')
        ttk.Label(header,text=f'{label} · 빌드 {BUILD}').pack(anchor='w')
        ttk.Label(header,text='현재 테마 · 최근 사신 · 현재 편성 / 진행 중인 판도 완료하면 1회',wraplength=660).pack(anchor='w')
        menu=tk.Menu(window);help_menu=tk.Menu(menu,tearoff=False)
        help_menu.add_command(label='사용 안내',command=lambda:self.open_document('USER_GUIDE'))
        help_menu.add_command(label='라이선스 · 소스',command=lambda:self.open_document('LICENSE_NOTICE'))
        help_menu.add_command(label='기록 폴더 열기',command=self.open_logs)
        help_menu.add_command(label='오래된 진단 정리',command=self.prune)
        help_menu.add_command(label='GUI 다시 열기',command=self.restart)
        menu.add_cascade(label='도움말',menu=help_menu);window.configure(menu=menu)
        footer=ttk.Frame(window,padding=(16,8));footer.pack(side='bottom',fill='x')
        buttons=ttk.Frame(footer);buttons.pack(fill='x')
        self.check=ttk.Button(buttons,text='사전 검사',command=lambda:self.start(True));self.check.pack(side='left')
        self.start_button=ttk.Button(buttons,text='Start',command=lambda:self.start(False));self.start_button.pack(side='left',padx=6)
        self.stop_button=ttk.Button(buttons,text='Stop',command=self.stop,state='disabled');self.stop_button.pack(side='left')
        self.pause_button=ttk.Button(buttons,text='일시정지',command=self.toggle_pause,state='disabled');self.pause_button.pack(side='left',padx=6)
        self.status=tk.StringVar(value='대기 · Start에서 창을 준비하고 현재 화면부터 진행합니다.')
        self.status_label=ttk.Label(footer,textvariable=self.status,wraplength=660);self.status_label.pack(anchor='w',pady=(8,3))
        self.progress=tk.StringVar(value='완료 0회');ttk.Label(footer,textvariable=self.progress).pack(anchor='w')
        self.details=tk.Text(footer,height=4,wrap='word',font=('Malgun Gothic',9),state='disabled');self.details.pack(fill='x',pady=4)
        outer=ttk.Frame(window);outer.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(outer,highlightthickness=0);scroll=ttk.Scrollbar(outer,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');self.canvas.pack(side='left',fill='both',expand=True)
        body=ttk.Frame(self.canvas,padding=(16,6));content=self.canvas.create_window((0,0),window=body,anchor='nw')
        body.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(content,width=e.width))
        window.bind('<Configure>',lambda e:self.status_label.configure(wraplength=max(300,window.winfo_width()-40)) if e.widget==window else None)
        self.canvas.bind_all('<MouseWheel>',self.wheel,add='+')
        row=ttk.Frame(body);row.pack(fill='x',pady=5);ttk.Label(row,text='완료할 횟수',width=15).pack(side='left')
        self.count=self.var('count','1')
        self.count_box=ttk.Combobox(row,textvariable=self.count,values=('1','2','3','5','10','20'),width=7);self.count_box.pack(side='left');self.fixed.append(self.count_box)
        self.debug=self.var('debug',False,boolean=True)
        self.debug_box=ttk.Checkbutton(row,text='디버그 화면 저장',variable=self.debug);self.debug_box.pack(side='left',padx=12);self.fixed.append(self.debug_box)
        for label,key,values,fixed in (
            ('난이도','difficulty',tuple(DIFFICULTY_LABELS),False),
            ('경로 우선순위','priority',tuple(PRIORITY_LABELS),False),
            ('일반 이벤트','event_position',('맨 위 · 진행 성향','맨 아래 · 거절 성향'),False),
            ('은총 선택','blessing',('왼쪽','가운데','오른쪽'),False),
            ('일시정지 단축키','pause_key',tuple(HOTKEYS),True),
            ('입력 방식','input_method',tuple(INPUT_LABELS),True)):
            variable=self.var(key,values[0],values=values);setattr(self,key,variable)
            row=ttk.Frame(body);row.pack(fill='x',pady=4);ttk.Label(row,text=label,width=15).pack(side='left')
            box=ttk.Combobox(row,textvariable=variable,values=values,state='readonly');box.pack(side='left',fill='x',expand=True)
            (self.fixed if fixed else self.mutable).append(box)
        self.skip_tickets=self.var('skip_tickets',True,boolean=True);self.shop_enabled=self.var('shop_enabled',False,boolean=True)
        for text,variable in [('일반 전투에 스킵 티켓 사용',self.skip_tickets),('숍 도착 시 대기 · 직접 조작하면 재개할 때까지 정지',self.shop_enabled)]:
            box=ttk.Checkbutton(body,text=text,variable=variable);box.pack(anchor='w',pady=4);self.mutable.append(box)
        row=ttk.Frame(body);row.pack(fill='x',pady=4);ttk.Label(row,text='숍 대기 시간',width=15).pack(side='left')
        self.shop_seconds=self.var('shop_seconds','30',values=('10','20','30','40','50','60'))
        box=ttk.Combobox(row,textvariable=self.shop_seconds,values=('10','20','30','40','50','60'),state='readonly',width=6);box.pack(side='left');self.mutable.append(box)
        ttk.Label(row,text='초').pack(side='left')
        self.notify_enabled=self.var('notify_enabled',True,boolean=True);self.notify_sound=self.var('notify_sound',False,boolean=True)
        for text,var in [('도착 알림',self.notify_enabled),('소리',self.notify_sound)]:ttk.Checkbutton(row,text=text,variable=var).pack(side='left',padx=8)
        ttk.Label(body,text='일시정지 중 옵션 변경 → 재개 시 적용합니다. 완료 목표는 유지됩니다.\n난이도는 다음 난이도 선택부터 적용됩니다. AUTO·배속은 자동으로 맞춥니다.\n게임 창 크기는 Start·재개에서 자동 조정합니다.',wraplength=640).pack(anchor='w',pady=10)
        ttk.Label(body,text='터치: 다른 창에서 마우스 사용 가능 · 게임 전경 전환 시 일시정지\n입력 순간 투명화와 겹친 창 클릭 간섭이 있을 수 있습니다.\n게임 직접 조작 전 일시정지 · F8 비상 중단 · 가챠/유료 재화 사용 안 함',wraplength=640).pack(anchor='w',pady=5)
        self.append('설정은 재실행 후에도 유지됩니다. 현재 화면부터 자동 시작하며, 요청한 횟수 뒤 종료합니다.')
        window.protocol('WM_DELETE_WINDOW',self.close);window.after(80,self.poll)
        for var in self.vars.values():var.trace_add('write',self.schedule_save)
        self.save_job=None;prune_diagnostics(ROOT)

    def var(self,key,default,values=None,boolean=False):
        value=self.saved.get(key,default)
        if boolean and not isinstance(value,bool):value=default
        if values and value not in values:value=default
        var=(tk.BooleanVar if boolean else tk.StringVar)(value=value);self.vars[key]=var;return var
    def wheel(self,event):
        widget=self.window.winfo_containing(event.x_root,event.y_root)
        if widget is self.details or isinstance(widget,ttk.Combobox):return
        self.canvas.yview_scroll(-int(event.delta/120),'units')
    def schedule_save(self,*_):
        if self.save_job:self.window.after_cancel(self.save_job)
        self.save_job=self.window.after(400,self.persist)
    def persist(self):
        self.save_job=None
        if not save_settings(ROOT,{k:v.get() for k,v in self.vars.items()}):self.append('설정 저장 실패 · 현재 실행에는 적용되지만 다음 실행에 유지되지 않을 수 있습니다.')
    def open_logs(self):os.startfile(data_home(ROOT))
    def prune(self):
        if self.busy:self.append('진단 정리는 실행 종료 후 사용할 수 있습니다.');return
        self.append(f'오래된 진단 {prune_diagnostics(ROOT)}개 정리. 원본 캡처·설정·과거 검증 자료는 보존합니다.')
    def open_document(self,name):
        path=ROOT/(name+'.html')
        if not path.is_file():
            source=ROOT/'docs'/(name+'.md')
            if not source.is_file():self.append('도움말 파일을 찾지 못했습니다: '+str(source));return
            from rlyeh_assistant.help_view import render_document
            path=data_home(ROOT)/'help'/(name+'.html');path.parent.mkdir(exist_ok=True)
            path.write_text(render_document(source.read_text(encoding='utf-8'),base=source.parent.as_uri()+'/'),encoding='utf-8')
        os.startfile(path)
    def append(self,text):
        self.details.configure(state='normal');self.details.insert('end',text+'\n')
        if int(self.details.index('end-1c').split('.')[0])>80:self.details.delete('1.0','20.0')
        self.details.see('end');self.details.configure(state='disabled')
    def options(self):
        return dict(difficulty=DIFFICULTY_LABELS[self.difficulty.get()],priority=list(PRIORITY_LABELS[self.priority.get()]),
            blessing={'왼쪽':'left','가운데':'middle','오른쪽':'right'}[self.blessing.get()],
            event_position='top' if self.event_position.get().startswith('맨 위') else 'bottom',
            use_skip_tickets=self.skip_tickets.get(),shop_wait=int(self.shop_seconds.get()) if self.shop_enabled.get() else 0)
    def controls(self,running):
        self.busy=running
        for b in (self.check,self.start_button):b.configure(state='disabled' if running else 'normal')
        for widget in self.fixed+self.mutable:
            available=not running or (self.paused and widget in self.mutable)
            widget.configure(state=('normal' if widget is self.count_box or not isinstance(widget,ttk.Combobox) else 'readonly') if available else 'disabled')
        self.stop_button.configure(state='normal' if running else 'disabled')
        self.pause_button.configure(state='normal' if running and self.mode=='run' else 'disabled')
    def start(self,preflight):
        if self.busy or self.closing:return
        try:
            import re
            text=(ROOT/'src/rlyeh_assistant/app_data.py').read_text(encoding='utf-8-sig')
            disk=re.search(r"BUILD\s*=\s*['\"]([^'\"]+)",text)
            if disk and disk[1]!=BUILD:
                self.persist();self.restart();return
            count=1 if preflight else positive_count(self.count.get())
            self.finished=False;self.mode='check' if preflight else 'run';self.paused=False
            self.pause_button.configure(text='일시정지')
            if not preflight:
                try:self.hotkey=Hotkey(self.pause_key.get(),lambda:self.hotkey_events.put(True))
                except RuntimeError as exc:self.hotkey=None;self.append('단축키 사용 불가 · GUI 버튼 사용: '+str(exc))
            self.persist()
            self.worker.start(count,preflight=preflight,debug=self.debug.get(),input_method=INPUT_LABELS[self.input_method.get()],resume=True,**self.options())
            self.controls(True);self.progress.set('화면 검사' if preflight else f'완료 0/{count}회 · 현재 판 포함')
            self.status.set('준비 중 · 창 자동 조정 및 현재 화면 확인')
        except Exception as exc:
            if self.hotkey:self.hotkey.close();self.hotkey=None
            self.status.set(str(exc))
    def toggle_pause(self):
        if not self.busy or self.mode!='run' or self.closing:return
        desired=not self.paused
        if self.worker.set_paused(desired,options=None if desired else self.options()):
            # Enable editing only after the worker acknowledges PAUSED.
            if not desired:self.paused=False;self.pause_button.configure(text='일시정지');self.controls(True)
    def stop(self):
        if self.worker.stop():self.stop_button.configure(state='disabled')
    def close(self):
        self.persist()
        if self.busy:self.closing=True;self.stop();self.status.set('입력을 해제한 뒤 창을 닫습니다.')
        else:self.destroy()
    def destroy(self):
        if self.hotkey:self.hotkey.close();self.hotkey=None
        if self.notifier:self.notifier.close();self.notifier=None
        if self.instance:self.instance.close();self.instance=None
        self.window.destroy()
    def restart(self):
        if self.busy:self.append('실행을 마친 뒤 GUI를 다시 열 수 있습니다.');return
        self.persist();self.destroy()
        subprocess.Popen([sys.executable,str(ROOT/'gui.py')],cwd=ROOT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    def poll(self):
        while not self.hotkey_events.empty():self.hotkey_events.get_nowait();self.toggle_pause()
        while True:
            try:row=self.worker.messages.get_nowait()
            except queue.Empty:break
            text=status_text(row)
            if text:self.status.set(text);self.append(text)
            event=row.get('event')
            if event=='batch_progress':self.progress.set(f"완료 {row['completed']}/{row['requested']}회")
            if event=='BATCH_COMPLETE':self.finished=True
            if event in ('PAUSED','RESUMED'):
                self.paused=event=='PAUSED';self.pause_button.configure(text='설정 적용 · 재개' if self.paused else '일시정지');self.controls(True)
            if event=='WORKER_READY' and row.get('build')!=BUILD:self.append('GUI와 실행기 버전이 다릅니다. 종료 후 도움말 → GUI 다시 열기를 사용하세요.')
            if event=='SHOP_ARRIVED' and self.notify_enabled.get():
                try:
                    if self.notifier is None:self.notifier=Notifier(self.window.winfo_id())
                    self.notifier.shop(row['seconds'],self.pause_key.get(),self.notify_sound.get())
                except Exception as exc:self.append('알림 전달 실패: '+str(exc))
            if event=='worker_message' and row.get('message'):self.append(row['message'])
            if event=='GUI_WORKER_EXIT':
                if self.hotkey:self.hotkey.close();self.hotkey=None
                self.paused=False;self.pause_button.configure(text='일시정지');self.controls(False)
                code=row['exit_code']
                if code==130:self.status.set('중단됨 · 현재 화면에서 다시 Start할 수 있습니다.')
                elif code!=0:self.append('실행 종료 · 위 원인을 확인한 뒤 다시 Start할 수 있습니다.')
                elif self.mode=='run' and not self.finished:self.status.set('실행 종료 · 완료 기록 없음')
                self.append('기록: '+str(self.worker.log_path))
                if self.closing:self.destroy();return
        self.window.after(80,self.poll)

if __name__=='__main__':
    window=tk.Tk();window.withdraw();window.update_idletasks()
    instance=GuiInstance(window.winfo_id())
    if instance.duplicate:instance.close();window.destroy()
    else:
        App(window,instance);window.deiconify();window.mainloop()
