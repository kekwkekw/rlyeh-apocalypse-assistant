import sys,json,tempfile,tkinter as tk
from pathlib import Path
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import gui
with tempfile.TemporaryDirectory() as tmp:
    target=Path(tmp)/'src/rlyeh_assistant/app_data.py';target.parent.mkdir(parents=True);target.write_text((ROOT/'src/rlyeh_assistant/app_data.py').read_text(encoding='utf-8'),encoding='utf-8')
    window=tk.Tk();window.withdraw()
    with patch.object(gui,'ROOT',Path(tmp)),patch.object(gui._dpi,'work_area',return_value=[0,0,640,520]):
        app=gui.App(window);window.geometry('560x480');window.attributes('-alpha',0);window.deiconify();window.update();window.update_idletasks()
        rows=[]
        for b in (app.check,app.start_button,app.stop_button,app.pause_button):
            x=b.winfo_rootx()-window.winfo_rootx();y=b.winfo_rooty()-window.winfo_rooty();w=b.winfo_width();h=b.winfo_height()
            rows.append({'label':b.cget('text'),'bounds':[x,y,w,h]})
            assert w>30 and h>15
            assert x>=0 and y>=0 and x+w<=window.winfo_width() and y+h<=window.winfo_height(),rows
        assert app.canvas.winfo_height()>0
        assert float(app.canvas.cget('scrollregion').split()[-1])>app.canvas.winfo_height()
        app.count.set('invalid');app.worker.start=Mock();app.start(True)
        app.worker.start.assert_called_once();assert app.worker.start.call_args.args[0]==1
        app.mode='run';app.paused=True;app.controls(True)
        assert str(app.count_box.cget('state'))=='disabled'
        assert all(str(w.cget('state'))!='disabled' for w in app.mutable)
        out=dict(small_window=rows,preflight_ignores_count=True,paused_policy_editable=True)
        print(json.dumps(out,ensure_ascii=False))
        (ROOT/'local/gui-layout-verification-20261202.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
        app.destroy()
