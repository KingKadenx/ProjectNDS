"""Live settings editor. No dependencies beyond the existing Python/Tk runtime."""
import copy,json,os
from pathlib import Path
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox
import pygame as pg

DEFAULTS={
 'volume':.7,'muted':False,'mute_unfocused':True,'pause_unfocused':False,
 'speed':1.,'fast_speed':2.,'audio_fast':False,'screen_gap':8,'screen_filter':'nearest',
 'layout':'vertical','swap_screens':False,'integer_scale':False,'show_status':True,'ui_scale':'Auto','hidpi_initialized':False,
 'window_width':900,'window_height':800,'state_slot':1,'gamepad':True,
 'pad_buttons':{'A':0,'B':1,'X':2,'Y':3,'L':4,'R':5,'Select':6,'Start':7},
 'hotkeys':{'Open':'f1','Pause':'tab','Save state':'f5','Load state':'f8','Fullscreen':'f11','Reload UI':'f12','Layout':'f6','Speed':'f7','Settings':'f2'},
 'keys':{'A':'x','B':'z','X':'s','Y':'a','L':'q','R':'w','Start':'return','Select':'backspace','Up':'up','Down':'down','Left':'left','Right':'right'},
 'core_options':{},'title':'Project NDS','subtitle':'Nintendo DS • university emulator project','background':'#11151F','panel':'#202838','accent':'#8AB4F8','text':'#E7EDF7','muted_color':'#9AAAC1'}
LAYOUTS=('vertical','horizontal','top-large','bottom-large','top-only','bottom-only')
def read_config(root):
    raw=json.loads((root/'theme.json').read_text(encoding='utf-8'))
    # v0.1 used "muted" for a text color, not audio.
    if isinstance(raw.get('muted'),str):raw['muted_color']=raw.pop('muted')
    cfg=copy.deepcopy(DEFAULTS)
    for k,v in raw.items():
        if k in ('keys','hotkeys','pad_buttons','core_options') and isinstance(v,dict):cfg[k].update(v)
        else:cfg[k]=v
    return cfg

def save_config(root,cfg):
    p=root/'theme.json';tmp=p.with_suffix('.json.tmp');tmp.write_text(json.dumps(cfg,indent=2,ensure_ascii=False)+'\n',encoding='utf-8');os.replace(tmp,p)

def core_locked(key,definition):
    k=key.lower();label=definition.get('label','').lower()
    if 'render' in k and any(v.lower()=='software' for v in definition['values']):return 'Software rendering required by this frontend'
    # The frontend owns screen arrangement and pointer mapping.
    if any(x in k for x in ('screen_layout','screen_gap','screen_rotation','screen_swap','screenlayout')) or 'screen layout' in label or 'screen gap' in label or 'screen rotation' in label:return 'Use Display settings to keep touchscreen alignment'
    return ''

class Settings:
    P={'bg':'#11151D','sidebar':'#171D28','card':'#1C2430','input':'#293342','border':'#344052','text':'#E7EDF7','muted':'#A4B1C4','accent':'#2785DE','hover':'#35465C'}
    PAGES={'Audio':('♪','Sound and playback behavior'),'Controls':('⌘','Configure keyboard, controller and emulator shortcuts'),'Display':('▣','Screen layout, scaling and presentation'),'Emulation':('⚙','Speed, save states and startup updates'),'Appearance':('◈','Customize the emulator title and palette'),'Core options':('▤','Advanced settings from the installed emulation core')}
    def __init__(self,app):
        self.app=app;self.win=tk.Toplevel(app.tk);self.win.withdraw();self.win.title('Project NDS — Settings')
        self.factor=app.ui_factor;self.px=lambda n:max(1,round(n*self.factor))
        self.win.tk.call('tk','scaling',self.factor*96/72)
        self.style=ttk.Style(self.win);self.configure_style()
        self.win.configure(bg=self.P['bg'])
        dw,dh=self.win.winfo_screenwidth(),self.win.winfo_screenheight()
        w,h=min(self.px(1120),max(360,dw-80)),min(self.px(710),max(360,dh-100))
        self.win.geometry(f'{w}x{h}+{max(0,(dw-w)//2)}+{max(0,(dh-h)//2)}');self.win.minsize(min(w,self.px(720)),min(h,self.px(440)));self.win.protocol('WM_DELETE_WINDOW',self.close)
        self.capture=None;self.note=tk.StringVar(value='Changes are saved automatically.')
        self.vars=[];self.tabs={};self.canvases={};self.pages={};self.nav={};self.binding_widgets={};self.conflict_colors={};self.wheel_remainder=0;self.active_page=None
        self.wheel_tag='ProjectNDSSettingsWheel'+str(id(self))
        for sequence in ('<MouseWheel>','<Button-4>','<Button-5>'):self.win.bind_class(self.wheel_tag,sequence,self.scroll_content)
        self.win.bind_class(self.wheel_tag,'<KeyPress>',self.on_key)
        sidebar=ttk.Frame(self.win,style='Sidebar.TFrame',padding=self.px(16));sidebar.pack(side='left',fill='y')
        ttk.Label(sidebar,text='Project NDS',style='Brand.TLabel').pack(anchor='w',pady=(self.px(7),0))
        ttk.Label(sidebar,text='Nintendo DS emulator',style='SidebarMuted.TLabel').pack(anchor='w',pady=(0,self.px(27)))
        for title,(glyph,description) in self.PAGES.items():
            b=ttk.Button(sidebar,text=glyph+'   '+title,style='Nav.TButton',command=lambda t=title:self.show_page(t));b.pack(fill='x',pady=self.px(3));self.nav[title]=b
        try:version=(Path(__file__).resolve().parent/'VERSION').read_text().strip()
        except OSError:version=''
        ttk.Label(sidebar,text='Project NDS  '+version,style='SidebarMuted.TLabel').pack(side='bottom',anchor='w',pady=self.px(9))
        main=ttk.Frame(self.win,padding=self.px(20));main.pack(side='left',fill='both',expand=True)
        self.heading=ttk.Label(main,style='Heading.TLabel');self.heading.pack(anchor='w')
        self.subheading=ttk.Label(main,style='Muted.TLabel');self.subheading.pack(anchor='w',pady=(self.px(3),self.px(17)))
        footer=ttk.Frame(main);footer.pack(side='bottom',fill='x',pady=(self.px(12),0))
        ttk.Label(footer,textvariable=self.note,style='Muted.TLabel',wraplength=self.px(480)).pack(side='left',fill='x',expand=True)
        ttk.Button(footer,text='Close',style='Accent.TButton',command=self.close).pack(side='right')
        self.page_host=ttk.Frame(main);self.page_host.pack(fill='both',expand=True)
        for title in self.PAGES:
            outer=ttk.Frame(self.page_host);self.pages[title]=outer
            canvas=tk.Canvas(outer,bg=self.P['bg'],highlightthickness=0,yscrollincrement=self.px(18))
            scroll=ttk.Scrollbar(outer,orient='vertical',command=canvas.yview);canvas.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
            inner=ttk.Frame(canvas,padding=(0,0,self.px(10),0));wid=canvas.create_window((0,0),window=inner,anchor='nw')
            inner.bind('<Configure>',lambda e,c=canvas:c.configure(scrollregion=c.bbox('all')))
            canvas.bind('<Configure>',lambda e,c=canvas,w=wid:c.itemconfigure(w,width=e.width))
            inner.columnconfigure(0,weight=1);self.tabs[title]=inner;self.canvases[title]=canvas
        self.build();self.show_page('Controls');self.install_wheel_bindings(self.win)
        self.win.deiconify();self.win.update_idletasks();self.dark_titlebar();self.win.lift();self.win.focus_force()
    def dark_titlebar(self):
        if os.name=='nt':
            try:
                import ctypes
                hwnd=int(self.win.wm_frame(),0);value=ctypes.c_int(1)
                for attr in (20,19):
                    if ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd),attr,ctypes.byref(value),ctypes.sizeof(value))==0:break
            except Exception:pass
    def configure_style(self):
        p=self.P;st=self.style;st.theme_use('clam')
        font=('Segoe UI',10)
        st.configure('.',background=p['bg'],foreground=p['text'],font=font,bordercolor=p['border'],lightcolor=p['border'],darkcolor=p['border'],troughcolor=p['sidebar'],fieldbackground=p['input'],selectbackground=p['accent'],selectforeground=p['text'],focuscolor=p['accent'])
        st.configure('TFrame',background=p['bg']);st.configure('Card.TFrame',background=p['card']);st.configure('Sidebar.TFrame',background=p['sidebar'])
        for name,bg,fg,f in [('TLabel',p['bg'],p['text'],font),('Muted.TLabel',p['bg'],p['muted'],font),('Heading.TLabel',p['bg'],p['text'],('Segoe UI',22,'bold')),('Brand.TLabel',p['sidebar'],p['text'],('Segoe UI',16,'bold')),('SidebarMuted.TLabel',p['sidebar'],p['muted'],('Segoe UI',9)),('Card.TLabel',p['card'],p['text'],font),('CardMuted.TLabel',p['card'],p['muted'],('Segoe UI',9)),('CardTitle.TLabel',p['card'],p['text'],('Segoe UI',12,'bold'))]:
            st.configure(name,background=bg,foreground=fg,font=f)
        for name,bg in [('TButton',p['input']),('Nav.TButton',p['sidebar']),('Selected.Nav.TButton',p['accent']),('Accent.TButton',p['accent']),('Key.TButton',p['input'])]:
            st.configure(name,background=bg,foreground=p['text'],bordercolor=p['border'],lightcolor=bg,darkcolor=bg,relief='flat',padding=(self.px(12),self.px(7)),anchor='w' if 'Nav' in name else 'center')
            st.map(name,background=[('pressed',p['accent']),('active',p['hover'])],foreground=[('disabled',p['muted'])])
        st.configure('TCombobox',fieldbackground=p['input'],background=p['input'],foreground=p['text'],arrowcolor=p['muted'],padding=self.px(5))
        st.map('TCombobox',fieldbackground=[('readonly',p['input']),('disabled',p['sidebar'])],foreground=[('readonly',p['text']),('disabled',p['muted'])],selectbackground=[('readonly',p['input'])],selectforeground=[('readonly',p['text'])])
        self.win.option_add('*TCombobox*Listbox.background',p['input']);self.win.option_add('*TCombobox*Listbox.foreground',p['text']);self.win.option_add('*TCombobox*Listbox.selectBackground',p['accent']);self.win.option_add('*TCombobox*Listbox.selectForeground',p['text'])
        st.configure('TEntry',fieldbackground=p['input'],foreground=p['text'],insertcolor=p['text'],padding=self.px(6))
        st.configure('Horizontal.TScale',background=p['accent'],troughcolor=p['input'],sliderlength=self.px(18),bordercolor=p['card'])
        st.configure('Vertical.TScrollbar',background=p['input'],troughcolor=p['bg'],arrowcolor=p['muted'],bordercolor=p['bg'],width=self.px(12))
        st.map('Vertical.TScrollbar',background=[('active',p['hover'])])
        st.configure('TCheckbutton',background=p['card'],foreground=p['text'],indicatorcolor=p['input'],padding=self.px(4))
        st.map('TCheckbutton',background=[('active',p['card'])],indicatorcolor=[('selected',p['accent']),('!selected',p['input'])])
    def show_page(self,title):
        if self.capture:self.capture=None;self.refresh_binding_conflicts()
        if self.active_page:self.pages[self.active_page].pack_forget()
        self.active_page=title;self.pages[title].pack(fill='both',expand=True)
        self.heading.configure(text=title);self.subheading.configure(text=self.PAGES[title][1])
        for name,b in self.nav.items():b.configure(style='Selected.Nav.TButton' if name==title else 'Nav.TButton')
    def card(self,parent,title,description=''):
        p=self.P
        shell=tk.Frame(parent,bg=p['border'],borderwidth=0);shell.pack(fill='x',expand=False,pady=(0,self.px(12)))
        f=ttk.Frame(shell,style='Card.TFrame',padding=self.px(14));f.pack(fill='both',expand=True,padx=1,pady=1)
        ttk.Label(f,text=title,style='CardTitle.TLabel').grid(row=0,column=0,columnspan=2,sticky='w')
        if description:ttk.Label(f,text=description,style='CardMuted.TLabel',wraplength=self.px(550)).grid(row=1,column=0,columnspan=2,sticky='w',pady=(self.px(3),self.px(10)))
        f.columnconfigure(0,weight=1);f.columnconfigure(1,weight=1)
        return f
    def section(self,tab,title,description=''):
        return self.card(self.tabs[tab],title,description)
    def install_wheel_bindings(self,widget):
        # Run before widget class bindings so scrolling over a combobox does not change it.
        tags=widget.bindtags()
        if self.wheel_tag not in tags:widget.bindtags((self.wheel_tag,)+tags)
        for child in widget.winfo_children():self.install_wheel_bindings(child)
    def scroll_content(self,event):
        widget=event.widget;canvas=None
        while widget is not None:
            if widget in self.canvases.values():canvas=widget;break
            widget=getattr(widget,'master',None)
        if canvas is None:return
        number=getattr(event,'num',None)
        if number in (4,5):units=-3 if number==4 else 3
        else:
            delta=getattr(event,'delta',0)
            if not delta:return 'break'
            if self.win.tk.call('tk','windowingsystem')=='aqua':units=-int(delta)
            else:
                self.wheel_remainder+=delta
                ticks=int(self.wheel_remainder/120);self.wheel_remainder-=ticks*120;units=-3*ticks
        if units:canvas.yview_scroll(units,'units')
        return 'break'
    def close(self):
        for sequence in ('<MouseWheel>','<Button-4>','<Button-5>'):self.win.unbind_class(self.wheel_tag,sequence)
        self.win.unbind_class(self.wheel_tag,'<KeyPress>')
        self.win.destroy();self.app.settings=None
    def changed(self,key,value):
        try:self.app.apply_setting(key,value);self.note.set('Applied and saved: '+key)
        except Exception as e:self.note.set(str(e))
    def row(self,tab,label,widget):
        f=self.tabs[tab];n=f.grid_size()[1];ttk.Label(f,text=label,wraplength=self.px(250)).grid(row=n,column=0,sticky='w',padx=(0,self.px(12)),pady=self.px(5));widget.grid(row=n,column=1,sticky='ew',pady=self.px(5))
    def check(self,tab,label,key):
        v=tk.BooleanVar(value=self.app.theme[key]);self.vars.append(v);self.row(tab,label,ttk.Checkbutton(self.tabs[tab],variable=v,command=lambda:self.changed(key,v.get())))
    def choice(self,tab,label,key,values):
        v=tk.StringVar(value=str(self.app.theme[key]));self.vars.append(v);w=ttk.Combobox(self.tabs[tab],textvariable=v,values=values,state='readonly');w.bind('<<ComboboxSelected>>',lambda e:self.changed(key,v.get()));self.row(tab,label,w)
    def scale(self,tab,label,key,lo,hi,step=1):
        f=ttk.Frame(self.tabs[tab]);v=tk.DoubleVar(value=self.app.theme[key]);self.vars.append(v);out=ttk.Label(f,width=8,text=f'{v.get():g}');out.pack(side='right')
        def update(x):
            val=round(round(float(x)/step)*step,4);val=max(lo,min(hi,val));out.configure(text=f'{val:g}');self.changed(key,int(val) if step>=1 else val)
        ttk.Scale(f,from_=lo,to=hi,variable=v,command=update).pack(side='left',fill='x',expand=True);self.row(tab,label,f)
    def entry(self,tab,label,key):
        f=ttk.Frame(self.tabs[tab]);v=tk.StringVar(value=self.app.theme[key]);self.vars.append(v);e=ttk.Entry(f,textvariable=v);e.pack(side='left',fill='x',expand=True);ttk.Button(f,text='Apply',command=lambda:self.changed(key,v.get())).pack(side='right');e.bind('<Return>',lambda e:self.changed(key,v.get()));self.row(tab,label,f)
    def build(self):
        self.scale('Audio','Volume (0–100%)','volume',0,1,.01)
        for label,key in [('Mute all sound','muted'),('Mute when game window loses focus','mute_unfocused'),('Allow audio at non-1× speed (experimental)','audio_fast')]:self.check('Audio',label,key)
        f=self.tabs['Controls'];ttk.Label(f,text='Shared keys are allowed. Matching colored outlines identify each overlap across both sections. All assigned actions run; Save state runs before Load state.',wraplength=self.px(620)).grid(row=f.grid_size()[1],columnspan=2,sticky='w',pady=self.px(6))
        for group in ('keys','hotkeys'):
            f=self.tabs['Controls'];ttk.Label(f,text='Nintendo DS buttons' if group=='keys' else 'Emulator shortcuts',font=('Segoe UI',11,'bold')).grid(row=f.grid_size()[1],columnspan=2,sticky='w',pady=(12,4))
            for name,value in self.app.theme[group].items():
                outline=tk.Frame(f,borderwidth=0,highlightthickness=0)
                b=ttk.Button(outline,text=value);b.pack(fill='both',expand=True,padx=self.px(3),pady=self.px(3));b.configure(command=lambda g=group,n=name,w=b:self.begin_capture(g,n,w));self.binding_widgets[(group,name)]=(outline,b);self.row('Controls',name,outline)
        self.refresh_binding_conflicts()
        self.check('Controls','Enable gamepad (D-pad / stick)','gamepad')
        for name,value in self.app.theme['pad_buttons'].items():
            f=ttk.Frame(self.tabs['Controls']);v=tk.StringVar(value=str(value));self.vars.append(v);w=ttk.Combobox(f,textvariable=v,values=tuple(range(-1,32)),state='readonly');w.pack(fill='x');w.bind('<<ComboboxSelected>>',lambda e,n=name,var=v:self.app.apply_binding('pad_buttons',n,int(var.get())));self.row('Controls',name+' controller button (-1 disabled)',f)
        self.choice('Display','Interface scale (reopen Settings to resize this dialog)','ui_scale',('Auto','75%','100%','125%','150%','175%','200%','225%','250%','300%'));self.choice('Display','Screen layout','layout',LAYOUTS);self.choice('Display','Image filter','screen_filter',('nearest','linear'));self.scale('Display','Screen gap (scaled pixels)','screen_gap',0,80);self.check('Display','Swap top / bottom screens','swap_screens');self.check('Display','Integer scaling','integer_scale');self.check('Display','Show status footer','show_status');self.scale('Display','Window width','window_width',480,3840,20);self.scale('Display','Window height','window_height',420,2160,20)
        self.row('Display','Fullscreen',ttk.Button(self.tabs['Display'],text='Toggle fullscreen',command=self.app.toggle_full))
        self.scale('Emulation','Normal speed multiplier','speed',.25,4,.25);self.scale('Emulation','Fast-forward multiplier','fast_speed',1,8,.5);self.check('Emulation','Pause when game window loses focus','pause_unfocused');self.scale('Emulation','Save state slot','state_slot',1,10);self.row('Emulation','Game',ttk.Button(self.tabs['Emulation'],text='Reload ROM (save in game first)',command=self.reload_rom))
        for key in ('title','subtitle'):self.entry('Appearance',key.capitalize(),key)
        for key in ('background','panel','accent','text','muted_color'):
            b=ttk.Button(self.tabs['Appearance'],text=self.app.theme[key]);b.configure(command=lambda k=key,w=b:self.pick_color(k,w));self.row('Appearance',key.replace('_',' ').title(),b)
        self.core_tab()
    def reload_rom(self):
        if self.app.rom and messagebox.askyesno('Reload ROM','Reloading loses unsaved in-game progress. Continue?',parent=self.win):self.app.load(self.app.rom);self.core_tab()
    def pick_color(self,key,widget):
        color=colorchooser.askcolor(self.app.theme[key],parent=self.win)[1]
        if color:self.changed(key,color);widget.configure(text=color)
    def refresh_binding_conflicts(self):
        # SDL key codes identify aliases of the same physical key as well.
        groups={}
        for (group,name),(outline,button) in self.binding_widgets.items():
            key=self.app.theme[group][name];code=pg.key.key_code(key)
            groups.setdefault(code,[]).append((outline,button,key))
        duplicates={code for code,items in groups.items() if len(items)>1}
        palette=('#E34B54','#259E58','#3179D8','#A05BD4','#DB861F','#009AAB','#CF429B','#94752B','#6176AD','#849B27','#C65F3B','#6279C9','#598C86','#985E82')
        preferred={pg.key.key_code('x'):palette[0],pg.key.key_code('z'):palette[1]}
        # Keep each active group's color when other overlaps change.
        self.conflict_colors={code:c for code,c in self.conflict_colors.items() if code in duplicates and code not in preferred and c not in preferred.values()}
        self.conflict_colors.update({code:c for code,c in preferred.items() if code in duplicates})
        used=set(self.conflict_colors.values())
        for code in sorted(duplicates):
            if code not in self.conflict_colors:
                color=next(c for c in palette if c not in used and c not in preferred.values()) if any(c not in used and c not in preferred.values() for c in palette) else next(c for c in palette if c not in used)
                self.conflict_colors[code]=color;used.add(color)
        neutral=ttk.Style(self.win).lookup('TFrame','background') or self.win.cget('background')
        for code,items in groups.items():
            for outline,button,key in items:
                outline.configure(background=self.conflict_colors.get(code,neutral))
                if not self.capture or button is not self.capture[2]:button.configure(text=key+('  (shared)' if code in duplicates else ''))
    def begin_capture(self,group,name,widget):
        self.capture=None;self.refresh_binding_conflicts()
        self.capture=(group,name,widget);widget.configure(text='Press a key…');self.win.focus_force();self.note.set('Press a new key (Escape cancels).')
    def on_key(self,event):
        if not self.capture:return
        group,name,w=self.capture;self.capture=None
        if event.keysym!='Escape':
            special={'Return':'return','KP_Enter':'enter','BackSpace':'backspace','Prior':'page up','Next':'page down','Shift_L':'left shift','Shift_R':'right shift','Control_L':'left ctrl','Control_R':'right ctrl','Alt_L':'left alt','Alt_R':'right alt','space':'space','minus':'-','equal':'=','comma':',','period':'.','slash':'/','semicolon':';','apostrophe':"'",'bracketleft':'[','bracketright':']','backslash':'\\','grave':'`'}
            key=special.get(event.keysym,event.keysym.lower());
            try:self.app.apply_binding(group,name,key);self.note.set('Binding applied: '+name)
            except Exception as e:self.note.set(str(e))
        self.refresh_binding_conflicts();return 'break'
    def core_tab(self):
        f=self.tabs['Core options'];[w.destroy() for w in f.winfo_children()]
        ttk.Label(f,text='Options advertised by the installed core. Some require a ROM reload; unsupported renderer/layout options are locked.',wraplength=self.px(620)).grid(row=0,columnspan=2,sticky='w',pady=8)
        ttk.Button(f,text='Refresh options',command=self.core_tab).grid(row=1,columnspan=2,sticky='w')
        if not self.app.core:
            ttk.Label(f,text='Open a ROM first.').grid(row=2,columnspan=2,sticky='w');self.install_wheel_bindings(f);return
        for k,d in sorted(self.app.core.option_defs.items(),key=lambda x:(x[1].get('category',''),x[1]['label'])):
            lock=core_locked(k,d);v=tk.StringVar(value=self.app.core.options[k].decode());self.vars.append(v);w=ttk.Combobox(f,textvariable=v,values=d['values'],state='disabled' if lock else 'readonly');w.bind('<<ComboboxSelected>>',lambda e,key=k,var=v:self.change_core(key,var));self.row('Core options',d['label'],w)
            info=lock or d.get('info','')
            if info:ttk.Label(f,text=info,wraplength=self.px(620),foreground='#666666').grid(row=f.grid_size()[1],columnspan=2,sticky='w',pady=(0,8))
        self.install_wheel_bindings(f)
    def change_core(self,key,var):
        try:self.app.apply_core_option(key,var.get());self.note.set('Core option saved. Reload ROM if the change is not immediate.')
        except Exception as e:self.note.set(str(e))
