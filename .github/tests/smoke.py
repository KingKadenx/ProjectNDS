"""Headless regression tests for settings and the startup installer."""
import copy
import hashlib
import json
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

release=Path(__file__).resolve().parents[2]/'release'
sys.path.insert(0,str(release))
# Settings needs only pygame's key-name lookup for this UI test.
sys.modules['pygame']=SimpleNamespace(key=SimpleNamespace(key_code=lambda k:k.lower()),error=ValueError)
from settings import DEFAULTS, Settings, section_defaults, RoundedSlider, pad_labels, pad_pressed, speed_fraction, speed_from_fraction, display_version, pad_stick, pad_stylus_pressed, pad_semantic_binding, PadContacts, TOUCHPAD_BINDINGS, BIND_ACTIONS, DS_ACTIONS, HOTKEY_ACTIONS, SLOT_ACTIONS, keyboard_binding, keyboard_parts, controller_binding, controller_value, legacy_bindings, valid_binding
from core import Core, normalize_cheat, validate_cheats

root=tk.Tk()
root.withdraw()
theme=copy.deepcopy(DEFAULTS)
class FakeApp:
    tk=root
    ui_factor=1.0
    core=None
    rom=None
    def __init__(self):self.theme=theme;self.settings=None;self.pad_info={};self.active_pad=set()
    def pad_active(self,device):return set(self.active_pad)
    def apply_setting(self,key,value):self.theme[key]=value
    def apply_binding(self,group,name,value):
        index,binding=value;self.theme[group][name][index]=binding
    def restore_section(self,section):self.theme.update(section_defaults(section))
    def toggle_full(self):pass
    def apply_core_option(self,key,value):pass

app=FakeApp()
try:
    for scale in (1.,2.,1.):
        app.ui_factor=scale
        theme['last_settings_page']='Audio'
        win=Settings(app);app.settings=win;root.update()
        assert len(win.pages)==7
        assert win.built_pages=={'Audio'} and not win.binding_widgets
        win.show_page('Controls');root.update()
        assert len(win.binding_widgets)==2*len(BIND_ACTIONS)
        assert win.binding_widgets['A',0][1].cget('text')=='X'
        assert win.binding_widgets['Stylus tap',0][1].cget('text')=='R3 (automatic)'
        assert 'stylus_speed' in win.numeric_editors and 'stylus_deadzone' in win.numeric_editors
        app.pad_info={7:{'name':'DualSense Wireless Controller','labels':pad_labels('DualSense Wireless Controller',{'a':'b1','b':'b2','x':'b0','rightshoulder':'b5','lefttrigger':'a4'},8)}}
        win.refresh_pad_devices()
        assert win.binding_widgets['A',1][1].cget('text')=='Square'
        app.active_pad={1};win.begin_capture('A',1);win.poll_pad_record()
        assert win.pad_capture is not None and theme['bindings']['A'][1]=='pad:0'
        app.active_pad=set();win.poll_pad_record()
        app.active_pad={1};win.poll_pad_record()
        assert win.pad_capture is None and theme['bindings']['A'][1]=='pad:1' and win.binding_widgets['A',1][1].cget('text')=='Cross'
        app.active_pad=set();win.begin_capture('Save state',1);app.active_pad={5};win.poll_pad_record()
        assert theme['bindings']['Save state']==['key:f5','pad:5'] and win.binding_widgets['Save state',1][1].cget('text')=='R1'
        app.active_pad=set();win.begin_capture('Load slot 4',1);app.active_pad={'touchpad-right'};win.poll_pad_record()
        assert theme['bindings']['Load slot 4'][1]=='pad:touchpad-right'
        win.begin_capture('B',1);win.on_key(SimpleNamespace(keysym='q',state=0))
        assert theme['bindings']['B'][1]=='key:q'
        win.set_binding('B',1,None);assert theme['bindings']['B'][1] is None
        win.restore_defaults('Controls');assert theme['bindings']==DEFAULTS['bindings']
        app.active_pad=set();app.pad_info={};win.refresh_pad_devices()
        for page in win.pages:
            win.show_page(page);root.update()
            assert sum(item.selected for item in win.nav.values())==1
            assert win.nav[page].selected
            assert len(win.nav[page].find_withtag('highlight'))==6
            for item in win.nav.values():
                assert item.find_withtag('icon')
                label=item.find_withtag('label')[0]
                assert item.coords(label)==[float(win.px(48)),item.winfo_height()/2]
                assert item.winfo_height()==win.px(44)
        assert win.nav['Cheats'].icon=='shark'
        assert win.nav['Appearance'].icon=='brush'
        assert win.nav['Display'].icon=='monitor'
        theme['bindings']['A'][0]='key:x';theme['bindings']['B'][0]='key:x'
        theme['bindings']['Save state'][1]='pad:5';theme['bindings']['Load state'][1]='pad:5'
        win.refresh_binding_conflicts()
        assert win.conflict_colors['key','', 'x']!=win.conflict_colors['pad:5']
        assert win.binding_widgets['A',0][0].cget('background')==win.binding_widgets['B',0][0].cget('background')
        win.show_page('Appearance');root.update()
        assert len(win.color_swatches)==5
        for key,(canvas,shape) in win.color_swatches.items():assert canvas.itemcget(shape,'fill')==theme[key]
        theme['accent']='#FF258F'
        for refresh in win.value_refresh['accent']:refresh()
        canvas,shape=win.color_swatches['accent'];assert canvas.itemcget(shape,'fill')=='#FF258F'
        win.restore_defaults('Appearance');assert canvas.itemcget(shape,'fill')==DEFAULTS['accent']
        win.show_page('Audio');root.update()
        out,begin,finish,cancel=win.numeric_editors['volume']
        begin();out.delete(0,'end');out.insert(0,'37');finish()
        assert theme['volume']==.37 and out.get()=='37%'
        begin();out.delete(0,'end');out.insert(0,'150');finish()
        assert theme['volume']==.37 and out.get()=='37%'
        begin();out.delete(0,'end');out.insert(0,'12');cancel()
        assert theme['volume']==.37 and out.get()=='37%'
        before=copy.deepcopy(theme)
        win.restore_defaults('Audio')
        assert theme['volume']==DEFAULTS['volume'] and out.get()=='70%'
        slider=next(w for w in out.master.winfo_children() if isinstance(w,RoundedSlider))
        root.update()
        assert slider.find_withtag('thumb')
        coords=slider.coords(slider.find_withtag('thumb')[0])
        assert abs((coords[2]-coords[0])-(coords[3]-coords[1]))<.001
        assert slider.winfo_reqheight()>=win.px(32)
        slider.choose(.25)
        assert theme['volume']==.25 and out.get()=='25%'
        slider.nudge(1)
        assert theme['volume']==.26 and out.get()=='26%'
        slider.choose(1)
        assert theme['volume']==1 and out.get()=='100%'
        win.restore_defaults('Audio')
        assert out.get()=='70%'

        assert all(theme[k]==v for k,v in before.items() if k not in section_defaults('Audio'))
        win.restore_defaults('Controls')
        assert theme['bindings']==DEFAULTS['bindings']
        assert not win.conflict_colors
        win.show_page('Emulation');root.update()
        speed_out,begin_speed,finish_speed,_=win.numeric_editors['fast_speed']
        speed_slider=next(w for w in speed_out.master.winfo_children() if isinstance(w,RoundedSlider))
        assert 'speed' not in win.numeric_editors
        assert speed_slider.hi==50 and speed_slider.log_speed
        assert not slider.log_speed
        assert speed_fraction(10)>.58 and speed_fraction(10)<.60
        assert speed_fraction(2)-speed_fraction(1)>speed_fraction(50)-speed_fraction(49)
        for value in (1,1.1,2.5,10,25.7,50):assert speed_from_fraction(speed_fraction(value))==value
        assert speed_from_fraction(-1)==1 and speed_from_fraction(2)==50
        assert speed_slider.step==.1
        speed_slider.choose(2.34)
        assert theme['fast_speed']==2.3 and speed_out.get()=='2.3×'
        speed_slider.choose(2.36)
        assert theme['fast_speed']==2.4 and speed_out.get()=='2.4×'
        speed_slider.choose(50)
        assert theme['fast_speed']==50 and speed_out.get()=='50×'
        begin_speed();speed_out.delete(0,'end');speed_out.insert(0,'7.5×');finish_speed()
        assert theme['fast_speed']==7.5 and speed_out.get()=='7.5×'
        begin_speed();speed_out.delete(0,'end');speed_out.insert(0,'51');finish_speed()
        assert theme['fast_speed']==7.5
        win.show_page('Display');root.update()
        out,begin,finish,cancel=win.numeric_editors['window_width']
        begin();out.delete(0,'end');out.insert(0,'1537');finish()
        assert theme['window_width']==1537 and out.get()=='1537'
        win.restore_defaults('Display')
        assert theme['window_width']==DEFAULTS['window_width'] and out.get()=='900'
        # A huge core option catalogue must never become one giant native frame.
        defs={f'opt{i:03}':{'label':f'Option {i:03}','values':['a','b'],'default':'a','info':'Long description '*25} for i in range(100)}
        app.core=SimpleNamespace(option_defs=defs,options={k:b'a' for k in defs})
        win.show_page('Core options');win.core_tab();root.update()
        assert len(win.core_vars)==6
        win.core_page=16;win.core_tab();root.update();assert len(win.core_vars)==4
        canvas=win.canvases['Core options'];win.scroll_view(canvas,'scroll',3,'units');win.scroll_view(canvas,'moveto',0)
        assert canvas.bbox('all')[3]<16000
        app.core=None;win.close();root.update()
        assert theme['last_settings_page']=='Core options'
        reopened=Settings(app);app.settings=reopened;root.update()
        assert reopened.active_page=='Core options' and reopened.built_pages=={'Core options'}
        reopened.close();root.update()
finally:
    root.destroy()

# SDL names come from the device mapping rather than assumed raw indices.
assert pad_labels('Xbox Controller',{'a':'b3','rightshoulder':'b1','dpleft':'h0.8'},4)=={0:'Button 0',1:'RB',2:'Button 2',3:'A','h0.8':'D-pad Left'}
assert pad_labels('Unknown controller',{},3)=={0:'Button 0',1:'Button 1',2:'Button 2'}
joy=SimpleNamespace(get_numbuttons=lambda:4,get_button=lambda n:n==3,get_numaxes=lambda:2,get_axis=lambda n:.9,get_numhats=lambda:1,get_hat=lambda n:(-1,1))
assert pad_pressed(joy,3) and not pad_pressed(joy,0) and not pad_pressed(joy,-1)
assert pad_pressed(joy,'a1+') and not pad_pressed(joy,'a1-') and pad_pressed(joy,'h0.8') and pad_pressed(joy,'h0.1')
# Verify formatting, persistence, and actual ABI argument order via a fake core.
code='12345678 90abcdef\nD2000000 00000000'
assert normalize_cheat(code)=='12345678 90ABCDEF\nD2000000 00000000'
assert normalize_cheat('12345678+90abcdef')=='12345678 90ABCDEF'
for bad in ('','12345678','12345678 90ABCDEFG','1234 00000000'):
    try:normalize_cheat(bad)
    except ValueError:pass
    else:raise AssertionError('Invalid code accepted')
with tempfile.TemporaryDirectory() as d:
    calls=[]
    c=Core.__new__(Core)
    c.lib=SimpleNamespace(retro_cheat_reset=lambda:calls.append('reset'),retro_cheat_set=lambda *args:calls.append(args))
    c.loaded=True;c.cheats_supported=True;c.cheatpath=Path(d)/'rom1.json';c.messages=[]
    c.load_cheats()
    c.replace_cheats([{'name':'Test','code':code,'enabled':True},{'name':'Off','code':code,'enabled':False}])
    c.sync_cheats()
    assert calls==['reset',(0,True,b'12345678 90ABCDEF D2000000 00000000')]
    c.load_cheats()
    assert c.cheats[0]['enabled'] and not c.cheats[1]['enabled']
    c.replace_cheats([{**item,'enabled':False} for item in c.cheats]);calls.clear();c.sync_cheats()
    assert calls==['reset']
    c.cheatpath=Path(d)/'rom2.json';c.load_cheats()
    assert c.cheats==[]
# Resume must select the newest state of this ROM, regardless of selected slot.
import os
with tempfile.TemporaryDirectory() as d:
    c=Core.__new__(Core);c.statepath=Path(d)/'game-hash.state'
    assert c.latest_state_slot() is None
    for slot,t in ((1,100),(4,300),(10,200)):
        f=c.state_file(slot);f.write_bytes(b'state');os.utime(f,(t,t))
    other=Path(d)/'another-game.slot2.state';other.write_bytes(b'other')
    c.state_file(2).touch()
    assert c.latest_state_slot()==4
    calls=[]
    c.lib=SimpleNamespace(retro_run=lambda:calls.append('frame'))
    c.cheats_ready=False;c.shutdown=False;c.audio=bytearray();c.frame=None
    c.state=lambda load,slot:calls.append((load,slot))
    assert c.resume_latest_state()==4
    assert calls==['frame',(True,4)]
    assert c.cheats_ready
    c.state_file(4).unlink()
    assert c.latest_state_slot()==10
# Simulated two-PC cloud folder: offline queue, immutable revisions, ROM
# and core isolation, timestamp ordering, checksum rejection and local backups.
import os
from core import CLOUD_NAME
with tempfile.TemporaryDirectory() as d:
    base=Path(d);drive=base/'drive'
    def fake_core(name,rom='a'*64,build='b'*64):
        c=Core.__new__(Core);c.root=base/name;c.root.mkdir()
        c.rom_digest=rom;c.cloud_core_digest=build;c.statepath=c.root/'game.state'
        return c
    a=fake_core('pc1');b=fake_core('pc2')
    def write_state(c,slot,data,stamp):
        f=c.state_file(slot);f.write_bytes(data);os.utime(f,ns=(stamp,stamp))
    write_state(a,1,b'old',1000000000);a.queue_cloud_state(1)
    try:a.sync_cloud(drive)
    except OSError:pass
    else:raise AssertionError('Missing Drive folder was treated as connected')
    drive.mkdir()
    assert a.sync_cloud(drive)==(1,0)
    assert b.sync_cloud(drive)==(0,1)
    assert b.state_file(1).read_bytes()==b'old'
    write_state(b,1,b'new',2000000000);b.queue_cloud_state(1)
    assert b.sync_cloud(drive,import_remote=False)==(1,0)
    assert a.sync_cloud(drive)==(0,1)
    assert a.state_file(1).read_bytes()==b'new'
    assert len(list((drive/a.rom_digest/a.cloud_core_digest).glob('*.state.gz')))==2
    assert any(p.read_bytes()==b'old' for p in (a.root/'cloud_state_backups'/a.rom_digest).glob('*.bak'))
    bad=drive/a.rom_digest/a.cloud_core_digest/('3000000000-slot1-'+'0'*64+'.state.gz')
    bad.write_bytes(b'corrupt')
    assert a.sync_cloud(drive)==(0,0)
    assert a.state_file(1).read_bytes()==b'new'
    assert fake_core('other-rom','c'*64).sync_cloud(drive)==(0,0)
    assert fake_core('other-core',build='d'*64).sync_cloud(drive)==(0,0)
# Mock the Drive API, exercise transfers between two independent local installs.
from core import GoogleDrive,google_client_config
cfg={'installed':{'client_id':'test.apps.googleusercontent.com','client_secret':'test'}}
assert google_client_config(cfg)['client_id']=='test.apps.googleusercontent.com'
# An official release must sign in without a local JSON file; existing
# installs retain their own client identity and associated token.
import core as core_module
with tempfile.TemporaryDirectory() as d:
    drive=GoogleDrive.__new__(GoogleDrive)
    drive.config_path=Path(d)/'desktop-client.json'
    original=core_module.GOOGLE_BUNDLED_CLIENT
    try:
        core_module.GOOGLE_BUNDLED_CLIENT=google_client_config(cfg)
        assert drive.configured() and not drive.config_path.exists()
        assert drive.credentials()==google_client_config(cfg)
        custom={'installed':{'client_id':'custom.apps.googleusercontent.com','client_secret':'custom'}}
        drive.config_path.write_text(json.dumps(custom))
        assert drive.credentials()==google_client_config(custom)
    finally:core_module.GOOGLE_BUNDLED_CLIENT=original

try:google_client_config({'web':cfg['installed']})
except ValueError:pass
else:raise AssertionError('Web credentials accepted')
with tempfile.TemporaryDirectory() as d:
    root=Path(d);remote={}
    drive=GoogleDrive.__new__(GoogleDrive)
    drive.about=lambda:{'permissionId':'test-account'}
    drive.credentials=lambda:google_client_config(cfg)
    drive.folders=lambda:['test-folder']
    drive.files=lambda *a:[{'name':name,'id':name,'size':str(len(data))} for name,data in remote.items()]
    drive.upload=lambda folder,name,data:remote.__setitem__(name,data)
    from urllib.parse import unquote
    drive.api=lambda path,*a,**kw:remote[unquote(path.split('/')[-1])]
    def pc(name):
        c=Core.__new__(Core);c.root=root/name;c.root.mkdir();c.rom_digest='a'*64;c.cloud_core_digest='b'*64;c.statepath=c.root/'game.state';return c
    a=pc('a');b=pc('b')
    a.state_file(1).write_bytes(b'cloud state');os.utime(a.state_file(1),ns=(1000000000,1000000000))
    a.queue_cloud_state(1)
    assert drive.sync(a,False)==(1,0)
    assert drive.sync(b)==(0,1)
    assert b.state_file(1).read_bytes()==b'cloud state'
    assert drive.sync(b)==(0,0)
    b.state_file(1).write_bytes(b'new state');os.utime(b.state_file(1),ns=(2000000000,2000000000))
    b.queue_cloud_state(1)
    assert drive.sync(b,False)==(1,0)
    assert drive.sync(a)==(0,1)
    assert a.state_file(1).read_bytes()==b'new state' and len(remote)==2
source=(release/'app.py').read_text(encoding='utf-8')
# Test startup orchestration without SDL or a real cartridge.
import ast,time
tree=ast.parse(source)
app_class=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
# Audio queue must prime before playback and use whole mixer blocks, even
# when emulated frames supply irregular sample counts.
audio_class=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Audio')
class FakeChannel:
    def __init__(self):self.current=None;self.queued=None
    def get_busy(self):return self.current is not None
    def get_queue(self):return self.queued
    def play(self,sound):self.current=sound;self.queued=None
    def queue(self,sound):self.queued=sound
    def stop(self):self.current=None;self.queued=None
    def set_volume(self,value):self.volume=value
    def finish(self):self.current=self.queued;self.queued=None
channel=FakeChannel();init_args={}
def mixer_init(**kw):init_args.update(kw)
fake_pg=SimpleNamespace(error=RuntimeError,mixer=SimpleNamespace(get_init=lambda:False,init=mixer_init,Channel=lambda i:channel,Sound=lambda buffer:buffer))
ns_audio={'pg':fake_pg}
exec(compile(ast.Module(body=[audio_class],type_ignores=[]),'audio-test','exec'),ns_audio)
audio=ns_audio['Audio'](32768,.7);n=audio.chunk_bytes
assert n==1024*4 and (n//4)%init_args['buffer']==0
audio.feed(b'a'*(n*2));assert not channel.get_busy()
audio.feed(b'b'*n);assert channel.current==b'a'*n and channel.queued==b'a'*n
channel.finish();audio.pump();assert channel.current==b'a'*n and channel.queued==b'b'*n
channel.finish();channel.finish();audio.pump();assert audio.underruns==1 and not audio.primed
audio.feed(b'c'*(n*2));assert not channel.get_busy()
audio.feed(b'd'*n);assert channel.current==b'c'*n and channel.queued==b'c'*n
audio.set_silent(True);assert not channel.get_busy() and not audio.buffer
audio.feed(b'e'*n);assert not audio.buffer
audio.set_silent(False);audio.feed(b'f'*(n*15));assert audio.overruns==1 and len(audio.buffer)<=n*audio.MAX_CHUNKS
audio.set_speed(2);assert not channel.get_busy() and not audio.buffer and not audio.primed

# Fast forward label never changes with speed or toggle state.
label=next(n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name=='button_label')
ns_label={}
exec(compile(ast.Module(body=[label],type_ignores=[]),'toolbar-label-test','exec'),ns_label)
fake=SimpleNamespace(paused=False,fast=False,update_busy=False)
assert ns_label['button_label'](fake,'Speed')=='Fast forward'
fake.fast=True
assert ns_label['button_label'](fake,'Speed')=='Fast forward'
# Window state persists on resize and fullscreen changes, never replacing
# the last windowed dimensions with the desktop's fullscreen resolution.
window_methods=[n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name in ('remember_window_size','set_fullscreen','toggle_full')]
from settings import read_config,save_config
with tempfile.TemporaryDirectory() as d:
    path=Path(d);size=[(1234,876)];position=[[-7,0]];moves=[];writes=[]
    def set_mode(request,flags):
        size[0]=(3840,2160) if flags==2 else request
        return object()
    ns_window={'pg':SimpleNamespace(RESIZABLE=1,FULLSCREEN=2,display=SimpleNamespace(get_window_size=lambda:size[0],set_mode=set_mode)),
        'time':time,'ROOT':path,'save_config':lambda root,cfg:(writes.append(dict(cfg)),save_config(root,cfg)),
        'window_position':lambda:list(position[0]),'restore_window_position':lambda p:moves.append(p)}
    exec(compile(ast.Module(body=window_methods,type_ignores=[]),'window-test','exec'),ns_window)
    app=SimpleNamespace(theme=copy.deepcopy(DEFAULTS),full=False,window_save_due=None,settings=None)
    for method in window_methods:setattr(app,method.name,ns_window[method.name].__get__(app))
    app.remember_window_size()
    assert app.window_save_due is not None and not writes
    app.remember_window_size(flush=True)
    assert read_config(path)['window_width']==1234 and read_config(path)['window_position']==[-7,0] and read_config(path)['window_height']==876
    assert read_config(path)['window_position']==[-7,0]
    app.toggle_full()
    assert app.full and size[0]==(3840,2160) and read_config(path)['start_fullscreen']
    position[0]=[0,0];app.remember_window_size(flush=True)
    assert read_config(path)['window_width']==1234 and read_config(path)['window_position']==[-7,0]
    app.set_fullscreen(False,persist=False)
    assert size[0]==(1234,876) and read_config(path)['start_fullscreen'] and moves[-1]==[-7,0]
    position[0]=[-7,0]
    app.set_fullscreen(True,persist=False)
    app.toggle_full()
    assert not app.full and size[0]==(1234,876) and not read_config(path)['start_fullscreen']
    size[0]=(1400,950);app.remember_window_size(flush=True)
    assert read_config(path)['window_height']==950
# Custom layouts persist normalized geometry and reverse the exact rotation
# for touch input, including non-right-angle rotations and resized windows.
from settings import validate_custom_layout
import math
helpers=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('layout_local','layout_world','layout_fit','layout_encode','layout_uv')]
ns_layout={}
exec(compile(ast.Module(body=helpers,type_ignores=[]),'custom-layout-test','exec'),ns_layout)
area=SimpleNamespace(left=10,top=100,right=1010,bottom=800,w=1000,h=700)
fit,encode,uv,world=[ns_layout[n] for n in ('layout_fit','layout_encode','layout_uv','layout_world')]
for angle in (0,30,90,179,270,359):
    item=[.3,.6,.6,.4,angle]
    g=fit(item,area);cx,cy,w,h,a=g
    assert abs(w/h-1.5)<1e-8
    for u,v in ((.1,.1),(.5,.5),(.85,.75)):
        dx,dy=world((u-.5)*w,(v-.5)*h,a)
        actual=uv(g,(cx+dx,cy+dy))
        assert abs(actual[0]-u)<1e-8 and abs(actual[1]-v)<1e-8
    assert uv(g,(cx+area.w*2,cy)) is None
    assert validate_custom_layout([encode(g,area),item]) is not None
    for x,y in ((-.5,-.5),(.5,-.5),(.5,.5),(-.5,.5)):
        dx,dy=world(x*w,y*h,a)
        assert area.left-1e-7<=cx+dx<=area.right+1e-7 and area.top-1e-7<=cy+dy<=area.bottom+1e-7
assert validate_custom_layout([[.5,.5,.3,.3,0],[.5,.5,float('nan'),.3,0]]) is None
with tempfile.TemporaryDirectory() as d:
    path=Path(d);cfg=copy.deepcopy(DEFAULTS);cfg['layout']='custom';cfg['custom_layout']=[[.25,.5,.5,.375,90],[.75,.5,.4,.3,315]]
    save_config(path,cfg);loaded=read_config(path)
    assert loaded['layout']=='custom' and loaded['custom_layout']==cfg['custom_layout']
# Rendering keeps exact integer multiples pixel-perfect, filters fractional
# dimensions, and uses interpolation only for non-right-angle rotation.
render_helpers=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('scale_game_surface','render_game_surface')]
render_calls=[]
class FakeSurface:
    def __init__(self,size):self.size=size
    def get_size(self):return self.size
    def convert_alpha(self):return self
def resize(kind,source,size):
    render_calls.append((kind,source.get_size(),size));return FakeSurface(size)
def rotate(kind,source,angle,*args):
    render_calls.append((kind,angle));return source
ns_render={'pg':SimpleNamespace(transform=SimpleNamespace(
    scale=lambda s,z:resize('nearest',s,z),smoothscale=lambda s,z:resize('linear',s,z),
    rotate=lambda s,a:rotate('rotate',s,a),rotozoom=lambda s,a,z:rotate('rotozoom',s,a,z)))}
exec(compile(ast.Module(body=render_helpers,type_ignores=[]),'render-test','exec'),ns_render)
render=ns_render['render_game_surface'];test_surface=FakeSurface((256,192))
render(test_surface,(768,576),'sharp')
assert render_calls==[('nearest',(256,192),(768,576))]
render_calls.clear();render(test_surface,(900,675),'sharp')
assert render_calls==[('nearest',(256,192),(768,576)),('linear',(768,576),(900,675))]
render_calls.clear();render(test_surface,(128,96),'sharp')
assert render_calls==[('linear',(256,192),(128,96))]
render_calls.clear();render(test_surface,(900,675),'nearest',90)
assert render_calls==[('nearest',(256,192),(900,675)),('rotate',90)]
render_calls.clear();render(test_surface,(900,675),'linear',27)
assert render_calls==[('linear',(256,192),(900,675)),('rotozoom',27)]
with tempfile.TemporaryDirectory() as d:
    path=Path(d);(path/'theme.json').write_text('{"screen_filter":"nearest"}')
    cfg=read_config(path);assert cfg['screen_filter']=='sharp' and cfg['screen_filter_migrated']
    cfg['screen_filter']='nearest';save_config(path,cfg);assert read_config(path)['screen_filter']=='nearest'
    (path/'theme.json').write_text('{"screen_filter":"linear"}');assert read_config(path)['screen_filter']=='linear'
# Save/load confirmation is independent of footer messages and expires
# after two seconds, even if a cloud sync message arrives in the meantime.
def test_state_notice():
    clock=[100.]
    methods=[n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name in ('msg','draw_state_notice')]
    ns={'time':SimpleNamespace(monotonic=lambda:clock[0])}
    exec(compile(ast.Module(body=methods,type_ignores=[]),'state-notice-test','exec'),ns)
    app=SimpleNamespace(notice='',notice_until=0,state_notice='',state_notice_until=0)
    msg=ns['msg'].__get__(app)
    msg('Saving state: slot 3…')
    assert app.notice_until==107 and not app.state_notice
    msg('State saved: slot 3')
    assert app.state_notice=='State saved: slot 3' and app.state_notice_until==102 and app.notice_until==0
    clock[0]=101.
    msg('Google Drive: 1 uploaded, 0 restored')
    assert app.state_notice_until==102 and app.state_notice=='State saved: slot 3'
    msg('State loaded: slot 4 | downloaded')
    assert app.state_notice=='State loaded: slot 4' and app.state_notice_until==103
    msg('Load state failed: invalid state')
    assert app.state_notice_until==103
    clock[0]=103.
    # Expired notice returns before accessing the renderer or font.
    ns['draw_state_notice'](app,SimpleNamespace(w=500,h=375))
test_state_notice()
# Remember the Settings page across config reloads, and use the installed
# version in the native window title without mutating the in-app title.
def test_settings_page_and_title():
    with tempfile.TemporaryDirectory() as d:
        root_path=Path(d);cfg=copy.deepcopy(DEFAULTS)
        cfg['last_settings_page']='Display';save_config(root_path,cfg)
        assert read_config(root_path)['last_settings_page']=='Display'
        cfg['last_settings_page']='Old page';save_config(root_path,cfg)
        assert read_config(root_path)['last_settings_page']=='Audio'
        captions=[]
        method=next(n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name=='update_title')
        ns={'ROOT':root_path,'pg':SimpleNamespace(display=SimpleNamespace(set_caption=captions.append)),'display_version':display_version}
        exec(compile(ast.Module(body=[method],type_ignores=[]),'window-title-test','exec'),ns)
        app=SimpleNamespace(theme={'title':'Custom NDS'})
        (root_path/'VERSION').write_text('0.2.99\n')
        ns['update_title'](app)
        assert captions[-1]=='Custom NDS — v0.2.99' and app.theme['title']=='Custom NDS'
        (root_path/'VERSION').write_text('1.0.0\n')
        ns['update_title'](app)
        assert captions[-1]=='Custom NDS — v1.0'
        assert display_version('1.1.0')=='1.1' and display_version('1.9.0')=='1.9' and display_version('2.0.0')=='2.0'
        assert display_version('1.1.1')=='1.1.1' and display_version('0.2.29')=='0.2.29'
        (root_path/'VERSION').unlink()
        ns['update_title'](app)
        assert captions[-1]=='Custom NDS'
test_settings_page_and_title()
# Virtual stylus: SDL mapping, stick independence, radial dead zone,
# real-time cursor movement and accurate touch after a rotated layout.
def test_virtual_stylus():
    axes=[.75,-.6,.1,-.2,.9,-.8]
    mapping={'leftx':'a0','lefty':'a1','rightx':'a4','righty':'a5~','rightstick':'b9','dpup':'b10'}
    pressed={9,10}
    joy=SimpleNamespace(get_numaxes=lambda:len(axes),get_axis=lambda i:axes[i],get_numbuttons=lambda:12,get_button=lambda i:i in pressed,get_numhats=lambda:0)
    assert pad_stick(joy,mapping,'left')==(.75,-.6)
    assert pad_stick(joy,mapping,'right')==(.9,.8)
    assert pad_stick(joy,{},'right')==(0.,0.) # unknown six-axis pads: no trigger guessing
    assert pad_stylus_pressed(joy,mapping,'auto-r3')
    assert not pad_stylus_pressed(joy,mapping,-1)
    assert pad_semantic_binding('b10')==10 and pad_semantic_binding('h0.4')=='h0.4'
    assert pad_semantic_binding('-a3~')=='a3+'
    helpers=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('layout_local','layout_world','stylus_velocity','stylus_move','stylus_touch','stylus_screen_position')]
    ns={}
    exec(compile(ast.Module(body=helpers,type_ignores=[]),'virtual-stylus-test','exec'),ns)
    velocity=ns['stylus_velocity'];move=ns['stylus_move'];touch=ns['stylus_touch'];screen_position=ns['stylus_screen_position']
    assert velocity(.1,.1,.18)==(0.,0.)
    assert velocity(1,0,.18)==(1.,0.)
    assert abs(math.hypot(*velocity(1,1,.18))-1)<1e-8
    assert 0<velocity(.4,0,.18)[0]<.4
    position=move((.5,.5),(1.,0.),255,.1)
    assert abs(position[0]-.6)<1e-8 and position[1]==.5
    assert move((.99,.01),(1.,-1.),300,.2)==(1.,0.)
    # Right stick always moves visually right, even when DS screen is rotated.
    geometry=(300,200,256,192,90)
    before=screen_position(geometry,(.5,.5))
    after=screen_position(geometry,move((.5,.5),(1.,0.),200,.1,90))
    assert after[0]>before[0] and after[1]==before[1]
    assert touch((0,0))==(-32767,0,True) and touch((1,1))==(32767,32767,True)
    # Exercise actual app controller polling, independent of mouse and keyboard.
    clock=[10.]
    ids={name:i for i,name in enumerate(('Up','Down','Left','Right','A'))}
    methods=[n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name in ('controller_input','stylus_geometry','update_stylus','pad_binding_pressed','touchpad_event','pad_active','pad_action_pressed','current_modifier')]
    ns.update({'time':SimpleNamespace(monotonic=lambda:clock[0]),'pg':SimpleNamespace(error=RuntimeError,KMOD_SHIFT=1,KMOD_CTRL=2,KMOD_ALT=4,key=SimpleNamespace(get_focused=lambda:True,get_pressed=lambda:{},get_mods=lambda:0)),
        'IDS':ids,'pad_pressed':pad_pressed,'pad_stick':pad_stick,'pad_semantic_binding':pad_semantic_binding,'pad_stylus_pressed':pad_stylus_pressed,'TOUCHPAD_BINDINGS':TOUCHPAD_BINDINGS,'DS_ACTIONS':DS_ACTIONS})
    exec(compile(ast.Module(body=methods,type_ignores=[]),'stylus-poll-test','exec'),ns)
    app=SimpleNamespace(theme=copy.deepcopy(DEFAULTS),settings=None,core=object(),frame=object(),layout='custom',layout_edit=False,
        speed_popup=False,restoring=False,paused=False,custom_geometry=[geometry,geometry],touch_rect=None,joys={1:joy},pad_info={1:{'mapping':mapping,'labels':{}}},pad_contacts=PadContacts(),pad_map={'Up':{'direction-up'},'Down':{'direction-down'},'Left':{'direction-left'},'Right':{'direction-right'},'Stylus tap':{'auto-r3'}},stylus_keys=[],
        stylus_clock=10.,stylus_position=(.5,.5),stylus_visible=False,stylus_down=False,stylus_pending=False,stylus_device=None)
    for method in methods:setattr(app,method.name,ns[method.name].__get__(app))
    buttons=app.controller_input()
    assert ids['Right'] in buttons and ids['Up'] in buttons and ids['Down'] not in buttons
    clock[0]+=.02;app.update_stylus()
    assert app.stylus_visible and app.stylus_down and app.stylus_pending and app.stylus_position!=(.5,.5)
    app.stylus_pending=False;pressed.clear();clock[0]+=.02;app.update_stylus()
    assert not app.stylus_down and not app.stylus_pending
    # pygame-ce's native event attributes are instance_id/touch_id/finger_id.
    ns['pg'].CONTROLLERTOUCHPADDOWN=100;ns['pg'].CONTROLLERTOUCHPADMOTION=101;ns['pg'].CONTROLLERTOUCHPADUP=102
    app.pad_map['A']={'touchpad-left'};app.pad_map['Stylus tap']={'touchpad-right'}
    def contact(event_type,x,finger=0,device=1):
        assert app.touchpad_event(SimpleNamespace(type=event_type,instance_id=device,touch_id=0,finger_id=finger,x=x))
    contact(100,.2);contact(101,.8)
    assert app.pad_active(1)&set(TOUCHPAD_BINDINGS)=={'touchpad-left'} and ids['A'] in app.controller_input()
    contact(100,.8,1);app.update_stylus()
    assert app.stylus_down and app.pad_active(1)&set(TOUCHPAD_BINDINGS)=={'touchpad-left','touchpad-right'}
    contact(102,.8);contact(102,.8,1)
    assert app.pad_active(1)&set(TOUCHPAD_BINDINGS)=={'touchpad-left','touchpad-right'} # very short taps survive polling
    clock[0]+=.11;app.update_stylus()
    assert not (app.pad_active(1)&set(TOUCHPAD_BINDINGS)) and not app.stylus_down
    contact(100,.8,device=2);assert not (app.pad_active(1)&set(TOUCHPAD_BINDINGS))
    contact(100,.1);app.pad_contacts.clear(1);assert not (app.pad_active(1)&set(TOUCHPAD_BINDINGS))
    app.layout_edit=True;pressed.add(9);app.update_stylus()
    assert not app.stylus_down and not app.stylus_pending
test_virtual_stylus()
# Main toolbar is centered row by row and preserves every button when wrapped.
toolbar=next(n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name=='toolbar_rows')
ns_toolbar={}
exec(compile(ast.Module(body=[toolbar],type_ignores=[]),'toolbar-test','exec'),ns_toolbar)
fake_toolbar=SimpleNamespace(px=lambda n:n,button_width=lambda name:len(name)*7+22)
for width in (480,900,1920,3840):
    rows=ns_toolbar['toolbar_rows'](fake_toolbar,width)
    assert [name for row,total in rows for name,w in row]==['Open','Pause','Reset','Layout','Fullscreen','Speed','Save state','Load state','Settings','Update']
    for row,total in rows:
        assert total==sum(w for name,w in row)+6*(len(row)-1)
        assert total<=width-36
        left=(width-total)//2
        assert abs(left-(width-total-left))<=1
assert len(ns_toolbar['toolbar_rows'](fake_toolbar,480))>1
assert len(ns_toolbar['toolbar_rows'](fake_toolbar,3840))==1

resume=next(n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name=='resume_on_startup')
with tempfile.TemporaryDirectory() as d:
    root_path=Path(d);rom=root_path/'game.nds';rom.write_bytes(b'rom')
    calls=[]
    ns_resume={'Path':Path,'time':time,'ROOT':root_path,'save_config':lambda *a:None}
    exec(compile(ast.Module(body=[resume],type_ignores=[]),'resume-test','exec'),ns_resume)
    app=SimpleNamespace(theme={'last_rom':str(rom),'state_slot':1},rom=rom,sound=None,
        load=lambda p,after=None:(calls.append(p),after() if after else None)[0] or True,msg=lambda m:None,
        core=SimpleNamespace(resume_latest_state=lambda:calls.append('state') or 4),disk=None,
        begin_state_restore=lambda work,done,label,executor:done(True,work()))
    ns_resume['resume_on_startup'](app)
    assert calls==[rom,'state'] and app.theme['state_slot']==4
    calls.clear();app.theme['resume_last_state']=False
    ns_resume['resume_on_startup'](app)
    assert calls==[rom]
    calls.clear();app.theme['reopen_last_rom']=False
    ns_resume['resume_on_startup'](app)
    assert calls==[]
    app.theme['reopen_last_rom']=True;rom.unlink()
    ns_resume['resume_on_startup'](app)
    assert calls==[]

# The in-app updater must leave running sessions alone when no update exists,
# and only restart once a verified update and private checkpoint are ready.
update=next(n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name=='update_now')
with tempfile.TemporaryDirectory() as d:
    root_path=Path(d);(root_path/'VERSION').write_text('0.2.11')
    checkpoint=root_path/'private.state'
    available=[None];applied=[];messages=[]
    def apply_update(root,info):
        applied.append(info)
        if info[0]=='fail':raise RuntimeError('download failed')
        return True
    ns_update={'Path':Path,'ROOT':root_path,'time':time,'pg':SimpleNamespace(event=SimpleNamespace(pump=lambda:None)),
        '_ensure_update_lock':lambda r:True,'_find_update':lambda r:available[0],
        '_apply_available_update':apply_update,'display_version':display_version}
    exec(compile(ast.Module(body=[update],type_ignores=[]),'update-test','exec'),ns_update)
    core=SimpleNamespace(update_checkpoint=lambda t:checkpoint,state=lambda **kw:checkpoint.write_bytes(b'checkpoint'))
    app=SimpleNamespace(update_busy=False,paused=False,fast=True,full=True,running=True,restart_args=None,
        core=core,rom=root_path/'game.nds',sound=None,sync_audio=lambda:None,draw=lambda:None,msg=messages.append,remember_window_size=lambda **kw:None)
    ns_update['update_now'](app)
    assert app.running and not app.paused and not checkpoint.exists() and not applied
    available[0]=('fail',{},'')
    ns_update['update_now'](app)
    assert app.running and not app.paused and not checkpoint.exists() and app.restart_args is None
    available[0]=('1.0.0',{},'')
    ns_update['update_now'](app)
    assert not app.running and checkpoint.exists() and app.restart_args[0]=='--after-update'
    assert app.restart_args[1]==str(app.rom) and app.restart_args[3:]==['0','1','1']
with tempfile.TemporaryDirectory() as d:
    c=Core.__new__(Core);c.statepath=Path(d)/'game.state'
    private=c.update_checkpoint('a'*32);private.write_bytes(b'private')
    assert c.latest_state_slot() is None
    c.state_file(1).write_bytes(b'manual')
    assert c.latest_state_slot()==1 and private.read_bytes()==b'private'
# The save button captures bytes on the calling thread and only writes them on
# the disk executor. The cloud job receives the exact immutable snapshot.
from concurrent.futures import ThreadPoolExecutor
from core import atomic
save_method=next(n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name=='save_state_async')
ns_save={'atomic':atomic}
exec(compile(ast.Module(body=[save_method],type_ignores=[]),'async-save-test','exec'),ns_save)
with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(max_workers=1) as disk, ThreadPoolExecutor(max_workers=1) as io:
    import threading
    target=Path(d)/'game.state';main_thread=threading.get_ident();seen=[]
    def capture():
        assert threading.get_ident()==main_thread
        return b'exact frame'
    def queue(slot,data,stamp):
        assert threading.get_ident()!=main_thread
        seen.append((slot,data,stamp))
    core=SimpleNamespace(state_file=lambda slot:target,capture_state=capture,queue_cloud_state=queue)
    app=SimpleNamespace(job=None,core=core,theme={'state_slot':1,'cloud_enabled':True},disk=disk,io=io,pending=[],msg=lambda m:None,cloud_work=lambda *args:'uploaded')
    ns_save['save_state_async'](app)
    for f,label in app.pending:f.result()
    assert target.read_bytes()==b'exact frame'
    assert seen[0][:2]==(1,b'exact frame')
# Local state restoration must not wait for the cloud worker; native restore
# runs off the UI thread, and paused status is restored on success or error.
methods=[n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name in ('begin_state_restore','load_state_async','submit_job','poll_jobs')]
ns_restore={'time':time,'traceback':__import__('traceback')}
exec(compile(ast.Module(body=methods,type_ignores=[]),'restore-test','exec'),ns_restore)
with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(max_workers=1) as disk, ThreadPoolExecutor(max_workers=1) as io:
    import threading
    target=Path(d)/'game.state';target.write_bytes(b'local')
    main=threading.get_ident();calls=[];messages=[];cloud_block=threading.Event()
    def native(slot):
        assert threading.get_ident()!=main
        assert app.restoring
        calls.append(slot)
    def cloud(*args):
        calls.append('cloud');target.write_bytes(b'remote');return 'downloaded'
    app=SimpleNamespace(job=None,paused=False,restoring=False,sound=None,core=SimpleNamespace(state_file=lambda slot:target,resume_state=native),
        disk=disk,io=io,pending=[],theme={'state_slot':1,'cloud_enabled':True},frame='old',last_frame_obj='old',scaled_cache={},msg=messages.append,cloud_work=cloud)
    for name in ('begin_state_restore','load_state_async','submit_job','poll_jobs'):
        setattr(app,name,ns_restore[name].__get__(app))
    blocker=io.submit(cloud_block.wait)
    try:
        app.load_state_async()
        assert app.restoring and not app.paused
        app.job[0].result(timeout=2);app.poll_jobs()
        assert calls==[1] and not app.paused and not app.restoring and app.job is None
    finally:cloud_block.set()
    blocker.result(timeout=2)
    target.unlink();app.load_state_async();app.job[0].result(timeout=2);app.poll_jobs()
    assert app.job is not None and app.restoring and not app.paused
    app.job[0].result(timeout=2);app.poll_jobs()
    assert calls==[1,'cloud',1] and not app.paused and not app.restoring
    app.paused=True;app.load_state_async();assert app.paused and app.restoring
    app.job[0].result(timeout=2);app.poll_jobs()
    assert app.paused and not app.restoring
    app.paused=False
    def broken(slot):raise RuntimeError('bad state')
    app.core.resume_state=broken
    app.load_state_async();app.job[0].result(timeout=2);app.poll_jobs()
    assert not app.paused and not app.restoring and 'bad state' in messages[-1]
# Two mixed-device binds per action and edge-triggered hotkeys.
def test_mixed_bindings():
    with tempfile.TemporaryDirectory() as d:
        root_path=Path(d)
        (root_path/'theme.json').write_text(json.dumps({'keys':{'A':'q'},'pad_buttons':{'A':7,'Stylus tap':'touchpad-right'},'hotkeys':{'Save state':'f3'},'slot_save_modifier':'Alt'}))
        cfg=read_config(root_path)
        assert cfg['bindings']['A']==['key:q','pad:7']
        assert cfg['bindings']['Stylus tap']==['pad:touchpad-right',None]
        assert cfg['bindings']['Save slot 1']==['key:Alt|f1',None]
        assert cfg['bindings']['Load slot 1']==['key:Ctrl|f1',None]
        cfg['bindings']['Save state']=['pad:4','pad:5']
        cfg['bindings']['Load slot 3']=['key:Ctrl|f3','pad:touchpad-left']
        save_config(root_path,cfg);assert read_config(root_path)['bindings']==cfg['bindings']
        cfg['bindings']['A']=[None,None];save_config(root_path,cfg);assert read_config(root_path)['bindings']['A']==[None,None]
    clock_keys=set();pad_actions=set();calls=[];mods=[0];focus=[True]
    methods=[n for n in app_class.body if isinstance(n,ast.FunctionDef) and n.name in ('rebind','current_modifier','run_bound_actions','poll_bound_hotkeys')]
    ns={'pg':SimpleNamespace(KMOD_SHIFT=1,KMOD_CTRL=2,KMOD_ALT=4,key=SimpleNamespace(key_code=lambda k:k,get_focused=lambda:focus[0],get_pressed=lambda:SimpleNamespace(__getitem__=None),get_mods=lambda:mods[0])),
        'IDS':{'A':1},'keyboard_parts':keyboard_parts,'controller_value':controller_value,'HOTKEY_ACTIONS':HOTKEY_ACTIONS,'SLOT_ACTIONS':SLOT_ACTIONS}
    class Pressed:
        def __getitem__(self,k):return k in clock_keys
    ns['pg'].key.get_pressed=lambda:Pressed()
    exec(compile(ast.Module(body=methods,type_ignores=[]),'mixed-bindings-test','exec'),ns)
    cfg=copy.deepcopy(DEFAULTS);cfg['bindings']['Save state']=['key:f5','pad:4'];cfg['bindings']['Load state']=['pad:5','pad:6']
    app=SimpleNamespace(theme=cfg,core=object(),job=None,settings=None,layout_edit=False,speed_popup=False,action=calls.append,apply_setting=lambda k,v:calls.append((k,v)),pad_action_pressed=lambda n:n in pad_actions)
    for method in methods:setattr(app,method.name,ns[method.name].__get__(app))
    app.rebind();app.poll_bound_hotkeys()
    pad_actions.add('Save state');app.poll_bound_hotkeys();app.poll_bound_hotkeys()
    assert calls==['Save state']
    clock_keys.add('f5');app.poll_bound_hotkeys();assert calls==['Save state']
    pad_actions.clear();clock_keys.clear();app.poll_bound_hotkeys()
    pad_actions.add('Load state');app.poll_bound_hotkeys();assert calls[-1]=='Load state'
    pad_actions.clear();app.poll_bound_hotkeys()
    mods[0]=1;clock_keys.add('f1');app.poll_bound_hotkeys()
    assert calls[-2:]==[('state_slot',1),'Save state']
    app.settings=object();app.poll_bound_hotkeys();app.settings=None;app.poll_bound_hotkeys()
    assert calls.count('Save state')==2
    focus[0]=False;app.poll_bound_hotkeys();focus[0]=True;app.poll_bound_hotkeys()
    assert calls.count('Save state')==2
test_mixed_bindings()
startup=source.split("if __name__=='__main__' and os.environ.get('PROJECTNDS_STARTUP_CHECKED')",1)[0]
ns={}
exec(compile(startup,'startup-test','exec'),ns)
assert ns['_version_tuple']('0.2.10')>ns['_version_tuple']('0.2.9')
assert ns['_version_tuple']('0.2.29')<ns['_version_tuple']('1.0.0')<ns['_version_tuple']('1.1.0')<ns['_version_tuple']('1.9.0')<ns['_version_tuple']('2.0.0')
files=ns['_UPDATE_FILES'];install=ns['_install_update']
with tempfile.TemporaryDirectory() as d:
    path=Path(d)
    old={n:(release/n).read_bytes() for n in files}
    old['VERSION']=b'0.2.29\n'
    for name,data in old.items():(path/name).write_bytes(data)
    (path/'theme.json').write_text('{"auto_update":true}')
    (path/'saves').mkdir();(path/'saves'/'test.sav').write_bytes(b'pokemon')
    new=dict(old);new['VERSION']=b'1.0.0\n';new['settings.py']+=b'\n# smoke test\n'
    manifest={'version':'1.0.0','files':{k:hashlib.sha256(v).hexdigest() for k,v in new.items()}}
    bad=dict(new);bad['settings.py']=b'bad checksum'
    try:install(path,'1.0.0',manifest,lambda n,limit:bad[n])
    except ValueError:pass
    else:raise AssertionError('Bad checksum was accepted')
    assert (path/'VERSION').read_bytes()==old['VERSION']
    assert (path/'settings.py').read_bytes()==old['settings.py']
    downloads=[]
    def fetch(name,limit):
        downloads.append(name);return new[name]
    assert install(path,'1.0.0',manifest,fetch)
    assert set(downloads)=={'settings.py','VERSION'}
    assert (path/'VERSION').read_bytes()==new['VERSION']
    assert (path/'settings.py').read_bytes()==new['settings.py']
    assert (path/'theme.json').read_text()=='{"auto_update":true}'
    assert (path/'saves'/'test.sav').read_bytes()==b'pokemon'
    assert list((path/'update_backups').glob('*/settings.py'))
print('Settings and startup update smoke tests passed.')
