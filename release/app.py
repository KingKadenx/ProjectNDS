"""Project NDS: editable Pygame frontend for a libretro Nintendo DS core."""
import json, os, sys, time, traceback
from pathlib import Path

# Startup updater uses only the standard library, before importing the game UI.
# The repository is fixed; saves, themes, cores, venv and executables are never assets.
_UPDATE_FILES=frozenset(('app.py','core.py','settings.py','setup_core.py','requirements.txt','START_WINDOWS.bat','README.md','TESTING.md','LICENSE','UPDATE_0.2.md','VERSION'))
_UPDATE_REPO='https://github.com/KingKadenx/ProjectNDS'
_UPDATE_API='https://api.github.com/repos/KingKadenx/ProjectNDS/releases/latest'
_startup_lock=globals().get('_inherited_update_lock')

def _version_tuple(value):
    import re
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',value):
        raise ValueError('Invalid version')
    return tuple(int(part) for part in value.split('.'))

def _download(url,limit):
    import urllib.request
    request=urllib.request.Request(url,headers={'User-Agent':'ProjectNDS-StartupUpdater','Accept':'application/json' if url==_UPDATE_API else '*/*'})
    with urllib.request.urlopen(request,timeout=4) as response:
        data=response.read(limit+1)
    if len(data)>limit:raise ValueError('Update asset exceeds size limit')
    return data

def _install_update(root,version,manifest,fetch):
    import hashlib,re,shutil,tempfile
    if manifest.get('version')!=version:raise ValueError('Release and manifest versions differ')
    files=manifest.get('files')
    if not isinstance(files,dict) or set(files)!=_UPDATE_FILES:raise ValueError('Unexpected update manifest file list')
    changed={}
    for name,digest in files.items():
        if not isinstance(digest,str) or not re.fullmatch(r'[0-9a-fA-F]{64}',digest):raise ValueError('Invalid checksum')
        path=root/name
        if path.is_symlink() or path.exists() and not path.is_file():raise ValueError('Unsafe update target: '+name)
        old=path.read_bytes() if path.exists() else None
        if old is not None and hashlib.sha256(old).hexdigest()==digest.lower():
            if name=='VERSION' and old.decode('utf-8').strip()!=version:raise ValueError('VERSION mismatch')
            continue
        data=fetch(name,8*1024*1024)
        if hashlib.sha256(data).hexdigest()!=digest.lower():raise ValueError('Checksum mismatch: '+name)
        if name=='VERSION' and data.decode('utf-8').strip()!=version:raise ValueError('VERSION mismatch')
        if name.endswith('.py'):compile(data,name,'exec')
        changed[name]=(old,data)
    if not changed:return False
    # A dependency change needs an explicit setup run, not a silent potentially broken install.
    if 'requirements.txt' in changed:raise RuntimeError('Dependency list changed; install this release with the manual updater and refresh the environment.')
    backup=root/'update_backups'/('startup-'+time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns()))
    backup.mkdir(parents=True)
    for name,(old,data) in changed.items():
        if old is not None:(backup/name).write_bytes(old)
    done=[]
    with tempfile.TemporaryDirectory(prefix='.nds-stage-',dir=root) as tmp:
        stage=Path(tmp)
        for name,(old,data) in changed.items():(stage/name).write_bytes(data)
        try:
            for name in sorted(changed,key=lambda n:(n=='VERSION',n)):
                os.replace(stage/name,root/name);done.append(name)
        except Exception:
            for name in reversed(done):
                old=changed[name][0]
                if old is None:(root/name).unlink(missing_ok=True)
                else:
                    restore=stage/(name+'.restore');restore.write_bytes(old);os.replace(restore,root/name)
            raise
    # Avoid old timestamp-based bytecode when a replacement is the same size.
    for name in changed:
        if name.endswith('.py'):
            for cache in (root/'__pycache__').glob(Path(name).stem+'.*.pyc'):
                try:cache.unlink()
                except OSError:pass
    return True

def _ensure_update_lock(root):
    global _startup_lock
    if _startup_lock is not None and not _startup_lock.closed:return True
    # Upgrade from an older startup wrapper which used runpy without passing
    # its already-held lock into the new module.
    if os.environ.get('PROJECTNDS_STARTUP_CHECKED')=='1':
        frame=sys._getframe(1)
        while frame is not None:
            scope=frame.f_globals;candidate=scope.get('_startup_lock')
            if scope is not globals() and scope.get('__file__')==str(root/'app.py') and candidate is not None and not getattr(candidate,'closed',True):
                _startup_lock=candidate;return True
            frame=frame.f_back
    lock=open(root/'.startup-update.lock','a+b')
    try:
        if os.name=='nt':
            import msvcrt
            lock.seek(0,2)
            if not lock.tell():lock.write(b'0');lock.flush()
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        lock.close();return False
    _startup_lock=lock
    return True

def _release_update_lock():
    global _startup_lock
    if _startup_lock is not None:_startup_lock.close();_startup_lock=None

def _find_update(root):
    current=(root/'VERSION').read_text(encoding='utf-8').strip()
    release=json.loads(_download(_UPDATE_API,2*1024*1024))
    tag=release.get('tag_name','')
    if not tag.startswith('v'):raise ValueError('Unexpected release tag')
    version=tag[1:]
    if _version_tuple(version)<=_version_tuple(current):return None
    base=_UPDATE_REPO+'/releases/download/'+tag+'/'
    manifest=json.loads(_download(base+'manifest.json',65536))
    return version,manifest,base

def _apply_available_update(root,available):
    version,manifest,base=available
    return _install_update(root,version,manifest,lambda name,limit:_download(base+name,limit))

def _startup_update(root):
    try:
        if not _ensure_update_lock(root):return False
        cfg=json.loads((root/'theme.json').read_text(encoding='utf-8')) if (root/'theme.json').is_file() else {}
        if cfg.get('auto_update',True) is False:return False
        available=_find_update(root)
        if not available:return False
        result=_apply_available_update(root,available)
        if result:
            try:(root/'startup_update.log').write_text('Updated to '+available[0]+'\n',encoding='utf-8')
            except OSError:pass
        return result
    except Exception as exc:
        try:(root/'startup_update.log').write_text('Update skipped; launching installed version. '+str(exc)+'\n',encoding='utf-8')
        except OSError:pass
        return False

if __name__=='__main__' and os.environ.get('PROJECTNDS_STARTUP_CHECKED')!='1':
    if _startup_update(Path(__file__).resolve().parent):
        # Load the new app from disk in the same process, before importing any local modules.
        import runpy,importlib
        os.environ['PROJECTNDS_STARTUP_CHECKED']='1'
        importlib.invalidate_caches()
        runpy.run_path(str(Path(__file__).resolve()),run_name='__main__',init_globals={'_inherited_update_lock':_startup_lock})
        raise SystemExit(0)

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
from core import Core,GoogleDrive,atomic
from concurrent.futures import ThreadPoolExecutor
from settings import Settings,read_config,save_config,core_locked,LAYOUTS,section_defaults,speed_fraction,speed_from_fraction,pad_labels,pad_pressed,validate_custom_layout,display_version,pad_stick,pad_semantic_binding,pad_stylus_pressed,PadContacts,TOUCHPAD_BINDINGS,DS_ACTIONS,HOTKEY_ACTIONS,SLOT_ACTIONS,keyboard_parts,controller_value,valid_binding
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

def scale_game_surface(source,size,mode):
    """Sharp scaling: equal-sized integer pixels, then a filtered fractional pass."""
    sw,sh=source.get_size();w,h=size
    if (sw,sh)==size:return source
    if mode=='nearest':return pg.transform.scale(source,size)
    if mode=='linear':return pg.transform.smoothscale(source,size)
    # Exact integer multiples never need interpolation.
    if w%sw==0 and h%sh==0:return pg.transform.scale(source,size)
    factor=max(1,min(w//sw,h//sh))
    if factor>1:source=pg.transform.scale(source,(sw*factor,sh*factor))
    return pg.transform.smoothscale(source,size)

def render_game_surface(source,size,mode,angle=0):
    rendered=scale_game_surface(source,size,mode)
    angle=angle%360
    if angle==0:return rendered
    rendered=rendered.convert_alpha()
    # Right-angle rotations are lossless. For oblique angles, use filtered
    # rotation rather than a second nearest-neighbor sampling pass.
    if angle%90==0:return pg.transform.rotate(rendered,angle)
    return pg.transform.rotozoom(rendered,angle,1.)

class Audio:
    # Use complete SDL mixer blocks: a 546-frame (~1/60 s) Sound can
    # otherwise finish partway through a 512-frame device callback.
    MIXER_BLOCK=512
    CHUNK_FRAMES=1024
    PRIME_CHUNKS=3
    MAX_CHUNKS=8
    def __init__(self,rate,volume):
        self.buffer=bytearray();self.enabled=False;self.silent=False;self.rate=int(round(rate));self.volume=volume;self.speed=1.;self.phase=0.
        self.chunk_bytes=self.CHUNK_FRAMES*4
        self.primed=False;self.underruns=0;self.overruns=0
        try:
            if pg.mixer.get_init():pg.mixer.quit()
            pg.mixer.init(frequency=self.rate,size=-16,channels=2,buffer=self.MIXER_BLOCK,allowedchanges=0)
            self.channel=pg.mixer.Channel(0);self.channel.set_volume(volume);self.enabled=True
        except pg.error:pass
    def feed(self,data):
        if not self.enabled or self.silent:return
        if self.speed!=1 and data:
            samples=np.frombuffer(data,dtype=np.int16).reshape(-1,2)
            positions=np.arange(self.phase,len(samples),self.speed)
            self.phase=(positions[-1]+self.speed-len(samples)) if len(positions) else self.phase-len(samples)
            if len(positions):data=samples[positions.astype(np.intp)].tobytes()
            else:data=b''
        self.buffer.extend(data)
        self.pump()
    def next_sound(self):
        n=self.chunk_bytes
        sound=pg.mixer.Sound(buffer=bytes(self.buffer[:n]))
        del self.buffer[:n]
        return sound
    def pump(self):
        if not self.enabled or self.silent:return
        n=self.chunk_bytes
        busy=self.channel.get_busy()
        if not busy:
            if self.primed:self.underruns+=1;self.primed=False
            # Prime enough audio before starting or recovering from a gap.
            # Immediately queue the second chunk; do not wait another frame.
            if len(self.buffer)<n*self.PRIME_CHUNKS:return
            self.channel.play(self.next_sound())
            self.channel.queue(self.next_sound())
            self.primed=True
        elif self.channel.get_queue() is None and len(self.buffer)>=n:
            self.channel.queue(self.next_sound())
        # Bound latency if emulation produces data faster than the device.
        # Drop only whole stereo blocks, preserving channel/sample alignment.
        if len(self.buffer)>n*self.MAX_CHUNKS:
            excess=(len(self.buffer)//n-self.PRIME_CHUNKS)*n
            del self.buffer[:excess]
            self.overruns+=1
    def set_speed(self,speed):
        if self.speed!=speed:self.clear();self.speed=speed
    def set_silent(self,silent):
        if silent and not self.silent:self.clear()
        self.silent=silent
    def set_volume(self,volume):
        self.volume=volume
        if self.enabled:self.channel.set_volume(volume)
    def clear(self):
        self.buffer.clear();self.phase=0.;self.primed=False
        if self.enabled:self.channel.stop()

def window_position():
    # Use the outer window's native coordinates on Windows, rather than
    # confusing client origin with the invisible resize border.
    try:
        if sys.platform=='win32':
            import ctypes as C
            from ctypes import wintypes as W
            hwnd=pg.display.get_wm_info()['window'];rect=W.RECT()
            fn=C.windll.user32.GetWindowRect;fn.argtypes=[W.HWND,C.POINTER(W.RECT)];fn.restype=W.BOOL
            if fn(hwnd,C.byref(rect)) and rect.left>-30000 and rect.top>-30000:return [rect.left,rect.top]
        else:
            from pygame._sdl2.video import Window
            return list(Window.from_display_module().position)
    except Exception:pass
    return None

def restore_window_position(position,align_top=False):
    if not position and not align_top:return
    try:
        if sys.platform=='win32':
            import ctypes as C
            from ctypes import wintypes as W
            user=C.windll.user32;hwnd=pg.display.get_wm_info()['window']
            get=user.GetWindowRect;get.argtypes=[W.HWND,C.POINTER(W.RECT)];get.restype=W.BOOL
            rect=W.RECT()
            if not get(hwnd,C.byref(rect)):return
            monitor=user.MonitorFromRect;monitor.argtypes=[C.POINTER(W.RECT),W.DWORD];monitor.restype=W.HMONITOR
            if position:x,y=position
            else:
                # First migration: align the *visible* top edge with the
                # monitor work area, accounting for DWM's invisible frame.
                class MonitorInfo(C.Structure):
                    _fields_=[('cbSize',W.DWORD),('rcMonitor',W.RECT),('rcWork',W.RECT),('dwFlags',W.DWORD)]
                info=MonitorInfo();info.cbSize=C.sizeof(info)
                query=user.GetMonitorInfoW;query.argtypes=[W.HMONITOR,C.POINTER(MonitorInfo)];query.restype=W.BOOL
                if not query(monitor(C.byref(rect),2),C.byref(info)):return
                visible=W.RECT();offset=0
                try:
                    dwm=C.windll.dwmapi.DwmGetWindowAttribute;dwm.argtypes=[W.HWND,W.DWORD,C.c_void_p,W.DWORD];dwm.restype=C.c_long
                    if dwm(hwnd,9,C.byref(visible),C.sizeof(visible))==0:offset=visible.top-rect.top
                except Exception:pass
                x,y=rect.left,info.rcWork.top-offset
            target=W.RECT(x,y,x+rect.right-rect.left,y+rect.bottom-rect.top)
            if not monitor(C.byref(target),0):return
            move=user.SetWindowPos;move.argtypes=[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT];move.restype=W.BOOL
            move(hwnd,None,x,y,0,0,0x0001|0x0004|0x0010)
        else:
            from pygame._sdl2.video import Window
            if position:Window.from_display_module().position=tuple(position)
    except Exception:pass

def layout_local(dx,dy,angle):
    import math
    a=math.radians(angle);c=math.cos(a);s=math.sin(a)
    return c*dx-s*dy,s*dx+c*dy

def layout_world(x,y,angle):
    return layout_local(x,y,-angle)

def layout_fit(item,area):
    # Positions are fractions of the game area. Dimensions use one common
    # scale, so aspect ratios survive changes in window shape.
    import math
    x,y,w,h,angle=item;unit=max(1,min(area.w,area.h))
    w=max(1,w*unit);h=max(1,h*unit)
    c=abs(math.cos(math.radians(angle)));s=abs(math.sin(math.radians(angle)))
    bw=c*w+s*h;bh=s*w+c*h
    factor=min(1.,area.w/max(1,bw),area.h/max(1,bh))
    w*=factor;h*=factor;bw*=factor;bh*=factor
    cx=max(area.left+bw/2,min(area.right-bw/2,area.left+x*area.w))
    cy=max(area.top+bh/2,min(area.bottom-bh/2,area.top+y*area.h))
    return cx,cy,w,h,angle

def layout_encode(geometry,area):
    cx,cy,w,h,angle=geometry;unit=max(1,min(area.w,area.h))
    return [(cx-area.left)/max(1,area.w),(cy-area.top)/max(1,area.h),w/unit,h/unit,angle%360]

def layout_uv(geometry,pos):
    cx,cy,w,h,a=geometry
    dx,dy=layout_local(pos[0]-cx,pos[1]-cy,a)
    u=dx/max(1,w)+.5;v=dy/max(1,h)+.5
    return (u,v) if 0<=u<=1 and 0<=v<=1 else None

def stylus_velocity(x,y,deadzone):
    import math
    magnitude=math.hypot(x,y)
    if magnitude<=deadzone:return 0.,0.
    # Radial dead zone and nonlinear response: fine aiming near center,
    # full-speed movement at the edge without a diagonal speed boost.
    strength=(min(1.,(magnitude-deadzone)/(1.-deadzone)))**1.7
    return x/magnitude*strength,y/magnitude*strength

def stylus_move(position,velocity,speed,dt,angle=0):
    x,y=layout_local(velocity[0],velocity[1],angle)
    u,v=position
    return max(0.,min(1.,u+x*speed*dt/255)),max(0.,min(1.,v+y*speed*dt/191))

def stylus_touch(position):
    u,v=position
    return int(u*65534-32767),int((.5+v*.5)*65534-32767),True

def stylus_screen_position(geometry,position):
    cx,cy,w,h,a=geometry;u,v=position
    dx,dy=layout_world((u-.5)*max(0,w-1),(v-.5)*max(0,h-1),a)
    return round(cx+dx),round(cy+dy)

class App:
    def __init__(self):
        if sys.platform=='win32':
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('ProjectNDS.Emulator')
            except Exception:pass
        # Settings is a separate Tk window; SDL must still report gamepad input.
        os.environ.setdefault('SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS','1')
        pg.display.init();pg.font.init();self.read_theme()
        # Extended Bluetooth reports can affect other DirectInput apps, so
        # only enable them when explicitly requested in Controls.
        if self.theme.get('pad_bluetooth_touchpad',False):
            os.environ.setdefault('SDL_JOYSTICK_HIDAPI_PS5_RUMBLE','1')
            os.environ.setdefault('SDL_JOYSTICK_HIDAPI_PS4_RUMBLE','1')
            os.environ.setdefault('SDL_JOYSTICK_ENHANCED_REPORTS','1')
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
        self.full=self.theme.get('start_fullscreen',False);self.window_save_due=None
        try:self.screen=pg.display.set_mode((0,0),pg.FULLSCREEN) if self.full else pg.display.set_mode((self.theme['window_width'],self.theme['window_height']),pg.RESIZABLE)
        except pg.error:
            self.full=False;self.theme['start_fullscreen']=False
            self.screen=pg.display.set_mode((min(900,dw),min(800,dh)),pg.RESIZABLE)
        if not self.full:restore_window_position(self.theme.get('window_position'),align_top=True)
        self.remember_window_size(flush=True)
        self.ui_factor=0;self.refresh_ui()
        self.core=None;self.sound=None;self.rom=None;self.paused=False;self.fast=False;self.running=True;self.layout=self.theme['layout'];self.frame=None;self.rects=[];self.touch_rect=None;self.next_frame=0.;self.notice='Open an .nds ROM to begin';self.notice_until=0;self.state_notice='';self.state_notice_until=0.;self.state_notice_font=None;self.game_notice_rect=None;self.last_frame_obj=None;self.last_message_count=0
        self.clock=pg.time.Clock()
        self.tk=tk.Tk();self.tk.withdraw();self.tk.attributes('-topmost',True)
        self.update_busy=False;self.restart_args=None;self.restoring=False;self.speed_popup=False;self.speed_drag=False;self.speed_edit=None;self.speed_mouse_block=False
        self.layout_edit=False;self.layout_draft=None;self.layout_selected=0;self.layout_drag=None;self.layout_mouse_block=False;self.layout_area=None;self.preset_rects={};self.custom_geometry=[];self.layout_done_rect=None;self.layout_reset_rect=None;self.layout_cancel_rect=None
        self.io=ThreadPoolExecutor(max_workers=1,thread_name_prefix='NDS-cloud');self.disk=ThreadPoolExecutor(max_workers=1,thread_name_prefix='NDS-save');self.job=None;self.pending=[];self.ui_cache_key=None;self.text_cache={};self.scaled_cache={}
        self.settings=None;self.joys={};self.pad_info={};self.pad_controllers={};self.pad_contacts=PadContacts();self.stylus_position=(.5,.5);self.stylus_visible=False;self.stylus_down=False;self.stylus_pending=False;self.stylus_device=None;self.stylus_clock=time.monotonic();pg.joystick.init();self.update_title();self.sync_joysticks()
    def px(self,n):return max(1,round(n*self.ui_factor)) if n>0 else round(n*self.ui_factor)
    def refresh_ui(self):
        W,H=self.screen.get_size();mode=self.theme.get('ui_scale','Auto')
        now=time.monotonic();key=(W,H,mode)
        if getattr(self,'ui_cache_key',None)==key and now-getattr(self,'ui_checked',0)<.5:return
        self.ui_cache_key=key;self.ui_checked=now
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
            if hasattr(self,'text_cache'):self.text_cache.clear()
            self.font=pg.font.SysFont('Segoe UI',self.px(17));self.small=pg.font.SysFont('Segoe UI',self.px(14));self.large=pg.font.SysFont('Segoe UI',self.px(26),bold=True)
    def read_theme(self):
        self.theme=read_config(ROOT);self.rebind()
    def rebind(self):
        self.keymap={};self.hotkeys={};self.pad_map={};self.stylus_keys=[]
        for name,pair in self.theme['bindings'].items():
            for binding in pair:
                parts=keyboard_parts(binding)
                if parts:
                    mod,key=parts;code=pg.key.key_code(key)
                    if name in IDS:self.keymap.setdefault((mod,code),set()).add(IDS[name])
                    elif name=='Stylus tap':self.stylus_keys.append((mod,code))
                    else:self.hotkeys.setdefault((mod,code),set()).add(name)
                else:
                    value=controller_value(binding)
                    if value is not None:self.pad_map.setdefault(name,set()).add(value)
        self.hotkey_down=None
    def apply_binding(self,group,name,value):
        if group!='bindings' or name not in self.theme['bindings']:raise ValueError('Unknown binding.')
        index,binding=value
        if index not in (0,1) or not valid_binding(binding):raise ValueError('Invalid input.')
        self.theme['bindings'][name][index]=binding
        self.rebind();save_config(ROOT,self.theme)
    def current_modifier(self,mod):
        return '+'.join(name for name,mask in (('Shift',pg.KMOD_SHIFT),('Ctrl',pg.KMOD_CTRL),('Alt',pg.KMOD_ALT)) if mod&mask)
    def run_bound_actions(self,actions):
        # Deterministic save-before-load ordering for intentionally shared keys.
        for name in sorted(actions,key=lambda n:(0 if n.startswith('Save') else 2 if n.startswith('Load') else 1,n)):
            if name in SLOT_ACTIONS:
                if self.core and self.job is None:
                    try:
                        self.apply_setting('state_slot',int(name.rsplit(' ',1)[1]))
                        self.action('Save state' if name.startswith('Save') else 'Load state')
                    except Exception as e:self.msg(e)
            else:self.action(name)
    def poll_bound_hotkeys(self,event_actions=()):
        # Edge detection runs even when paused. Seed held inputs after rebinding
        # or focus changes, so closing Settings cannot fire a captured shortcut.
        if not pg.key.get_focused() or self.settings or self.layout_edit or self.speed_popup:
            self.hotkey_down=None;return
        keys=pg.key.get_pressed();mod=self.current_modifier(pg.key.get_mods())
        active=set()
        for (modifier,key),actions in self.hotkeys.items():
            if modifier==mod and keys[key]:active.update(actions)
        if self.theme['gamepad']:
            for name in HOTKEY_ACTIONS+SLOT_ACTIONS:
                if self.pad_action_pressed(name):active.add(name)
        previous=self.hotkey_down;self.hotkey_down=active
        if previous is not None:self.run_bound_actions((active|set(event_actions))-previous)
    def apply_setting(self,key,value):
        if key=='fast_speed':value=round(max(1.,min(50.,float(value))),1)
        self.theme[key]=value
        if key=='layout':
            if value=='custom' and self.theme.get('custom_layout') is None:
                self.theme['layout']='vertical';self.layout='vertical';self.begin_layout_edit();return
            self.layout=value
        if key in ('window_width','window_height') and not self.full:self.screen=pg.display.set_mode((self.theme['window_width'],self.theme['window_height']),pg.RESIZABLE)
        if key=='volume' and self.sound:self.sound.set_volume(value)
        if key in ('speed','fast_speed'):self.next_frame=time.monotonic()
        if key in ('fast_speed','state_slot') and self.settings:
            for refresh in self.settings.value_refresh.get(key,()):refresh()
        if key=='title':self.update_title()
        if key=='ui_scale':self.refresh_ui()
        if key in ('muted','mute_unfocused','audio_fast'):self.sync_audio()
        save_config(ROOT,self.theme)
    def restore_section(self,section):
        defaults=section_defaults(section)
        # Restore the whole page together so settings are saved once and runtime
        # side effects (especially window resizing) are not repeated per field.
        if section=='Core options':
            if self.job is not None:raise RuntimeError('Wait for the current operation to finish.')
            preserved={}
            if self.core:
                for key,d in self.core.option_defs.items():
                    if core_locked(key,d):
                        if key in self.theme['core_options']:preserved[key]=self.theme['core_options'][key]
                        continue
                    self.core.set_option(key,d['default'])
                    self.core.overrides.pop(key,None)
            self.theme['core_options']=preserved
        else:
            if section=='Display':
                # Match first-run HiDPI defaults instead of shrinking a 4K window.
                desktops=pg.display.get_desktop_sizes()
                dw,dh=desktops[0] if desktops else (1920,1080)
                if dh>=1800:
                    factor=min(2.,dh/1080)
                    defaults['window_width']=min(round(900*factor),dw-100)
                    defaults['window_height']=min(round(800*factor),dh-120)
            self.theme.update(defaults)
            if section=='Controls':self.rebind()
            elif section=='Audio':
                if self.sound:self.sound.set_volume(self.theme['volume'])
                self.sync_audio()
            elif section=='Display':
                self.layout=self.theme['layout']
                if not self.full:self.screen=pg.display.set_mode((self.theme['window_width'],self.theme['window_height']),pg.RESIZABLE)
                self.refresh_ui()
            elif section=='Emulation':
                self.fast=False;self.next_frame=time.monotonic();self.sync_audio()
            elif section=='Appearance':self.update_title()
        save_config(ROOT,self.theme)
    def apply_core_option(self,key,value):
        if self.job is not None:raise RuntimeError('Wait for the current operation to finish.')
        if core_locked(key,self.core.option_defs[key]):raise ValueError('Option controlled by the frontend')
        self.core.set_option(key,value);self.theme['core_options'][key]=value;save_config(ROOT,self.theme)
    def sync_audio(self):
        if self.sound:self.sound.set_speed(self.multiplier());self.sound.set_silent(self.theme['muted'] or ((self.theme['mute_unfocused'] or self.theme['pause_unfocused']) and not pg.key.get_focused()) or (not self.theme['audio_fast'] and self.multiplier()!=1) or self.paused or self.restoring)
    def multiplier(self):return self.theme['fast_speed'] if self.fast else 1.
    def sync_joysticks(self):
        try:
            from pygame._sdl2 import controller
            if not controller.get_init():controller.init()
            controller.set_eventstate(True)
        except Exception:controller=None
        seen=set()
        for i in range(pg.joystick.get_count()):
            try:
                j=pg.joystick.Joystick(i);j.init();iid=j.get_instance_id();seen.add(iid)
                if iid in self.joys:continue
                self.joys[iid]=j;mapping={};name=j.get_name()
                if controller is not None:
                    try:
                        if controller.is_controller(i):
                            c=controller.Controller(i)
                            self.pad_controllers[iid]=c
                            mapping=c.get_mapping()
                    except Exception:pass
                self.pad_info[iid]={'name':name,'labels':pad_labels(name,mapping,j.get_numbuttons()),'mapping':mapping}
            except pg.error:pass
        for iid in set(self.joys)-seen:self.remove_pad(iid)
        if self.settings:self.settings.refresh_pad_devices()
    def remove_pad(self,device):
        self.pad_contacts.clear(device)
        self.joys.pop(device,None);self.pad_info.pop(device,None)
        controller=self.pad_controllers.pop(device,None)
        if controller is not None:
            try:controller.quit()
            except pg.error:pass
    def touchpad_event(self,event):
        # pygame-ce supplies normalized x plus per-controller/pad/finger IDs.
        kind=next((kind for name,kind in (('CONTROLLERTOUCHPADDOWN','down'),('CONTROLLERTOUCHPADMOTION','motion'),('CONTROLLERTOUCHPADUP','up')) if event.type==getattr(pg,name,-1)),None)
        if kind is None:return False
        device=getattr(event,'instance_id',getattr(event,'which',None))
        if device in self.joys:
            self.pad_contacts.event(device,getattr(event,'touch_id',getattr(event,'touchpad',0)),getattr(event,'finger_id',getattr(event,'finger',0)),getattr(event,'x',-1.),kind,time.monotonic())
        return True
    def pad_binding_pressed(self,device,joy,binding):
        mapping=self.pad_info.get(device,{}).get('mapping',{})
        if isinstance(binding,str):
            if binding in TOUCHPAD_BINDINGS:return binding in self.pad_contacts.active(device,time.monotonic())
            if binding=='auto-r3':return pad_stylus_pressed(joy,mapping,binding)
            if binding.startswith('direction-'):
                direction=binding[10:];ax,ay=pad_stick(joy,mapping,'left')
                hx,hy=joy.get_hat(0) if joy.get_numhats() else (0,0)
                left={'up':ay<-.5 or hy>0,'down':ay>.5 or hy<0,'left':ax<-.5 or hx<0,'right':ax>.5 or hx>0}
                return left.get(direction,False) or pad_pressed(joy,pad_semantic_binding(mapping.get('dp'+direction)))
        return pad_pressed(joy,binding)
    def pad_active(self,device):
        joy=self.joys.get(device)
        if joy is None:return set()
        try:
            labels=self.pad_info[device]['labels']
            values=set(labels)
            # Record actual mapped stick directions and hats, not idle trigger axes.
            mapping=self.pad_info[device].get('mapping',{})
            import re
            for semantic in ('leftx','lefty','rightx','righty'):
                raw=mapping.get(semantic)
                m=re.fullmatch(r'a(\d+)~?',raw) if isinstance(raw,str) else None
                if m:values.update(('a'+m[1]+'+','a'+m[1]+'-'))
            if not mapping and joy.get_numaxes()==4:
                for i in range(4):values.update((f'a{i}+',f'a{i}-'))
            for i in range(joy.get_numhats()):
                values.update(f'h{i}.{bit}' for bit in (1,2,4,8))
            return {value for value in values if pad_pressed(joy,value)}|self.pad_contacts.active(device,time.monotonic())
        except (pg.error,KeyError):return set()
    def pad_action_pressed(self,name,device=None):
        if not self.theme['gamepad']:return False
        bindings=self.pad_map.get(name,())
        if not bindings:return False
        for i,j in self.joys.items():
            if device is not None and device!=i:continue
            try:
                if any(self.pad_binding_pressed(i,j,b) for b in bindings):return True
            except pg.error:pass
        return False
    def controller_input(self):
        if not self.theme['gamepad'] or self.settings and self.settings.pad_capture is not None:return set()
        return {IDS[name] for name in DS_ACTIONS if name in IDS and self.pad_action_pressed(name)}
    def stylus_geometry(self):
        if self.layout_edit:return None
        if self.layout=='custom' and len(self.custom_geometry)==2:return self.custom_geometry[1]
        r=self.touch_rect
        return (r.x+r.w/2,r.y+r.h/2,r.w,r.h,0) if r is not None and r.w>1 and r.h>1 else None
    def update_stylus(self):
        now=time.monotonic();dt=max(0.,min(.05,now-self.stylus_clock));self.stylus_clock=now
        geometry=self.stylus_geometry()
        active=(self.core is not None and self.frame is not None and self.theme['gamepad'] and self.theme.get('pad_stylus',True)
                and pg.key.get_focused() and not self.layout_edit and not self.speed_popup and not self.restoring
                and not (self.settings and self.settings.pad_capture is not None) and geometry is not None)
        if not active:
            self.stylus_down=False;self.stylus_pending=False
            return
        # Pick one physical controller; a second pad cannot accidentally tap
        # the cursor while the first pad is moving it.
        selected=None
        for device in sorted(self.joys,key=lambda i:i!=self.stylus_device):
            joy=self.joys[device];mapping=self.pad_info.get(device,{}).get('mapping',{})
            try:
                x,y=pad_stick(joy,mapping,'right')
                velocity=stylus_velocity(x,y,self.theme['stylus_deadzone'])
                pressed=self.pad_action_pressed('Stylus tap',device)
            except pg.error:continue
            if pressed or velocity!=(0.,0.):
                selected=(device,velocity,pressed);break
        keys=pg.key.get_pressed();mod=self.current_modifier(pg.key.get_mods())
        key_pressed=any(m==mod and keys[k] for m,k in self.stylus_keys)
        if selected is None and key_pressed and self.joys:
            device=self.stylus_device if self.stylus_device in self.joys else next(iter(self.joys));selected=(device,(0.,0.),True)
        if selected is None:
            self.stylus_down=False
            if self.paused:self.stylus_pending=False
            return
        device,velocity,pressed=selected;pressed=pressed or key_pressed
        if device!=self.stylus_device:self.stylus_down=False;self.stylus_pending=False
        self.stylus_device=device;self.stylus_visible=True
        self.stylus_position=stylus_move(self.stylus_position,velocity,self.theme['stylus_speed'],dt,geometry[4])
        if pressed and not self.stylus_down and not self.paused:self.stylus_pending=True
        self.stylus_down=pressed and not self.paused
        if self.paused:self.stylus_pending=False
    def draw_stylus(self):
        if not (self.stylus_visible and self.core and self.frame and self.theme['gamepad'] and self.theme.get('pad_stylus',True)
                and self.stylus_device in self.joys and pg.key.get_focused() and not self.layout_edit and not self.speed_popup and not self.restoring):return
        geometry=self.stylus_geometry()
        if geometry is None:return
        x,y=stylus_screen_position(geometry,self.stylus_position)
        radius=max(4,min(self.px(11),round(min(geometry[2],geometry[3])*.035)))
        color='#8AB4F8' if self.stylus_down else '#FFFFFF'
        pg.draw.circle(self.screen,'#101010',(x,y),radius+1,max(2,self.px(2)))
        pg.draw.circle(self.screen,color,(x,y),radius,max(1,self.px(1)))
        pg.draw.circle(self.screen,color,(x,y),max(1,radius//4))
    def update_title(self):
        try:version=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
        except OSError:version=''
        pg.display.set_caption(self.theme['title']+(' — v'+display_version(version) if version else ''))
    def msg(self,s):
        message=str(s);print(message,flush=True)
        # Only confirmed state operations get the in-game toast. Progress,
        # errors and cloud status continue to use the normal status line.
        if message.startswith(('State saved: slot ','State loaded: slot ')):
            self.state_notice=message.split(' | ',1)[0]
            self.state_notice_until=time.monotonic()+2.
            self.notice_until=0.
            return
        self.notice=message;self.notice_until=time.monotonic()+7.
    def draw_state_notice(self,rect):
        if not self.state_notice or time.monotonic()>=self.state_notice_until or rect is None or rect.w<20 or rect.h<15:return
        # Size relative to the actual displayed game screen, not the desktop.
        size=max(9,round(min(rect.w,rect.h*4/3)*.026))
        if self.state_notice_font is None or self.state_notice_font[0]!=size:
            self.state_notice_font=(size,pg.font.SysFont('Segoe UI',size))
        font=self.state_notice_font[1];margin=max(2,round(size*.55))
        text=font.render(self.state_notice,True,'#FFFFFF')
        shadow=font.render(self.state_notice,True,'#151515')
        # Keep small screens readable without overflowing their edges.
        available=max(1,rect.w-2*margin)
        if text.get_width()>available:
            h=max(1,round(text.get_height()*available/text.get_width()))
            text=pg.transform.smoothscale(text,(available,h));shadow=pg.transform.smoothscale(shadow,(available,h))
        previous=self.screen.get_clip();self.screen.set_clip(previous.clip(rect))
        try:
            x,y=rect.left+margin,rect.top+margin
            self.screen.blit(shadow,(x+1,y+1));self.screen.blit(text,(x,y))
        finally:self.screen.set_clip(previous)
    def pick(self):
        if self.job is not None:self.msg('Please let the current operation finish.');return
        was_paused=self.paused;was_full=self.full;self.paused=True
        if self.sound:self.sound.clear()
        if was_full:self.set_fullscreen(False,persist=False)
        try:p=filedialog.askopenfilename(parent=self.tk,title='Open Nintendo DS ROM',filetypes=[('Nintendo DS ROM','*.nds'),('All files','*.*')])
        finally:
            self.paused=was_paused
            if was_full:self.set_fullscreen(True,persist=False)
        if p:self.load(p)
    def submit_job(self,work,done,label,executor=None):
        if self.job is not None:return False
        self.job=((executor or self.io).submit(work),done)
        self.msg(label);return True
    def poll_jobs(self):
        if self.job is not None and self.job[0].done():
            future,done=self.job;self.job=None
            try:done(future.result())
            except Exception as e:self.msg(str(e));traceback.print_exc()
        remaining=[]
        for future,label in self.pending:
            if not future.done():remaining.append((future,label));continue
            try:
                value=future.result()
                if value:self.msg(value)
            except Exception as e:self.msg(label+': '+str(e))
        self.pending=remaining
    @staticmethod
    def cloud_work(core,enabled,import_remote=True,export_existing=True):
        if not enabled:return ''
        try:
            drive=GoogleDrive()
            if not drive.connected():raise RuntimeError('Sign in to Google in Settings → Emulation')
            copied,imported=drive.sync(core,import_remote=import_remote,export_existing=export_existing)
            return f'Google Drive: {copied} uploaded, {imported} restored'
        except Exception as e:return 'Cloud sync pending: '+str(e)+' (local saves safe)'
    def load(self,path,after=None):
        if self.job is not None:self.msg('Another operation is in progress.');return False
        try:
            path=Path(path).expanduser().resolve(strict=True)
            if not path.is_file():raise ValueError('ROM file not found')
            if self.core:self.core.close();self.core=None
            if self.sound:self.sound.clear();self.sound=None
            self.frame=None;self.last_frame_obj=None;self.last_message_count=0;self.state_notice='';self.state_notice_until=0.
            self.stylus_position=(.5,.5);self.stylus_visible=False;self.stylus_down=False;self.stylus_pending=False
            self.scaled_cache.clear();self.rom=None;self.paused=True
            if self.settings:self.settings.core_tab();self.settings.cheat_tab()
            ext='.dll' if sys.platform=='win32' else '.so'
            overrides=dict(self.theme.get('core_options',{}));enabled=self.theme.get('cloud_enabled',False)
            # Finish local save writes before the new ROM's cloud import.
            barrier=self.disk.submit(lambda:None)
            def work():
                barrier.result()
                c=Core(ROOT/'cores'/('melondsds_libretro'+ext),ROOT,overrides)
                try:
                    c.load(path)
                    return c,self.cloud_work(c,enabled)
                except Exception:c.close();raise
            def done(result):
                c,cloud=result
                self.core=c;self.rom=path;self.sound=Audio(c.av.timing.sample_rate or 32768,self.theme.get('volume',.7))
                self.paused=False;self.fast=False;self.next_frame=time.monotonic()
                try:
                    (ROOT/'core_options_available.json').write_text(json.dumps(c.option_defs,indent=2),encoding='utf-8')
                    self.theme['last_rom']=str(path);save_config(ROOT,self.theme)
                except OSError as e:self.msg(str(e))
                if self.settings:self.settings.core_tab();self.settings.cheat_tab()
                self.sync_audio()
                self.msg('Loaded '+path.name+(' | '+cloud if cloud else ''))
                if after:after()
            return self.submit_job(work,done,'Loading '+path.name+'…')
        except Exception as e:self.msg('Load failed: '+str(e));return False
    def sync_cloud_states(self,quiet=False,import_remote=True,slot=None):
        if not self.theme.get('cloud_enabled',False) or not self.core:return ''
        if self.job is not None:return 'Another operation is in progress.'
        core=self.core;barrier=self.disk.submit(lambda:None)
        def work():
            barrier.result();return self.cloud_work(core,True,import_remote)
        self.submit_job(work,lambda value:self.msg(value),'Synchronizing Google Drive…')
        return 'Cloud sync started.'
    def save_state_async(self):
        if self.job is not None:return
        core=self.core;slot=int(self.theme['state_slot']);path=core.state_file(slot)
        data=core.capture_state();enabled=self.theme.get('cloud_enabled',False)
        # Capture the exact frame on the emulation thread; write on a separate
        # serial queue so disk writes and uploads cannot block the UI.
        def write():
            atomic(path,data)
            stamp=path.stat().st_mtime_ns
            if enabled:core.queue_cloud_state(slot,data,stamp)
            return 'State saved: slot '+str(slot)
        future=self.disk.submit(write);self.pending.append((future,'Save failed'))
        if enabled:
            def upload():
                future.result()
                return self.cloud_work(core,True,False,False)
            self.pending.append((self.io.submit(upload),'Cloud sync pending'))
        self.msg('Saving state: slot '+str(slot)+'…')
    def begin_state_restore(self,work,done,label,executor=None):
        # The core is exclusively owned by the restore worker while paused.
        # SDL/Tk remain on the UI thread, and no retro_run can overlap a restore.
        if self.job is not None:return False
        self.restoring=True
        if self.sound:self.sound.clear()
        def guarded():
            try:return True,work()
            except Exception as e:return False,str(e)
        def finish(result):
            self.restoring=False;self.next_frame=time.monotonic()
            ok,value=result
            if ok:
                self.frame=None;self.last_frame_obj=None;self.scaled_cache.clear()
                if self.sound:self.sound.clear()
            done(ok,value)
        return self.submit_job(guarded,finish,label,executor)
    def load_state_async(self):
        if self.job is not None:return
        core=self.core;slot=int(self.theme['state_slot'])
        enabled=self.theme.get('cloud_enabled',False)
        # A local state takes priority. Do not wait behind Drive uploads just
        # to load a file already on disk. The disk queue also preserves F5/F8
        # ordering when Save and Load are bound to the same physical key.
        def local():
            if not core.state_file(slot).is_file():return 'missing'
            core.resume_state(slot=slot);return 'loaded'
        def finish(ok,value):
            if not ok:self.msg('Load state failed: '+value);return
            if value=='loaded':self.msg('State loaded: slot '+str(slot));return
            if not enabled:self.msg('No save state in slot '+str(slot));return
            def remote():
                cloud=self.cloud_work(core,True)
                if not core.state_file(slot).is_file():raise RuntimeError('No save state in slot '+str(slot)+' | '+cloud)
                core.resume_state(slot=slot);return cloud
            def remote_done(success,result):
                self.msg(('State loaded: slot '+str(slot)+' | ' if success else 'Load state failed: ')+result)
            self.begin_state_restore(remote,remote_done,'Retrieving cloud state: slot '+str(slot)+'…',self.io)
        self.begin_state_restore(local,finish,'Loading state: slot '+str(slot)+'…',self.disk)
    def resume_on_startup(self):
        if not self.theme.get('reopen_last_rom',True):return
        previous=self.theme.get('last_rom','')
        if not isinstance(previous,str) or not previous:return
        try:
            path=Path(previous)
            if path.suffix.lower()!='.nds' or not path.is_file():
                self.msg('Last ROM missing. Open a ROM to continue.');return
            def after():
                if not self.theme.get('resume_last_state',True):return
                core=self.core
                def restore():
                    try:return core.resume_latest_state()
                    except Exception:
                        core.reset();core.import_save();core.last_save=time.monotonic();raise
                def finish(ok,slot):
                    if not ok:self.msg('Could not resume save state; started ROM normally: '+slot);return
                    if slot is not None:
                        self.theme['state_slot']=slot
                        try:save_config(ROOT,self.theme)
                        except OSError:pass
                        self.msg('Resumed '+self.rom.name+' | save state slot '+str(slot))
                self.begin_state_restore(restore,finish,'Restoring last save state…',self.disk)
            self.load(path,after=after)
        except Exception as e:self.msg('Startup resume unavailable: '+str(e))
    def update_now(self):
        if self.update_busy or getattr(self,'job',None) is not None:return
        if hasattr(self,'pending') and any(not f.done() for f,_ in self.pending):self.msg('Save or cloud sync is still running. Try Update again shortly.');return
        self.update_busy=True;was_paused=self.paused;self.paused=True
        checkpoint=None;installed=False
        try:
            self.sync_audio()
            if self.sound:self.sound.clear()
            self.msg('Checking for updates…');self.draw();pg.event.pump()
            if not _ensure_update_lock(ROOT):raise RuntimeError('Another emulator instance holds the update lock. Close it first.')
            available=_find_update(ROOT)
            if available is None:
                self.msg('Already up to date ('+display_version((ROOT/'VERSION').read_text().strip())+').');return
            self.msg('Installing v'+display_version(available[0])+'…');self.draw();pg.event.pump()
            self.remember_window_size(flush=True)
            args=['--after-update']
            if self.core and self.rom:
                import uuid
                token=uuid.uuid4().hex
                checkpoint=self.core.update_checkpoint(token)
                # Abort the update if current gameplay cannot be safely captured.
                self.core.state(checkpoint=token)
                args+= [str(self.rom),token,'1' if was_paused else '0','1' if self.fast else '0','1' if self.full else '0']
            if not _apply_available_update(ROOT,available):
                self.msg('Already up to date.');return
            installed=True
            self.restart_args=args
            self.running=False
            self.msg('Updated to v'+display_version(available[0])+'; restarting…');self.draw()
        except Exception as exc:
            self.msg('Update failed: '+str(exc))
        finally:
            self.update_busy=False
            if not installed:
                if checkpoint is not None:
                    try:checkpoint.unlink(missing_ok=True)
                    except OSError:pass
                self.paused=was_paused;self.next_frame=time.monotonic();self.sync_audio()
    def restore_after_update(self,args):
        if not args:return
        if len(args)!=5:
            self.msg('Invalid update session. Open a ROM to continue.');return
        path,token,paused,fast,full=args
        def after():
            core=self.core
            def restore():
                try:
                    core.resume_state(checkpoint=token)
                    try:core.update_checkpoint(token).unlink(missing_ok=True)
                    except OSError:pass
                except Exception:
                    core.reset();core.import_save();core.last_save=time.monotonic();raise
            def finish(ok,result):
                if not ok:self.msg('Update installed; session restore failed. Checkpoint retained: '+result);return
                self.paused=paused=='1';self.fast=fast=='1'
                if (full=='1')!=self.full:self.set_fullscreen(full=='1')
                self.next_frame=time.monotonic();self.sync_audio()
                self.msg('Update complete | resumed '+self.rom.name)
            self.begin_state_restore(restore,finish,'Restoring update session…',self.disk)
        self.load(path,after=after)
    def remember_window_size(self,flush=False):
        # Only windowed sizes are persisted; fullscreen resolution must never
        # replace the dimensions used to return to windowed mode.
        if not self.full:
            pos=window_position()
            if pos is not None and pos!=self.theme.get('window_position'):
                self.theme['window_position']=pos;self.window_save_due=time.monotonic()+.35
            w,h=pg.display.get_window_size()
            if w>1 and h>1 and (w,h)!=(self.theme['window_width'],self.theme['window_height']):
                self.theme['window_width']=w;self.theme['window_height']=h
                self.window_save_due=time.monotonic()+.35
                if getattr(self,'settings',None):
                    for key in ('window_width','window_height'):
                        for refresh in self.settings.value_refresh.get(key,()):refresh()
        if flush or self.window_save_due is not None and time.monotonic()>=self.window_save_due:
            try:save_config(ROOT,self.theme);self.window_save_due=None
            except OSError:self.window_save_due=time.monotonic()+2
    def set_fullscreen(self,enabled,persist=True):
        enabled=bool(enabled)
        if enabled!=self.full:
            if enabled and persist:self.remember_window_size(flush=True)
            size=(0,0) if enabled else (self.theme['window_width'],self.theme['window_height'])
            self.screen=pg.display.set_mode(size,pg.FULLSCREEN if enabled else pg.RESIZABLE)
            self.full=enabled
            if not enabled:restore_window_position(self.theme.get('window_position'))
        if persist:
            self.theme['start_fullscreen']=self.full
            self.remember_window_size(flush=True)
    def toggle_full(self):self.set_fullscreen(not self.full)
    def action(self,name):
        if self.job is not None and name in ('Open','Update','Save state','Load state','Reset','Pause','Speed'):self.msg('Operation in progress…');return
        try:
            if name=='Open':self.pick()
            elif name=='Update':self.update_now()
            elif name=='Pause' and self.core:
                self.paused=not self.paused;self.next_frame=time.monotonic()
                if self.sound:self.sound.clear()
            elif name=='Layout':
                layouts=LAYOUTS if self.theme.get('custom_layout') else LAYOUTS[:-1]
                self.apply_setting('layout',layouts[(layouts.index(self.layout)+1)%len(layouts)])
            elif name=='Settings':
                if self.settings:self.settings.win.lift();self.settings.win.focus_force()
                else:self.settings=Settings(self)
                self.sync_audio()
            elif name=='Fullscreen':self.toggle_full()
            elif name=='Reload UI':self.read_theme();self.layout=self.theme['layout'];self.update_title();self.sync_audio();self.sound.set_volume(self.theme['volume']) if self.sound else None;self.msg('Theme and keyboard mapping reloaded')
            elif name=='Save state' and self.core:self.save_state_async()
            elif name=='Load state' and self.core:self.load_state_async()
            elif name=='Reset' and self.core:self.core.reset();self.msg('Console reset')
            elif name=='Speed' and self.core:
                self.fast=not self.fast;self.sound.clear() if self.sound else None;self.next_frame=time.monotonic()
        except Exception as e:self.msg(e)
    def text(self,text,pos,font=None,color='text'):
        font=font or self.font;key=(font,str(text),self.theme[color]);surface=self.text_cache.get(key)
        if surface is None:
            if len(self.text_cache)>=256:self.text_cache.clear()
            surface=font.render(str(text),True,self.theme[color]);self.text_cache[key]=surface
        self.screen.blit(surface,pos)
    def button_label(self,name):
        return {'Pause':'Resume' if self.paused else 'Pause','Speed':'Fast forward','Update':'Updating…' if self.update_busy else 'Update'}.get(name,name)
    def button_width(self,name):
        return self.small.size(self.button_label(name))[0]+self.px(22)
    def toolbar_rows(self,width):
        # Measure before drawing so every wrapped row is centered independently.
        names=('Open','Pause','Reset','Layout','Fullscreen','Speed','Save state','Load state','Settings','Update')
        gap=self.px(6);available=max(1,width-self.px(36))
        rows=[];row=[];total=0
        for name in names:
            w=self.button_width(name)
            if row and total+gap+w>available:
                rows.append((row,total));row=[];total=0
            total+=w+(gap if row else 0);row.append((name,w))
        if row:rows.append((row,total))
        return rows
    def button(self,name,x,y):
        label=self.button_label(name)
        p=self.px;w=self.button_width(name);r=pg.Rect(x,y,w,p(31));pg.draw.rect(self.screen,self.theme['panel'],r,border_radius=p(6))
        if name=='Speed':
            if self.fast:pg.draw.rect(self.screen,'#2785DE',r,p(2),border_radius=p(6))
        elif name=='Layout' and self.layout_edit:pg.draw.rect(self.screen,'#2785DE',r,p(2),border_radius=p(6))
        elif r.collidepoint(pg.mouse.get_pos()):pg.draw.rect(self.screen,self.theme['accent'],r,p(1),border_radius=p(6))
        self.text(label,(x+p(11),y+(r.h-self.small.get_height())//2),self.small);self.rects.append((r,name));return w
    def draw(self):
        self.refresh_ui();p=self.px
        W,H=self.screen.get_size();self.screen.fill(self.theme['background']);self.rects=[];self.touch_rect=None;self.preset_rects={};self.custom_geometry=[];self.game_notice_rect=None
        self.text(self.theme['title'],(p(18),p(12)),self.large);self.text(self.theme['subtitle'],(p(18),p(44)),self.small,'muted_color')
        y=p(70)
        for index,(row,total) in enumerate(self.toolbar_rows(W)):
            y=p(70)+index*p(36);x=(W-total)//2
            for name,w in row:
                self.button(name,x,y);x+=w+p(6)
        area=pg.Rect(p(18),y+p(45),max(1,W-p(36)),max(1,H-y-p(100 if self.theme['show_status'] else 55)));gap=min(max(0,p(int(self.theme['screen_gap']))),max(0,min(area.w,area.h)-2))
        self.layout_area=area.copy()
        if (self.layout_edit or self.layout=='custom') and (self.frame is None or abs(self.frame.get_width()/self.frame.get_height()-2/3)<.04 and self.frame.get_height()%2==0):
            self.draw_custom_layout(area)
        elif self.frame:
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
                    ww,hh=fitted(area.w,area.h);r=pg.Rect(0,0,ww,hh);r.center=area.center;idx=int(layout=='bottom-only')^int(swap);self.blit_scaled((a,b)[idx],r);self.preset_rects[idx]=r.copy();self.touch_rect=r if idx==1 else None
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
                    self.touch_rect=rects[1];self.preset_rects={i:r.copy() for i,r in enumerate(rects)}
            else:
                scale=min(area.w/sw,area.h/sh)
                if self.theme['integer_scale'] and scale>=1:scale=int(scale)
                r=pg.Rect(0,0,max(1,int(sw*scale)),max(1,int(sh*scale)));r.center=area.center;self.blit_scaled(src,r);self.touch_rect=None;self.game_notice_rect=r.copy()
        else:
            ww=max(1,min(area.w,int(area.h*.65)));hh=max(1,min(int(ww*.75),(area.h-gap)//2));ww=max(1,int(hh*4/3))
            for i,label in enumerate(('TOP DISPLAY','TOUCH DISPLAY')):
                r=pg.Rect(area.centerx-ww//2,area.centery-hh-gap//2+i*(hh+gap),ww,hh);self.preset_rects[i]=r.copy();pg.draw.rect(self.screen,self.theme['panel'],r,border_radius=p(5));t=self.font.render(label,True,self.theme['muted_color']);self.screen.blit(t,t.get_rect(center=r.center))
        if self.theme['show_status']:
            pg.draw.line(self.screen,self.theme['panel'],(p(18),H-p(49)),(W-p(18),H-p(49)),p(1));status=self.notice if time.monotonic()<self.notice_until or not self.core else f'{self.rom.name} | {"Paused" if self.paused else "Running"} | {self.multiplier():g}× | {"Muted" if self.sound and self.sound.silent else "Audio"} | Slot {self.theme["state_slot"]}'
            limit=max(1,W-p(36))
            if self.small.size(status)[0]>limit:
                while status and self.small.size(status+'…')[0]>limit:status=status[:-1]
                status+='…'
            self.text(status,(p(18),H-p(32)),self.small)
        self.draw_stylus()
        if not self.layout_edit:
            rect=self.game_notice_rect if self.game_notice_rect is not None else self.preset_rects.get(0,self.preset_rects.get(1))
            self.draw_state_notice(rect)
        if self.layout_edit:self.draw_layout_editor()
        if self.speed_popup:self.draw_speed_popup()
        pg.display.flip()
    def default_custom_layout(self):
        area=self.layout_area
        if area is None:return [[.5,.25,.5,.375,0],[.5,.75,.5,.375,0]]
        unit=max(1,min(area.w,area.h));w=max(1,min(area.w,area.h*.63));h=w*.75
        defaults=[layout_encode((area.centerx,area.top+area.h*f,w,h,0),area) for f in (.25,.75)]
        for i,r in self.preset_rects.items():
            defaults[i]=layout_encode((r.centerx,r.centery,r.w,r.h,0),area)
        return defaults
    def begin_layout_edit(self):
        if self.layout_edit:return
        if self.frame is not None and (abs(self.frame.get_width()/self.frame.get_height()-2/3)>=.04 or self.frame.get_height()%2):
            self.msg('Custom layout requires the standard stacked DS framebuffer.');return
        self.close_speed_popup()
        saved=self.theme.get('custom_layout') if self.layout=='custom' else None
        self.layout_draft=[list(item) for item in (saved or self.default_custom_layout())]
        self.layout_edit=True;self.layout_selected=0;self.layout_drag=None
        self.msg('Layout editor: drag screens or handles; Enter to save, Escape to cancel.')
        self.draw()
    def finish_layout_edit(self,commit=True):
        if not self.layout_edit:return
        if commit:
            config=validate_custom_layout(self.layout_draft)
            if config is None:self.msg('Invalid custom layout.');return
            self.theme['custom_layout']=config;self.theme['layout']='custom';self.layout='custom'
            try:save_config(ROOT,self.theme)
            except OSError as e:self.msg('Layout save failed: '+str(e))
            else:self.msg('Custom layout saved.')
            if self.settings:
                for refresh in self.settings.value_refresh.get('layout',()):refresh()
        else:self.msg('Layout edit cancelled.')
        self.layout_edit=False;self.layout_draft=None;self.layout_drag=None
        self.draw()
    def draw_custom_layout(self,area):
        config=self.layout_draft if self.layout_edit else self.theme.get('custom_layout')
        if not config:config=self.default_custom_layout()
        self.custom_geometry=[layout_fit(item,area) for item in config]
        sources=None
        if self.frame is not None:
            sw,sh=self.frame.get_size()
            sources=[self.frame.subsurface((0,i*sh//2,sw,sh//2)) for i in range(2)]
        old_clip=self.screen.get_clip();self.screen.set_clip(area)
        try:
            order=[1-self.layout_selected,self.layout_selected] if self.layout_edit else [0,1]
            for i in order:
                cx,cy,w,h,angle=self.custom_geometry[i];size=(max(1,round(w)),max(1,round(h)))
                if sources:
                    source=sources[i];mode=self.theme.get('screen_filter')
                    key=('custom',i,size,round(angle,3),mode)
                    rendered=self.scaled_cache.get(key)
                    if rendered is None:
                        rendered=render_game_surface(source,size,mode,angle)
                        if len(self.scaled_cache)>=8:self.scaled_cache.clear()
                        self.scaled_cache[key]=rendered
                else:
                    rendered=pg.Surface(size);rendered.fill(self.theme['panel'])
                    if angle%360:rendered=render_game_surface(rendered,size,'sharp',angle)
                rect=rendered.get_rect(center=(round(cx),round(cy)))
                self.screen.blit(rendered,rect)
                if i==0:self.game_notice_rect=rect.clip(area)
        finally:self.screen.set_clip(old_clip)
    def layout_handles(self,geometry):
        cx,cy,w,h,a=geometry
        def point(x,y):
            dx,dy=layout_world(x,y,a);return round(cx+dx),round(cy+dy)
        return [point(x*w/2,y*h/2) for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))],point(0,-h/2)
    def draw_layout_editor(self):
        p=self.px;area=self.layout_area
        if area is None or len(self.custom_geometry)!=2:return
        for i,geometry in enumerate(self.custom_geometry):
            corners,rotate=self.layout_handles(geometry);selected=i==self.layout_selected
            color='#2785DE' if selected else '#A4B1C4'
            pg.draw.lines(self.screen,color,True,corners,p(2) if selected else p(1))
            cx,cy,w,h,a=geometry
            tag=self.small.render(('TOP' if i==0 else 'TOUCH')+f'  {a:g}°',True,'#FFFFFF','#1C2430')
            self.screen.blit(tag,tag.get_rect(center=(round(cx),round(cy))))
            if selected:
                for point in corners:
                    r=pg.Rect(0,0,p(10),p(10));r.center=point;pg.draw.rect(self.screen,'#E7EDF7',r,border_radius=p(2));pg.draw.rect(self.screen,color,r,p(1),border_radius=p(2))
                pg.draw.circle(self.screen,'#E7EDF7',rotate,p(8));pg.draw.circle(self.screen,color,rotate,p(8),p(2))
        W,H=self.screen.get_size();bar=pg.Rect(p(12),max(0,H-p(48)),max(1,W-p(24)),p(39))
        pg.draw.rect(self.screen,'#1C2430',bar,border_radius=p(7))
        x=bar.right-p(7)
        for name,attr in (('Done','layout_done_rect'),('Cancel','layout_cancel_rect'),('Reset','layout_reset_rect')):
            text=self.small.render(name,True,'#E7EDF7');w=text.get_width()+p(18);r=pg.Rect(x-w,bar.y+p(5),w,bar.h-p(10));x=r.left-p(5)
            pg.draw.rect(self.screen,'#2785DE' if name=='Done' else '#293342',r,border_radius=p(4))
            self.screen.blit(text,text.get_rect(center=r.center));setattr(self,attr,r)
        hint='Drag: move · corners: resize · round handle: rotate · Shift: stretch'
        text=self.small.render(hint,True,'#A4B1C4')
        if text.get_width()>x-bar.x-p(12):text=self.small.render('Drag / resize / rotate',True,'#A4B1C4')
        if text.get_width()<x-bar.x:self.screen.blit(text,(bar.x+p(8),bar.centery-text.get_height()//2))
    def update_layout_drag(self,pos,stretch=False):
        import math
        if self.layout_drag is None or self.layout_area is None:return
        kind,i,start,original=self.layout_drag;cx,cy,w,h,a=original
        dx,dy=pos[0]-start[0],pos[1]-start[1]
        if kind=='move':geometry=(cx+dx,cy+dy,w,h,a)
        elif kind=='rotate':
            before=math.atan2(start[1]-cy,start[0]-cx);after=math.atan2(pos[1]-cy,pos[0]-cx)
            angle=(a-math.degrees(after-before))%360
            if stretch:angle=round(angle/15)*15%360
            geometry=(cx,cy,w,h,round(angle,1))
        else:
            ox,oy=layout_local(start[0]-cx,start[1]-cy,a)
            nx,ny=layout_local(pos[0]-cx,pos[1]-cy,a)
            if stretch:
                nw=max(self.px(28),2*abs(nx));nh=max(self.px(21),2*abs(ny))
            else:
                scale=max(.05,(nx*ox+ny*oy)/max(1,ox*ox+oy*oy))
                scale=max(scale,self.px(28)/max(1,w),self.px(21)/max(1,h));nw=w*scale;nh=h*scale
            geometry=(cx,cy,nw,nh,a)
        area=self.layout_area
        item=layout_encode(geometry,area)
        self.layout_draft[i]=layout_encode(layout_fit(item,area),area)
    def layout_event(self,e):
        if e.type==pg.MOUSEBUTTONUP and e.button==1 and self.layout_mouse_block:
            if self.layout_edit and self.layout_drag:self.update_layout_drag(e.pos,bool(pg.key.get_mods()&pg.KMOD_SHIFT))
            self.layout_drag=None;self.layout_mouse_block=False;return True
        if not self.layout_edit:return False
        if e.type==pg.WINDOWFOCUSLOST:self.layout_drag=None;self.layout_mouse_block=False;return False
        if e.type==pg.KEYDOWN:
            if e.key==pg.K_ESCAPE:self.finish_layout_edit(False)
            elif e.key in (pg.K_RETURN,pg.K_KP_ENTER):self.finish_layout_edit()
            elif e.key==pg.K_TAB:self.layout_selected=1-self.layout_selected
            elif e.key in (pg.K_LEFT,pg.K_RIGHT,pg.K_UP,pg.K_DOWN) and len(self.custom_geometry)==2:
                i=self.layout_selected;cx,cy,w,h,a=self.custom_geometry[i]
                dx=(int(e.key==pg.K_RIGHT)-int(e.key==pg.K_LEFT))*self.px(1)
                dy=(int(e.key==pg.K_DOWN)-int(e.key==pg.K_UP))*self.px(1)
                area=self.layout_area;self.layout_draft[i]=layout_encode(layout_fit(layout_encode((cx+dx,cy+dy,w,h,a),area),area),area)
            return True
        if e.type==pg.MOUSEBUTTONDOWN and e.button in (1,3):
            if e.button==1:self.layout_mouse_block=True
            if any(name=='Layout' and r.collidepoint(e.pos) for r,name in self.rects) or self.layout_done_rect and self.layout_done_rect.collidepoint(e.pos):self.finish_layout_edit();return True
            if self.layout_cancel_rect and self.layout_cancel_rect.collidepoint(e.pos):self.finish_layout_edit(False);return True
            if self.layout_reset_rect and self.layout_reset_rect.collidepoint(e.pos):
                area=self.layout_area;w=max(1,min(area.w,area.h*.63));h=w*.75
                self.layout_draft=[layout_encode((area.centerx,area.top+area.h*f,w,h,0),area) for f in (.25,.75)];return True
            if len(self.custom_geometry)!=2:return True
            if e.button==3:
                for i in (self.layout_selected,1-self.layout_selected):
                    if layout_uv(self.custom_geometry[i],e.pos) is not None:
                        self.layout_selected=i;g=list(self.custom_geometry[i]);g[4]=(g[4]+90)%360
                        self.layout_draft[i]=layout_encode(layout_fit(layout_encode(g,self.layout_area),self.layout_area),self.layout_area);break
                return True
            i=self.layout_selected;g=self.custom_geometry[i];corners,rotate=self.layout_handles(g)
            def near(point):return (point[0]-e.pos[0])**2+(point[1]-e.pos[1])**2<=self.px(12)**2
            kind='rotate' if near(rotate) else 'resize' if any(near(point) for point in corners) else None
            if kind is None:
                for j in (i,1-i):
                    if layout_uv(self.custom_geometry[j],e.pos) is not None:i=j;g=self.custom_geometry[j];kind='move';break
            if kind:self.layout_selected=i;self.layout_drag=(kind,i,e.pos,g)
            return True
        if e.type==pg.MOUSEMOTION and self.layout_drag:
            self.update_layout_drag(e.pos,bool(pg.key.get_mods()&pg.KMOD_SHIFT));return True
        if e.type==pg.MOUSEWHEEL and len(self.custom_geometry)==2:
            i=self.layout_selected;g=list(self.custom_geometry[i]);g[4]=(g[4]+e.y*5)%360
            self.layout_draft[i]=layout_encode(layout_fit(layout_encode(g,self.layout_area),self.layout_area),self.layout_area);return True
        return False
    def speed_geometry(self):
        p=self.px;W,H=self.screen.get_size()
        anchor=next((r for r,name in self.rects if name=='Speed'),None)
        w=min(p(350),W-p(16));h=p(112)
        x=max(p(8),min(W-w-p(8),(anchor.centerx if anchor else W//2)-w//2))
        y=max(p(8),min(H-h-p(8),anchor.bottom+p(7) if anchor else p(75)))
        box=pg.Rect(x,y,w,h)
        entry=pg.Rect(box.right-p(84),box.top+p(10),p(70),p(28))
        track=pg.Rect(box.left+p(18),box.top+p(62),max(1,box.w-p(36)),p(10))
        return box,entry,track
    def draw_speed_popup(self):
        p=self.px;box,entry,track=self.speed_geometry()
        shadow=box.move(p(3),p(4));pg.draw.rect(self.screen,'#090D14',shadow,border_radius=p(9))
        pg.draw.rect(self.screen,'#1C2430',box,border_radius=p(9))
        pg.draw.rect(self.screen,'#344052',box,p(1),border_radius=p(9))
        def label(value,pos,color='#E7EDF7'):
            self.screen.blit(self.small.render(value,True,color),pos)
        label('Fast-forward speed',(box.left+p(14),box.top+p(16)))
        pg.draw.rect(self.screen,'#293342',entry,border_radius=p(5))
        if self.speed_edit is not None:pg.draw.rect(self.screen,'#2785DE',entry,p(1),border_radius=p(5))
        value=self.theme['fast_speed']
        shown=self.speed_edit+'|' if self.speed_edit is not None else f'{value:.1f}×'
        surface=self.small.render(shown,True,'#E7EDF7');self.screen.blit(surface,surface.get_rect(center=entry.center))
        pg.draw.rect(self.screen,'#344052',track,border_radius=p(5))
        tx=track.left+round(track.w*speed_fraction(value))
        if tx>track.left:pg.draw.rect(self.screen,'#2785DE',(track.left,track.y,tx-track.left,track.h),border_radius=p(5))
        pg.draw.circle(self.screen,'#E7EDF7',(tx,track.centery),p(8));pg.draw.circle(self.screen,'#2785DE',(tx,track.centery),p(8),p(2))
        for v in (1,2,5,10,20,50):
            xx=track.left+round(track.w*speed_fraction(v))
            tick=self.small.render(f'{v}×',True,'#A4B1C4')
            self.screen.blit(tick,(max(box.left+p(4),min(box.right-p(4)-tick.get_width(),xx-tick.get_width()//2)),track.bottom+p(9)))
    def choose_speed(self,value):
        try:
            value=round(max(1.,min(50.,float(value))),1)
            if value!=self.theme['fast_speed']:self.apply_setting('fast_speed',value)
        except (ValueError,TypeError,OSError) as e:self.msg(str(e))
    def finish_speed_edit(self):
        if self.speed_edit is not None:
            text=self.speed_edit;self.speed_edit=None
            if text:self.choose_speed(text)
    def close_speed_popup(self,commit=True):
        if commit:self.finish_speed_edit()
        else:self.speed_edit=None
        self.speed_popup=False;self.speed_drag=False
    def speed_event(self,e):
        # Modal mouse input stays in the SDL surface; it cannot click the DS touchscreen.
        if e.type==pg.MOUSEBUTTONUP and e.button==1 and self.speed_mouse_block:
            self.speed_mouse_block=False
            if self.speed_popup and self.speed_drag:
                _,_,track=self.speed_geometry();self.choose_speed(speed_from_fraction((e.pos[0]-track.left)/track.w))
            self.speed_drag=False;return True
        if not self.speed_popup:return False
        box,entry,track=self.speed_geometry()
        if e.type==pg.KEYDOWN:
            if e.key==pg.K_ESCAPE:self.close_speed_popup(False)
            elif e.key in (pg.K_RETURN,pg.K_KP_ENTER):self.finish_speed_edit()
            elif e.key in (pg.K_LEFT,pg.K_DOWN,pg.K_RIGHT,pg.K_UP):
                self.finish_speed_edit();self.choose_speed(self.theme['fast_speed']+(.1 if e.key in (pg.K_RIGHT,pg.K_UP) else -.1))
            elif e.key==pg.K_BACKSPACE:
                self.speed_edit=(self.speed_edit or '')[:-1]
            elif getattr(e,'unicode','') and e.unicode in '0123456789.':
                self.speed_edit=((self.speed_edit or '')+e.unicode)[:6]
            return True
        if e.type==pg.MOUSEBUTTONDOWN and e.button in (1,3):
            if e.button==1:self.speed_mouse_block=True
            if not box.collidepoint(e.pos):self.close_speed_popup();return True
            if e.button==1:
                if entry.collidepoint(e.pos):self.speed_edit=''
                else:
                    self.finish_speed_edit()
                    if track.inflate(self.px(22),self.px(26)).collidepoint(e.pos):
                        self.speed_drag=True;self.choose_speed(speed_from_fraction((e.pos[0]-track.left)/track.w))
            return True
        if e.type==pg.MOUSEMOTION and self.speed_drag:
            self.choose_speed(speed_from_fraction((e.pos[0]-track.left)/track.w));return True
        if e.type==pg.MOUSEWHEEL:
            self.finish_speed_edit();self.choose_speed(self.theme['fast_speed']+e.y*.1);return True
        if e.type==pg.WINDOWFOCUSLOST:self.close_speed_popup();self.speed_mouse_block=False
        return False
    def blit_scaled(self,s,r):
        if r.w<=0 or r.h<=0:return
        mode=self.theme.get('screen_filter');key=(s.get_abs_offset(),s.get_size(),r.size,mode)
        scaled=self.scaled_cache.get(key)
        if scaled is None:
            if len(self.scaled_cache)>=8:self.scaled_cache.clear()
            scaled=scale_game_surface(s,r.size,mode);self.scaled_cache[key]=scaled
        self.screen.blit(scaled,r)
    def focus_on_launch(self):
        # One activation attempt after both SDL and the hidden Tk root exist.
        # Never keep the game topmost or steal focus again during gameplay.
        if sys.platform!='win32':return
        try:
            import ctypes as C
            from ctypes import wintypes as W
            hwnd=pg.display.get_wm_info().get('window')
            if not hwnd:return
            user=C.windll.user32;kernel=C.windll.kernel32
            signatures={
                'GetForegroundWindow':(W.HWND,[]),
                'IsIconic':(W.BOOL,[W.HWND]),
                'ShowWindow':(W.BOOL,[W.HWND,C.c_int]),
                'SetForegroundWindow':(W.BOOL,[W.HWND]),
                'BringWindowToTop':(W.BOOL,[W.HWND]),
                'GetWindowThreadProcessId':(W.DWORD,[W.HWND,C.POINTER(W.DWORD)]),
                'AttachThreadInput':(W.BOOL,[W.DWORD,W.DWORD,W.BOOL]),
                'SetFocus':(W.HWND,[W.HWND]),
            }
            for name,(rest,args) in signatures.items():
                fn=getattr(user,name);fn.restype=rest;fn.argtypes=args
            kernel.GetCurrentThreadId.restype=W.DWORD;kernel.GetCurrentThreadId.argtypes=[]
            if user.IsIconic(hwnd):user.ShowWindow(hwnd,9)  # SW_RESTORE
            else:user.ShowWindow(hwnd,5)  # SW_SHOW
            if user.GetForegroundWindow()==hwnd:
                user.SetFocus(hwnd);return
            if user.SetForegroundWindow(hwnd):
                user.SetFocus(hwnd);return
            # Windows sometimes gives the launcher's foreground permission to
            # another thread. Temporarily share its input queue if permitted.
            foreground=user.GetForegroundWindow()
            current=kernel.GetCurrentThreadId()
            other=user.GetWindowThreadProcessId(foreground,None) if foreground else 0
            attached=False
            try:
                if other and other!=current:attached=bool(user.AttachThreadInput(current,other,True))
                user.BringWindowToTop(hwnd)
                user.SetForegroundWindow(hwnd)
                if user.GetForegroundWindow()==hwnd:user.SetFocus(hwnd)
            finally:
                if attached:user.AttachThreadInput(current,other,False)
        except Exception:
            # Foreground restrictions or unavailable native APIs must never
            # prevent the emulator from starting.
            pass
    def run(self):
        self.tk.update_idletasks()
        self.draw()
        self.focus_on_launch()
        if not self.full:restore_window_position(self.theme.get('window_position'))
        next_draw=0.
        while self.running:
            self.tk.update();self.poll_jobs()
            events=pg.event.get();pressed_hotkeys=set()
            for e in events:
                if not self.running:break
                if e.type==pg.QUIT:self.running=False
                elif self.touchpad_event(e):continue
                elif self.layout_event(e):continue
                elif self.speed_event(e):continue
                elif e.type in (pg.VIDEORESIZE,pg.WINDOWRESIZED,pg.WINDOWSIZECHANGED,pg.WINDOWMOVED):self.remember_window_size()
                elif e.type==pg.DROPFILE:self.load(e.file)
                elif e.type==pg.KEYDOWN:
                    if not getattr(e,'repeat',False) and pg.key.get_focused() and not self.settings:
                        pressed_hotkeys.update(self.hotkeys.get((self.current_modifier(e.mod),e.key),()))
                elif e.type==pg.WINDOWFOCUSLOST:
                    self.pad_contacts.clear()
                    if self.sound and self.theme['mute_unfocused']:self.sound.set_silent(True)
                    if self.core and self.job is None:self.core.buttons.clear();self.core.touch=(0,0,False)
                elif e.type==pg.JOYDEVICEADDED:self.sync_joysticks()
                elif e.type==pg.JOYDEVICEREMOVED:
                    self.remove_pad(e.instance_id)
                    if self.stylus_device==e.instance_id:self.stylus_device=None;self.stylus_visible=False;self.stylus_down=False;self.stylus_pending=False
                    if self.settings:self.settings.refresh_pad_devices()
                elif e.type==pg.MOUSEBUTTONDOWN and e.button in (1,3):
                    for r,name in self.rects:
                        if r.collidepoint(e.pos):
                            if e.button==1:self.action(name)
                            elif name=='Speed':self.speed_popup=True;self.speed_edit=None;self.speed_drag=False
                            elif name=='Layout':self.begin_layout_edit()
                            break
            if not self.running:break
            if self.window_save_due is not None and time.monotonic()>=self.window_save_due:self.remember_window_size()
            if self.settings:self.settings.poll_pad_record()
            self.poll_bound_hotkeys(pressed_hotkeys)
            if not self.running:break
            self.update_stylus()
            self.sync_audio()
            if self.core and not self.paused and not self.restoring and not (self.theme['pause_unfocused'] and not pg.key.get_focused()):
                now=time.monotonic();rate=(self.core.av.timing.fps or 59.898)*self.multiplier();period=1/rate
                if now-self.next_frame>.15:self.next_frame=now
                steps=0
                while time.monotonic()>=self.next_frame and steps<max(4,int(self.multiplier())+1) and (steps==0 or time.monotonic()-now<.008):
                    keys=pg.key.get_pressed();focused=pg.key.get_focused();mod=self.current_modifier(pg.key.get_mods());self.core.buttons={v for (m,k),values in self.keymap.items() if focused and not self.speed_popup and not self.layout_edit and (not m or m==mod) and keys[k] for v in values}
                    if focused and not self.layout_edit and not self.speed_popup:self.core.buttons.update(self.controller_input())
                    # libretro pointer coordinates span the whole stacked core framebuffer, not just the bottom screen.
                    r=self.touch_rect;mx,my=pg.mouse.get_pos();down=pg.mouse.get_pressed()[0] and focused and not self.speed_popup and not self.speed_mouse_block and not self.layout_edit and not self.layout_mouse_block
                    if down and self.layout=='custom' and len(self.custom_geometry)==2:
                        uv=layout_uv(self.custom_geometry[1],(mx,my))
                        self.core.touch=(int(uv[0]*65534-32767),int((.5+uv[1]*.5)*65534-32767),True) if uv else (0,0,False)
                    elif r and r.w>1 and r.h>1 and r.collidepoint(mx,my) and down:
                        px=(mx-r.x)/(r.w-1);py=(my-r.y)/(r.h-1)
                        if self.frame and abs(self.frame.get_width()/self.frame.get_height()-2/3)<.04:py=.5+py*.5
                        self.core.touch=(int(px*65534-32767),int(py*65534-32767),True)
                    elif focused and not self.layout_edit and not self.speed_popup and not pg.mouse.get_pressed()[0] and (self.stylus_down or self.stylus_pending) and self.stylus_geometry() is not None:
                        self.core.touch=stylus_touch(self.stylus_position)
                    else:self.core.touch=(0,0,False)
                    self.stylus_pending=False
                    self.core.step();steps+=1;self.next_frame+=period
                    if self.sound:self.sound.feed(self.core.audio)
                if self.core.frame is not None and self.core.frame is not self.last_frame_obj:
                    self.frame=pixels(self.core.frame);self.last_frame_obj=self.core.frame;self.scaled_cache.clear()
                if len(self.core.messages)>self.last_message_count:self.msg(self.core.messages[-1]);self.last_message_count=len(self.core.messages)
                if self.core.shutdown:self.paused=True;self.msg('Core requested shutdown')
            else:self.next_frame=time.monotonic()
            if self.sound:self.sound.pump()
            now=time.monotonic()
            if events or now>=next_draw:
                self.draw();next_draw=now+1/120
            # At high requested speeds, don't artificially sleep while the
            # core is behind; keep the per-iteration work budget above.
            self.clock.tick(0 if self.core and not self.paused and not self.restoring and self.multiplier()>4 and time.monotonic()>=self.next_frame else 240)
    def close(self):
        try:
            self.remember_window_size(flush=True)
            self.disk.shutdown(wait=True);self.io.shutdown(wait=True)
            if self.job is not None:
                future,done=self.job;self.job=None
                try:
                    result=future.result()
                    if isinstance(result,tuple) and isinstance(result[0],Core):result[0].close()
                except Exception:pass
            if self.core:self.core.close()
        finally:
            if self.sound:self.sound.clear()
            for device in list(self.joys):self.remove_pad(device)
            self.tk.destroy();pg.quit()
if __name__=='__main__':
    try:_ensure_update_lock(ROOT)
    except OSError:pass
    app=App()
    try:
        if len(sys.argv)>1 and sys.argv[1]=='--after-update':app.restore_after_update(sys.argv[2:])
        elif len(sys.argv)>1:app.load(sys.argv[1])
        else:app.resume_on_startup()
        app.run()
    finally:
        try:app.close()
        finally:_release_update_lock()
    if app.restart_args is not None:
        import subprocess
        env=os.environ.copy();env['PROJECTNDS_STARTUP_CHECKED']='1'
        try:subprocess.Popen([sys.executable,str(ROOT/'app.py'),*app.restart_args],cwd=str(ROOT),env=env)
        except OSError as exc:
            (ROOT/'startup_update.log').write_text('Update installed; automatic restart failed: '+str(exc)+'\n',encoding='utf-8')
            # A private checkpoint is retained if relaunch fails.
            from tkinter import messagebox
            messagebox.showerror('Project NDS','Update installed, but automatic restart failed. Reopen Project NDS.\n'+str(exc))
