"""Muted stone-and-metal Tk interface; all game actions stay in App/Worker."""
import math
import random
import tkinter as tk
from tkinter import ttk, messagebox

BG='#292b29'
PANEL='#323431'
EDGE='#666963'
INK='#dcdad2'
MUTED='#aaa99f'
ACCENT='#aaa38b'
FONT=('Malgun Gothic',10)


def install_theme(window):
    window.configure(background=BG)
    style=ttk.Style(window)
    style.theme_use('clam')
    style.configure('.',font=FONT,background=BG,foreground=INK,bordercolor=EDGE,
                    lightcolor='#5a5c56',darkcolor='#171917',troughcolor='#1d201e')
    style.configure('TFrame',background=BG)
    style.configure('TLabel',background=BG,foreground=INK)
    style.configure('Muted.TLabel',foreground=MUTED,font=('Malgun Gothic',9))
    style.configure('Section.TLabel',foreground=ACCENT,font=('Malgun Gothic',9))
    style.configure('TButton',padding=(12,7),background='#3c3f3b',relief='raised',borderwidth=1,
                    lightcolor='#777a72',darkcolor='#171917',focuscolor=ACCENT)
    style.map('TButton',background=[('disabled','#2b2e2b'),('pressed','#272a27'),('active','#4a4d46')],
              foreground=[('disabled','#787c74')],bordercolor=[('focus',ACCENT)])
    style.configure('Start.TButton',background='#633b3f',lightcolor='#937375',darkcolor='#261b1c',font=('Malgun Gothic',11,'bold'))
    style.map('Start.TButton',background=[('disabled','#342a2b'),('pressed','#4d2c30'),('active','#75474a')],foreground=[('disabled','#8b7d7c')])
    style.configure('Fold.TButton',anchor='w',padding=(12,10),background='#30332f',relief='flat',font=('Malgun Gothic',10))
    style.configure('TMenubutton',padding=(9,5),background='#2b2e2b',arrowcolor=MUTED)
    style.configure('TCombobox',padding=(8,6),fieldbackground='#232623',background='#3a3e38',
                    foreground=INK,arrowcolor='#b6b9ad',insertcolor=INK,selectbackground='#53605c',selectforeground='#efeee8')
    style.map('TCombobox',fieldbackground=[('disabled','#292c29'),('readonly','#232623')],
              foreground=[('disabled','#82867e')],arrowcolor=[('disabled','#70766c')],bordercolor=[('focus',ACCENT)])
    window.option_add('*TCombobox*Listbox.background','#292d29')
    window.option_add('*TCombobox*Listbox.foreground',INK)
    window.option_add('*TCombobox*Listbox.selectBackground','#505b55')
    window.option_add('*TCombobox*Listbox.selectForeground','#f0eee6')
    window.option_add('*TCombobox*Listbox.font',FONT)
    style.configure('TCheckbutton',padding=(0,4),indicatorbackground='#272a26',indicatorforeground='#bdc9c5',focuscolor=ACCENT)
    style.map('TCheckbutton',background=[('active',BG)],foreground=[('disabled','#82867e')])
    # Keep checked/unchecked distinguishable even while the worker locks options.
    images=[]
    for selected,disabled in ((False,False),(True,False),(False,True),(True,True)):
        img=tk.PhotoImage(master=window,width=23,height=17)
        img.put(BG,to=(0,0,23,17))
        img.put('#62695c' if disabled else '#8b9480',to=(0,1,16,17))
        img.put(('#35433e' if disabled else '#415c5c') if selected else '#22271f',to=(1,2,15,16))
        if selected:
            for x,y in ((3,8),(4,9),(5,10),(6,11),(7,10),(8,9),(9,8),(10,7),(11,6)):
                img.put('#8d9b90' if disabled else '#d8dfd2',to=(x,y,x+2,y+2))
        images.append(img)
    window._raa_theme_images=images
    style.element_create('RAA.Check.indicator','image',images[0],
                         ('disabled','selected',images[3]),('disabled',images[2]),('selected',images[1]))
    style.layout('TCheckbutton',[('Checkbutton.padding',{'sticky':'nswe','children':[
        ('RAA.Check.indicator',{'side':'left','sticky':''}),
        ('Checkbutton.focus',{'side':'left','sticky':'w','children':[('Checkbutton.label',{'sticky':'nswe'})]})]})])
    style.configure('Vertical.TScrollbar',background='#464b43',arrowcolor=MUTED,arrowsize=12,
                    borderwidth=0,troughcolor='#232623')
    style.configure('Horizontal.TProgressbar',background='#939782',troughcolor='#1d201d',
                    lightcolor='#939782',darkcolor='#939782',borderwidth=0,thickness=3)
    style.configure('TSeparator',background='#55594f')


class StoneHeader(tk.Canvas):
    """Small generated grain; no game assets, fonts, or image libraries required."""
    def __init__(self,parent,menu):
        super().__init__(parent,height=118,background='#222522',highlightthickness=0)
        rng=random.Random(17)
        self.tile=tk.PhotoImage(master=self,width=96,height=96)
        rows=[]
        for y in range(96):
            pixels=[]
            for x in range(96):
                v=34+int(2*math.sin(x*.13)*math.sin(y*.09))+rng.choice((-2,-1,0,0,1,2))
                pixels.append(f'#{v:02x}{v+2:02x}{v:02x}')
            rows.append('{'+ ' '.join(pixels)+'}')
        self.tile.put(' '.join(rows))
        self.help=ttk.Menubutton(self,text='도움말',menu=menu)
        self.bind('<Configure>',self.draw)

    def draw(self,event):
        self.delete('all');w=event.width
        for y in range(0,118,96):
            for x in range(0,w,96):self.create_image(x,y,image=self.tile,anchor='nw')
        self.create_line(0,0,w,0,fill='#63675e')
        self.create_line(0,116,w,116,fill='#0f120f')
        self.create_line(0,117,w,117,fill='#575b52')
        # Tarnished seal and short corner cuts, deliberately subdued.
        self.create_polygon(33,30,49,46,33,62,17,46,outline='#8c9082',fill='',width=1)
        self.create_polygon(33,36,43,46,33,56,23,46,outline='#555c50',fill='')
        self.create_text(33,46,text='✦',font=('Segoe UI Symbol',16),fill='#aeb1a3')
        self.create_text(64,37,text='아포칼립스 어시스턴트',anchor='w',font=('Batang',18 if w>570 else 16,'bold'),fill=INK)
        self.create_text(66,62,text='R L Y E H   ·   F A S T',anchor='w',font=('Segoe UI',8),fill='#9c9d90')
        self.create_text(26,93,text='현재 테마 · 최근 사용 사신 · 현재 편성',anchor='w',font=('Malgun Gothic',9),fill=MUTED)
        self.create_window(w-26,38,window=self.help,anchor='e')


class Fold(ttk.Frame):
    def __init__(self,parent,title,*,opened=False):
        super().__init__(parent)
        self.title=title;self.opened=False
        self.button=ttk.Button(self,text='＋  '+title,style='Fold.TButton',command=self.toggle)
        self.button.pack(fill='x')
        self.body=ttk.Frame(self,padding=(12,4,12,12))
        if opened:self.set_open(True)
    def set_open(self,value):
        if bool(value)==self.opened:return
        self.opened=bool(value)
        self.button.configure(text=('−  ' if self.opened else '＋  ')+self.title)
        if self.opened:self.body.pack(fill='x')
        else:self.body.pack_forget()
    def toggle(self):self.set_open(not self.opened)


def build_interface(app,label,difficulty_labels,input_labels,priority_labels,hotkeys,default_difficulty,build):
    window=app.window
    install_theme(window)
    menu=tk.Menu(window,tearoff=False,background='#292d28',foreground=INK,activebackground='#4a5348',activeforeground=INK)
    for title,action in (
        ('사용 안내',lambda:app.open_document('USER_GUIDE')),
        ('기록 폴더 열기',app.open_logs),
        ('버전 · 라이선스',lambda:messagebox.showinfo('RAA 버전',f'Rlyeh Apocalypse Assistant\n{label}\n빌드 {build}\n\n자체 코드 AGPL-3.0-only\n구성요소별 고지는 라이선스 안내에 있습니다.',parent=window)),
        ('라이선스 · 소스 안내',lambda:app.open_document('LICENSE_NOTICE')),
        ('오래된 진단 정리',app.prune),('GUI 다시 열기',app.restart)):
        menu.add_command(label=title,command=action)
    app.header=StoneHeader(window,menu);app.header.pack(fill='x')

    footer=ttk.Frame(window,padding=(24,13,24,14));footer.pack(side='bottom',fill='x')
    ttk.Separator(footer).pack(fill='x',pady=(0,12))
    line=ttk.Frame(footer);line.pack(fill='x')
    ttk.Label(line,text='실행 상태',style='Section.TLabel').pack(side='left')
    app.progress=tk.StringVar(value='완료 0회')
    ttk.Label(line,textvariable=app.progress,foreground='#c1bba6').pack(side='right')
    app.status=tk.StringVar(value='대기 · 시작하면 현재 화면부터 진행합니다.')
    app.status_label=ttk.Label(footer,textvariable=app.status,wraplength=620)
    app.status_label.pack(fill='x',pady=(6,9))
    app.progress_bar=ttk.Progressbar(footer,mode='determinate',maximum=1,value=0)
    app.progress_bar.pack(fill='x',pady=(0,12),ipady=0)
    app.progress_bar.configure(length=1)
    buttons=ttk.Frame(footer);buttons.pack(fill='x')
    for c,weight in enumerate((3,2,2)):buttons.columnconfigure(c,weight=weight,uniform='actions')
    app.start_button=ttk.Button(buttons,text='시작',style='Start.TButton',command=lambda:app.start(False))
    app.pause_button=ttk.Button(buttons,text='일시정지',command=app.toggle_pause,state='disabled')
    app.stop_button=ttk.Button(buttons,text='중단',command=app.stop,state='disabled')
    for i,b in enumerate((app.start_button,app.pause_button,app.stop_button)):b.grid(row=0,column=i,sticky='ew',padx=(0,8 if i<2 else 0))
    app.shortcut_label=ttk.Label(footer,style='Muted.TLabel')
    app.shortcut_label.pack(anchor='w',pady=(9,0))
    app.log_fold=Fold(footer,'실행 기록');app.log_fold.pack(fill='x',pady=(9,0))
    app.details=tk.Text(app.log_fold.body,height=3,wrap='word',font=('Malgun Gothic',9),state='disabled',
                        background='#20241f',foreground='#b6b9ac',insertbackground=INK,relief='flat',borderwidth=0,padx=8,pady=6)
    app.details.pack(fill='x')

    outer=ttk.Frame(window);outer.pack(fill='both',expand=True)
    app.canvas=tk.Canvas(outer,highlightthickness=0,background=BG)
    scroll=ttk.Scrollbar(outer,orient='vertical',command=app.canvas.yview)
    app.canvas.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y');app.canvas.pack(side='left',fill='both',expand=True)
    body=ttk.Frame(app.canvas,padding=(24,18,16,12));content=app.canvas.create_window((0,0),window=body,anchor='nw')
    body.bind('<Configure>',lambda e:app.canvas.configure(scrollregion=app.canvas.bbox('all')))
    app.canvas.bind('<Configure>',lambda e:app.canvas.itemconfigure(content,width=e.width))
    app.canvas.bind_all('<MouseWheel>',app.wheel,add='+')
    ttk.Label(body,text='반복 설정',style='Section.TLabel').pack(anchor='w',pady=(0,10))
    basic=ttk.Frame(body);basic.pack(fill='x')
    basic.columnconfigure(0,weight=1);basic.columnconfigure(1,weight=2)
    count_group=ttk.Frame(basic);difficulty_group=ttk.Frame(basic)
    count_group.grid(row=0,column=0,sticky='ew',padx=(0,16));difficulty_group.grid(row=0,column=1,sticky='ew')
    ttk.Label(count_group,text='완료할 횟수').pack(anchor='w',pady=(0,6))
    app.count=app.var('count','1')
    app.count_box=ttk.Combobox(count_group,textvariable=app.count,values=('1','2','3','5','10','20','무제한'),width=9)
    app.count_box.pack(fill='x');app.fixed.append(app.count_box)
    ttk.Label(difficulty_group,text='난이도').pack(anchor='w',pady=(0,6))
    app.difficulty=app.var('difficulty',next(k for k,v in difficulty_labels.items() if v==default_difficulty),values=tuple(difficulty_labels))
    box=ttk.Combobox(difficulty_group,textvariable=app.difficulty,values=tuple(difficulty_labels),state='readonly',width=20)
    box.pack(fill='x');app.mutable.append(box)
    app.count_hint=ttk.Label(body,style='Muted.TLabel',wraplength=600);app.count_hint.pack(anchor='w',pady=(8,0))
    def count_changed(*_):
        unlimited=app.count.get().strip().lower() in ('무제한','unlimited')
        app.count_hint.configure(text='횟수 제한 없이 반복 · 중단 버튼/F8로 종료' if unlimited else '지정한 횟수를 완료하면 자동 종료합니다.')
    app.count.trace_add('write',count_changed);count_changed()
    ttk.Separator(body).pack(fill='x',pady=(17,12))
    app.skip_tickets=app.var('skip_tickets',True,boolean=True)
    app.shop_enabled=app.var('shop_enabled',False,boolean=True)
    for text,var in [('일반 전투 스킵 티켓 사용',app.skip_tickets),('숍에서 잠시 대기 · 구매는 직접',app.shop_enabled)]:
        box=ttk.Checkbutton(body,text=text,variable=var);box.pack(anchor='w',pady=3);app.mutable.append(box)
    app.shop_options=ttk.Frame(body,padding=(20,4,0,8))
    row=ttk.Frame(app.shop_options);row.pack(fill='x')
    ttk.Label(row,text='대기 시간').pack(side='left',padx=(0,12))
    app.shop_seconds=app.var('shop_seconds','30',values=('10','20','30','40','50','60'))
    box=ttk.Combobox(row,textvariable=app.shop_seconds,values=('10','20','30','40','50','60'),state='readonly',width=4)
    box.pack(side='left');app.mutable.append(box);ttk.Label(row,text='초').pack(side='left',padx=(5,14))
    app.notify_enabled=app.var('notify_enabled',True,boolean=True);app.notify_sound=app.var('notify_sound',False,boolean=True)
    for text,var in [('도착 알림',app.notify_enabled),('소리',app.notify_sound)]:ttk.Checkbutton(row,text=text,variable=var).pack(side='left',padx=6)
    ttk.Label(app.shop_options,text='직접 조작하면 재개할 때까지 기다립니다.',style='Muted.TLabel').pack(anchor='w',pady=(4,0))
    app.strategy_fold=Fold(body,'선택 전략  ·  경로 / 이벤트 / 은총');app.strategy_fold.pack(fill='x',pady=(12,0))
    app.execution_fold=Fold(body,'실행 설정  ·  입력 / 단축키 / 진단');app.execution_fold.pack(fill='x',pady=(10,0))
    def shop_changed(*_):
        if app.shop_enabled.get():app.shop_options.pack(fill='x',before=app.strategy_fold)
        else:app.shop_options.pack_forget()
    app.shop_enabled.trace_add('write',shop_changed);shop_changed()
    for title,key,values,fixed,parent in (
        ('경로 우선순위','priority',tuple(priority_labels),False,app.strategy_fold.body),
        ('일반 이벤트','event_position',('맨 위 · 진행 성향','맨 아래 · 거절 성향'),False,app.strategy_fold.body),
        ('은총 선택','blessing',('왼쪽','가운데','오른쪽'),False,app.strategy_fold.body),
        ('입력 방식','input_method',tuple(input_labels),True,app.execution_fold.body),
        ('일시정지 키','pause_key',tuple(hotkeys),True,app.execution_fold.body)):
        variable=app.var(key,values[0],values=values);setattr(app,key,variable)
        row=ttk.Frame(parent);row.pack(fill='x',pady=(10,0))
        ttk.Label(row,text=title,width=12).pack(side='left')
        box=ttk.Combobox(row,textvariable=variable,values=values,state='readonly',width=12);box.pack(side='left',fill='x',expand=True)
        (app.fixed if fixed else app.mutable).append(box)
    app.debug=app.var('debug',False,boolean=True)
    app.debug_box=ttk.Checkbutton(app.execution_fold.body,text='디버그 화면 저장',variable=app.debug)
    app.debug_box.pack(anchor='w',pady=(12,0));app.fixed.append(app.debug_box)
    app.check=ttk.Button(app.execution_fold.body,text='사전 검사',command=lambda:app.start(True));app.check.pack(anchor='w',pady=(10,0))
    app.input_hint=ttk.Label(app.execution_fold.body,text='터치: 다른 창에서 마우스 사용 가능. 게임 전경 전환 시 일시정지.\n입력 순간 겹친 창 클릭에 간섭할 수 있습니다. 기존 방식은 마우스 동시 사용 불가.',
                             style='Muted.TLabel',wraplength=580);app.input_hint.pack(anchor='w',pady=(10,0))
    app.edit_hint=ttk.Label(body,text='진행 중인 판도 완료하면 1회로 집계합니다.',style='Muted.TLabel',wraplength=600)
    app.edit_hint.pack(anchor='w',pady=(13,2))
    def shortcut_changed(*_):
        key=app.pause_key.get()
        app.shortcut_label.configure(text=(f'{key} 일시정지 / 재개  ·  ' if key!='없음' else '')+'F8 즉시 중단')
    app.pause_key.trace_add('write',shortcut_changed);shortcut_changed()
    def reflow(event):
        if event.widget is not window:return
        width=window.winfo_width()
        app.status_label.configure(wraplength=max(280,width-55))
        app.count_hint.configure(wraplength=max(260,width-70))
        app.input_hint.configure(wraplength=max(240,width-100))
        app.edit_hint.configure(wraplength=max(260,width-70))
        if width<560:
            count_group.grid_configure(row=0,column=0,columnspan=2,padx=0)
            difficulty_group.grid_configure(row=1,column=0,columnspan=2,pady=(10,0))
        else:
            count_group.grid_configure(row=0,column=0,columnspan=1,padx=(0,16))
            difficulty_group.grid_configure(row=0,column=1,columnspan=1,pady=0)
    window.bind('<Configure>',reflow,add='+')
