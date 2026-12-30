"""Physical-key shortcuts; no keyboard-layout / HIToolbox calls."""
import Quartz as Q
import threading

CODES = dict(zip('abcdefghijklmnopqrstuvwxyz', [0,11,8,2,14,3,5,4,34,38,40,37,46,45,31,35,12,15,1,17,32,9,13,7,16,6]))
CODES.update(dict(zip('0123456789',[29,18,19,20,21,23,22,26,28,25])))
CODES.update(space=49, tab=48, enter=36, escape=53, backspace=51, left=123, right=124, down=125, up=126)
CODES.update({f'f{i}': k for i,k in enumerate([122,120,99,118,96,97,98,100,101,109,103,111],1)})
MODS={'ctrl':Q.kCGEventFlagMaskControl,'shift':Q.kCGEventFlagMaskShift,'alt':Q.kCGEventFlagMaskAlternate,'cmd':Q.kCGEventFlagMaskCommand}
NAMES={v:k for k,v in CODES.items()}
ALIASES={'control':'ctrl','command':'cmd','option':'alt','return':'enter','esc':'escape'}
def describe_key(code, flags):
    # A is virtual keycode ZERO; never use truthiness to validate it.
    mods=[name for name,mask in MODS.items() if flags & mask]
    return '+'.join(mods+[NAMES.get(code, f'keycode-{code}')]), '+'.join(mods)

def effective_flags(event_flags):
    # Cocoa may supply a key event with modifiers stripped (e.g. Tk routing).
    # Sample actual modifier key state synchronously, not after queue delivery.
    flags=int(event_flags)
    for source in (Q.kCGEventSourceStateCombinedSessionState, Q.kCGEventSourceStateHIDSystemState):
        try: flags |= int(Q.CGEventSourceFlagsState(source))
        except Exception: pass
        for name, codes in {'ctrl':(59,62),'shift':(56,60),'alt':(58,61),'cmd':(55,54)}.items():
            try:
                if any(Q.CGEventSourceKeyState(source,k) for k in codes): flags |= MODS[name]
            except Exception: pass
    return flags

def listen_granted():
    return bool(Q.CGPreflightListenEventAccess())

def request_listen():
    return bool(Q.CGRequestListenEventAccess())

class LocalRecorder:
    """Foreground-only Cocoa monitor, independent of global input permission."""
    def __init__(self, events):
        self.events=events; self.monitor=None; self.code=None
    def start(self):
        from AppKit import NSEvent, NSEventMaskKeyDown, NSEventMaskKeyUp, NSEventTypeKeyDown
        self.stop()
        def handler(event):
            code=int(event.keyCode())
            if event.type()==NSEventTypeKeyDown:
                if self.code is None:
                    self.code=code
                    combo,mods=describe_key(code,effective_flags(event.modifierFlags()))
                    self.events.put(('local_key_diag',('down',code,combo,mods,True)))
                return None
            if code==self.code:
                combo,mods=describe_key(code,int(event.modifierFlags()))
                self.events.put(('local_key_diag',('up',code,combo,mods,True)))
                return None
            return event
        self.monitor=NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyDown|NSEventMaskKeyUp,handler)
        if self.monitor is None: raise RuntimeError('Could not start local shortcut recorder')
    def stop(self):
        if self.monitor is not None:
            from AppKit import NSEvent
            NSEvent.removeMonitor_(self.monitor)
        self.monitor=None; self.code=None

def parse(hot):
    parts=[ALIASES.get(p.strip().lower(),p.strip().lower()) for p in hot.split('+')]
    keys=[p for p in parts if p not in MODS]
    if len(keys)!=1 or len(set(parts))!=len(parts):
        raise ValueError('Use modifiers and one physical key, e.g. ctrl+shift+space or cmd+f8.')
    mask=0
    for p in parts:
        if p in MODS: mask |= MODS[p]
    key=keys[0]
    if key in CODES: code=CODES[key]
    elif key.startswith('keycode-') and key[8:].isdigit() and 0<=int(key[8:])<=127: code=int(key[8:])
    else: raise ValueError('Unsupported physical key: '+key)
    return code,mask

class MacHotkey:
    """Listen-only event tap on the main run loop. Callback only queues work."""
    def __init__(self, hot, events):
        if threading.current_thread() is not threading.main_thread(): raise RuntimeError('Main thread required')
        self.code,self.mask=parse(hot); self.events=events; self.held=False; self.active=False
        self.tap=None; self.source=None; self.loop=Q.CFRunLoopGetMain(); self.diagnostic=False
    def callback(self, proxy, kind, event, ref):
        if kind in (Q.kCGEventTapDisabledByTimeout,Q.kCGEventTapDisabledByUserInput):
            self.held=False
            if self.diagnostic: self.events.put(('key_diag_error','Event tap disabled; attempting to re-enable.'))
            if self.active: self.active=False; self.events.put(('stop',None))
            if self.tap: Q.CGEventTapEnable(self.tap,True)
            return event
        if kind in (Q.kCGEventKeyDown,Q.kCGEventKeyUp):
            if Q.CGEventGetIntegerValueField(event,Q.kCGKeyboardEventKeycode)==self.code:
                self.held=kind==Q.kCGEventKeyDown
        flags=Q.CGEventGetFlags(event)
        if kind==Q.kCGEventKeyDown: flags=effective_flags(flags)
        if self.diagnostic:
            code=Q.CGEventGetIntegerValueField(event,Q.kCGKeyboardEventKeycode)
            mods=[name for name,mask in MODS.items() if flags & mask]
            name=NAMES.get(code, f'keycode-{code}') if kind in (Q.kCGEventKeyDown,Q.kCGEventKeyUp) else None
            combo='+'.join(mods+[name]) if name else ''
            action='down' if kind==Q.kCGEventKeyDown else 'up' if kind==Q.kCGEventKeyUp else 'modifier'
            self.events.put(('key_diag',(action,code,combo,'+'.join(mods),bool(name))))
            self.held=self.active=False
            return event
        active=self.held and (flags & sum(MODS.values()))==self.mask
        if active!=self.active:
            self.active=active; self.events.put(('start_mac' if active else 'stop',None))
        return event
    def start(self):
        mask=sum(1<<k for k in (Q.kCGEventKeyDown,Q.kCGEventKeyUp,Q.kCGEventFlagsChanged))
        if not listen_granted(): raise RuntimeError("Input Monitoring is not granted. Use Request keyboard access, then restart.")
        self.tap=Q.CGEventTapCreate(Q.kCGSessionEventTap,Q.kCGHeadInsertEventTap,Q.kCGEventTapOptionListenOnly,mask,self.callback,None)
        if self.tap is None: raise RuntimeError('Keyboard access unavailable. Grant Input Monitoring and Accessibility to GeminiVoice, then restart.')
        self.source=Q.CFMachPortCreateRunLoopSource(None,self.tap,0)
        if self.source is None: self.stop(); raise RuntimeError("Could not create keyboard event source")
        Q.CFRunLoopAddSource(self.loop,self.source,Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(self.tap,True)
    def stop(self):
        if self.tap: Q.CGEventTapEnable(self.tap,False)
        if self.source: Q.CFRunLoopRemoveSource(self.loop,self.source,Q.kCFRunLoopCommonModes)
        if self.tap: Q.CFMachPortInvalidate(self.tap)
        self.tap=self.source=None
        if self.active: self.events.put(('stop',None))
        self.active=self.held=False

def paste():
    if threading.current_thread() is not threading.main_thread(): raise RuntimeError('Main thread required')
    for down in (True,False):
        event=Q.CGEventCreateKeyboardEvent(None,CODES['v'],down)
        if event is None: raise RuntimeError('Cannot create paste event; use Command+V.')
        Q.CGEventSetFlags(event,Q.kCGEventFlagMaskCommand)
        Q.CGEventPost(Q.kCGHIDEventTap,event)


def permissions():
    result=[]
    for label,fn in [('Input Monitoring','CGPreflightListenEventAccess'),('Accessibility / paste','CGPreflightPostEventAccess')]:
        try: result.append(label+': '+('granted' if getattr(Q,fn)() else 'not granted'))
        except Exception: result.append(label+': unknown')
    return ' | '.join(result)
