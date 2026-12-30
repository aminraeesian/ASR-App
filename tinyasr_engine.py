"""Local TinyASR engine. Audio never leaves this module's process."""
import ctypes as C
import gzip
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path
from array import array
from urllib.request import urlopen
from tinyasr_catalog import LANGUAGES, DEFAULT_LANGUAGES

CODE_REV = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
MODEL_REV = CODE_REV
PACKS = {"fa": "fa.tzf", "en": "en-ru-uk.tzf"}
VAD = "silero_vad.onnx"
LID = "tinylid.bin"
LIB = "tinyasr.dll" if sys.platform == "win32" else "libtinyasr.dylib" if sys.platform == "darwin" else "libtinyasr.so"
LOCK = threading.RLock()
ASSETS=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))/"tinyasr_assets"
SOURCE_URL=f"https://raw.githubusercontent.com/dkaraush/tinyasr/{CODE_REV}/models/"

def required(language):
    if language == "Auto": return [VAD, LID, *PACKS.values()]
    if language in LANGUAGES: return [VAD, LANGUAGES[language][1]]
    raise ValueError("Select a supported TinyASR language.")

def bundled(language):
    return all((ASSETS/"models"/(f+".gz")).is_file() for f in required(language))

def installed(root,language):
    p=folder(root)
    return all((p/f).is_file() and (p/f).stat().st_size>0 for f in required(language))

def extract_model(name,p,status,allow_download):
    dst=p/name
    if dst.is_file() and dst.stat().st_size>0: return
    local=ASSETS/"models"/(name+".gz")
    tmp=p/(name+".tmp")
    try:
        if local.is_file():
            status("Installing bundled "+name+"…")
            with gzip.open(local,"rb") as stream,tmp.open("wb") as out: shutil.copyfileobj(stream,out)
        else:
            if not allow_download: raise RuntimeError("This language is not bundled. Select Download language to install it.")
            status("Downloading "+name+"…")
            with urlopen(SOURCE_URL+name+".gz",timeout=60) as response,gzip.GzipFile(fileobj=response) as stream,tmp.open("wb") as out: shutil.copyfileobj(stream,out)
        if not tmp.stat().st_size: raise RuntimeError("Empty model file")
        os.replace(tmp,dst)
    finally: tmp.unlink(missing_ok=True)

def folder(root):
    return Path(root) / "tinyasr" / (CODE_REV[:8] + "-" + MODEL_REV[:8])

def ready(root, language):
    p = folder(root)
    return all((p / f).is_file() and (p / f).stat().st_size > 0 for f in [LIB, *required(language)])

def executable(name):
    p = shutil.which(name)
    if not p and name == "cargo":
        candidate = Path.home()/".cargo"/"bin"/("cargo.exe" if os.name == "nt" else "cargo")
        if candidate.is_file(): p = str(candidate)
    if not p:
        raise RuntimeError(f"{name} is required for first-time TinyASR setup. Install Rust (rustup.rs); on macOS install Xcode Command Line Tools; on Windows install Visual Studio C++ Build Tools.")
    return p

def run(args, cwd):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    result = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **options)
    if result.returncode:
        raise RuntimeError("TinyASR setup failed:\n" + result.stdout[-2500:])

def install(root, language, status=lambda _: None, allow_download=False):
    """First-time setup uses included source and models. Network only on explicit download."""
    with LOCK:
        p=folder(root); p.mkdir(parents=True,exist_ok=True)
        if not (p/LIB).is_file():
            prebuilt=ASSETS/"bin"/LIB
            if prebuilt.is_file():
                status("Installing prebuilt TinyASR engine…")
                shutil.copyfile(prebuilt,p/(LIB+".tmp"))
                os.replace(p/(LIB+".tmp"),p/LIB)
            elif sys.platform=="win32":
                raise RuntimeError("Prebuilt Windows TinyASR engine missing. Download the Windows runtime artifact from GitHub Actions and extract it into the project folder.")
        if not (p/LIB).is_file():
            cargo=executable("cargo")
            status("Building included native TinyASR engine (offline)…")
            with tempfile.TemporaryDirectory() as tmp:
                repo=Path(tmp)/"native"
                shutil.copytree(ASSETS/"native",repo)
                manifest=repo/"Cargo.toml"
                source=manifest.read_text(encoding="utf-8")
                old='crate-type = ["rlib", "staticlib"]'
                if old not in source: raise RuntimeError("Unexpected TinyASR manifest.")
                manifest.write_text(source.replace(old,'crate-type = ["cdylib"]'),encoding="utf-8")
                run([cargo,"build","--offline","--release","--features","c-api"],repo)
                lib=repo/"target"/"release"/LIB
                if not lib.is_file(): raise RuntimeError("Native library was not produced.")
                shutil.copyfile(lib,p/(LIB+".tmp")); os.replace(p/(LIB+".tmp"),p/LIB)
        # All default modes become ready without downloading models.
        for name in dict.fromkeys(f for mode in DEFAULT_LANGUAGES for f in required(mode)):
            extract_model(name,p,status,False)
        for name in required(language):
            extract_model(name,p,status,allow_download)
        native=Native(p)
        pairs=[(code,PACKS[code]) for code in ("fa","en")] if language=="Auto" else [LANGUAGES[language]]
        for code,pack in pairs:
            model=native.load(code,pack)
            native.lib.tinyasr_free(model)
        if language=="Auto":
            lid=native.load_lid(); native.lib.tinylid_free(lid)
        status("TinyASR ready. Offline transcription needs no internet.")

def pcm16k(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        if w.getnchannels()!=1 or w.getsampwidth()!=2: raise ValueError("Expected mono 16-bit PCM WAV.")
        rate = w.getframerate()
        data = array("h", w.readframes(w.getnframes()))
    if sys.byteorder != "little": data.byteswap()
    if not data: return array("f")
    if rate == 16000: return array("f",(x/32768 for x in data))
    # Fractional area averaging when downsampling; interpolation when upsampling.
    step = rate/16000
    n = max(1, int(len(data)/step))
    out = array("f")
    for i in range(n):
        a = i*step
        if step >= 1:
            b=min((i+1)*step,len(data)); j=int(a); total=0.
            while j < b:
                total += data[j]*(min(b,j+1)-max(a,j)); j+=1
            out.append(total/max(b-a,1e-9)/32768)
        else:
            j=min(int(a),len(data)-1); k=min(j+1,len(data)-1)
            out.append((data[j]*(1-(a-j))+data[k]*(a-j))/32768)
    return out

def words_text(words):
    text=""
    for word in words:
        value=word.get("text","")
        if not value: continue
        if text and not word.get("join",False) and not value[0].isspace() and not text[-1].isspace() and value[0] not in ".,!?;:،؛؟)]}":
            text+=" "
        text+=value
    return text.strip()

class Native:
    def __init__(self, p):
        self.p=p
        self.lib=C.CDLL(str(p/LIB))
        P,S,U,F,B = C.c_void_p,C.c_size_t,C.c_uint32,C.POINTER(C.c_float),C.c_char_p
        def sig(name,restype,*args):
            f=getattr(self.lib,name); f.restype=restype; f.argtypes=list(args)
        sig("tinyasr_version",U)
        if self.lib.tinyasr_version()!=10: raise RuntimeError("Unsupported TinyASR native ABI.")
        sig("tinyasr_load_file",P,B,B,P,S)
        sig("tinyasr_free",None,P)
        sig("tinyasr_set_threads",None,P,U)
        sig("tinyasr_file_new",P,P,B,U,P,S)
        sig("tinyasr_file_push",None,P,F,S)
        sig("tinyasr_file_next",B,P)
        sig("tinyasr_file_finish",None,P)
        sig("tinyasr_file_free",None,P)
        sig("tinylid_load",P,P,S)
        sig("tinylid_free",None,P)
        sig("tinylid_set_vad",C.c_int32,P,P,S)
        sig("tinylid_detect",C.c_int32,P,F,S,B,P,S,F)
    def load(self,code,pack=None):
        err=C.create_string_buffer(1024)
        p=self.lib.tinyasr_load_file(str(self.p/(pack or PACKS[code])).encode("utf-8"),str(self.p/VAD).encode("utf-8"),err,len(err))
        if not p: raise RuntimeError("TinyASR model: "+err.value.decode("utf-8","replace"))
        self.lib.tinyasr_set_threads(p,min(4,os.cpu_count() or 1))
        return p
    def load_lid(self):
        raw=(self.p/LID).read_bytes()
        lid=self.lib.tinylid_load(raw,len(raw))
        if not lid: raise RuntimeError("Invalid TinyASR language detection model.")
        vad=(self.p/VAD).read_bytes()
        if self.lib.tinylid_set_vad(lid,vad,len(vad))!=0:
            self.lib.tinylid_free(lid); raise RuntimeError("Invalid TinyASR VAD.")
        return lid
    def recognize(self,audio,language):
        samples=pcm16k(audio)
        if not samples: return ""
        data=(C.c_float*len(samples)).from_buffer(samples)
        if language=="Auto":
            lid=self.load_lid()
            try:
                output=C.create_string_buffer(32)
                if self.lib.tinylid_detect(lid,data,len(data),b"fa,en",output,len(output),None)!=1: return ""
                code=output.value.decode("ascii")
            finally: self.lib.tinylid_free(lid)
        else: code,pack=LANGUAGES[language]
        if language=="Auto": pack=PACKS[code]
        model=self.load(code,pack)
        handle=None
        try:
            err=C.create_string_buffer(1024)
            handle=self.lib.tinyasr_file_new(model,code.encode("ascii"),4,err,len(err))
            if not handle: raise RuntimeError(err.value.decode("utf-8","replace"))
            words=[]
            def drain():
                while True:
                    raw=self.lib.tinyasr_file_next(handle)
                    if not raw: break
                    words.extend(json.loads(raw))
            for i in range(0,len(data),16000):
                ptr=C.cast(C.byref(data,i*C.sizeof(C.c_float)),C.POINTER(C.c_float))
                self.lib.tinyasr_file_push(handle,ptr,min(16000,len(data)-i))
                drain()
            self.lib.tinyasr_file_finish(handle); drain()
            return words_text(words)
        finally:
            if handle: self.lib.tinyasr_file_free(handle)
            self.lib.tinyasr_free(model)

def transcribe(root, audio, language):
    if not ready(root,language):
        raise RuntimeError("Offline engine/model not installed. Open settings and click Install Offline.")
    with LOCK:
        result=Native(folder(root)).recognize(audio,language)
    if not result: raise RuntimeError("No speech recognized by TinyASR.")
    return result
