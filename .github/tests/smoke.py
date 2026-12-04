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
sys.modules['pygame']=SimpleNamespace(key=SimpleNamespace(key_code=lambda k:k.lower()))
from settings import DEFAULTS, Settings

root=tk.Tk()
root.withdraw()
theme=copy.deepcopy(DEFAULTS)
class FakeApp:
    tk=root
    ui_factor=1.0
    core=None
    rom=None
    def __init__(self):self.theme=theme;self.settings=None
    def apply_setting(self,key,value):self.theme[key]=value
    def apply_binding(self,group,name,key):self.theme[group][name]=key
    def toggle_full(self):pass
    def apply_core_option(self,key,value):pass

app=FakeApp()
try:
    for scale in (1.,2.,1.):
        app.ui_factor=scale
        win=Settings(app);app.settings=win;root.update()
        assert len(win.pages)==6
        assert len(win.binding_widgets)==len(theme['keys'])+len(theme['hotkeys'])
        for page in win.pages:
            win.show_page(page);root.update()
        app.theme['keys']['A']='x';app.theme['keys']['B']='x'
        app.theme['hotkeys']['Save state']='f1';app.theme['hotkeys']['Load state']='f1'
        win.refresh_binding_conflicts()
        assert win.conflict_colors['x']!=win.conflict_colors['f1']
        assert win.binding_widgets['keys','A'][0].cget('background')==win.binding_widgets['keys','B'][0].cget('background')
        win.close();root.update()
finally:
    root.destroy()

source=(release/'app.py').read_text(encoding='utf-8')
startup=source.split("if __name__=='__main__' and os.environ.get('PROJECTNDS_STARTUP_CHECKED')",1)[0]
ns={}
exec(compile(startup,'startup-test','exec'),ns)
assert ns['_version_tuple']('0.2.10')>ns['_version_tuple']('0.2.9')
files=ns['_UPDATE_FILES'];install=ns['_install_update']
with tempfile.TemporaryDirectory() as d:
    path=Path(d)
    old={n:(release/n).read_bytes() for n in files}
    old['VERSION']=b'0.2.3\n'
    for name,data in old.items():(path/name).write_bytes(data)
    (path/'theme.json').write_text('{"auto_update":true}')
    (path/'saves').mkdir();(path/'saves'/'test.sav').write_bytes(b'pokemon')
    new=dict(old);new['VERSION']=b'0.2.4\n';new['settings.py']+=b'\n# smoke test\n'
    manifest={'version':'0.2.4','files':{k:hashlib.sha256(v).hexdigest() for k,v in new.items()}}
    bad=dict(new);bad['settings.py']=b'bad checksum'
    try:install(path,'0.2.4',manifest,lambda n,limit:bad[n])
    except ValueError:pass
    else:raise AssertionError('Bad checksum was accepted')
    assert (path/'VERSION').read_bytes()==old['VERSION']
    assert (path/'settings.py').read_bytes()==old['settings.py']
    downloads=[]
    def fetch(name,limit):
        downloads.append(name);return new[name]
    assert install(path,'0.2.4',manifest,fetch)
    assert set(downloads)=={'settings.py','VERSION'}
    assert (path/'VERSION').read_bytes()==new['VERSION']
    assert (path/'settings.py').read_bytes()==new['settings.py']
    assert (path/'theme.json').read_text()=='{"auto_update":true}'
    assert (path/'saves'/'test.sav').read_bytes()==b'pokemon'
    assert list((path/'update_backups').glob('*/settings.py'))
print('Settings and startup update smoke tests passed.')
