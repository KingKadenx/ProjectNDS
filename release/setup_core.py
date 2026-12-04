"""Download the official libretro buildbot artifact once. Existing core is never replaced."""
import io, zipfile, urllib.request, hashlib, sys
from pathlib import Path
root=Path(__file__).resolve().parent
if sys.platform=='win32': platform='windows/x86_64'; name='melondsds_libretro.dll'
elif sys.platform.startswith('linux'): platform='linux/x86_64';name='melondsds_libretro.so'
else:raise SystemExit('Automatic setup supports Windows/Linux x86-64 only.')
if sys.maxsize<2**32:raise SystemExit('64-bit Python required.')
p=root/'cores'/name;p.parent.mkdir(exist_ok=True)
if p.exists():print('Using existing core:',p);raise SystemExit(0)
url=f'https://buildbot.libretro.com/nightly/{platform}/latest/{name}.zip'
print('Downloading:',url,flush=True)
with urllib.request.urlopen(url,timeout=90) as r: data=r.read(64*1024*1024+1)
if len(data)>64*1024*1024:raise RuntimeError('Unexpected download size')
with zipfile.ZipFile(io.BytesIO(data)) as z:
    matches=[x for x in z.namelist() if Path(x).name==name]
    if len(matches)!=1:raise RuntimeError('Unexpected archive contents')
    blob=z.read(matches[0]);p.write_bytes(blob)
(root/'cores'/'download.txt').write_text(url+'\nSHA256 '+hashlib.sha256(blob).hexdigest()+'\n')
print('Installed',p)
