"""Build the self-contained Windows x64 edition and a portable distribution ZIP."""
import ctypes
import hashlib
import importlib.metadata as metadata
import os
from pathlib import Path
import platform
import subprocess
import sys
import zipfile
from branding import VERSION, icon

ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'build'
DIST=ROOT/'dist'/('TinyVoice-'+VERSION+'-Windows-x64')
ASSETS=ROOT/'tinyasr_assets'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def resources():
    BUILD.mkdir(exist_ok=True)
    logo=BUILD/'TinyVoice.ico'
    icon(size=256).save(logo,sizes=[(s,s) for s in (16,20,24,32,40,48,64,128,256)])
    v=VERSION+'.0.0'
    numbers=tuple(map(int,v.split('.')))
    info=BUILD/'version.txt'
    info.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers},prodvers={numbers},mask=63,flags=0,OS=262148,fileType=1,subtype=0,date=(0,0)),
  kids=[StringFileInfo([StringTable('040904B0',[
    StringStruct('FileDescription','Tiny Voice - Offline Dictation'),
    StringStruct('FileVersion','{v}'),StringStruct('ProductName','Tiny Voice'),
    StringStruct('ProductVersion','{VERSION}'),StringStruct('OriginalFilename','TinyVoice.exe'),
    StringStruct('InternalName','TinyVoice')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])""")
    hooks=BUILD/'x64-hooks'
    hooks.mkdir(exist_ok=True)
    (hooks/'hook-sounddevice.py').write_text("""from PyInstaller.utils.hooks import collect_dynamic_libs
binaries=collect_dynamic_libs('_sounddevice_data',search_patterns=['libportaudio64bit*.dll'])
""")
    return logo,info,hooks


def build():
    if sys.platform!='win32' or platform.machine().lower() not in ('amd64','x86_64') or ctypes.sizeof(ctypes.c_void_p)!=8:
        raise RuntimeError('Use 64-bit Python on x64 Windows')
    os.chdir(ROOT)
    logo,info,hooks=resources()
    dll=ASSETS/'bin'/'tinyasr.dll'
    if ctypes.CDLL(str(dll)).tinyasr_version()!=10:
        raise RuntimeError('Unexpected TinyASR ABI')
    args=[sys.executable,'-m','PyInstaller','--onefile','--windowed','--noconfirm',
          '--log-level','WARN','--name','TinyVoice','--specpath',str(BUILD),
          '--distpath',str(DIST),'--icon',str(logo),'--version-file',str(info),
          '--additional-hooks-dir',str(hooks),'--hidden-import','pystray._win32']
    for name in ('requests','keyring','PIL.AvifImagePlugin','PIL.WebPImagePlugin',
                 'PIL._avif','PIL._webp','PIL._imagingft','PIL._imagingcms'):
        args+=['--exclude-module',name]
    files=[(dll,'tinyasr_assets/bin'),(ASSETS/'native'/'LICENSE','tinyasr_assets')]
    for line in (ROOT/'model-sha256.txt').read_text().splitlines():
        if not line.strip(): continue
        expected,filename=line.split()
        if digest(ROOT/filename)!=expected:
            raise RuntimeError('Model hash mismatch: '+filename)
        files.append((ROOT/filename,'tinyasr_assets/models'))
    for path,dest in files:
        args+=['--add-data',str(path)+';'+dest]
    subprocess.run(args+['offline/tiny_voice.py'],check=True)
    package()


def package():
    from PyInstaller.archive.readers import CArchiveReader
    exe=DIST/'TinyVoice.exe'
    archive=CArchiveReader(str(exe))
    names={k.replace(chr(92),'/') for k in archive.toc}
    required={'_sounddevice_data/portaudio-binaries/libportaudio64bit.dll','tinyasr_assets/bin/tinyasr.dll'}
    required.update(line.split()[1] for line in (ROOT/'model-sha256.txt').read_text().splitlines() if line.strip())
    if required-names: raise RuntimeError(str(required-names))
    for line in (ROOT/'model-sha256.txt').read_text().splitlines():
        if line.strip():
            sha,path=line.split()
            if hashlib.sha256(archive.extract(str(Path(path)))).hexdigest()!=sha:
                raise RuntimeError(path)
    output=DIST.parent/(DIST.name+'.zip')
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.write(exe,exe.name)
        z.writestr('SHA256.txt',digest(exe)+'  TinyVoice.exe\n')
        z.write(ROOT/'offline'/'START-HERE-fa.txt','START-HERE-fa.txt')
        z.write(ASSETS/'native'/'LICENSE','licenses/TinyASR.txt')
        z.write(ASSETS/'native'/'README.md','licenses/TinyASR-README.md')
        z.write(Path(sys.base_prefix)/'LICENSE.txt','licenses/Python.txt')
        for name in ('pycaw','psutil','comtypes','pystray','sounddevice','keyboard','pyperclip','Pillow','cffi','six'):
            dist=metadata.distribution(name)
            for f in dist.files or ():
                if f.name.lower().startswith(('license','copying','notice')) and '.dist-info' in str(f):
                    z.write(f.locate(),'licenses/'+name+'/'+f.name)
    output.with_suffix('.sha256').write_text(digest(output)+'  '+output.name+'\n')
    print(output,exe.stat().st_size,output.stat().st_size)


if __name__=='__main__':
    build()
