"""Event-driven Windows microphone selection. All PortAudio changes are serialized."""
import queue
import threading
import time
from array import array
import comtypes
import microphones as mic
from tinyasr_engine import raw16k


def watch_inputs(notify, closing):
    from pycaw.callbacks import MMNotificationClient
    from pycaw.pycaw import AudioUtilities
    signal=threading.Event()

    class Monitor(MMNotificationClient):
        def on_default_device_changed(self,flow,flow_id,role,role_id,device):
            if flow=='eCapture':
                signal.set()

        def on_device_added(self,*args):
            signal.set()

        on_device_removed=on_device_added
        on_device_state_changed=on_device_added

    def snapshot():
        endpoints=enum.EnumAudioEndpoints(1,1)  # capture, active
        ids=frozenset(endpoints.Item(i).GetId() for i in range(endpoints.GetCount()))
        try:
            default=enum.GetDefaultAudioEndpoint(1,0).GetId() if ids else None
        except (OSError,comtypes.COMError):
            default=None
        return ids,default

    comtypes.CoInitializeEx(0)
    try:
        enum=AudioUtilities.GetDeviceEnumerator()
        monitor=Monitor()
        enum.RegisterEndpointNotificationCallback(monitor)
        try:
            last=snapshot()
            while not closing.is_set():
                if not signal.wait(2): continue
                # A Bluetooth transition usually sends several events together.
                if closing.wait(.25): break
                signal.clear()
                current=snapshot()
                if current!=last:
                    last=current
                    notify()
        finally:
            enum.UnregisterEndpointNotificationCallback(monitor)
    finally:
        comtypes.CoUninitialize()


class Capture:
    def __init__(self,owner,callback):
        self.owner=owner
        self.callback=callback
        self.closed=threading.Event()
        self.lock=threading.Lock()

    def stop(self):
        with self.lock:
            if not self.closed.is_set():
                self.closed.set()
                self.owner.commands.put(('end',self))

    close=stop


class Manager:
    def __init__(self,events):
        self.events=events
        self.commands=queue.Queue()
        self.capture=None
        self.stream=None
        self.inputs={}
        self.active=None
        self.failed=set()
        self.generation=0
        self.retry_at=None
        self.closing=threading.Event()

    def launch(self):
        # Transfer PortAudio initialization to the worker before any streams exist.
        if mic.sd._initialized:
            mic.sd._terminate()
        threading.Thread(target=self.run,daemon=True).start()
        threading.Thread(target=self.watch,daemon=True).start()

    def watch(self):
        try:
            watch_inputs(self.refresh,self.closing)
        except Exception:
            # Some restricted Windows profiles deny notification access.
            while not self.closing.wait(5):
                self.commands.put(('probe',None))

    def close(self):
        self.closing.set()
        self.commands.put(('quit',None))

    def refresh(self):
        self.commands.put(('refresh',None))

    def start(self,preferred,callback):
        capture=Capture(self,callback)
        self.commands.put(('begin',(preferred,capture)))
        return capture,16000

    def publish(self):
        names=mic.ordered(self.inputs,'')
        self.events.put(('inputs',(names,self.active)))

    def disconnect(self):
        self.generation+=1
        stream,self.stream=self.stream,None
        self.active=None
        if stream is not None:
            try:
                stream.abort(ignore_errors=True)
            finally:
                stream.close(ignore_errors=True)

    def connect(self):
        capture=self.capture
        if not capture or capture.closed.is_set():
            return
        self.generation+=1
        token=self.generation
        def receive(data,*args):
            if not capture.closed.is_set() and token==self.generation:
                self.commands.put(('data',(token,bytes(data))))
        result=mic.open_input(self.inputs,self.preferred,receive,self.failed,
                              cancelled=capture.closed.is_set)
        if result:
            self.stream,self.rate,self.active=result
            self.last_data=time.monotonic()
            self.publish()

    def rescan(self):
        self.disconnect()
        self.inputs={}
        self.inputs=mic.devices(refresh=True)
        self.publish()
        if self.capture and self.inputs:
            self.connect()

    def deliver(self,token,data):
        if token!=self.generation or not self.capture or not self.stream:
            return
        self.last_data=time.monotonic()
        # The decoder keeps one 16 kHz time base even across device changes.
        if self.rate!=16000:
            data=array('h',(int(x*32768) for x in raw16k(data,self.rate))).tobytes()
        with self.capture.lock:
            if not self.capture.closed.is_set():
                self.capture.callback(data)

    def handle(self,kind,value):
        if kind=='data':
            self.deliver(*value)
        elif kind=='begin':
            self.preferred,self.capture=value
            self.failed.clear()
            if not self.inputs:
                self.rescan()
            else:
                self.connect()
        elif kind=='end' and value is self.capture:
            self.capture=None
            self.disconnect()
            self.publish()
        elif kind=='refresh':
            self.failed.clear()
            self.retry_at=time.monotonic()+1.5
            self.rescan()
        elif kind=='probe' and not self.capture:
            self.rescan()

    def run(self):
        try:
            self.rescan()
        except Exception as exc:
            self.retry_at=time.monotonic()+1.5
            self.events.put(('mic_error',str(exc)))
        while not self.closing.is_set():
            try:
                timeout=.2 if self.stream or self.retry_at else None
                try:
                    self.handle(*self.commands.get(timeout=timeout))
                except queue.Empty:
                    pass
                now=time.monotonic()
                if self.stream and now-self.last_data>1.5:
                    self.failed.add(self.active)
                    self.rescan()
                if self.retry_at and now>=self.retry_at:
                    self.retry_at=None
                    if not self.inputs or (self.capture and (not self.stream or (self.preferred and self.active!=self.preferred))):
                        self.rescan()
            except Exception as exc:
                self.events.put(('mic_error',str(exc)))
                self.retry_at=time.monotonic()+2 if self.capture else None
        self.disconnect()
