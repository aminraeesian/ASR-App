"""Local TinyASR engine. Audio never leaves this module's process."""
import ctypes as C
import gzip
import io
import json
import math
import os
import shutil
import sys
import threading
import wave
from contextlib import contextmanager
from pathlib import Path
from array import array
from tinyasr_catalog import LANGUAGES, DEFAULT_LANGUAGES

CODE_REV = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
MODEL_REV = CODE_REV
PACKS = {"fa": "fa.tzf", "en": "en-ru-uk.tzf"}
VAD = "silero_vad.onnx"
LID = "tinylid.bin"
LIB = "tinyasr.dll" if sys.platform == "win32" else "libtinyasr.dylib" if sys.platform == "darwin" else "libtinyasr.so"
LOCK = threading.RLock()
MODEL_IDLE_SECONDS = 10 * 60
ASSETS=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parents[1]))/"tinyasr_assets"

def required(language):
    if language == "Auto": return [VAD, LID, *PACKS.values()]
    if language in LANGUAGES: return [VAD, LANGUAGES[language][1]]
    raise ValueError("Select a supported TinyASR language.")

def extract_model(name,p,status):
    dst=p/name
    if dst.is_file() and dst.stat().st_size>0: return
    local=ASSETS/"models"/(name+".gz")
    tmp=p/(name+".tmp")
    try:
        if local.is_file():
            status("Installing bundled "+name+"…")
            with gzip.open(local,"rb") as stream,tmp.open("wb") as out: shutil.copyfileobj(stream,out)
        else:
            raise FileNotFoundError(local)
        if not tmp.stat().st_size: raise RuntimeError("Empty model file")
        os.replace(tmp,dst)
    finally: tmp.unlink(missing_ok=True)

def folder(root):
    return Path(root) / "tinyasr" / (CODE_REV[:8] + "-" + MODEL_REV[:8])

def ready(root, language):
    p = folder(root)
    return all((p / f).is_file() and (p / f).stat().st_size > 0 for f in [LIB, *required(language)])


def install(root, language, status=lambda _: None):
    with LOCK:
        p=folder(root)
        p.mkdir(parents=True,exist_ok=True)
        if not (p/LIB).is_file():
            shutil.copyfile(ASSETS/'bin'/LIB,p/(LIB+'.tmp'))
            os.replace(p/(LIB+'.tmp'),p/LIB)
        for name in dict.fromkeys(f for mode in DEFAULT_LANGUAGES for f in required(mode)):
            extract_model(name,p,status)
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
        return raw16k(w.readframes(w.getnframes()),rate)

def raw16k(raw,rate):
    data = array("h",raw)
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
        sig("tinyasr_session_new",P,P,B,P,U,C.c_int,P,S)
        sig("tinyasr_session_push",B,P,F,S)
        sig("tinyasr_session_finish",B,P)
        sig("tinyasr_session_free",None,P)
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
    def recognize(self,audio,language,cache=None):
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
        model=cache.model(self,code,pack) if cache else self.load(code,pack)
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
            if not cache: self.lib.tinyasr_free(model)


class _ModelCache:
    """Own one native model. Sessions and input audio remain per recording."""
    def __init__(self):
        self.owner = self.handle = self.key = self.timer = None

    def _clear(self):
        if self.handle:
            self.owner.lib.tinyasr_free(self.handle)
        self.owner = self.handle = self.key = None

    def model(self, native, code, pack):
        # Called under use()'s lock, before creating a session.
        key = (native.p, code, pack)
        if self.key != key:
            self._clear()
            self.handle = native.load(code, pack)
            self.owner, self.key = native, key
        return self.handle

    def _expire(self):
        with LOCK:
            # A cancelled timer may already have been waiting for the lock.
            if self.timer is threading.current_thread():
                self.timer = None
                self._clear()

    @contextmanager
    def use(self, root):
        with LOCK:
            if self.timer is not None:
                self.timer.cancel()
                self.timer = None
            try:
                path = folder(root)
                if self.owner and self.owner.p != path:
                    self._clear()
                yield self.owner or Native(path)
            finally:
                if self.handle:
                    self.timer = threading.Timer(MODEL_IDLE_SECONDS, self._expire)
                    self.timer.daemon = True
                    self.timer.start()


_cache = _ModelCache()

def transcribe(root, audio, language):
    if not ready(root,language):
        raise RuntimeError("Offline engine/model not installed. Open settings and click Install Offline.")
    with _cache.use(root) as native:
        result=native.recognize(audio,language,_cache)
    if not result: raise RuntimeError("No speech recognized by TinyASR.")
    return result

class LiveText:
    """Only append stable words. Never backspace over text in another application."""
    def __init__(self, emit):
        self.emit = emit
        self.committed = []
        self.previous = []
        self.sent = []
        self.output = ""

    def update(self, events):
        for event in events:
            if event["type"] == "partial":
                words = event["open"] + event["tail"]
                stable = 0
                for old, new in zip(self.previous, words[:-1]):
                    if old["text"] != new["text"]:
                        break
                    stable += 1
                # A word with two successors need not wait for another
                # 320 ms native pass. Keep the uncertain tail out of the field.
                stable = max(stable, len(words)-2)
                self.previous = words
                self.append(words[:stable])
            elif event["type"] == "commit":
                words = event["words"]
                self.append(words)
                self.committed.extend(words)
                self.previous = []
                self.sent = []

    def append(self, words):
        # Align the last typed word if the full-context pass changed tokenization.
        index = len(self.sent)
        if self.sent:
            last = self.sent[-1]["text"].casefold().rstrip(".,!?،؟")
            matches = [i+1 for i,w in enumerate(words)
                       if abs(i+1-index)<=3 and w["text"].casefold().rstrip(".,!?،؟")==last]
            if matches:
                index = min(matches,key=lambda n:abs(n-index))
        if index >= len(words):
            return
        prefix = [{"text":self.output}] if self.output else []
        text = words_text(prefix + words[index:])
        if len(text)>len(self.output):
            self.emit(text[len(self.output):])
            self.output = text
        self.sent = words[:]


def audio_blocks(source,rate):
    pending = bytearray()
    size = 2*(rate//25)  # 40 ms, one native frame
    for raw in iter(source.get,None):
        pending.extend(raw)
        while len(pending)>=size:
            yield raw16k(pending[:size],rate)
            del pending[:size]
    if pending:
        yield raw16k(pending,rate)
    yield array("f",[0])*4000


def auto_start(native, blocks):
    """Prepare a likely model during capture. Confirm the language before typing."""
    from itertools import chain
    lib = native.lib
    lid = native.load_lid()
    initial = array("f")
    output = C.create_string_buffer(32)
    confidence = C.c_float()
    candidate = None
    prepared = None
    threshold = 7680  # 480 ms

    def detect():
        ptr = (C.c_float*len(initial)).from_buffer(initial)
        result = lib.tinylid_detect(lid,ptr,len(initial),b"fa,en",output,len(output),
                                   C.byref(confidence))
        return output.value.decode("ascii") if result == 1 else None

    try:
        for block in blocks:
            initial.extend(block)
            if len(initial)<threshold:
                continue
            code = detect()
            if code and (len(initial)>=25600 or
                         (code==candidate and confidence.value>=0.60)):
                break
            if code and prepared is None:
                # The audio callback keeps filling the queue during this load.
                prepared = _cache.model(native,code,PACKS[code])
                candidate = code
            threshold += 2560 if len(initial)<25600 else 7680
        else:
            code = detect()
            if not code:
                raise RuntimeError("No speech detected.")
        prepared = _cache.model(native,code,PACKS[code])
        return code,prepared,chain([initial],blocks)
    finally:
        lib.tinylid_free(lid)


def live(root,source,rate,language,emit):
    with _cache.use(root) as native:
        lib = native.lib
        blocks = audio_blocks(source,rate)
        if language=="Auto":
            code,model,blocks = auto_start(native,blocks)
        else:
            code,pack = LANGUAGES[language]
            model = _cache.model(native,code,pack)
        session = None
        text = LiveText(emit)
        try:
            err = C.create_string_buffer(1024)
            session = lib.tinyasr_session_new(model,code.encode(),None,4,0,err,len(err))
            if not session: raise RuntimeError(err.value.decode("utf8","replace"))
            for block in blocks:
                ptr = (C.c_float*len(block)).from_buffer(block)
                text.update(json.loads(lib.tinyasr_session_push(session,ptr,len(block))))
            text.update(json.loads(lib.tinyasr_session_finish(session)))
            result = words_text(text.committed) or text.output
            if not result: raise RuntimeError("No speech recognized by TinyASR.")
            return result
        finally:
            if session: lib.tinyasr_session_free(session)
