"""Minimal libretro host. No Nintendo emulation code is implemented here."""
import ctypes as C
import os, hashlib, time, json, re, gzip, tempfile
from pathlib import Path

P=C.c_void_p; U=C.c_uint; B=C.c_bool; S=C.c_size_t; I16=C.c_int16; STR=C.c_char_p
ENV=C.CFUNCTYPE(B,U,P); VIDEO=C.CFUNCTYPE(None,P,U,U,S)
AUDIO=C.CFUNCTYPE(None,I16,I16); BATCH=C.CFUNCTYPE(S,P,S)
POLL=C.CFUNCTYPE(None); INPUT=C.CFUNCTYPE(I16,U,U,U,U)
class Game(C.Structure):
    _fields_=[('path',STR),('data',P),('size',S),('meta',STR)]
class Info(C.Structure):
    _fields_=[('name',STR),('version',STR),('extensions',STR),('need_fullpath',B),('block_extract',B)]
class Geometry(C.Structure):
    _fields_=[('width',U),('height',U),('max_width',U),('max_height',U),('aspect',C.c_float)]
class Timing(C.Structure):
    _fields_=[('fps',C.c_double),('sample_rate',C.c_double)]
class AV(C.Structure):
    _fields_=[('geometry',Geometry),('timing',Timing)]
class Variable(C.Structure):
    _fields_=[('key',STR),('value',STR)]
class Value(C.Structure):
    _fields_=[('value',STR),('label',STR)]
class OptionV1(C.Structure):
    _fields_=[('key',STR),('desc',STR),('info',STR),('values',Value*128),('default',STR)]
class OptionV2(C.Structure):
    _fields_=[('key',STR),('desc',STR),('desc_categorized',STR),('info',STR),('info_categorized',STR),('category',STR),('values',Value*128),('default',STR)]
class OptionsV2(C.Structure):
    _fields_=[('categories',P),('definitions',C.POINTER(OptionV2))]
class Intl(C.Structure):
    _fields_=[('us',P),('local',P)]
class Message(C.Structure):
    _fields_=[('msg',STR),('frames',U)]

def atomic(path,data):
    path=Path(path); tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_bytes(data); os.replace(tmp,path)

def normalize_cheat(code):
    if not isinstance(code,str) or len(code)>32768:raise ValueError('Cheat is too long')
    words=re.split(r'[\s+\-]+',code.strip())
    if not words or len(words)%2 or any(not re.fullmatch(r'[0-9A-Fa-f]{8}',word) for word in words):
        raise ValueError('Action Replay DS requires pairs of eight hexadecimal digits.')
    if len(words)>2048:raise ValueError('Too many code words')
    return '\n'.join(words[i].upper()+' '+words[i+1].upper() for i in range(0,len(words),2))

def validate_cheats(entries):
    if not isinstance(entries,list) or len(entries)>256:raise ValueError('Maximum 256 cheats per ROM')
    result=[]
    for item in entries:
        name=item.get('name','').strip()
        if not name or len(name)>120:raise ValueError('Enter a cheat name (1–120 characters).')
        result.append({'name':name,'code':normalize_cheat(item['code']),'enabled':item.get('enabled') is True})
    return result

MAX_STATE=256*1024*1024
CLOUD_NAME=re.compile(r'([0-9]{1,20})-slot(10|[1-9])-([0-9a-f]{64})\.state\.gz')
def cloud_atomic(path,data):
    path=Path(path);tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.nds-',suffix='.tmp',delete=False) as f:
            tmp=Path(f.name);f.write(data)
        os.replace(tmp,path)
    finally:
        if tmp is not None:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass

def cloud_snapshot(path,slot):
    data=path.read_bytes()
    if not 0<len(data)<=MAX_STATE:raise ValueError('Invalid state size')
    stamp=path.stat().st_mtime_ns
    digest=hashlib.sha256(data).hexdigest()
    return f'{stamp}-slot{slot}-{digest}.state.gz',gzip.compress(data,compresslevel=3,mtime=0)

def read_cloud_snapshot(path,digest):
    if not 0<path.stat().st_size<=MAX_STATE+1024*1024:raise ValueError('Invalid compressed state size')
    with gzip.open(path,'rb') as f:data=f.read(MAX_STATE+1)
    if not 0<len(data)<=MAX_STATE or hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Cloud state checksum mismatch')
    return data

# Google OAuth desktop client. No third-party libraries or Drive desktop app.
# App credentials and encrypted user tokens are local, never release assets.
GOOGLE_SCOPE='https://www.googleapis.com/auth/drive.file'
GOOGLE_API='https://www.googleapis.com/drive/v3'
GOOGLE_TOKEN='https://oauth2.googleapis.com/token'
GOOGLE_FOLDER='Project NDS Cloud Saves'
# Official release workflow injects the public desktop application identity.
# Never put individual users' access or refresh tokens here.
GOOGLE_BUNDLED_CLIENT = None  # RELEASE_OAUTH_CLIENT

def google_private_dir():
    if os.name!='nt':raise RuntimeError('Google sign-in currently supports Windows only.')
    root=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData'/'Local')))/'ProjectNDS'/'Google'
    root.mkdir(parents=True,exist_ok=True)
    return root

def google_client_config(raw):
    cfg=raw.get('installed') if isinstance(raw,dict) else None
    if not isinstance(cfg,dict):raise ValueError('Choose a Google OAuth Desktop app JSON file, not a web or service-account credential.')
    cid=cfg.get('client_id','');secret=cfg.get('client_secret','')
    if not isinstance(cid,str) or not re.fullmatch(r'[A-Za-z0-9_-]+\.apps\.googleusercontent\.com',cid) or not isinstance(secret,str) or not secret:
        raise ValueError('Invalid Google desktop client credentials')
    return {'client_id':cid,'client_secret':secret}

def dpapi(data,decrypt=False):
    from ctypes import wintypes as W
    class Blob(C.Structure):
        _fields_=[('cbData',W.DWORD),('pbData',C.POINTER(C.c_ubyte))]
    buf=(C.c_ubyte*len(data)).from_buffer_copy(data)
    src=Blob(len(data),C.cast(buf,C.POINTER(C.c_ubyte)));dst=Blob()
    crypt=C.windll.crypt32;kernel=C.windll.kernel32
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes=[C.POINTER(Blob),C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,W.DWORD,C.POINTER(Blob)];fn.restype=W.BOOL
    kernel.LocalFree.argtypes=[C.c_void_p];kernel.LocalFree.restype=C.c_void_p
    if not fn(C.byref(src),None,None,None,None,1,C.byref(dst)):raise OSError('Windows credential protection failed')
    try:return C.string_at(dst.pbData,dst.cbData)
    finally:kernel.LocalFree(C.cast(dst.pbData,C.c_void_p))

class GoogleDrive:
    def __init__(self):
        self.root=google_private_dir();self.config_path=self.root/'desktop-client.json';self.token_path=self.root/'account.dpapi';self.token=None
    def configured(self):return self.config_path.is_file() or GOOGLE_BUNDLED_CLIENT is not None
    def connected(self):return self.token_path.is_file()
    def configure(self,path):
        cfg=google_client_config(json.loads(Path(path).read_text(encoding='utf-8')))
        old=self.config_path.read_bytes() if self.config_path.is_file() else None
        data=json.dumps({'installed':cfg}).encode()
        if old!=data:
            self.disconnect();cloud_atomic(self.config_path,data)
    def credentials(self):
        # Retain existing custom credentials so installed sessions keep working.
        if self.config_path.is_file():return google_client_config(json.loads(self.config_path.read_text(encoding='utf-8')))
        if GOOGLE_BUNDLED_CLIENT is not None:return google_client_config({'installed':GOOGLE_BUNDLED_CLIENT})
        raise RuntimeError('This development build has no bundled Google client. Import a Desktop OAuth client JSON.')
    def disconnect(self):
        self.token=None;self.token_path.unlink(missing_ok=True)
    def store_token(self,token):
        self.token=token;cloud_atomic(self.token_path,dpapi(json.dumps(token).encode()))
    def read_token(self):
        if self.token is None:
            if not self.connected():raise RuntimeError('Sign in to Google first.')
            self.token=json.loads(dpapi(self.token_path.read_bytes(),True))
        return self.token
    @staticmethod
    def request(url,method='GET',data=None,headers=None,limit=4*1024*1024):
        import urllib.request,urllib.error,urllib.parse
        parsed=urllib.parse.urlsplit(url)
        if parsed.scheme!='https' or parsed.hostname not in ('www.googleapis.com','oauth2.googleapis.com'):raise RuntimeError('Unexpected Google API URL')
        req=urllib.request.Request(url,data=data,headers=headers or {},method=method)
        try:
            with urllib.request.urlopen(req,timeout=15) as response:
                body=response.read(limit+1)
                if len(body)>limit:raise RuntimeError('Google response exceeds size limit')
                return body,response.headers
        except urllib.error.HTTPError as e:
            # Never include request URLs, tokens or authorization codes in errors.
            raise RuntimeError('Google API HTTP '+str(e.code)+'. Check account authorization or retry.') from None
    def token_request(self,params):
        from urllib.parse import urlencode
        body,_=self.request(GOOGLE_TOKEN,'POST',urlencode(params).encode(),{'Content-Type':'application/x-www-form-urlencoded'})
        return json.loads(body)
    def sign_in(self,cancel=None):
        import base64,secrets,webbrowser,urllib.parse,http.server
        cfg=self.credentials();verifier=secrets.token_urlsafe(64);state=secrets.token_urlsafe(32)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        result={}
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                u=urllib.parse.urlsplit(self.path);q=urllib.parse.parse_qs(u.query)
                if u.path!='/oauth2callback' or q.get('state',[''])[0]!=state:
                    self.send_error(400,'Invalid authorization response');return
                result['code']=q.get('code',[''])[0];result['error']=q.get('error',[''])[0]
                self.send_response(200);self.send_header('Content-Type','text/plain; charset=utf-8');self.end_headers()
                self.wfile.write(b'Authorization received. Return to Project NDS.')
        with http.server.HTTPServer(('127.0.0.1',0),Handler) as server:
            server.timeout=.5
            redirect=f'http://127.0.0.1:{server.server_port}/oauth2callback'
            query=urllib.parse.urlencode({'client_id':cfg['client_id'],'redirect_uri':redirect,'response_type':'code','scope':GOOGLE_SCOPE,'access_type':'offline','prompt':'consent select_account','state':state,'code_challenge':challenge,'code_challenge_method':'S256'})
            if not webbrowser.open('https://accounts.google.com/o/oauth2/v2/auth?'+query):raise RuntimeError('Could not open your browser.')
            deadline=time.monotonic()+180
            while not result and time.monotonic()<deadline and not (cancel and cancel.is_set()):server.handle_request()
        if not result.get('code') or (cancel and cancel.is_set()):raise RuntimeError('Google sign-in cancelled or expired.')
        tok=self.token_request({**cfg,'code':result['code'],'code_verifier':verifier,'redirect_uri':redirect,'grant_type':'authorization_code'})
        if not tok.get('refresh_token'):raise RuntimeError('Google did not grant persistent access. Try signing in again.')
        if GOOGLE_SCOPE not in tok.get('scope',GOOGLE_SCOPE).split():raise RuntimeError('Google Drive permission was not granted.')
        tok['expires_at']=time.time()+int(tok.get('expires_in',3600))
        self.token=tok
        user=self.about()
        tok['account']=user
        if cancel and cancel.is_set():raise RuntimeError('Google sign-in cancelled.')
        self.store_token(tok)
        return user
    def access_token(self):
        tok=self.read_token()
        if tok.get('expires_at',0)>time.time()+60 and tok.get('access_token'):return tok['access_token']
        fresh=self.token_request({**self.credentials(),'refresh_token':tok['refresh_token'],'grant_type':'refresh_token'})
        tok.update(fresh);tok['expires_at']=time.time()+int(fresh.get('expires_in',3600));self.store_token(tok)
        return tok['access_token']
    def api(self,path,params=None,method='GET',payload=None,limit=4*1024*1024,raw=False):
        from urllib.parse import urlencode
        url=GOOGLE_API+path+('?' + urlencode(params) if params else '')
        headers={'Authorization':'Bearer '+self.access_token()}
        data=None
        if payload is not None:data=json.dumps(payload).encode();headers['Content-Type']='application/json'
        body,_=self.request(url,method,data,headers,limit)
        return body if raw else json.loads(body)
    def about(self):
        user=self.api('/about',{'fields':'user(displayName,emailAddress,permissionId)'})['user']
        if not user.get('permissionId'):raise RuntimeError('Could not identify Google Drive account')
        return user
    def files(self,q,fields='id,name'):
        result=[];page=None
        while True:
            params={'q':q,'fields':'nextPageToken,files('+fields+')','pageSize':1000,'spaces':'drive'}
            if page:params['pageToken']=page
            reply=self.api('/files',params);result.extend(reply.get('files',[]));page=reply.get('nextPageToken')
            if not page:return result
    def folders(self):
        folders=self.files("trashed = false and mimeType = 'application/vnd.google-apps.folder' and appProperties has { key='projectnds' and value='cloud-v1' }")
        if not folders:
            folders=[self.api('/files',{'fields':'id,name'},'POST',{'name':GOOGLE_FOLDER,'mimeType':'application/vnd.google-apps.folder','appProperties':{'projectnds':'cloud-v1'}})]
        return sorted(f['id'] for f in folders)
    def upload(self,folder,name,data):
        from urllib.parse import urlsplit
        headers={'Authorization':'Bearer '+self.access_token(),'Content-Type':'application/json','X-Upload-Content-Type':'application/gzip','X-Upload-Content-Length':str(len(data))}
        meta=json.dumps({'name':name,'parents':[folder],'mimeType':'application/gzip'}).encode()
        _,reply=self.request('https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id','POST',meta,headers)
        url=reply.get('Location','');parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.hostname!='www.googleapis.com':raise RuntimeError('Unexpected Google upload endpoint')
        self.request(url,'PUT',data,{'Authorization':'Bearer '+self.access_token(),'Content-Type':'application/gzip','Content-Length':str(len(data))})
    def sync(self,core,import_remote=True,export_existing=True):
        # Reuse the immutable snapshot logic through an account-isolated local cache.
        from urllib.parse import quote
        user=self.about();account=hashlib.sha256(user['permissionId'].encode()).hexdigest()
        client=hashlib.sha256(self.credentials()['client_id'].encode()).hexdigest()
        cache=core.root/'google_cloud_cache'/client/account;cache.mkdir(parents=True,exist_ok=True)
        target,_=core.cloud_paths(cache)
        prefix=core.rom_digest+'-'+core.cloud_core_digest+'-'
        folders=self.folders();remote={}
        for folder in folders:
            for item in self.files("'"+folder+"' in parents and trashed = false and name contains '"+prefix+"'",'id,name,size'):
                name=item['name']
                if name.startswith(prefix) and CLOUD_NAME.fullmatch(name[len(prefix):]):remote[name[len(prefix):]]=item
        if import_remote:
            by_slot={}
            for name,item in remote.items():
                m=CLOUD_NAME.fullmatch(name);by_slot.setdefault(int(m.group(2)),[]).append((int(m.group(1)),name,item))
            for slot,items in by_slot.items():
                local=core.state_file(slot);stamp=local.stat().st_mtime_ns if local.is_file() else -1
                for created,name,item in sorted(items,reverse=True):
                    if created<=stamp:break
                    dest=target/name;digest=CLOUD_NAME.fullmatch(name).group(3)
                    try:
                        if not dest.exists():
                            data=self.api('/files/'+quote(item['id'],safe=''),{'alt':'media'},limit=MAX_STATE+1024*1024,raw=True)
                            cloud_atomic(dest,data)
                        read_cloud_snapshot(dest,digest);break
                    except (OSError,ValueError,EOFError):
                        dest.unlink(missing_ok=True)
        _,imported=core.sync_cloud(cache,import_remote=import_remote,export_existing=export_existing)
        uploaded=0
        for file in target.iterdir():
            m=CLOUD_NAME.fullmatch(file.name)
            if not m or not file.is_file() or file.name in remote:continue
            read_cloud_snapshot(file,m.group(3))
            self.upload(folders[0],prefix+file.name,file.read_bytes());uploaded+=1
        return uploaded,imported

class Core:
    def __init__(self, path, root, overrides=None):
        self.root=Path(root).resolve(); self.path=Path(path).resolve()
        for d in ('system','saves','states','cheats'): (self.root/d).mkdir(parents=True,exist_ok=True)
        self.lib=C.CDLL(str(self.path)); self.loaded=False; self.initialized=False
        self.cheats=[];self.cheats_pending=False;self.cheats_ready=False;self.cheatpath=None;self.cheats_error=''
        self.cheats_supported=hasattr(self.lib,'retro_cheat_reset') and hasattr(self.lib,'retro_cheat_set')
        if self.cheats_supported:
            self.lib.retro_cheat_reset.argtypes=[];self.lib.retro_cheat_reset.restype=None
            self.lib.retro_cheat_set.argtypes=[U,B,STR];self.lib.retro_cheat_set.restype=None
        self.frame=None; self.audio=bytearray(); self.pixel=0; self.buttons=set(); self.touch=(0,0,False)
        self.options={}; self.option_defs={}; self.overrides=overrides or {}; self.changed=False
        self.messages=[]; self.shutdown=False; self.av=AV(); self._rom=None; self.last_save=0; self.last_saved=None; self._strings={}
        self._callbacks=[ENV(self.env),VIDEO(self.video),AUDIO(self.sample),BATCH(self.batch),POLL(lambda:None),INPUT(self.input)]
        signatures={'retro_api_version':(U,[]),'retro_init':(None,[]),'retro_deinit':(None,[]),'retro_get_system_info':(None,[C.POINTER(Info)]),'retro_get_system_av_info':(None,[C.POINTER(AV)]),'retro_load_game':(B,[C.POINTER(Game)]),'retro_unload_game':(None,[]),'retro_run':(None,[]),'retro_reset':(None,[]),'retro_set_controller_port_device':(None,[U,U]),'retro_get_memory_size':(S,[U]),'retro_get_memory_data':(P,[U]),'retro_serialize_size':(S,[]),'retro_serialize':(B,[P,S]),'retro_unserialize':(B,[P,S])}
        for name,(rest,args) in signatures.items():
            fn=getattr(self.lib,name); fn.restype=rest; fn.argtypes=args
        if self.lib.retro_api_version()!=1: raise RuntimeError('Unsupported libretro API version')
        for name,cb in zip(('environment','video_refresh','audio_sample','audio_sample_batch','input_poll','input_state'),self._callbacks):
            fn=getattr(self.lib,'retro_set_'+name); fn.argtypes=[type(cb)]; fn.restype=None; fn(cb)
        self.lib.retro_init(); self.initialized=True
        self.info=Info(); self.lib.retro_get_system_info(C.byref(self.info))
    def store_option(self,key,desc,values,default,info=None,category=None):
        if not key or not values:return
        k=key.decode(); vals=[v.decode() for v in values]; d=default.decode() if default else vals[0]
        v=str(self.overrides.get(k,d))
        # Software rendering only; choose the advertised software value if available.
        if 'render' in k.lower() and any(x.lower()=='software' for x in vals): v=next(x for x in vals if x.lower()=='software')
        self.option_defs[k]={'label':(desc or key).decode(errors='replace'),'values':vals,'default':d,'info':(info or b'').decode(errors='replace'),'category':(category or b'').decode(errors='replace')}
        self.options[k]=(v if v in vals else d).encode()
    def set_option(self,key,value):
        if key not in self.option_defs or value not in self.option_defs[key]['values']:raise ValueError('Unsupported core option')
        if 'render' in key.lower() and any(x.lower()=='software' for x in self.option_defs[key]['values']) and value.lower()!='software':raise ValueError('This frontend requires software rendering')
        self.options[key]=value.encode();self.overrides[key]=value;self.changed=True
    def defs(self,ptr,cls):
        a=C.cast(ptr,C.POINTER(cls))
        if not a:return
        for i in range(4096):
            o=a[i]
            if not o.key:break
            vals=[]
            for v in o.values:
                if not v.value:break
                vals.append(v.value)
            self.store_option(o.key,o.desc,vals,o.default,o.info,getattr(o,'category',None))
    def env(self,cmd,p):
        try:return self._env(cmd,p)
        except Exception as e:
            self.messages.append(f'Environment {cmd}: {e}'); return False
    def _env(self,cmd,p):
        def write(t,v): C.cast(p,C.POINTER(t))[0]=v
        if cmd in (9,19,30,31):
            value={9:self.root/'system',19:self.path,30:self.root/'system',31:self.root/'saves'}[cmd]
            self._strings[cmd]=os.fsencode(value); write(STR,self._strings[cmd]);return True
        if cmd==10:
            fmt=C.cast(p,C.POINTER(C.c_int))[0]
            if fmt not in (0,1,2):return False
            self.pixel=fmt;return True
        if cmd==15:
            v=C.cast(p,C.POINTER(Variable)).contents
            v.value=self.options.get(v.key.decode() if v.key else '');return v.value is not None
        if cmd==16:
            a=C.cast(p,C.POINTER(Variable))
            for i in range(4096):
                v=a[i]
                if not v.key:break
                desc,sep,vals=(v.value or b'').partition(b'; ')
                if sep:self.store_option(v.key,desc,vals.split(b'|'),None)
            return True
        if cmd==17:write(B,self.changed);self.changed=False;return True
        if cmd==52:write(U,2);return True
        if cmd==53:self.defs(p,OptionV1);return True
        if cmd==54:self.defs(C.cast(p,C.POINTER(Intl)).contents.us,OptionV1);return True
        if cmd in (67,68):
            q=p if cmd==67 else C.cast(p,C.POINTER(Intl)).contents.us
            if q:self.defs(C.cast(q,C.POINTER(OptionsV2)).contents.definitions,OptionV2)
            return True
        if cmd==6:
            m=C.cast(p,C.POINTER(Message)).contents;self.messages.append((m.msg or b'').decode(errors='replace'));return True
        if cmd==7:self.shutdown=True;return True
        if cmd==3:write(B,True);return True
        if cmd==39:write(U,0);return True # English
        if cmd==32:self.av=C.cast(p,C.POINTER(AV)).contents; self.av=AV.from_buffer_copy(self.av);return True
        if cmd==37:self.av.geometry=Geometry.from_buffer_copy(C.cast(p,C.POINTER(Geometry)).contents);return True
        if cmd==(47|0x10000):write(C.c_int,3);return True # audio/video enabled
        if cmd==(51|0x10000):return True # joypad bitmask
        if cmd in (61,61|0x10000):write(U,1);return True # max users
        if cmd in (8,11,18,34,35,55,63):return True # optional descriptors/notifications
        if cmd==70: # set variable
            v=C.cast(p,C.POINTER(Variable)).contents
            if v.key and v.value and v.key.decode() in self.options:
                self.options[v.key.decode()]=v.value;self.changed=True;return True
        return False
    def video(self,data,w,h,pitch):
        if not data or data==C.c_void_p(-1).value:return
        if 0<w<=4096 and 0<h<=4096 and pitch*h<=128*1024*1024:
            self.frame=(C.string_at(data,pitch*h),w,h,pitch,self.pixel)
    def sample(self,l,r):self.audio.extend(bytes((C.c_int16*2)(l,r)))
    def batch(self,p,n):
        if p and n<100000:self.audio.extend(C.string_at(p,n*4))
        return n
    def input(self,port,device,index,id):
        if port!=0:return 0
        dev=device&255
        if dev==1:
            if id==256:return C.c_int16(sum(1<<x for x in self.buttons if 0<=x<16)).value
            return int(id in self.buttons)
        if dev==6:
            x,y,pressed=self.touch
            return {0:x,1:y,2:int(pressed),3:1 if pressed else 0}.get(id,0) if index==0 else 0
        return 0
    def load(self,rom):
        rom=Path(rom).resolve(); data=rom.read_bytes()
        if len(data)<512:raise ValueError('ROM too small to be a Nintendo DS cartridge')
        digest=hashlib.sha256(data).hexdigest();self.rom_digest=digest;self.key=rom.stem+'-'+digest[:12]
        self.cheatpath=self.root/'cheats'/(digest+'.json')
        self.savepath=self.root/'saves'/(self.key+'.srm');self.statepath=self.root/'states'/(self.key+'.state')
        self._rom=C.create_string_buffer(data) if not self.info.need_fullpath else None
        self._rompath=os.fsencode(rom)
        g=Game(self._rompath,C.cast(self._rom,P) if self._rom is not None else None,len(data) if self._rom is not None else 0,None)
        if not self.lib.retro_load_game(C.byref(g)):raise RuntimeError('Core rejected ROM. Check core version, ROM validity and system files. '+ ' '.join(self.messages[-4:]))
        self.loaded=True;self.lib.retro_set_controller_port_device(0,1);self.lib.retro_get_system_av_info(C.byref(self.av));self.import_save();self.load_cheats()
    def load_cheats(self):
        self.cheats=[];self.cheats_ready=False;self.cheats_pending=True;self.cheats_error=''
        try:
            if self.cheatpath.is_file():
                self.cheats=validate_cheats(json.loads(self.cheatpath.read_text(encoding='utf-8')))
        except (OSError,ValueError,TypeError,AttributeError,KeyError) as exc:
            self.cheats_error='Cheat file could not be read; original file preserved: '+str(exc)
            self.messages.append(self.cheats_error)
    def replace_cheats(self,entries):
        if not self.loaded or not self.cheats_supported:raise RuntimeError('Load a game with a cheat-capable core first.')
        if self.cheats_error:raise RuntimeError(self.cheats_error)
        entries=validate_cheats(entries)
        atomic(self.cheatpath,(json.dumps(entries,indent=2,ensure_ascii=False)+'\n').encode('utf-8'))
        self.cheats=entries;self.cheats_pending=True
    def sync_cheats(self):
        if not self.cheats_supported or not self.loaded or not self.cheats_pending:return
        # Rebuild the core list with dense indices. Disabling does not undo prior writes.
        self.lib.retro_cheat_reset()
        for index,item in enumerate(item for item in self.cheats if item['enabled']):
            self.lib.retro_cheat_set(index,True,item['code'].replace('\n',' ').encode('ascii'))
        self.cheats_pending=False
    def reset(self):
        self.lib.retro_reset();self.cheats_ready=False;self.cheats_pending=True
    def import_save(self):
        if self.savepath.exists():
            data=self.savepath.read_bytes();n=self.lib.retro_get_memory_size(0);p=self.lib.retro_get_memory_data(0)
            if p and n==len(data):C.memmove(p,data,n);self.last_saved=data
            else:self.messages.append('Save size differs; original save preserved.');self.save_conflict=True
    def save(self):
        if not self.loaded or getattr(self,'save_conflict',False):return
        n=self.lib.retro_get_memory_size(0);p=self.lib.retro_get_memory_data(0)
        if p and 0<n<=64*1024*1024:
            data=C.string_at(p,n)
            if data!=self.last_saved:atomic(self.savepath,data);self.last_saved=data
    def step(self):
        if self.cheats_ready:self.sync_cheats()
        self.audio.clear();self.lib.retro_run()
        # Some core builds initialize the console during the first frame.
        if not self.cheats_ready and not self.shutdown:
            self.cheats_ready=True;self.sync_cheats()
        if time.monotonic()-self.last_save>5:self.save();self.last_save=time.monotonic()
    def cloud_paths(self,folder):
        # Use the full cartridge and core binary hashes, independent of ROM filename.
        # Never transfer a state into a different ROM or unverified core build.
        if not getattr(self,'cloud_core_digest',None):
            self.cloud_core_digest=hashlib.sha256(self.path.read_bytes()).hexdigest()
        scope=Path(self.rom_digest)/self.cloud_core_digest
        root=Path(folder).expanduser()
        if not root.is_absolute() or not root.is_dir():raise OSError('Cloud folder unavailable')
        target=root/scope
        target.mkdir(parents=True,exist_ok=True)
        queue=self.root/'cloud_pending'/scope
        queue.mkdir(parents=True,exist_ok=True)
        return target,queue
    def queue_cloud_state(self,slot,data=None,stamp=None):
        if not getattr(self,'cloud_core_digest',None):self.cloud_core_digest=hashlib.sha256(self.path.read_bytes()).hexdigest()
        queue=self.root/'cloud_pending'/self.rom_digest/self.cloud_core_digest
        queue.mkdir(parents=True,exist_ok=True)
        if data is None:name,data=cloud_snapshot(self.state_file(slot),slot)
        else:
            if not 0<len(data)<=MAX_STATE:raise ValueError('Invalid state size')
            name=f'{stamp}-slot{slot}-{hashlib.sha256(data).hexdigest()}.state.gz'
            data=gzip.compress(data,compresslevel=3,mtime=0)
        target=queue/name
        if not target.exists():cloud_atomic(target,data)
    def sync_cloud(self,folder,export_existing=True,import_remote=True):
        target,queue=self.cloud_paths(folder)
        imported=0;copied=0
        # Copy every queued revision first; an offline save is never replaced
        # by a remote save before its own immutable snapshot is preserved.
        for pending in queue.iterdir():
            if not CLOUD_NAME.fullmatch(pending.name) or not pending.is_file():continue
            dest=target/pending.name
            if not dest.exists():cloud_atomic(dest,pending.read_bytes());copied+=1
            # Check the destination before dropping the local queued copy.
            match=CLOUD_NAME.fullmatch(pending.name)
            read_cloud_snapshot(dest,match.group(3))
            pending.unlink()
        latest={}
        for file in target.iterdir():
            match=CLOUD_NAME.fullmatch(file.name)
            if not match or not file.is_file():continue
            stamp,slot,digest=int(match.group(1)),int(match.group(2)),match.group(3)
            latest.setdefault(slot,[]).append((stamp,digest,file))
        for slot in range(1,11):
            local=self.state_file(slot)
            local_stamp=local.stat().st_mtime_ns if local.is_file() else -1
            # Publish an existing local state before replacing it with a newer
            # remote revision. This preserves both sides of a conflict.
            if export_existing and local.is_file() and local.stat().st_size>0:
                local_hash=hashlib.sha256(local.read_bytes()).hexdigest()
                if not any(stamp==local_stamp and digest==local_hash for stamp,digest,_ in latest.get(slot,[])):
                    name,data=cloud_snapshot(local,slot)
                    dest=target/name
                    if not dest.exists():cloud_atomic(dest,data);copied+=1
            if not import_remote:continue
            for stamp,digest,file in sorted(latest.get(slot,[]),reverse=True):
                if stamp<=local_stamp:break
                try:data=read_cloud_snapshot(file,digest)
                except (OSError,ValueError,EOFError):continue
                # Back up the previous local version as well as retaining all
                # cloud revisions. Import is atomic; never truncate a local state.
                if local.is_file():
                    backup=self.root/'cloud_state_backups'/self.rom_digest
                    backup.mkdir(parents=True,exist_ok=True)
                    name=local.name+'.'+str(local_stamp)+'.'+hashlib.sha256(local.read_bytes()).hexdigest()[:16]+'.bak'
                    dest=backup/name
                    if not dest.exists():cloud_atomic(dest,local.read_bytes())
                cloud_atomic(local,data);os.utime(local,ns=(stamp,stamp));imported+=1
                break
        return copied,imported
    def state_file(self,slot=1):
        if type(slot) is not int or not 1<=slot<=10:raise ValueError('Invalid save state slot')
        return self.statepath if slot==1 else self.statepath.with_name(self.statepath.stem+f'.slot{slot}.state')
    def latest_state_slot(self):
        # Compare only the existing ten slots for this exact ROM, not the
        # currently selected slot or state files belonging to other games.
        candidates=[]
        for slot in range(1,11):
            path=self.state_file(slot)
            try:
                if path.is_file():
                    info=path.stat()
                    if info.st_size>0:candidates.append((info.st_mtime_ns,slot))
            except OSError:continue
        return max(candidates)[1] if candidates else None
    def resume_latest_state(self):
        slot=self.latest_state_slot()
        if slot is None:return None
        self.resume_state(slot=slot)
        return slot
    def resume_state(self,slot=1,checkpoint=None):
        # melonDS may initialize its console on the first frame. Run that
        # frame without applying cheats or flushing battery-save memory.
        if not self.cheats_ready:
            self.audio.clear();self.lib.retro_run()
            if self.shutdown:raise RuntimeError('Core shut down during startup')
            self.cheats_ready=True
        if checkpoint is None:self.state(True,slot=slot)
        else:self.state(True,checkpoint=checkpoint)
        self.audio.clear();self.frame=None
        self.last_save=time.monotonic()
    def update_checkpoint(self,token):
        if not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{32}',token):raise ValueError('Invalid update checkpoint')
        return self.statepath.with_name(self.statepath.stem+'.update-'+token+'.state')
    def state(self,load=False,slot=1,checkpoint=None):
        path=self.state_file(slot) if checkpoint is None else self.update_checkpoint(checkpoint)
        if load:
            if not 0<path.stat().st_size<=256*1024*1024:raise RuntimeError('Invalid save state size')
            data=path.read_bytes();buf=C.create_string_buffer(data)
            if not self.lib.retro_unserialize(buf,len(data)):raise RuntimeError('State rejected (may be incompatible with this core version)')
            self.cheats_pending=True
        else:atomic(path,self.capture_state())
    def capture_state(self):
        # Native serialization must stay on the thread owning the running core.
        n=self.lib.retro_serialize_size()
        if not 0<n<=MAX_STATE:raise RuntimeError('Save states unavailable')
        buf=C.create_string_buffer(n)
        if not self.lib.retro_serialize(buf,n):raise RuntimeError('State serialization failed')
        return buf.raw
    def close(self):
        try:
            if self.loaded:
                try:self.save()
                finally:self.lib.retro_unload_game();self.loaded=False
        finally:
            if self.initialized:self.lib.retro_deinit();self.initialized=False
