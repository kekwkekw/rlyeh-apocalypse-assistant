"""Desktop controls for current-screen Fast runs."""
from pathlib import Path
import itertools,json,os,queue,subprocess,sys,tkinter as tk
from tkinter import ttk
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant import window as _dpi
from rlyeh_assistant.gui_process import Worker,status_text
from rlyeh_assistant.desktop_controls import Hotkey,Notifier,HOTKEYS,GuiInstance
from rlyeh_assistant.gui_theme import build_interface
from rlyeh_assistant.app_data import BUILD,data_home,load_settings,save_settings,completion_count,progress_text,prune_diagnostics,DEFAULT_DIFFICULTY

DIFFICULTY_LABELS={'노멀':'normal','하드':'hard','엘드리치':'eldritch','해방된 최고 난이도':'highest'}
INPUT_LABELS={'터치 · 배경 실행 · 다른 작업 가능':'AnchoredTouch','기존 방식 · 마우스 동시 사용 불가':'SendMessageCursorLease'}
NODE_LABELS={'special':'스페셜','normal':'일반','event':'이벤트','exceed':'익시드'}
PRIORITY_LABELS={' > '.join(NODE_LABELS[k] for k in order):order for order in itertools.permutations(NODE_LABELS)}

class App:
    def __init__(self,window,instance=None):
        self.window,self.instance=window,instance
        self.worker=Worker(ROOT);self.closing=False;self.busy=False;self.mode=None
        self.finished=False;self.paused=False;self.hotkeys=[];self.notifier=None
        self.hotkey_events=queue.Queue();self.vars={};self.mutable=[];self.fixed=[]
        self.saved=load_settings(ROOT)
        manifest=ROOT/'PACKAGE_MANIFEST.json'
        release=json.loads(manifest.read_text(encoding='utf-8')) if manifest.is_file() else {}
        label=('v'+release['version']+('-'+release['candidate'] if release.get('candidate') else '')) if release else '개발본'
        window.title(f'Rlyeh Apocalypse Assistant · {label} · {BUILD}')
        area=_dpi.work_area(window.winfo_id());width=min(720,area[2]-area[0]-24);height=min(840,area[3]-area[1]-48)
        window.geometry(f'{width}x{height}+{max(area[0],area[2]-width-16)}+{area[1]+12}')
        window.minsize(min(520,width),min(460,height))
        self.completed=0;self.requested=1
        build_interface(self,label,DIFFICULTY_LABELS,INPUT_LABELS,PRIORITY_LABELS,HOTKEYS,DEFAULT_DIFFICULTY,BUILD)
        self.append('설정은 재실행 후에도 유지됩니다. 현재 화면부터 시작합니다. 지정 횟수 완료 시 종료하며, 무제한은 중단 버튼/F8로 종료합니다.')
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
        self.edit_hint.configure(text='선택 전략을 바꾼 뒤 재개하면 적용됩니다. 완료 목표는 유지됩니다.' if self.paused else '진행 중인 판도 완료하면 1회로 집계합니다.')
        self.update_progress_bar()

    def update_progress_bar(self):
        self.progress_bar.stop()
        if self.requested is None:
            self.progress_bar.configure(mode='indeterminate',maximum=100,value=0)
            if self.busy and not self.paused and self.mode=='run':self.progress_bar.start(80)
        else:self.progress_bar.configure(mode='determinate',maximum=max(1,self.requested),value=self.completed)
    def start(self,preflight):
        if self.busy or self.closing:return
        try:
            import re
            text=(ROOT/'src/rlyeh_assistant/app_data.py').read_text(encoding='utf-8-sig')
            disk=re.search(r"BUILD\s*=\s*['\"]([^'\"]+)",text)
            if disk and disk[1]!=BUILD:
                self.persist();self.restart();return
            count=1 if preflight else completion_count(self.count.get())
            self.completed=0;self.requested=count
            self.finished=False;self.mode='check' if preflight else 'run';self.paused=False
            self.pause_button.configure(text='일시정지')
            if not preflight:
                self.register_keys()
            self.persist()
            self.worker.start(count,preflight=preflight,debug=self.debug.get(),input_method=INPUT_LABELS[self.input_method.get()],resume=True,**self.options())
            self.controls(True);self.progress.set('화면 검사' if preflight else progress_text(0,count)+' · 현재 판 포함')
            self.status.set('준비 중 · 창 자동 조정 및 현재 화면 확인')
        except Exception as exc:
            self.release_keys()
            self.status.set(str(exc));self.append(str(exc));self.log_fold.set_open(True)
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
        self.release_keys()
        if self.notifier:self.notifier.close();self.notifier=None
        if self.instance:self.instance.close();self.instance=None
        self.progress_bar.stop()
        self.window.destroy()
    def restart(self):
        if self.busy:self.append('실행을 마친 뒤 GUI를 다시 열 수 있습니다.');return
        self.persist();self.destroy()
        subprocess.Popen([sys.executable,str(ROOT/'gui.py')],cwd=ROOT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    def register_keys(self):
        # Each execution owns a queue. A delayed callback cannot stop a later run.
        events=self.hotkey_events=queue.Queue()
        for key,action in [('F8','stop'),(self.pause_key.get(),'pause')]:
            try:
                self.hotkeys.append(Hotkey(key,lambda action=action:events.put(action)))
            except RuntimeError as exc:
                self.append(f'{key} 등록 실패 · GUI 버튼 사용 권장 · {exc}')
    def release_keys(self):
        for key in self.hotkeys:key.close()
        self.hotkeys.clear()
        self.hotkey_events=queue.Queue()
    def poll(self):
        while not self.hotkey_events.empty():
            if self.hotkey_events.get_nowait()=='stop':
                self.stop()
                self.release_keys()
                break
            self.toggle_pause()
        while True:
            try:row=self.worker.messages.get_nowait()
            except queue.Empty:break
            text=status_text(row)
            if text:self.status.set(text);self.append(text)
            event=row.get('event')
            if event=='batch_progress':
                self.completed=row['completed'];self.requested=row['requested']
                self.progress.set(progress_text(self.completed,self.requested));self.update_progress_bar()
            if event in ('STOP','BATCH_STOP','CONTROL_ERROR') or (event=='PREFLIGHT' and row.get('passed') is False):
                self.log_fold.set_open(True)
            if event=='PAUSED' and row.get('reason') not in ('manual','game_foreground','shop_wait'):
                self.log_fold.set_open(True)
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
                self.release_keys()
                self.paused=False;self.pause_button.configure(text='일시정지');self.controls(False)
                code=row['exit_code']
                if code==130:self.status.set('중단됨 · 현재 화면에서 다시 시작할 수 있습니다.')
                elif code!=0:self.append('실행 종료 · 위 원인을 확인한 뒤 다시 시작할 수 있습니다.');self.log_fold.set_open(True)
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
