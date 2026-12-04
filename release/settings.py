"""Live settings editor. No dependencies beyond the existing Python/Tk runtime."""
import copy,json,os
from pathlib import Path
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox, filedialog
import pygame as pg
from core import normalize_cheat,GoogleDrive,GOOGLE_BUNDLED_CLIENT

DEFAULTS={
 'last_settings_page':'Audio','volume':.7,'muted':False,'mute_unfocused':True,'pause_unfocused':False,
 'speed':1.,'fast_speed':2.,'audio_fast':True,'audio_fast_migrated':False,'screen_gap':8,'screen_filter':'sharp','screen_filter_migrated':False,
 'layout':'vertical','swap_screens':False,'integer_scale':False,'show_status':True,'ui_scale':'Auto','hidpi_initialized':False,'auto_update':True,'reopen_last_rom':True,'resume_last_state':True,'last_rom':'','cloud_enabled':False,'cloud_folder':'',
 'window_width':900,'window_height':800,'window_position':None,'start_fullscreen':False,'custom_layout':None,'state_slot':1,'gamepad':True,'pad_bluetooth_touchpad':False,'pad_stylus':True,'stylus_speed':240,'stylus_deadzone':.18,
 'pad_buttons':{'A':0,'B':1,'X':2,'Y':3,'L':4,'R':5,'Select':6,'Start':7,'Stylus tap':'auto-r3'},
 'hotkeys':{'Open':'f1','Pause':'tab','Save state':'f5','Load state':'f8','Fullscreen':'f11','Reload UI':'f12','Layout':'f6','Speed':'f7','Settings':'f2'},
 'keys':{'A':'x','B':'z','X':'s','Y':'a','L':'q','R':'w','Start':'return','Select':'backspace','Up':'up','Down':'down','Left':'left','Right':'right'},
 'slot_keys':{f'Slot {i}':f'f{i}' for i in range(1,11)},'slot_save_modifier':'Shift','slot_load_modifier':'Ctrl',
 'core_options':{},'title':'Project NDS','subtitle':'Nintendo DS • university emulator project','background':'#11151F','panel':'#202838','accent':'#8AB4F8','text':'#E7EDF7','muted_color':'#9AAAC1'}
LAYOUTS=('vertical','horizontal','top-large','bottom-large','top-only','bottom-only','custom')
SECTION_DEFAULTS={
    'Audio':('volume','muted','mute_unfocused','audio_fast'),
    'Controls':('keys','hotkeys','pad_buttons','gamepad','pad_bluetooth_touchpad','pad_stylus','stylus_speed','stylus_deadzone','slot_keys','slot_save_modifier','slot_load_modifier'),
    'Display':('layout','swap_screens','screen_gap','screen_filter','integer_scale','show_status','ui_scale','window_width','window_height','custom_layout'),
    'Emulation':('speed','fast_speed','pause_unfocused','state_slot','auto_update','reopen_last_rom','resume_last_state','cloud_enabled','cloud_folder'),
    'Appearance':('title','subtitle','background','panel','accent','text','muted_color'),
    'Core options':('core_options',),
}
DS_ACTIONS=tuple(DEFAULTS['keys'])+('Stylus tap',)
HOTKEY_ACTIONS=('Open','Pause','Reset','Layout','Fullscreen','Speed','Save state','Load state','Settings','Update','Reload UI')
SLOT_ACTIONS=tuple(f'{action} slot {i}' for action in ('Save','Load') for i in range(1,11))
BIND_ACTIONS=DS_ACTIONS+HOTKEY_ACTIONS+SLOT_ACTIONS
MODIFIER_KEYS=('left shift','right shift','left ctrl','right ctrl','left alt','right alt')
def keyboard_binding(key,modifier=''):
    return 'key:'+ (modifier+'|' if modifier else '')+key
def keyboard_parts(binding):
    if not isinstance(binding,str) or not binding.startswith('key:'):return None
    value=binding[4:]
    return tuple(value.split('|',1)) if '|' in value else ('',value)
def controller_binding(value):
    return 'pad:'+str(value) if value is not None and value!=-1 else None
def controller_value(binding):
    if not isinstance(binding,str) or not binding.startswith('pad:'):return None
    value=binding[4:]
    return int(value) if value.isdecimal() and len(value)<=3 else value
def valid_binding(binding):
    import re
    if binding is None:return True
    parts=keyboard_parts(binding)
    if parts:
        mod,key=parts
        if mod not in ('','Shift','Ctrl','Alt','Shift+Ctrl','Shift+Alt','Ctrl+Alt','Shift+Ctrl+Alt') or not key:return False
        try:pg.key.key_code(key);return True
        except (ValueError,TypeError,OverflowError,pg.error):return False
    value=controller_value(binding)
    return isinstance(value,int) and 0<=value<=255 or isinstance(value,str) and bool(re.fullmatch(r'(?:a\d+[+-]|h\d+\.[1248]|auto-r3|touchpad-left|touchpad-right|direction-(?:up|down|left|right))',value))
def legacy_bindings(cfg):
    result={}
    for name in DS_ACTIONS:
        first=keyboard_binding(cfg['keys'][name]) if isinstance(cfg['keys'].get(name),str) else None
        value=cfg['pad_buttons'].get(name)
        second=controller_binding(value)
        if name in ('Up','Down','Left','Right'):second='pad:direction-'+name.lower()
        result[name]=[first,second]
        if first is None and second is not None:result[name]=[second,None]
    for name in HOTKEY_ACTIONS:
        key=cfg['hotkeys'].get(name);result[name]=[keyboard_binding(key) if isinstance(key,str) else None,None]
    for action,setting in (('Save','slot_save_modifier'),('Load','slot_load_modifier')):
        for i in range(1,11):
            key=cfg['slot_keys'].get(f'Slot {i}')
            result[f'{action} slot {i}']=[keyboard_binding(key,cfg[setting]) if isinstance(key,str) else None,None]
    return result
DEFAULTS['bindings']=legacy_bindings(DEFAULTS)
# The old dictionaries remain only for migrating pre-1.3 configurations.
SECTION_DEFAULTS['Controls']+=('bindings',)

def display_version(version):
    # Keep canonical three-part versions for update manifests and tags,
    # but present zero-patch stable releases using the shorter name.
    import re
    if re.fullmatch(r'[1-9][0-9]*\.[0-9]+\.0',version):return version.rsplit('.',1)[0]
    return version

def section_defaults(section):
    return {key:copy.deepcopy(DEFAULTS[key]) for key in SECTION_DEFAULTS[section]}

def read_config(root):
    raw=json.loads((root/'theme.json').read_text(encoding='utf-8'))
    # v0.1 used "muted" for a text color, not audio.
    if isinstance(raw.get('muted'),str):raw['muted_color']=raw.pop('muted')
    cfg=copy.deepcopy(DEFAULTS)
    for k,v in raw.items():
        if k in ('keys','hotkeys','pad_buttons','core_options','slot_keys') and isinstance(v,dict):cfg[k].update(v)
        else:cfg[k]=v
    if not cfg.get('audio_fast_migrated'):
        cfg['audio_fast']=True;cfg['audio_fast_migrated']=True
    if not cfg.get('screen_filter_migrated'):
        if cfg.get('screen_filter')=='nearest':cfg['screen_filter']='sharp'
        cfg['screen_filter_migrated']=True
    if cfg.get('screen_filter') not in ('sharp','nearest','linear'):cfg['screen_filter']='sharp'
    if cfg.get('last_settings_page') not in ('Audio','Controls','Display','Emulation','Appearance','Core options','Cheats'):cfg['last_settings_page']='Audio'
    cfg['start_fullscreen']=cfg.get('start_fullscreen') is True
    pos=cfg.get('window_position')
    cfg['window_position']=list(pos) if isinstance(pos,(list,tuple)) and len(pos)==2 and all(type(x) is int and abs(x)<100000 for x in pos) else None
    cfg['custom_layout']=validate_custom_layout(cfg.get('custom_layout'))
    if cfg.get('layout') not in LAYOUTS or cfg['layout']=='custom' and cfg['custom_layout'] is None:cfg['layout']='vertical'
    for key in ('window_width','window_height'):
        try:cfg[key]=max(1,min(16384,int(cfg[key])))
        except (ValueError,TypeError,OverflowError):cfg[key]=DEFAULTS[key]
    cfg['pad_stylus']=cfg.get('pad_stylus') is not False
    for key,lo,hi in (('stylus_speed',60,600),('stylus_deadzone',.05,.5)):
        try:
            import math
            value=float(cfg[key])
            if not math.isfinite(value):raise ValueError()
            cfg[key]=max(lo,min(hi,value))
        except (ValueError,TypeError,OverflowError):cfg[key]=DEFAULTS[key]
    cfg['speed']=1.
    try:cfg['fast_speed']=round(max(1.,min(50.,float(cfg['fast_speed']))),1)
    except (TypeError,ValueError):cfg['fast_speed']=2.
    for key,default in [('slot_save_modifier','Shift'),('slot_load_modifier','Ctrl')]:
        if cfg[key] not in ('Shift','Ctrl','Alt','Shift+Ctrl','Shift+Alt','Ctrl+Alt'):cfg[key]=default
    if cfg['slot_save_modifier']==cfg['slot_load_modifier']:cfg['slot_load_modifier']='Ctrl' if cfg['slot_save_modifier']!='Ctrl' else 'Shift'
    migrated=legacy_bindings(cfg)
    stored=raw.get('bindings')
    if isinstance(stored,dict):
        for name,pair in stored.items():
            if name in migrated and isinstance(pair,list) and len(pair)==2 and all(valid_binding(b) for b in pair):migrated[name]=pair[:]
    cfg['bindings']=migrated
    return cfg

def validate_custom_layout(value):
    import math
    if not isinstance(value,list) or len(value)!=2:return None
    result=[]
    for item in value:
        if not isinstance(item,(list,tuple)) or len(item)!=5:return None
        try:x,y,w,h,a=map(float,item)
        except (ValueError,TypeError,OverflowError):return None
        if not all(math.isfinite(v) for v in (x,y,w,h,a)) or not 0<=x<=1 or not 0<=y<=1 or not .001<=w<=10 or not .001<=h<=10:return None
        result.append([x,y,w,h,a%360])
    return result

def save_config(root,cfg):
    p=root/'theme.json';tmp=p.with_suffix('.json.tmp');tmp.write_text(json.dumps(cfg,indent=2,ensure_ascii=False)+'\n',encoding='utf-8');os.replace(tmp,p)

def core_locked(key,definition):
    k=key.lower();label=definition.get('label','').lower()
    if 'render' in k and any(v.lower()=='software' for v in definition['values']):return 'Software rendering required by this frontend'
    # The frontend owns screen arrangement and pointer mapping.
    if any(x in k for x in ('screen_layout','screen_gap','screen_rotation','screen_swap','screenlayout')) or 'screen layout' in label or 'screen gap' in label or 'screen rotation' in label:return 'Use Display settings to keep touchscreen alignment'
    return ''

def pad_labels(name,mapping,count):
    """Translate SDL's actual physical mapping, never assume a universal index."""
    import re
    name=name.lower()
    ps=any(x in name for x in ('dualsense','dualshock','playstation','ps4','ps5','ps3')) or name=='wireless controller'
    titles={'a':'Cross' if ps else 'A','b':'Circle' if ps else 'B','x':'Square' if ps else 'X','y':'Triangle' if ps else 'Y',
        'back':'Create/Share' if ps else 'Back/View','start':'Options' if ps else 'Start/Menu','guide':'PS' if ps else 'Guide',
        'leftshoulder':'L1' if ps else 'LB','rightshoulder':'R1' if ps else 'RB','lefttrigger':'L2' if ps else 'LT','righttrigger':'R2' if ps else 'RT',
        'leftstick':'L3','rightstick':'R3','dpup':'D-pad Up','dpdown':'D-pad Down','dpleft':'D-pad Left','dpright':'D-pad Right',
        'touchpad':'Touchpad Click','misc1':'Mute/Extra'}
    labels={i:'Button '+str(i) for i in range(count)}
    for semantic,raw in mapping.items():
        if semantic not in titles or not isinstance(raw,str):continue
        if re.fullmatch(r'b\d+',raw):
            i=int(raw[1:])
            if 0<=i<count:labels[i]=titles[semantic]
        elif re.fullmatch(r'h\d+\.[1248]',raw):labels[raw]=titles[semantic]
        elif semantic in ('lefttrigger','righttrigger') and re.fullmatch(r'[+-]?a\d+~?',raw):
            # Record trigger axes by their active end, not stick drift.
            axis=re.search(r'a\d+',raw).group()
            sign='-' if raw.startswith('-') or raw.endswith('~') else '+'
            labels[axis+sign]=titles[semantic]
    # Name actual analog directions independently of the DS directional aliases.
    for semantic,negative,positive in (('leftx','Left stick Left','Left stick Right'),('lefty','Left stick Up','Left stick Down'),('rightx','Right stick Left','Right stick Right'),('righty','Right stick Up','Right stick Down')):
        raw=mapping.get(semantic)
        m=re.fullmatch(r'a(\d+)(~?)',raw) if isinstance(raw,str) else None
        if m:
            axis='a'+m[1];inv=bool(m[2]);labels[axis+('+' if inv else '-')]=negative;labels[axis+('-' if inv else '+')]=positive
    return labels

TOUCHPAD_BINDINGS={'touchpad-left':'Touchpad Left','touchpad-right':'Touchpad Right'}

class PadContacts:
    """Latch each finger to its initial half until lifted; retain quick taps."""
    def __init__(self):
        self.fingers={};self.pulses={}
    def event(self,device,pad,finger,x,kind,now):
        key=(device,pad,finger)
        if kind=='up':
            self.fingers.pop(key,None);return
        if key in self.fingers:return
        if kind!='down' or not 0<=x<=1:return
        side='touchpad-left' if x<.5 else 'touchpad-right'
        self.fingers[key]=side
        self.pulses[(device,side)]=now+.10
    def active(self,device,now):
        self.pulses={key:until for key,until in self.pulses.items() if until>now}
        return {side for (d,p,f),side in self.fingers.items() if d==device}|{side for d,side in self.pulses if d==device}
    def clear(self,device=None):
        self.fingers={key:side for key,side in self.fingers.items() if device is not None and key[0]!=device}
        self.pulses={key:until for key,until in self.pulses.items() if device is not None and key[0]!=device}

def pad_semantic_binding(raw):
    import re
    if not isinstance(raw,str):return None
    if re.fullmatch(r'b\d+',raw):return int(raw[1:])
    if re.fullmatch(r'h\d+\.[1248]',raw):return raw
    if re.fullmatch(r'[+-]?a\d+~?',raw):
        axis=re.search(r'a\d+',raw).group()
        negative=raw.startswith('-') != raw.endswith('~')
        return axis+('-' if negative else '+')
    return None

def pad_stick(joy,mapping,side):
    """Use SDL's physical axis mapping, including inverted axes."""
    import re
    def axis(key,fallback):
        raw=mapping.get(key)
        if raw is None:
            if fallback is None:return 0.
            i=fallback;invert=False
        else:
            m=re.fullmatch(r'a(\d+)(~?)',raw) if isinstance(raw,str) else None
            if not m:return 0.
            i=int(m[1]);invert=bool(m[2])
        return float(joy.get_axis(i))*(-1 if invert else 1) if i<joy.get_numaxes() else 0.
    if side=='left':return axis('leftx',0),axis('lefty',1)
    # Four-axis generic gamepads have no extra trigger axes to confuse
    # with the right stick. Otherwise require the actual SDL mapping.
    fallback=not mapping and joy.get_numaxes()==4
    return axis('rightx',2 if fallback else None),axis('righty',3 if fallback else None)

def pad_stylus_pressed(joy,mapping,binding):
    if binding=='auto-r3':binding=pad_semantic_binding(mapping.get('rightstick'))
    return pad_pressed(joy,binding)

def pad_pressed(joy,binding):
    if isinstance(binding,int):return 0<=binding<joy.get_numbuttons() and bool(joy.get_button(binding))
    if not isinstance(binding,str):return False
    import re
    m=re.fullmatch(r'a(\d+)([+-])',binding)
    if m:
        i=int(m[1])
        return i<joy.get_numaxes() and joy.get_axis(i)*(1 if m[2]=='+' else -1)>.65
    m=re.fullmatch(r'h(\d+)\.([1248])',binding)
    if m and int(m[1])<joy.get_numhats():
        x,y=joy.get_hat(int(m[1]));mask=(1 if y>0 else 4 if y<0 else 0)|(2 if x>0 else 8 if x<0 else 0)
        return bool(mask&int(m[2]))
    return False

# Logarithmic speed scale: 1–10x occupies about 59% of the track.
def speed_fraction(value):
    import math
    return math.log(max(1.,min(50.,float(value))))/math.log(50.)

def speed_from_fraction(fraction):
    return round(50.**max(0.,min(1.,fraction)),1)

class RoundedSlider(tk.Canvas):
    """DPI-aware slider with a filled capsule track and circular thumb."""
    def __init__(self,parent,variable,lo,hi,step,command,px,palette,log_speed=False):
        super().__init__(parent,bg=palette['card'],height=px(32),width=px(100),highlightthickness=0,borderwidth=0,takefocus=True,cursor='hand2')
        self.variable=variable;self.lo=lo;self.hi=hi;self.step=step;self.command=command;self.px=px;self.palette=palette
        self.hover=False;self.dragging=False;self.log_speed=log_speed
        self.trace=variable.trace_add('write',self.redraw)
        self.bind('<Configure>',self.redraw)
        self.bind('<Enter>',lambda e:self.set_hover(True))
        self.bind('<Leave>',lambda e:self.set_hover(False))
        self.bind('<FocusIn>',self.redraw);self.bind('<FocusOut>',self.redraw)
        self.bind('<Button-1>',self.press);self.bind('<B1-Motion>',self.move);self.bind('<ButtonRelease-1>',self.release)
        for sequence,direction in (('<Left>',-1),('<Down>',-1),('<Right>',1),('<Up>',1)):
            self.bind(sequence,lambda e,d=direction:self.nudge(d))
        self.bind('<Home>',lambda e:self.choose(self.lo));self.bind('<End>',lambda e:self.choose(self.hi))
        self.bind('<Destroy>',self.cleanup)
    def cleanup(self,event):
        if event.widget is self:
            try:self.variable.trace_remove('write',self.trace)
            except tk.TclError:pass
    def bounds(self):
        margin=self.px(13);return margin,max(margin+1,self.winfo_width()-margin)
    def set_hover(self,value):
        self.hover=value;self.redraw()
    def capsule(self,left,right,y,r,color):
        if right<=left:return
        radius=min(r,(right-left)/2)
        self.create_rectangle(left+radius,y-r,right-radius,y+r,fill=color,outline='')
        self.create_oval(left,y-r,left+2*radius,y+r,fill=color,outline='')
        self.create_oval(right-2*radius,y-r,right,y+r,fill=color,outline='')
    def redraw(self,*args):
        if not self.winfo_exists():return
        self.delete('all')
        left,right=self.bounds();y=self.winfo_height()/2;r=self.px(5)
        fraction=speed_fraction(self.variable.get()) if self.log_speed else max(0.,min(1.,(self.variable.get()-self.lo)/(self.hi-self.lo)))
        x=left+(right-left)*fraction
        self.capsule(left-r,right+r,y,r,self.palette['border'])
        if fraction>0:self.capsule(left-r,x+r,y,r,self.palette['accent'])
        thumb=self.px(9)
        if self.hover or self.dragging or self.focus_get() is self:
            halo=thumb+self.px(3)
            self.create_oval(x-halo,y-halo,x+halo,y+halo,fill=self.palette['hover'],outline='')
        self.create_oval(x-thumb,y-thumb,x+thumb,y+thumb,fill='#F0F5FF',outline=self.palette['accent'],width=self.px(2),tags='thumb')
    def choose(self,value):
        self.command(max(self.lo,min(self.hi,value)));self.redraw();return 'break'
    def at(self,x):
        left,right=self.bounds()
        fraction=max(0.,min(1.,(x-left)/(right-left)))
        return speed_from_fraction(fraction) if self.log_speed else self.lo+(self.hi-self.lo)*fraction
    def press(self,event):
        self.focus_set();self.dragging=True;return self.choose(self.at(event.x))
    def move(self,event):
        if self.dragging:return self.choose(self.at(event.x))
    def release(self,event):
        self.dragging=False;return self.choose(self.at(event.x))
    def nudge(self,direction):
        return self.choose(self.variable.get()+direction*self.step)

class SidebarItem(tk.Canvas):
    """Font-independent, uniformly aligned navigation artwork."""
    def __init__(self,parent,title,icon,command,px,palette):
        super().__init__(parent,width=px(196),height=px(44),bg=palette['sidebar'],highlightthickness=0,borderwidth=0,takefocus=True,cursor='hand2')
        self.title=title;self.icon=icon;self.command=command;self.px=px;self.palette=palette
        self.selected=False;self.hover=False
        self.bind('<Configure>',self.redraw);self.bind('<FocusIn>',self.redraw);self.bind('<FocusOut>',self.redraw)
        self.bind('<Enter>',lambda e:self.set_hover(True));self.bind('<Leave>',lambda e:self.set_hover(False))
        self.bind('<Button-1>',self.activate);self.bind('<Return>',self.activate);self.bind('<space>',self.activate)
    def activate(self,event=None):
        self.focus_set();self.command();return 'break'
    def set_selected(self,value):
        self.selected=value;self.redraw()
    def set_hover(self,value):
        self.hover=value;self.redraw()
    def rounded(self,x1,y1,x2,y2,r,color):
        r=min(r,(x2-x1)/2,(y2-y1)/2)
        self.create_rectangle(x1+r,y1,x2-r,y2,fill=color,outline='',tags='highlight')
        self.create_rectangle(x1,y1+r,x2,y2-r,fill=color,outline='',tags='highlight')
        for x in (x1,x2-2*r):
            for y in (y1,y2-2*r):
                self.create_oval(x,y,x+2*r,y+2*r,fill=color,outline='',tags='highlight')
    def redraw(self,event=None):
        p=self.px;w=self.winfo_width();h=self.winfo_height()
        if w<=1 or h<=1:return
        self.delete('all')
        palette=self.palette
        if self.selected or self.hover:
            self.rounded(p(1),p(2),w-p(1),h-p(2),p(9), '#216FBE' if self.selected else palette['hover'])
        color='#F0F5FF' if self.selected else palette['text']
        # All symbols use the same 24x24 coordinate system and left column.
        ox=p(12);oy=(h-p(24))/2;scale=p(24)/24
        def points(coords):
            return [ox+x*scale if i%2==0 else oy+x*scale for i,x in enumerate(coords)]
        def line(*coords,**kwargs):
            self.create_line(*points(coords),fill=color,width=max(1,1.25*scale),capstyle='round',joinstyle='round',tags='icon',**kwargs)
        def oval(x1,y1,x2,y2,fill=''):
            self.create_oval(*points((x1,y1,x2,y2)),outline=color,fill=fill,width=max(1,1.25*scale),tags='icon')
        def polygon(*coords,fill=''):
            self.create_polygon(*points(coords),outline=color,fill=fill,width=max(1,1.25*scale),joinstyle='round',tags='icon')
        name=self.icon
        if name=='speaker':
            polygon(3,9,7,9,12,5,12,19,7,15,3,15)
            line(15,8,17,10,17,14,15,16,smooth=True)
            line(18,4,22,8,22,16,18,20,smooth=True)
        elif name=='gamepad':
            polygon(6,5,18,5,21,8,22,16,20,19,17,18,14,15,10,15,7,18,4,19,2,16,3,8)
            line(7,8,7,14);line(4,11,10,11)
            oval(15,8,17,10,color);oval(18,11,20,13,color)
        elif name=='monitor':
            polygon(2,4,22,4,22,17,2,17)
            line(12,17,12,21);line(7,21,17,21)
        elif name=='gear':
            import math
            gear=[]
            for i in range(32):
                a=2*math.pi*i/32;rad=10 if i%4 in (1,2) else 8
                gear.extend((12+rad*math.cos(a),12+rad*math.sin(a)))
            polygon(*gear);oval(9,9,15,15)
        elif name=='brush':
            polygon(9,12,18,3,21,3,21,6,12,15)
            line(9,12,12,15)
            polygon(9,13,12,16,11,19,8,21,2,22,4,19,5,15)
        elif name=='chip':
            polygon(5,5,19,5,19,19,5,19);polygon(9,9,15,9,15,15,9,15)
            for pos in (8,12,16):
                line(pos,2,pos,5);line(pos,19,pos,22)
                line(2,pos,5,pos);line(19,pos,22,pos)
        elif name=='shark':
            # Jaws-inspired head-on silhouette: pointed snout, eyes and open mouth.
            line(3,22,3,19,4,15,6,10,9,5,12,2,15,5,18,10,20,15,21,19,21,22,3,22)
            oval(5,11,6.5,13,color);oval(17.5,11,19,13,color)
            line(6,20,6,16,8,12,12,10,16,12,18,16,18,20,smooth=True)
            line(5,22,7,19,10,17,12,16.5,14,17,17,19,19,22,smooth=True)
            line(8,13,9,15,10,11.5);line(11,10.5,12,14,13,10.5);line(14,11.5,15,15,16,13)
            line(8,18.5,8,16.5,10,17);line(11,16.8,12,15,13,16.8);line(14,17,16,16.5,16,18.5)
        self.create_text(p(48),h/2,anchor='w',text=self.title,fill=color,font=('Segoe UI',10,'bold' if self.selected else 'normal'),tags='label')
        if self.focus_get() is self and not self.selected:
            self.create_line(p(5),h-p(4),w-p(5),h-p(4),fill=palette['muted'],width=p(1),dash=(p(2),p(2)),tags='focus')

class Settings:
    P={'bg':'#11151D','sidebar':'#171D28','card':'#1C2430','input':'#293342','border':'#344052','text':'#E7EDF7','muted':'#A4B1C4','accent':'#2785DE','hover':'#35465C'}
    PAGES={'Audio':('speaker','Sound and playback behavior'),'Controls':('gamepad','Configure keyboard, controller and emulator shortcuts'),'Display':('monitor','Screen layout, scaling and presentation'),'Emulation':('gear','Speed, save states and startup updates'),'Appearance':('brush','Customize the emulator title and palette'),'Core options':('chip','Advanced settings from the installed emulation core'),'Cheats':('shark','Manage Action Replay DS codes for the loaded ROM')}
    def __init__(self,app):
        self.app=app;self.win=tk.Toplevel(app.tk);self.win.withdraw();self.win.title('Project NDS — Settings')
        self.factor=app.ui_factor;self.px=lambda n:max(1,round(n*self.factor))
        self.win.tk.call('tk','scaling',self.factor*96/72)
        self.style=ttk.Style(self.win);self.configure_style()
        self.win.configure(bg=self.P['bg'])
        dw,dh=self.win.winfo_screenwidth(),self.win.winfo_screenheight()
        w,h=min(self.px(1120),max(360,dw-80)),min(self.px(710),max(360,dh-100))
        self.win.geometry(f'{w}x{h}+{max(0,(dw-w)//2)}+{max(0,(dh-h)//2)}');self.win.minsize(min(w,self.px(720)),min(h,self.px(440)));self.win.protocol('WM_DELETE_WINDOW',self.close)
        self.google_cancel=None;self.pad_capture=None;self.pad_widgets={};self.pad_device=None;self.capture=None;self.note=tk.StringVar(value='Changes are saved automatically.')
        self.vars=[];self.value_refresh={};self.numeric_editors={};self.tabs={};self.canvases={};self.pages={};self.nav={};self.binding_widgets={};self.conflict_colors={};self.wheel_remainder=0;self.active_page=None;self.built_pages=set()
        self.wheel_tag='ProjectNDSSettingsWheel'+str(id(self))
        for sequence in ('<MouseWheel>','<Button-4>','<Button-5>'):self.win.bind_class(self.wheel_tag,sequence,self.scroll_content)
        self.win.bind_class(self.wheel_tag,'<KeyPress>',self.on_key)
        sidebar=ttk.Frame(self.win,style='Sidebar.TFrame',padding=self.px(16));sidebar.pack(side='left',fill='y')
        ttk.Label(sidebar,text='Project NDS',style='Brand.TLabel').pack(anchor='w',pady=(self.px(7),0))
        ttk.Label(sidebar,text='Nintendo DS emulator',style='SidebarMuted.TLabel').pack(anchor='w',pady=(0,self.px(27)))
        for title,(icon,description) in self.PAGES.items():
            b=SidebarItem(sidebar,title,icon,lambda t=title:self.show_page(t),self.px,self.P);b.pack(fill='x',pady=self.px(2));self.nav[title]=b
        try:version=(Path(__file__).resolve().parent/'VERSION').read_text().strip()
        except OSError:version=''
        ttk.Label(sidebar,text='Project NDS  '+display_version(version),style='SidebarMuted.TLabel').pack(side='bottom',anchor='w',pady=self.px(9))
        main=ttk.Frame(self.win,padding=self.px(20));main.pack(side='left',fill='both',expand=True)
        header=ttk.Frame(main);header.pack(fill='x')
        self.heading=ttk.Label(header,style='Heading.TLabel');self.heading.pack(side='left')
        self.reset_button=ttk.Button(header,text='Restore defaults',command=self.confirm_reset);self.reset_button.pack(side='right')
        self.subheading=ttk.Label(main,style='Muted.TLabel');self.subheading.pack(anchor='w',pady=(self.px(3),self.px(17)))
        footer=ttk.Frame(main);footer.pack(side='bottom',fill='x',pady=(self.px(12),0))
        ttk.Label(footer,textvariable=self.note,style='Muted.TLabel',wraplength=self.px(480)).pack(side='left',fill='x',expand=True)
        ttk.Button(footer,text='Close',style='Accent.TButton',command=self.close).pack(side='right')
        self.page_host=ttk.Frame(main);self.page_host.pack(fill='both',expand=True)
        for title in self.PAGES:
            outer=ttk.Frame(self.page_host);self.pages[title]=outer
            canvas=tk.Canvas(outer,bg=self.P['bg'],highlightthickness=0,yscrollincrement=self.px(18))
            scroll=ttk.Scrollbar(outer,orient='vertical',command=lambda *args,c=canvas:self.scroll_view(c,*args));canvas.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
            inner=ttk.Frame(canvas,padding=(0,0,self.px(10),0));wid=canvas.create_window((0,0),window=inner,anchor='nw')
            inner.bind('<Configure>',lambda e,c=canvas:self.update_scroll_region(c))
            canvas.bind('<Configure>',lambda e,c=canvas,w=wid:self.resize_scroll_content(c,w,e.width))
            inner.columnconfigure(0,weight=1);self.tabs[title]=inner;self.canvases[title]=canvas
        # Build only the remembered page; other pages remain lazy.
        initial=app.theme.get('last_settings_page','Audio')
        self.install_wheel_bindings(self.win);self.show_page(initial if initial in self.PAGES else 'Audio')
        self.win.deiconify();self.win.update_idletasks();self.dark_titlebar();self.win.lift();self.win.focus_force()
    def dark_titlebar(self,window=None):
        window=window or self.win
        if os.name=='nt':
            try:
                import ctypes
                hwnd=int(window.wm_frame(),0);value=ctypes.c_int(1)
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
        st.map('TEntry',fieldbackground=[('readonly',p['input']),('disabled',p['sidebar'])],foreground=[('readonly',p['text']),('disabled',p['muted'])])
        st.configure('Horizontal.TScale',background=p['accent'],troughcolor=p['input'],sliderlength=self.px(18),bordercolor=p['card'])
        st.configure('Vertical.TScrollbar',background=p['input'],troughcolor=p['bg'],arrowcolor=p['muted'],bordercolor=p['bg'],width=self.px(12))
        st.map('Vertical.TScrollbar',background=[('active',p['hover'])])
        st.configure('TCheckbutton',background=p['card'],foreground=p['text'],indicatorcolor=p['input'],padding=self.px(4))
        st.map('TCheckbutton',background=[('active',p['card'])],indicatorcolor=[('selected',p['accent']),('!selected',p['input'])])
        # Cache switch images for the root's lifetime; opening Settings repeatedly
        # must not leave Tcl theme elements referencing destroyed PhotoImages.
        w,h=self.px(38),self.px(20);radius=h/2
        cache=getattr(self.app.tk,'_nds_toggle_images',None)
        if cache is None:cache={};self.app.tk._nds_toggle_images=cache
        element=f'NDS.Toggle.indicator{w}x{h}'
        if element not in cache:
            images=[]
            for enabled in (False,True):
                im=tk.PhotoImage(master=self.app.tk,width=w,height=h)
                track=p['accent'] if enabled else p['input']
                cx=w-radius if enabled else radius
                knob=max(1,radius-self.px(3))
                # Batch contiguous pixels into Tcl calls rather than one call per pixel.
                for y in range(h):
                    row=[];start=None
                    for x in range(w):
                        dx=x+.5-min(max(x+.5,radius),w-radius);dy=y+.5-radius
                        if dx*dx+dy*dy<=radius*radius:
                            if start is None:start=x
                            row.append(p['text'] if (x+.5-cx)**2+dy*dy<=knob*knob else track)
                    if row:im.put('{'+ ' '.join(row)+'}',(start,y))
                images.append(im)
            st.element_create(element,'image',images[0],('selected',images[1]))
            cache[element]=images
        st.layout('Toggle.TCheckbutton',[('Checkbutton.padding',{'sticky':'nswe','children':[(element,{'side':'left','sticky':''})]})])
        st.configure('Toggle.TCheckbutton',background=p['card'],padding=self.px(3))
        st.map('Toggle.TCheckbutton',background=[('active',p['card'])])
    def show_page(self,title):
        self.cancel_pad_record()
        if self.active_page:self.pages[self.active_page].pack_forget()
        self.active_page=title;self.pages[title].pack(fill='both',expand=True)
        self.heading.configure(text=title);self.subheading.configure(text=self.PAGES[title][1])
        self.reset_button.configure(text='Disable all' if title=='Cheats' else 'Restore defaults')
        if title not in self.built_pages:
            self.built_pages.add(title);self.build_page(title);self.install_wheel_bindings(self.tabs[title])
        for name,b in self.nav.items():b.set_selected(name==title)
        if self.app.theme.get('last_settings_page')!=title:
            try:self.app.apply_setting('last_settings_page',title)
            except OSError as e:self.note.set('Could not save selected page: '+str(e))
    def confirm_reset(self):
        section=self.active_page
        if not section:return
        if section=='Cheats':
            self.disable_cheats();return
        description='Restore only '+section.lower()+' to its original defaults? Other settings, ROMs and save files will not change.'
        if section=='Core options':description+=' Some core settings require a ROM reload; locked options remain controlled by the frontend.'
        win,f=self.dialog('Restore '+section+' defaults',description)
        buttons=ttk.Frame(f);buttons.pack(fill='x')
        def confirm():
            win.destroy()
            self.restore_defaults(section)
        ttk.Button(buttons,text='Cancel',command=win.destroy).pack(side='left')
        ttk.Button(buttons,text='Restore defaults',style='Accent.TButton',command=confirm).pack(side='right')
        self.reveal_dialog(win)
    def restore_defaults(self,section):
        self.cancel_pad_record();self.capture=None
        try:
            self.app.restore_section(section)
            for key in SECTION_DEFAULTS[section]:
                for refresh in self.value_refresh.get(key,()):refresh()
            if section=='Controls':self.refresh_binding_conflicts()
            if section=='Core options':self.core_tab()
            self.note.set(section+' defaults restored.'+(' Reload ROM if required.' if section=='Core options' else ''))
        except Exception as e:self.note.set('Restore failed: '+str(e))
    def track(self,key,refresh):
        self.value_refresh.setdefault(key,[]).append(refresh)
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
    def update_scroll_region(self,canvas):
        bounds=canvas.bbox('all')
        if bounds and tuple(map(int,canvas.tk.splitlist(canvas.cget('scrollregion')) or (0,0,0,0)))!=bounds:
            canvas.configure(scrollregion=bounds)
    def resize_scroll_content(self,canvas,item,width):
        if int(float(canvas.itemcget(item,'width')))!=width:canvas.itemconfigure(item,width=width)
    def scroll_view(self,canvas,*args):
        # Let Tk finish moving/redrawing the embedded native controls before
        # the SDL loop resumes. Avoid recursive update() / event processing.
        canvas.yview(*args)
        canvas.update_idletasks()
    def scroll_content(self,event):
        # Windows Tk can send wheel events to the focused widget rather than the hover target.
        try:widget=self.win.winfo_containing(event.x_root,event.y_root) or event.widget
        except (AttributeError,tk.TclError):widget=event.widget
        canvas=None
        while widget is not None:
            if widget in self.canvases.values():canvas=widget;break
            for title,page in self.pages.items():
                if widget is page:canvas=self.canvases[title];break
            if canvas is not None:break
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
        if units:self.scroll_view(canvas,'scroll',units,'units')
        return 'break'
    def close(self):
        self.cancel_pad_record()
        if getattr(self,'google_cancel',None) is not None:self.google_cancel.set()
        for sequence in ('<MouseWheel>','<Button-4>','<Button-5>'):self.win.unbind_class(self.wheel_tag,sequence)
        self.win.unbind_class(self.wheel_tag,'<KeyPress>')
        self.win.destroy();self.app.settings=None
    def changed(self,key,value):
        try:
            self.app.apply_setting(key,value)
            if key in ('slot_save_modifier','slot_load_modifier'):
                for name in ('slot_save_modifier','slot_load_modifier'):
                    for refresh in self.value_refresh.get(name,()):refresh()
                self.refresh_binding_conflicts()
            self.note.set('Applied and saved: '+key);return True
        except Exception as e:self.note.set(str(e));return False
    def row(self,f,label,widget):
        n=f.grid_size()[1];ttk.Label(f,text=label,style='Card.TLabel',wraplength=self.px(250)).grid(row=n,column=0,sticky='w',padx=(0,self.px(12)),pady=self.px(5));widget.grid(row=n,column=1,sticky='ew',pady=self.px(5))
    def check(self,f,label,key):
        v=tk.BooleanVar(value=self.app.theme[key]);self.vars.append(v);self.track(key,lambda:v.set(self.app.theme[key]));w=ttk.Checkbutton(f,variable=v,command=lambda:self.changed(key,v.get()),style='Toggle.TCheckbutton');self.row(f,label,w);w.grid_configure(sticky='e')
    def choice(self,f,label,key,values,width=20):
        v=tk.StringVar(value=str(self.app.theme[key]));self.vars.append(v);self.track(key,lambda:v.set(str(self.app.theme[key])));w=ttk.Combobox(f,textvariable=v,values=values,state='readonly',width=width);w.bind('<<ComboboxSelected>>',lambda e:v.set(self.app.theme[key]) if not self.changed(key,v.get()) else None);self.row(f,label,w)
    def scale(self,f,label,key,lo,hi,step=1):
        import math
        box=ttk.Frame(f,style='Card.TFrame')
        v=tk.DoubleVar(value=self.app.theme[key]);self.vars.append(v)
        # Volume is displayed as a percentage rather than the internal 0–1 fraction.
        unit=100 if key=='volume' else 1
        suffix='%' if key=='volume' else ('×' if key=='fast_speed' else '')
        editing=False
        def formatted(value):return f'{value*unit:g}'+suffix
        display=tk.StringVar(value=formatted(v.get()));self.vars.append(display)
        out=ttk.Entry(box,width=8,textvariable=display,justify='center',state='readonly',cursor='hand2')
        out.pack(side='right',padx=(self.px(24),0))
        def refresh():
            nonlocal editing
            editing=False
            v.set(self.app.theme[key]);display.set(formatted(v.get()))
            out.configure(state='readonly',cursor='hand2')
        def apply(value):
            if not self.changed(key,value):refresh();return
            v.set(value);display.set(formatted(value))
        def update(x):
            value=max(lo,min(hi,round(round(float(x)/step)*step,4)))
            apply(int(value) if step>=1 else value)
        slider=RoundedSlider(box,v,lo,hi,step,update,self.px,self.P,log_speed=key=='fast_speed')
        slider.pack(side='left',fill='x',expand=True)
        def begin(event=None):
            nonlocal editing
            editing=True
            out.configure(state='normal',cursor='xterm')
            display.set(f'{self.app.theme[key]*unit:g}')
            out.focus_set();out.selection_range(0,'end')
            return 'break'
        def finish(event=None):
            nonlocal editing
            if not editing:return
            editing=False
            try:
                raw=display.get().strip().removesuffix(suffix) if suffix else display.get().strip()
                value=float(raw)/unit
                if not math.isfinite(value) or not lo<=value<=hi:raise ValueError()
                if step>=1 and not value.is_integer():raise ValueError()
                if key=='fast_speed':value=round(value,1)
                apply(int(value) if step>=1 else value)
            except ValueError:
                self.note.set(f'Enter a valid number between {lo*unit:g} and {hi*unit:g}'+suffix+'.')
            refresh()
            return 'break'
        def cancel(event=None):
            refresh();return 'break'
        out.bind('<Double-Button-1>',begin);out.bind('<Return>',finish);out.bind('<FocusOut>',finish);out.bind('<Escape>',cancel)
        self.track(key,refresh);self.numeric_editors[key]=(out,begin,finish,cancel)
        self.row(f,label,box)
    def entry(self,f,label,key):
        box=ttk.Frame(f,style='Card.TFrame');v=tk.StringVar(value=self.app.theme[key]);self.vars.append(v);self.track(key,lambda:v.set(self.app.theme[key]));e=ttk.Entry(box,textvariable=v);e.pack(side='left',fill='x',expand=True);ttk.Button(box,text='Apply',command=lambda:self.changed(key,v.get())).pack(side='right');e.bind('<Return>',lambda e:self.changed(key,v.get()));self.row(f,label,box)
    def binding(self,f,name,row):
        label={'Speed':'Fast forward','Stylus tap':'Stylus tap'}.get(name,name)
        ttk.Label(f,text=label,style='Card.TLabel').grid(row=row,column=0,sticky='w',padx=(0,self.px(5)),pady=self.px(2))
        for index in range(2):
            outline=tk.Frame(f,bg=self.P['card'],borderwidth=0,highlightthickness=0)
            b=ttk.Button(outline,text='—',style='Key.TButton',width=12);b.pack(fill='x',expand=True,padx=self.px(2),pady=self.px(2))
            b.configure(command=lambda n=name,i=index:self.begin_capture(n,i))
            b.bind('<Button-3>',lambda e,n=name,i=index:self.binding_menu(e,n,i))
            self.binding_widgets[(name,index)]=(outline,b)
            outline.grid(row=row,column=index+1,sticky='ew',padx=self.px(2),pady=self.px(2))
    def build_page(self,title):
        {'Audio':self.build_audio,'Controls':self.build_controls,'Display':self.build_display,'Emulation':self.build_emulation,'Appearance':self.build_appearance,'Core options':self.core_tab,'Cheats':self.cheat_tab}[title]()
    def build_audio(self):
        f=self.section('Audio','Playback','Adjust sound without restarting the game.')
        self.scale(f,'Volume (0–100%)','volume',0,1,.01)
        for label,key in [('Mute all sound','muted'),('Mute when unfocused','mute_unfocused'),('Audio during fast-forward','audio_fast')]:self.check(f,label,key)
    def build_controls(self):
        f=self.section('Controls','Input setup','Two interchangeable keyboard/controller bindings for every action.')
        self.check(f,'Enable gamepad (D-pad / stick)','gamepad')
        self.check(f,'Right stick controls touchscreen','pad_stylus')
        self.check(f,'Bluetooth touchpad support (restart)','pad_bluetooth_touchpad')
        ttk.Label(f,text='Enable only if wireless touchpad halves do not register. Extended reports may affect older DirectInput games until the controller is power-cycled.',style='CardMuted.TLabel',wraplength=self.px(550)).grid(row=f.grid_size()[1],columnspan=2,sticky='w',pady=self.px(5))
        self.scale(f,'Stylus speed (DS pixels/sec)','stylus_speed',60,600,10)
        self.scale(f,'Stylus stick dead zone','stylus_deadzone',.05,.5,.01)
        ttk.Label(f,text='Left stick moves the character. Right stick moves a virtual stylus; R3 (or your mapped Stylus tap button) presses it.',style='CardMuted.TLabel',wraplength=self.px(550)).grid(row=f.grid_size()[1],columnspan=2,sticky='w',pady=self.px(5))
        self.pad_device_var=tk.StringVar(value='No controller connected')
        self.pad_device_box=ttk.Combobox(f,textvariable=self.pad_device_var,state='readonly',width=25)
        self.row(f,'Controller to record',self.pad_device_box);self.pad_device_box.bind('<<ComboboxSelected>>',self.select_pad_device)
        for titles,action_groups in ((('Nintendo DS bindings','Hotkeys'),(DS_ACTIONS,HOTKEY_ACTIONS)),(('Save-state slots','Load-state slots'),(SLOT_ACTIONS[:10],SLOT_ACTIONS[10:]))):
            group=ttk.Frame(self.tabs['Controls']);group.pack(fill='x');group.columnconfigure(0,weight=1);group.columnconfigure(1,weight=1)
            left=ttk.Frame(group);right=ttk.Frame(group)
            left.grid(row=0,column=0,sticky='nsew',padx=(0,self.px(8)));right.grid(row=0,column=1,sticky='nsew')
            def rearrange(e,g=group,l=left,r=right):
                narrow=e.width<self.px(740)
                if getattr(g,'_narrow',None)==narrow:return
                g._narrow=narrow
                l.grid_configure(row=0,column=0,columnspan=2 if narrow else 1,padx=0 if narrow else (0,self.px(8)))
                r.grid_configure(row=1 if narrow else 0,column=0 if narrow else 1,columnspan=2 if narrow else 1)
            group.bind('<Configure>',rearrange)
            for parent,title,names in zip((left,right),titles,action_groups):
                card=self.card(parent,title)
                for item in card.grid_slaves():item.grid_configure(columnspan=3)
                for col in (1,2):
                    card.columnconfigure(col,weight=1)
                    ttk.Label(card,text='Bind '+str(col),style='CardMuted.TLabel').grid(row=1,column=col,pady=self.px(3))
                for row,name in enumerate(names,2):self.binding(card,name,row)
        ttk.Label(self.tabs['Controls'],text='Click either binding and press a key or controller button. Right-click to choose an input or clear it. Matching outlines indicate shared inputs.',style='Muted.TLabel',wraplength=self.px(680)).pack(anchor='w',pady=(0,self.px(12)))
        self.track('bindings',self.refresh_binding_conflicts);self.refresh_pad_devices()
    def refresh_pad_devices(self):
        if not hasattr(self,'pad_device_box'):return
        info=getattr(self.app,'pad_info',{})
        self.pad_device_options={f'{data["name"]} ({i})':i for i,data in info.items()}
        self.pad_device_box.configure(values=tuple(self.pad_device_options))
        if self.pad_device not in info:
            self.cancel_pad_record();self.pad_device=next(iter(info),None)
        self.pad_device_var.set(next((n for n,i in self.pad_device_options.items() if i==self.pad_device),'No controller connected'))
        self.refresh_binding_conflicts()
    def select_pad_device(self,event=None):
        self.cancel_pad_record();self.pad_device=self.pad_device_options.get(self.pad_device_var.get());self.refresh_binding_conflicts()
    def pad_choices(self):
        info=getattr(self.app,'pad_info',{}).get(self.pad_device,{})
        return {**info.get('labels',{}),'auto-r3':'R3 (automatic)',**TOUCHPAD_BINDINGS,**{'direction-'+d:'Stick/D-pad '+d.title() for d in ('up','down','left','right')}}
    def binding_text(self,binding):
        if binding is None:return '—'
        parts=keyboard_parts(binding)
        if parts:
            mod,key=parts;key=key.upper() if len(key)==1 or key.startswith('f') and key[1:].isdigit() else key.title()
            return (mod+'+' if mod else '')+key
        value=controller_value(binding)
        return self.pad_choices().get(value,'Button '+str(value) if isinstance(value,int) else str(value))
    def binding_menu(self,event,name,index):
        self.cancel_pad_record()
        menu=tk.Menu(self.win,tearoff=False)
        menu.add_command(label='Clear binding',command=lambda:self.set_binding(name,index,None))
        menu.add_command(label='Record input',command=lambda:self.begin_capture(name,index))
        pad=tk.Menu(menu,tearoff=False)
        for value,label in self.pad_choices().items():pad.add_command(label=label,command=lambda v=value:self.set_binding(name,index,controller_binding(v)))
        menu.add_cascade(label='Controller input',menu=pad)
        try:menu.tk_popup(event.x_root,event.y_root)
        finally:menu.grab_release()
        return 'break'
    def set_binding(self,name,index,value):
        self.cancel_pad_record()
        try:self.app.apply_binding('bindings',name,(index,value));self.note.set('Binding saved: '+name)
        except Exception as e:self.note.set(str(e))
        self.refresh_binding_conflicts()
    def begin_capture(self,name,index):
        self.cancel_pad_record()
        import time
        active=self.app.pad_active(self.pad_device) if self.pad_device is not None else set()
        self.capture=(name,index,self.binding_widgets[(name,index)][1])
        # Keep the same recording flag for the runtime's focus/input guards,
        # even when no physical controller is connected.
        self.pad_capture=(name,index,self.pad_device,active,time.monotonic()+15)
        self.refresh_binding_conflicts();self.win.focus_force();self.note.set('Press a key or controller input. Escape cancels.')
    def cancel_pad_record(self):
        if self.pad_capture is not None or self.capture is not None:
            self.pad_capture=None;self.capture=None;self.refresh_binding_conflicts()
    def poll_pad_record(self):
        if self.pad_capture is None:return
        import time
        name,index,device,previous,deadline=self.pad_capture
        if time.monotonic()>deadline:self.cancel_pad_record();self.note.set('Recording timed out.');return
        current=self.app.pad_active(device) if device is not None else set();pressed=current-previous
        if not pressed:self.pad_capture=(name,index,device,current,deadline);return
        value=sorted(pressed,key=lambda v:(v not in TOUCHPAD_BINDINGS,not isinstance(v,int),str(v)))[0]
        self.set_binding(name,index,controller_binding(value))
    def build_display(self):
        f=self.section('Display','Screen arrangement','Choose a preset or right-click Layout in the game window to edit both screens independently. Custom layout uses its own screen positions and sizes.')
        self.choice(f,'Screen layout','layout',LAYOUTS);self.scale(f,'Screen gap (scaled pixels)','screen_gap',0,80);self.check(f,'Swap top / bottom screens','swap_screens')
        f=self.section('Display','Image and interface','Sharp: crisp pixels with smoother fractional scaling. Nearest: raw pixels. Linear: softer image.')
        self.choice(f,'Interface scale (reopen Settings to resize)','ui_scale',('Auto','75%','100%','125%','150%','175%','200%','225%','250%','300%'));self.choice(f,'Image filter','screen_filter',('sharp','nearest','linear'));self.check(f,'Integer scaling','integer_scale');self.check(f,'Show status footer','show_status')
        f=self.section('Display','Window size')
        self.scale(f,'Window width','window_width',480,3840,20);self.scale(f,'Window height','window_height',420,2160,20);self.row(f,'Fullscreen',ttk.Button(f,text='Toggle fullscreen',command=self.app.toggle_full))
    def build_emulation(self):
        f=self.section('Emulation','Speed and behavior')
        self.scale(f,'Fast-forward speed (1–50×)','fast_speed',1,50,.1);self.check(f,'Pause when game loses focus','pause_unfocused')
        f=self.section('Emulation','Save states and game')
        self.scale(f,'Save state slot','state_slot',1,10);self.row(f,'Game',ttk.Button(f,text='Reload ROM (save in game first)',command=self.reload_rom))
        f=self.section('Emulation','Resume on startup','Reopen the last successfully loaded game and restore its newest existing save state across all ten slots. No new state is created automatically.')
        self.check(f,'Reopen last ROM on launch','reopen_last_rom');self.check(f,'Load most recent save state','resume_last_state')
        f=self.section('Emulation','Automatic updates','Check the official project repository at startup. Offline launches still work.')
        self.check(f,'Update automatically on launch','auto_update')
        f=self.section('Emulation','Cloud saves · Google Drive','Sign in with your Google account using your browser. Project NDS creates its own Drive folder and only accesses files authorized for this app.')
        self.check(f,'Enable cloud save states','cloud_enabled')
        self.google_status=tk.StringVar(value='Not signed in');self.vars.append(self.google_status)
        self.google_cancel=None
        ttk.Label(f,textvariable=self.google_status,style='CardMuted.TLabel',wraplength=self.px(500)).grid(row=f.grid_size()[1],column=0,columnspan=2,sticky='w',pady=self.px(7))
        actions=ttk.Frame(f,style='Card.TFrame');actions.grid(row=f.grid_size()[1],column=0,columnspan=2,sticky='ew')
        self.google_signin=ttk.Button(actions,text='Sign in with Google',style='Accent.TButton',command=self.sign_in_google);self.google_signin.pack(side='left',padx=(0,self.px(8)))
        ttk.Button(actions,text='Disconnect',command=self.disconnect_google).pack(side='left',padx=(0,self.px(8)))
        ttk.Button(actions,text='Sync now',command=self.sync_cloud_now).pack(side='left')
        if GOOGLE_BUNDLED_CLIENT is None:
            config=ttk.Frame(f,style='Card.TFrame');config.grid(row=f.grid_size()[1],column=0,columnspan=2,sticky='ew',pady=self.px(8))
            ttk.Button(config,text='Import OAuth client JSON',command=self.configure_google).pack(side='left')
            ttk.Button(config,text='Google Cloud setup',command=self.open_google_setup).pack(side='left',padx=self.px(8))
        self.refresh_google_status()
    def build_appearance(self):
        f=self.section('Appearance','Application identity')
        for key in ('title','subtitle'):self.entry(f,key.capitalize(),key)
        f=self.section('Appearance','Game window palette','Select a custom hexadecimal color.')
        self.color_swatches={}
        for key in ('background','panel','accent','text','muted_color'):
            box=ttk.Frame(f,style='Card.TFrame')
            swatch=tk.Canvas(box,width=self.px(24),height=self.px(24),bg=self.P['card'],highlightthickness=0,borderwidth=0)
            swatch.pack(side='left',padx=(0,self.px(10)))
            shape=swatch.create_rectangle(1,1,self.px(24)-1,self.px(24)-1,fill=self.app.theme[key],outline=self.P['muted'])
            b=ttk.Button(box,text=self.app.theme[key]);b.pack(side='left',fill='x',expand=True)
            b.configure(command=lambda k=key,w=b:self.pick_color(k,w));swatch.bind('<Button-1>',lambda e,k=key,w=b:self.pick_color(k,w));swatch.configure(cursor='hand2')
            def refresh(k=key,w=b,c=swatch,i=shape):
                w.configure(text=self.app.theme[k]);c.itemconfigure(i,fill=self.app.theme[k])
            self.track(key,refresh);self.color_swatches[key]=(swatch,shape);self.row(f,key.replace('_',' ').title(),box)
    def refresh_google_status(self):
        try:
            drive=GoogleDrive()
            if drive.connected():
                user=drive.read_token().get('account',{})
                self.google_status.set('Connected: '+(user.get('emailAddress') or user.get('displayName') or 'Google account'))
            elif drive.configured():self.google_status.set('Ready to sign in with Google.')
            else:self.google_status.set('First-time setup: import a Desktop OAuth client JSON.')
        except Exception as e:self.google_status.set(str(e))
    def open_google_setup(self):
        import webbrowser
        webbrowser.open('https://console.cloud.google.com/auth/clients')
    def cloud_busy(self):
        return getattr(self.app,'job',None) is not None or any(not f.done() for f,_ in getattr(self.app,'pending',()))
    def configure_google(self):
        if self.google_cancel is not None:return
        if self.cloud_busy():self.note.set('Finish the current save or sync before changing Google credentials.');return
        path=filedialog.askopenfilename(parent=self.win,title='Import Desktop OAuth credentials',filetypes=[('Google OAuth JSON','*.json')])
        if not path:return
        try:
            GoogleDrive().configure(path);self.refresh_google_status();self.note.set('OAuth client configured on this PC.')
        except Exception as e:self.note.set(str(e))
    def sign_in_google(self):
        import threading,queue
        if self.google_cancel is not None:return
        if self.cloud_busy():self.note.set('Finish the current save or sync before signing in.');return
        try:
            drive=GoogleDrive();drive.credentials()
            if drive.connected():self.note.set('Already connected. Disconnect first to switch Google accounts.');return
        except Exception as e:self.note.set(str(e));return
        cancel=threading.Event();self.google_cancel=cancel
        result=queue.Queue()
        self.google_status.set('Complete Google sign-in in your browser.')
        self.google_signin.configure(text='Cancel sign-in',command=cancel.set)
        def work():
            try:result.put((True,drive.sign_in(cancel)))
            except Exception as e:result.put((False,str(e)))
        threading.Thread(target=work,daemon=True).start()
        def poll():
            if not self.win.winfo_exists():cancel.set();return
            try:ok,value=result.get_nowait()
            except queue.Empty:
                self.win.after(150,poll);return
            self.google_cancel=None
            self.google_signin.configure(text='Sign in with Google',command=self.sign_in_google)
            self.refresh_google_status()
            if ok:
                self.changed('cloud_enabled',True)
                for refresh in self.value_refresh.get('cloud_enabled',()):refresh()
                self.sync_cloud_now()
            else:self.note.set(value)
        self.win.after(150,poll)
    def disconnect_google(self):
        if self.google_cancel is not None:self.google_cancel.set();return
        if self.cloud_busy():self.note.set('Finish the current save or sync before disconnecting.');return
        try:
            GoogleDrive().disconnect();self.changed('cloud_enabled',False)
            for refresh in self.value_refresh.get('cloud_enabled',()):refresh()
            self.refresh_google_status();self.note.set('Disconnected locally. Existing Drive saves were retained.')
        except Exception as e:self.note.set(str(e))
    def sync_cloud_now(self):
        if not self.app.theme.get('cloud_enabled'):self.note.set('Enable cloud saves first.');return
        if not self.app.core:self.note.set('Google account configured. Open a ROM to sync its save states.');return
        result=self.app.sync_cloud_states()
        self.note.set(result or 'No cloud sync performed.')
    def dialog(self,title,description):
        win=tk.Toplevel(self.win);win.withdraw();win.title(title);win.configure(bg=self.P['bg']);win.transient(self.win);win.resizable(False,False)
        f=ttk.Frame(win,padding=self.px(18));f.pack(fill='both',expand=True)
        ttk.Label(f,text=title,style='Heading.TLabel').pack(anchor='w')
        ttk.Label(f,text=description,style='Muted.TLabel',wraplength=self.px(350)).pack(anchor='w',pady=(self.px(6),self.px(14)))
        return win,f
    def reveal_dialog(self,win):
        win.update_idletasks();x=self.win.winfo_rootx()+(self.win.winfo_width()-win.winfo_reqwidth())//2;y=self.win.winfo_rooty()+(self.win.winfo_height()-win.winfo_reqheight())//2
        win.geometry(f'+{max(0,x)}+{max(0,y)}');win.deiconify();win.update_idletasks();self.dark_titlebar(win);win.grab_set();win.focus_force()
    def reload_rom(self):
        if not self.app.rom:return
        win,f=self.dialog('Reload ROM','Unsaved in-game progress will be lost. Save in game before reloading.')
        buttons=ttk.Frame(f);buttons.pack(fill='x')
        def confirm():
            win.destroy();self.app.load(self.app.rom)
        ttk.Button(buttons,text='Cancel',command=win.destroy).pack(side='left');ttk.Button(buttons,text='Reload',style='Accent.TButton',command=confirm).pack(side='right');self.reveal_dialog(win)
    def pick_color(self,key,widget):
        import re
        win,f=self.dialog('Choose color','Enter a hexadecimal RGB color or select a preset.')
        v=tk.StringVar(win,value=self.app.theme[key]);preview=tk.Label(f,bg=self.app.theme[key],height=2);preview.pack(fill='x',pady=(0,self.px(8)))
        entry=ttk.Entry(f,textvariable=v);entry.pack(fill='x')
        note=ttk.Label(f,style='Muted.TLabel');note.pack(anchor='w',pady=self.px(5))
        def validate(*args):
            color=v.get().strip()
            if re.fullmatch(r'#[0-9a-fA-F]{6}',color):preview.configure(bg=color);note.configure(text='');return color
            note.configure(text='Use the format #RRGGBB');return None
        v.trace_add('write',validate)
        swatches=ttk.Frame(f);swatches.pack(fill='x',pady=self.px(7))
        for color in ('#11151F','#202838','#2785DE','#8AB4F8','#E7EDF7','#E34B54','#259E58','#A05BD4'):
            b=tk.Button(swatches,bg=color,activebackground=color,relief='flat',borderwidth=0,width=2,height=1,command=lambda c=color:v.set(c));b.pack(side='left',padx=self.px(2))
        def apply():
            color=validate()
            if color and self.changed(key,color):
                for refresh in self.value_refresh.get(key,()):refresh()
                win.destroy()
        buttons=ttk.Frame(f);buttons.pack(fill='x');ttk.Button(buttons,text='Cancel',command=win.destroy).pack(side='left');ttk.Button(buttons,text='Apply',style='Accent.TButton',command=apply).pack(side='right');entry.bind('<Return>',lambda e:apply());self.reveal_dialog(win);entry.focus_set()
    def refresh_binding_conflicts(self):
        groups={}
        for (name,index),(outline,button) in self.binding_widgets.items():
            binding=self.app.theme['bindings'][name][index]
            parts=keyboard_parts(binding)
            code=('key',parts[0],pg.key.key_code(parts[1])) if parts else binding
            groups.setdefault(code,[]).append((outline,button,binding))
        duplicates={code for code,items in groups.items() if code is not None and len(items)>1}
        palette=('#E34B54','#259E58','#3179D8','#A05BD4','#DB861F','#009AAB','#CF429B','#94752B','#6176AD','#849B27')
        self.conflict_colors={code:c for code,c in self.conflict_colors.items() if code in duplicates}
        used=set(self.conflict_colors.values())
        for code in sorted(duplicates,key=str):
            if code not in self.conflict_colors:
                color=next((c for c in palette if c not in used),palette[len(used)%len(palette)])
                self.conflict_colors[code]=color;used.add(color)
        for code,items in groups.items():
            for outline,button,binding in items:
                outline.configure(background=self.conflict_colors.get(code,self.P['card']))
                button.configure(text='Press input…' if self.capture and button is self.capture[2] else self.binding_text(binding))
    def on_key(self,event):
        if not self.capture:return
        if event.keysym=='Escape':self.cancel_pad_record();return 'break'
        name,index,_=self.capture
        special={'Return':'return','KP_Enter':'enter','BackSpace':'backspace','Prior':'page up','Next':'page down','Shift_L':'left shift','Shift_R':'right shift','Control_L':'left ctrl','Control_R':'right ctrl','Alt_L':'left alt','Alt_R':'right alt','space':'space','minus':'-','equal':'=','comma':',','period':'.','slash':'/','semicolon':';','apostrophe':"'",'bracketleft':'[','bracketright':']','backslash':chr(92),'grave':chr(96)}
        key=special.get(event.keysym,event.keysym.lower())
        # Hotkey modifiers are captured together with the next non-modifier.
        if key in MODIFIER_KEYS and name not in DS_ACTIONS:return 'break'
        mod='+'.join(label for label,mask in (('Shift',1),('Ctrl',4),('Alt',0x20000 if os.name=='nt' else 8)) if getattr(event,'state',0)&mask)
        if key in MODIFIER_KEYS:mod=''
        self.set_binding(name,index,keyboard_binding(key,mod));return 'break'
    def core_tab(self):
        if 'Core options' not in self.built_pages:return
        parent=self.tabs['Core options'];[w.destroy() for w in parent.winfo_children()]
        self.core_vars=[]
        f=self.section('Core options','Core configuration','Some options require a ROM reload. Renderer and layout options controlled by the frontend are locked.')
        if not self.app.core:
            self.core_page=0
            ttk.Label(f,text='Open a ROM first.',style='CardMuted.TLabel').grid(row=2,columnspan=2,sticky='w');self.install_wheel_bindings(parent);return
        # Tk on Windows can corrupt native child painting when a single giant
        # embedded frame exceeds native coordinate limits at high DPI. Keep
        # each page bounded, including long core descriptions and dropdowns.
        options=sorted(self.app.core.option_defs.items(),key=lambda x:(x[1].get('category',''),x[1]['label']))
        per_page=6;pages=max(1,(len(options)+per_page-1)//per_page)
        self.core_page=max(0,min(pages-1,getattr(self,'core_page',0)))
        nav=ttk.Frame(f,style='Card.TFrame');nav.grid(row=2,columnspan=2,sticky='ew',pady=self.px(6))
        def move(delta):
            self.core_page+=delta;self.core_tab()
        ttk.Button(nav,text='Previous',command=lambda:move(-1),state='normal' if self.core_page>0 else 'disabled').pack(side='left')
        ttk.Label(nav,text=f'Page {self.core_page+1} / {pages} · {len(options)} options',style='CardMuted.TLabel').pack(side='left',expand=True,padx=self.px(6))
        ttk.Button(nav,text='Next',command=lambda:move(1),state='normal' if self.core_page+1<pages else 'disabled').pack(side='right')
        for k,d in options[self.core_page*per_page:(self.core_page+1)*per_page]:
            lock=core_locked(k,d);v=tk.StringVar(value=self.app.core.options[k].decode());self.core_vars.append(v)
            w=ttk.Combobox(f,textvariable=v,values=d['values'],state='disabled' if lock else 'readonly',width=20)
            w.bind('<<ComboboxSelected>>',lambda e,key=k,var=v:self.change_core(key,var));self.row(f,d['label'],w)
            info=lock or d.get('info','')
            if info:ttk.Label(f,text=info,style='CardMuted.TLabel',wraplength=self.px(580)).grid(row=f.grid_size()[1],columnspan=2,sticky='w',pady=(0,self.px(8)))
        self.install_wheel_bindings(parent)
        canvas=self.canvases['Core options'];canvas.yview_moveto(0)
        if self.active_page=='Core options':canvas.update_idletasks()
    def cheat_tab(self):
        if 'Cheats' not in self.built_pages:return
        parent=self.tabs['Cheats']
        for w in parent.winfo_children():w.destroy()
        core=getattr(self.app,'core',None)
        f=self.section('Cheats','Action Replay DS','Paste codes for your exact ROM version. Back up your in-game save before enabling cheats. Disabling a code does not reverse changes it already made.')
        if not core:
            ttk.Label(f,text='Open a Nintendo DS ROM first.',style='CardMuted.TLabel').grid(row=2,column=0,columnspan=2,sticky='w');self.install_wheel_bindings(parent);return
        if not getattr(core,'cheats_supported',False) or core.cheats_error:
            ttk.Label(f,text=getattr(core,'cheats_error','') or 'This core does not expose the cheat API.',style='CardMuted.TLabel',wraplength=self.px(550)).grid(row=2,column=0,columnspan=2,sticky='w');self.install_wheel_bindings(parent);return
        ttk.Label(f,text=self.app.rom.name,style='Card.TLabel',wraplength=self.px(400)).grid(row=2,column=0,sticky='w')
        ttk.Button(f,text='+ Add cheat',style='Accent.TButton',command=self.edit_cheat).grid(row=2,column=1,sticky='e')
        f=self.section('Cheats','Saved cheats',f"{sum(c['enabled'] for c in core.cheats)} enabled  /  {len(core.cheats)} total")
        if not core.cheats:ttk.Label(f,text='No codes yet. Click Add cheat to create one.',style='CardMuted.TLabel').grid(row=2,columnspan=2,sticky='w')
        for i,item in enumerate(core.cheats):
            row=ttk.Frame(f,style='Card.TFrame');row.grid(row=2+i,column=0,columnspan=2,sticky='ew',pady=self.px(5))
            v=tk.BooleanVar(master=row,value=item['enabled'])
            toggle=ttk.Checkbutton(row,variable=v,style='Toggle.TCheckbutton',command=lambda n=i,var=v:self.toggle_cheat(n,var.get()))
            toggle._cheat_var=v;toggle.pack(side='left',padx=(0,self.px(8)))
            info=ttk.Frame(row,style='Card.TFrame');info.pack(side='left',fill='x',expand=True)
            ttk.Label(info,text=item['name'],style='Card.TLabel',wraplength=self.px(300)).pack(anchor='w')
            ttk.Label(info,text=f"{len(item['code'].splitlines())} lines · "+('Enabled' if item['enabled'] else 'Disabled'),style='CardMuted.TLabel').pack(anchor='w')
            ttk.Button(row,text='Delete',command=lambda n=i:self.delete_cheat(n)).pack(side='right',padx=(self.px(5),0))
            ttk.Button(row,text='Edit',command=lambda n=i:self.edit_cheat(n)).pack(side='right')
        self.install_wheel_bindings(parent)
    def save_cheats(self,entries,core=None):
        try:
            if getattr(self.app,'job',None) is not None:raise RuntimeError('Wait for the current operation to finish.')
            if core is not None and core is not self.app.core:raise RuntimeError('ROM changed; reopen the cheat editor.')
            self.app.core.replace_cheats(entries);self.cheat_tab();self.note.set('Cheats saved. Changes apply on the next emulated frame.');return True
        except Exception as e:self.note.set(str(e));self.cheat_tab();return False
    def toggle_cheat(self,index,enabled):
        entries=copy.deepcopy(self.app.core.cheats);entries[index]['enabled']=enabled;self.save_cheats(entries)
    def disable_cheats(self):
        core=getattr(self.app,'core',None)
        if not core or not getattr(core,'cheats_supported',False):return
        self.save_cheats([{**item,'enabled':False} for item in core.cheats])
    def delete_cheat(self,index):
        core=self.app.core
        win,f=self.dialog('Delete cheat','Remove '+core.cheats[index]['name']+' from this ROM?')
        buttons=ttk.Frame(f);buttons.pack(fill='x')
        def confirm():
            win.destroy()
            if core is self.app.core:self.save_cheats([c for i,c in enumerate(core.cheats) if i!=index],core)
        ttk.Button(buttons,text='Cancel',command=win.destroy).pack(side='left');ttk.Button(buttons,text='Delete',style='Accent.TButton',command=confirm).pack(side='right');self.reveal_dialog(win)
    def edit_cheat(self,index=None):
        core=self.app.core
        item=core.cheats[index] if index is not None else {'name':'','code':'','enabled':False}
        win,f=self.dialog('Edit cheat' if index is not None else 'Add cheat','Action Replay DS · two eight-digit hexadecimal words per line. New codes are disabled by default.')
        name=tk.StringVar(win,value=item['name']);enabled=tk.BooleanVar(win,value=item['enabled'])
        ttk.Label(f,text='Cheat name').pack(anchor='w');entry=ttk.Entry(f,textvariable=name);entry.pack(fill='x',pady=(0,self.px(12)))
        ttk.Label(f,text='Action Replay code').pack(anchor='w')
        box=ttk.Frame(f);box.pack(fill='both',expand=True)
        editor=tk.Text(box,width=44,height=10,bg=self.P['input'],fg=self.P['text'],insertbackground=self.P['text'],selectbackground=self.P['accent'],font=('Consolas',11),wrap='none',relief='flat',padx=self.px(8),pady=self.px(8),undo=True)
        scroll=ttk.Scrollbar(box,command=editor.yview);editor.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');editor.pack(side='left',fill='both',expand=True);editor.insert('1.0',item['code'])
        ttk.Checkbutton(f,text='Enable this cheat',variable=enabled,style='TCheckbutton').pack(anchor='w',pady=self.px(8))
        error=ttk.Label(f,text='',style='Muted.TLabel',wraplength=self.px(400));error.pack(anchor='w')
        def confirm():
            try:
                n=name.get().strip()
                if not n or len(n)>120:raise ValueError('Enter a name (1–120 characters).')
                code=normalize_cheat(editor.get('1.0','end-1c'))
                if getattr(self.app,'job',None) is not None:raise RuntimeError('Wait for the current operation to finish.')
                if core is not self.app.core:raise RuntimeError('ROM changed; reopen the editor.')
                entries=copy.deepcopy(core.cheats)
                new={'name':n,'code':code,'enabled':enabled.get()}
                if index is None:entries.append(new)
                else:entries[index]=new
                core.replace_cheats(entries)
            except Exception as e:error.configure(text=str(e));return
            win.destroy();self.cheat_tab();self.note.set('Cheat saved. Changes apply on the next emulated frame.')
        buttons=ttk.Frame(f);buttons.pack(fill='x',pady=(self.px(8),0))
        ttk.Button(buttons,text='Cancel',command=win.destroy).pack(side='left');ttk.Button(buttons,text='Save cheat',style='Accent.TButton',command=confirm).pack(side='right');self.reveal_dialog(win);entry.focus_set()
    def change_core(self,key,var):
        try:self.app.apply_core_option(key,var.get());self.note.set('Core option saved. Reload ROM if the change is not immediate.')
        except Exception as e:self.note.set(str(e))


