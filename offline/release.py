"""Build the self-contained Windows x64 edition and the single-file portable edition."""
import ctypes
import hashlib
import importlib.metadata as metadata
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from branding import VERSION, icon

ROOT=Path(__file__).resolve().parents[1]
DIST=ROOT/'dist'
ASSETS=ROOT/'tinyasr_assets'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def resources(BUILD,name):
    BUILD.mkdir(parents=True,exist_ok=True)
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
    StringStruct('ProductVersion','{VERSION}'),StringStruct('OriginalFilename','{name}.exe'),
    StringStruct('InternalName','{name}')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])""")
    hooks=BUILD/'x64-hooks'
    hooks.mkdir(exist_ok=True)
    (hooks/'hook-sounddevice.py').write_text("""from PyInstaller.utils.hooks import collect_dynamic_libs
binaries=collect_dynamic_libs('_sounddevice_data',search_patterns=['libportaudio64bit*.dll'])
""")
    return logo,info,hooks


def build(BUILD,portable):
    if sys.platform!='win32' or platform.machine().lower() not in ('amd64','x86_64') or ctypes.sizeof(ctypes.c_void_p)!=8:
        raise RuntimeError('Use 64-bit Python on x64 Windows')
    os.chdir(ROOT)
    name='TinyVoice-Portable' if portable else 'TinyVoice'
    logo,info,hooks=resources(BUILD,name)
    dll=ASSETS/'bin'/'tinyasr.dll'
    if ctypes.CDLL(str(dll)).tinyasr_version()!=10:
        raise RuntimeError('Unexpected TinyASR ABI')
    args=[sys.executable,'-m','PyInstaller','--onefile','--windowed','--noconfirm',
          '--log-level','WARN','--name',name,'--workpath',str(BUILD/'work'),'--specpath',str(BUILD),
          '--distpath',str(BUILD),'--icon',str(logo),'--version-file',str(info),
          '--additional-hooks-dir',str(hooks),'--hidden-import','pystray._win32']
    if portable:
        hook=BUILD/'portable.py'
        hook.write_text('import sys\nsys.tinyvoice_portable = True\n',encoding='ascii')
        args+=['--runtime-hook',str(hook)]
    for module in ('requests','keyring','PIL.AvifImagePlugin','PIL.WebPImagePlugin',
                   'PIL._avif','PIL._webp','PIL._imagingft','PIL._imagingcms'):
        args+=['--exclude-module',module]
    files=[(dll,'tinyasr_assets/bin'),(ASSETS/'native'/'LICENSE','tinyasr_assets'),
           (ASSETS/'native'/'README.md','licenses/TinyASR'),
           (Path(sys.base_prefix)/'LICENSE.txt','licenses/Python'),
           (ROOT/'offline'/'START-HERE-fa.txt','docs')]
    for package in ('pycaw','psutil','comtypes','pystray','sounddevice','keyboard','pyperclip','Pillow','cffi','six'):
        dist=metadata.distribution(package)
        for f in dist.files or ():
            if f.name.lower().startswith(('license','copying','notice')) and '.dist-info' in str(f):
                files.append((f.locate(),'licenses/'+package))
    for line in (ROOT/'model-sha256.txt').read_text().splitlines():
        if not line.strip(): continue
        expected,filename=line.split()
        if digest(ROOT/filename)!=expected:
            raise RuntimeError('Model hash mismatch: '+filename)
        files.append((ROOT/filename,'tinyasr_assets/models'))
    for path,dest in files:
        args+=['--add-data',str(path)+';'+dest]
    subprocess.run(args+['offline/tiny_voice.py'],check=True)
    return verify(BUILD/(name+".exe"),portable)


def verify(exe,portable):
    from PyInstaller.archive.readers import CArchiveReader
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
    if ('portable' in names)!=portable:
        raise RuntimeError('Portable startup hook mismatch')
    print(exe.name,exe.stat().st_size,digest(exe))
    return exe


if __name__=='__main__':
    DIST.mkdir(exist_ok=True)
    workspace=ROOT/'build'
    workspace.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=workspace) as tmp:
        outputs=[build(Path(tmp)/edition,flag) for edition,flag in [('standard',False),('portable',True)]]
        for exe in outputs:
            exe.replace(DIST/exe.name)
