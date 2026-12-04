"""Project NDS: editable Pygame frontend for a libretro Nintendo DS core."""
import json, os, sys, time, traceback
from pathlib import Path

# Request real device pixels before SDL or Tk create any windows.
if sys.platform == 'win32':
    os.environ.setdefault('SDL_WINDOWS_DPI_AWARENESS', 'permonitorv2')
    try:
        import ctypes
        user32=ctypes.windll.user32
        user32.SetProcessDpiAwarenessContext.argtypes=[ctypes.c_void_p]
        if not user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            try:ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:pass
    except Exception:
        try:ctypes.windll.user32.SetProcessDPIAware()
        except Exception:pass

import tkinter as tk
from tkinter import filedialog
import pygame as pg
import numpy as np
from core import Core
from settings import Settings,read_config,save_config,core_locked,LAYOUTS
ROOT=Path(__file__).resolve().parent
IDS={'B':0,'Y':1,'Select':2,'Start':3,'Up':4,'Down':5,'Left':6,'Right':7,'A':8,'X':9,'L':10,'R':11}

def pixels(frame):
    data,w,h,pitch,fmt=frame
    dtype='<u4' if fmt==1 else '<u2'
    a=np.frombuffer(data,dtype=dtype).reshape(h,pitch//np.dtype(dtype).itemsize)[:,:w]
    if fmt==1: rgb=np.stack(((a>>16)&255,(a>>8)&255,a&255),axis=-1).astype(np.uint8)
    else:
        a=a.astype(np.uint32);r=(a>>(11 if fmt==2 else 10))&31;g=(a>>5)&(63 if fmt==2 else 31);b=a&31
        rgb=np.stack((r*255//31,g*255//(63 if fmt==2 else 31),b*255//31),axis=-1).astype(np.uint8)
    return pg.image.frombytes(rgb.tobytes(),(w,h),'RGB')

class Audio:
    def __init__(self,rate,volume):
        self.buffer=bytearray();self.enabled=False;self.silent=False;self.rate=int(round(rate));self.volume=volume
        try:
            if pg.mixer.get_init():pg.mixer.quit()
            pg.mixer.init(frequency=self.rate,size=-16,channels=2,buffer=1024,allowedchanges=0)
            self.channel=pg.mixer.Channel(0);self.channel.set_volume(volume);self.enabled=True
        except pg.error:pass
    def feed(self,data):
        if not self.enabled or self.silent:return
        self.buffer.extend(data)
        n=max(1,self.rate//30)*4
        if len(self.buffer)>=n:
            if not self.channel.get_busy():self.channel.play(pg.mixer.Sound(buffer=bytes(self.buffer[:n])));del self.buffer[:n]
            elif self.channel.get_queue() is None:self.channel.queue(pg.mixer.Sound(buffer=bytes(self.buffer[:n])));del self.buffer[:n]
            if len(self.buffer)>n*6:del self.buffer[:-n*2]
    def set_silent(self,silent):
        if silent and not self.silent:self.clear()
        self.silent=silent
    def set_volume(self,volume):
        self.volume=volume
        if self.enabled:self.channel.set_volume(volume)
    def clear(self):
        self.buffer.clear()
        if self.enabled:self.channel.stop()

class App:
    def __init__(self):
        if sys.platform=='win32':
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('ProjectNDS.Emulator')
            except Exception:pass
        pg.display.init();pg.font.init();self.read_theme()
        # Preserve the optional Poké Ball icon from the earlier manual setup.
        try:
            icon_path=ROOT/'pokeball_128.png'
            if icon_path.is_file():pg.display.set_icon(pg.image.load(str(icon_path)))
        except (OSError,pg.error):pass
        desktops=pg.display.get_desktop_sizes();dw,dh=desktops[0] if desktops else (1920,1080)
        if not self.theme.get('hidpi_initialized'):
            # Migrate only the old default window size, never a custom size.
            if (self.theme['window_width'],self.theme['window_height'])==(900,800) and dh>=1800:
                factor=min(2.0,dh/1080)
                self.theme['window_width']=min(round(900*factor),dw-100)
                self.theme['window_height']=min(round(800*factor),dh-120)
            self.theme['hidpi_initialized']=True
            save_config(ROOT,self.theme)
        self.screen=pg.display.set_mode((self.theme['window_width'],self.theme['window_height']),pg.RESIZABLE)
        self.ui_factor=0;self.refresh_ui()
        self.core=None;self.sound=None;self.rom=None;self.paused=False;self.fast=False;self.running=True;self.full=False;self.layout=self.theme['layout'];self.frame=None;self.rects=[];self.touch_rect=None;self.next_frame=0.;self.notice='Open an .nds ROM to begin';self.notice_until=0;self.last_frame_obj=None;self.last_message_count=0
        self.clock=pg.time.Clock()
        self.tk=tk.Tk();self.tk.withdraw();self.tk.attributes('-topmost',True)
        self.settings=None;self.joys={};pg.joystick.init();self.update_title();self.sync_joysticks()
    def px(self,n):return max(1,round(n*self.ui_factor)) if n>0 else round(n*self.ui_factor)
    def refresh_ui(self):
        W,H=self.screen.get_size();mode=self.theme.get('ui_scale','Auto')
        if mode=='Auto':
            try:
                idx=pg.display.get_window_display_index() if hasattr(pg.display,'get_window_display_index') else 0
                dh=pg.display.get_desktop_sizes()[idx][1]
            except Exception:dh=H
            dpi=96
            if sys.platform=='win32':
                try:dpi=ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(pg.display.get_wm_info()['window'])) or 96
                except Exception:pass
            # Auto uses the display resolution / OS scale, but fits smaller windows.
            target=max(1.,dh/1080,dpi/96)
            factor=max(.75,min(3.,target,W/700,H/600))
        else:
            try:factor=max(.75,min(3.,float(mode.rstrip('%'))/100))
            except (ValueError,AttributeError):factor=1.
        factor=round(factor*8)/8
        if factor!=self.ui_factor:
            self.ui_factor=factor
            self.font=pg.font.SysFont('Segoe UI',self.px(17));self.small=pg.font.SysFont('Segoe UI',self.px(14));self.large=pg.font.SysFont('Segoe UI',self.px(26),bold=True)
    def read_theme(self):
        self.theme=read_config(ROOT);self.rebind()
    def rebind(self):
        # Each physical key can map to several DS buttons and shortcuts.
        self.keymap={};self.hotkeys={}
        for name,key in self.theme['keys'].items():
            if name in IDS:self.keymap.setdefault(pg.key.key_code(key),set()).add(IDS[name])
        for name,key in self.theme['hotkeys'].items():
            self.hotkeys.setdefault(pg.key.key_code(key),[]).append(name)
    def apply_binding(self,group,name,key):
        if group!='pad_buttons':pg.key.key_code(key)  # validate before changing config
        self.theme[group][name]=key;self.rebind();save_config(ROOT,self.theme)
    def dispatch_hotkeys(self,key):
        # Snapshot the list: a shortcut may reload the configuration.
        # Save runs before Load when both share a key, explicitly and predictably.
        actions=list(self.hotkeys.get(key,()))
        if 'Save state' in actions and 'Load state' in actions:
            actions.remove('Save state');actions.insert(actions.index('Load state'),'Save state')
        for name in actions:self.action(name)
    def apply_setting(self,key,value):
        self.theme[key]=value
        if key=='layout':self.layout=value
        if key in ('window_width','window_height') and not self.full:self.screen=pg.display.set_mode((self.theme['window_width'],self.theme['window_height']),pg.RESIZABLE)
        if key=='volume' and self.sound:self.sound.set_volume(value)
        if key in ('speed','fast_speed'):self.next_frame=time.monotonic()
        if key=='title':self.update_title()
        if key=='ui_scale':self.refresh_ui()
        if key in ('muted','mute_unfocused','audio_fast'):self.sync_audio()
        save_config(ROOT,self.theme)
    def apply_core_option(self,key,value):
        if core_locked(key,self.core.option_defs[key]):raise ValueError('Option controlled by the frontend')
        self.core.set_option(key,value);self.theme['core_options'][key]=value;save_config(ROOT,self.theme)
    def sync_audio(self):
        if self.sound:self.sound.set_silent(self.theme['muted'] or (self.theme['mute_unfocused'] and not pg.key.get_focused()) or (not self.theme['audio_fast'] and self.multiplier()!=1) or self.paused)
    def multiplier(self):return self.theme['fast_speed'] if self.fast else self.theme['speed']
    def sync_joysticks(self):
        for i in range(pg.joystick.get_count()):
            j=pg.joystick.Joystick(i);j.init();self.joys[j.get_instance_id()]=j
    def controller_input(self):
        buttons=set()
        if not self.theme['gamepad']:return buttons
        for j in self.joys.values():
            try:
                for name,i in self.theme['pad_buttons'].items():
                    if name in IDS and 0<=i<j.get_numbuttons() and j.get_button(i):buttons.add(IDS[name])
                x,y=j.get_hat(0) if j.get_numhats() else (0,0)
                if j.get_numaxes()>=2:
                    ax,ay=j.get_axis(0),j.get_axis(1);x=x or (1 if ax>.5 else -1 if ax<-.5 else 0);y=y or (-1 if ay>.5 else 1 if ay<-.5 else 0)
                if x:buttons.add(IDS['Right' if x>0 else 'Left'])
                if y:buttons.add(IDS['Up' if y>0 else 'Down'])
            except pg.error:pass
        return buttons
    def update_title(self):pg.display.set_caption(self.theme['title'])
    def msg(self,s):self.notice=str(s);self.notice_until=time.monotonic()+7;print(s,flush=True)
    def pick(self):
        self.paused=True
        if self.sound:self.sound.clear()
        if self.full:self.toggle_full()
        p=filedialog.askopenfilename(parent=self.tk,title='Open Nintendo DS ROM',filetypes=[('Nintendo DS ROM','*.nds'),('All files','*.*')])
        if p:self.load(p)
        elif self.core:self.paused=False
    def load(self,path):
        try:
            if self.core:self.core.close();self.core=None
            if self.sound:self.sound.clear();self.sound=None
            self.frame=None;self.last_frame_obj=None;self.last_message_count=0
            ext='.dll' if sys.platform=='win32' else '.so'
            c=Core(ROOT/'cores'/('melondsds_libretro'+ext),ROOT,self.theme.get('core_options'))
            try:c.load(path)
            except Exception:c.close();raise
            self.core=c;self.rom=Path(path);self.sound=Audio(c.av.timing.sample_rate or 32768,self.theme.get('volume',.7));self.paused=False;self.fast=False;self.next_frame=time.monotonic()
            (ROOT/'core_options_available.json').write_text(json.dumps(c.option_defs,indent=2),encoding='utf-8')
            self.sync_audio()
            if self.settings:self.settings.core_tab()
            self.msg('Loaded '+self.rom.name+(' | audio unavailable' if not self.sound.enabled else ''))
        except Exception as e:self.msg('Load failed: '+str(e));traceback.print_exc()
    def toggle_full(self):
        self.full=not self.full
        self.screen=pg.display.set_mode((0,0),pg.FULLSCREEN) if self.full else pg.display.set_mode((self.theme['window_width'],self.theme['window_height']),pg.RESIZABLE)
    def action(self,name):
        try:
            if name=='Open':self.pick()
            elif name=='Pause' and self.core:
                self.paused=not self.paused;self.next_frame=time.monotonic()
                if self.sound:self.sound.clear()
            elif name=='Layout':self.apply_setting('layout',LAYOUTS[(LAYOUTS.index(self.layout)+1)%len(LAYOUTS)])
            elif name=='Settings':
                if self.settings:self.settings.win.lift();self.settings.win.focus_force()
                else:self.settings=Settings(self)
                self.sync_audio()
            elif name=='Fullscreen':self.toggle_full()
            elif name=='Reload UI':self.read_theme();self.layout=self.theme['layout'];self.update_title();self.sync_audio();self.sound.set_volume(self.theme['volume']) if self.sound else None;self.msg('Theme and keyboard mapping reloaded')
            elif name=='Save state' and self.core:self.core.state(slot=self.theme['state_slot']);self.msg('State saved: slot '+str(self.theme['state_slot']))
            elif name=='Load state' and self.core:
                self.core.state(True,slot=self.theme['state_slot']);self.msg('State loaded: slot '+str(self.theme['state_slot']));self.sound.clear() if self.sound else None
            elif name=='Reset' and self.core:self.core.lib.retro_reset();self.msg('Console reset')
            elif name=='Speed' and self.core:
                self.fast=not self.fast;self.sound.clear() if self.sound else None;self.next_frame=time.monotonic()
        except Exception as e:self.msg(e)
    def text(self,text,pos,font=None,color='text'):
        self.screen.blit((font or self.font).render(str(text),True,self.theme[color]),pos)
    def button(self,name,x,y):
        label={'Pause':'Resume' if self.paused else 'Pause','Speed':f'{self.multiplier():g}× speed'}.get(name,name)
        p=self.px;w=self.small.size(label)[0]+p(22);r=pg.Rect(x,y,w,p(31));pg.draw.rect(self.screen,self.theme['panel'],r,border_radius=p(6))
        if r.collidepoint(pg.mouse.get_pos()):pg.draw.rect(self.screen,self.theme['accent'],r,p(1),border_radius=p(6))
        self.text(label,(x+p(11),y+(r.h-self.small.get_height())//2),self.small);self.rects.append((r,name));return w
    def draw(self):
        self.refresh_ui();p=self.px
        W,H=self.screen.get_size();self.screen.fill(self.theme['background']);self.rects=[];self.touch_rect=None
        self.text(self.theme['title'],(p(18),p(12)),self.large);self.text(self.theme['subtitle'],(p(18),p(44)),self.small,'muted_color')
        x,y=p(18),p(70)
        for name in ['Open','Pause','Reset','Layout','Fullscreen','Speed','Save state','Load state','Settings']:
            label={'Pause':'Resume' if self.paused else 'Pause','Speed':f'{self.multiplier():g}× speed'}.get(name,name)
            if x>p(18) and x+self.small.size(label)[0]+p(40)>W:x=p(18);y+=p(36)
            x+=self.button(name,x,y)+p(6)
        area=pg.Rect(p(18),y+p(45),max(1,W-p(36)),max(1,H-y-p(100 if self.theme['show_status'] else 55)));gap=min(max(0,p(int(self.theme['screen_gap']))),max(0,min(area.w,area.h)-2))
        if self.frame:
            src=self.frame;sw,sh=src.get_size()
            # Default melonDS DS layout is both screens stacked. Split only when the ratio matches a 2-screen stack.
            if abs(sw/sh-2/3)<.04 and sh%2==0:
                a=src.subsurface((0,0,sw,sh//2));b=src.subsurface((0,sh//2,sw,sh//2));ratio=sw/(sh//2)
                def fitted(w,h):
                    scale=max(.001,min(w/a.get_width(),h/a.get_height()))
                    if self.theme['integer_scale'] and scale>=1:scale=int(scale)
                    return max(1,int(a.get_width()*scale)),max(1,int(a.get_height()*scale))
                layout=self.layout;swap=self.theme['swap_screens']
                if layout in ('top-only','bottom-only'):
                    ww,hh=fitted(area.w,area.h);r=pg.Rect(0,0,ww,hh);r.center=area.center;idx=int(layout=='bottom-only')^int(swap);self.blit_scaled((a,b)[idx],r);self.touch_rect=r if idx==1 else None
                else:
                    if layout=='horizontal':
                        ww,hh=fitted((area.w-gap)//2,area.h);rects=[pg.Rect(area.centerx-ww-gap//2,area.centery-hh//2,ww,hh),pg.Rect(area.centerx+gap//2,area.centery-hh//2,ww,hh)]
                    elif layout in ('top-large','bottom-large'):
                        ww,hh=fitted((area.w-gap)*2/3,area.h);w2=max(1,ww//2);h2=max(1,hh//2);sizes=[(ww,hh),(w2,h2)] if layout=='top-large' else [(w2,h2),(ww,hh)];left=area.centerx-(ww+w2+gap)//2;rects=[]
                        for w,h in sizes:rects.append(pg.Rect(left,area.centery-h//2,w,h));left+=w+gap
                    else:
                        ww,hh=fitted(area.w,(area.h-gap)//2);rects=[pg.Rect(area.centerx-ww//2,area.centery-hh-gap//2,ww,hh),pg.Rect(area.centerx-ww//2,area.centery+gap//2,ww,hh)]
                    if swap:rects.reverse()
                    for source,r in zip((a,b),rects):self.blit_scaled(source,r)
                    self.touch_rect=rects[1]
            else:
                scale=min(area.w/sw,area.h/sh)
                if self.theme['integer_scale'] and scale>=1:scale=int(scale)
                r=pg.Rect(0,0,max(1,int(sw*scale)),max(1,int(sh*scale)));r.center=area.center;self.blit_scaled(src,r);self.touch_rect=None
        else:
            ww=max(1,min(area.w,int(area.h*.65)));hh=max(1,min(int(ww*.75),(area.h-gap)//2));ww=max(1,int(hh*4/3))
            for i,label in enumerate(('TOP DISPLAY','TOUCH DISPLAY')):
                r=pg.Rect(area.centerx-ww//2,area.centery-hh-gap//2+i*(hh+gap),ww,hh);pg.draw.rect(self.screen,self.theme['panel'],r,border_radius=p(5));t=self.font.render(label,True,self.theme['muted_color']);self.screen.blit(t,t.get_rect(center=r.center))
        if self.theme['show_status']:
            pg.draw.line(self.screen,self.theme['panel'],(p(18),H-p(49)),(W-p(18),H-p(49)),p(1));status=self.notice if time.monotonic()<self.notice_until or not self.core else f'{self.rom.name} | {"Paused" if self.paused else "Running"} | {self.multiplier():g}× | {"Muted" if self.sound and self.sound.silent else "Audio"} | Slot {self.theme["state_slot"]}'
            limit=max(1,W-p(36))
            if self.small.size(status)[0]>limit:
                while status and self.small.size(status+'…')[0]>limit:status=status[:-1]
                status+='…'
            self.text(status,(p(18),H-p(40)),self.small);self.text('Settings: '+self.theme['hotkeys']['Settings'].upper()+'   |   Changes saved automatically',(p(18),H-p(21)),self.small,'muted_color')
        pg.display.flip()
    def blit_scaled(self,s,r):
        if r.w<=0 or r.h<=0:return
        fn=pg.transform.smoothscale if self.theme.get('screen_filter')=='linear' else pg.transform.scale;self.screen.blit(fn(s,r.size),r)
    def run(self):
        while self.running:
            self.tk.update()
            for e in pg.event.get():
                if e.type==pg.QUIT:self.running=False
                elif e.type==pg.DROPFILE:self.load(e.file)
                elif e.type==pg.KEYDOWN:
                    self.dispatch_hotkeys(e.key)
                elif e.type==pg.WINDOWFOCUSLOST:
                    if self.sound and self.theme['mute_unfocused']:self.sound.set_silent(True)
                    if self.core:self.core.buttons.clear();self.core.touch=(0,0,False)
                elif e.type==pg.JOYDEVICEADDED:self.sync_joysticks()
                elif e.type==pg.JOYDEVICEREMOVED:self.joys.pop(e.instance_id,None)
                elif e.type==pg.MOUSEBUTTONDOWN and e.button==1:
                    for r,name in self.rects:
                        if r.collidepoint(e.pos):self.action(name);break
            self.sync_audio()
            if self.core and not self.paused and not (self.theme['pause_unfocused'] and not pg.key.get_focused()):
                now=time.monotonic();rate=(self.core.av.timing.fps or 59.898)*self.multiplier();period=1/rate
                if now-self.next_frame>.15:self.next_frame=now
                steps=0
                while now>=self.next_frame and steps<12:
                    keys=pg.key.get_pressed();focused=pg.key.get_focused();self.core.buttons={v for k,values in self.keymap.items() if focused and keys[k] for v in values}
                    if focused:self.core.buttons.update(self.controller_input())
                    # libretro pointer coordinates span the whole stacked core framebuffer, not just the bottom screen.
                    r=self.touch_rect;mx,my=pg.mouse.get_pos();down=pg.mouse.get_pressed()[0] and focused
                    if r and r.w>1 and r.h>1 and r.collidepoint(mx,my) and down:
                        px=(mx-r.x)/(r.w-1);py=(my-r.y)/(r.h-1)
                        if self.frame and abs(self.frame.get_width()/self.frame.get_height()-2/3)<.04:py=.5+py*.5
                        self.core.touch=(int(px*65534-32767),int(py*65534-32767),True)
                    else:self.core.touch=(0,0,False)
                    self.core.step();steps+=1;self.next_frame+=period
                    if self.sound:self.sound.feed(self.core.audio)
                if self.core.frame is not None and self.core.frame is not self.last_frame_obj:
                    self.frame=pixels(self.core.frame);self.last_frame_obj=self.core.frame
                if len(self.core.messages)>self.last_message_count:self.msg(self.core.messages[-1]);self.last_message_count=len(self.core.messages)
                if self.core.shutdown:self.paused=True;self.msg('Core requested shutdown')
            else:self.next_frame=time.monotonic()
            self.draw();self.clock.tick(120)
    def close(self):
        try:
            if self.core:self.core.close()
        finally:
            if self.sound:self.sound.clear()
            self.tk.destroy();pg.quit()
if __name__=='__main__':
    app=App()
    try:
        if len(sys.argv)>1:app.load(sys.argv[1])
        app.run()
    finally:app.close()
