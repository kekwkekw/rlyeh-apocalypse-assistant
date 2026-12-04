"""Isolated GUI layout/state checks. Worker launch and hotkeys are mocked."""
import sys,json,tempfile,tkinter as tk
from pathlib import Path
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));import gui

with tempfile.TemporaryDirectory() as tmp:
    target=Path(tmp)/'src/rlyeh_assistant/app_data.py';target.parent.mkdir(parents=True)
    target.write_text((ROOT/'src/rlyeh_assistant/app_data.py').read_text(encoding='utf-8'),encoding='utf-8')
    window=tk.Tk();window.withdraw()
    with patch.object(gui,'ROOT',Path(tmp)),patch.object(gui._dpi,'work_area',return_value=[0,0,1280,900]),patch.object(gui,'Hotkey'):
        app=gui.App(window);window.attributes('-alpha',0);window.deiconify()
        def settle():window.update();window.update_idletasks()
        rows=[]
        for width,height in ((680,820),(560,480),(520,460)):
            window.geometry(f'{width}x{height}');settle()
            for expanded in (False,True):
                app.strategy_fold.set_open(expanded);app.execution_fold.set_open(expanded);app.log_fold.set_open(expanded)
                app.shop_enabled.set(expanded);settle()
                for b in (app.start_button,app.pause_button,app.stop_button):
                    x=b.winfo_rootx()-window.winfo_rootx();y=b.winfo_rooty()-window.winfo_rooty();w=b.winfo_width();h=b.winfo_height()
                    assert x>=0 and y>=0 and w>60 and h>20 and x+w<=width and y+h<=height,(width,height,expanded,b.cget('text'),x,y,w,h)
                assert app.canvas.winfo_height()>0
                assert bool(app.shop_options.winfo_manager())==expanded,(width,height,expanded,app.shop_options.winfo_manager())
                if expanded:
                    assert app.execution_fold.body.winfo_manager()=='pack'
                    assert app.canvas.bbox('all')[3]>app.canvas.winfo_height()
                rows.append(dict(size=[width,height],expanded=expanded,controls_visible=True))
        app.worker.start=Mock()
        app.count.set('invalid');app.start(True)
        app.worker.start.assert_called_once();assert app.worker.start.call_args.args[0]==1
        app.mode='run';app.paused=True;app.controls(True)
        assert str(app.count_box.cget('state'))=='disabled'
        assert all(str(w.cget('state'))!='disabled' for w in app.mutable)
        app.worker.messages.put(dict(event='batch_progress',completed=2,requested=5));app.poll();settle()
        assert app.progress.get()=='완료 2/5회' and float(app.progress_bar['value'])==2
        app.log_fold.set_open(False)
        app.worker.messages.put(dict(event='PAUSED',reason='next_state_timeout',state='ThemeSelect'));app.poll();settle()
        assert app.log_fold.opened
        app.worker.messages.put(dict(event='batch_progress',completed=7,requested=None));app.poll()
        assert app.progress.get()=='완료 7회 · 무제한'
        assert str(app.progress_bar['mode'])=='indeterminate'
        app.destroy()
        result=dict(layouts=rows,preflight_independent_of_count=True,paused_options=True,completion_display=True,error_log_expands=True,game_input=False)
        print(json.dumps(result,ensure_ascii=False))
        (ROOT/'local/gui-layout-verification-20261205.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
