import os, sys, io, wave, json, threading, queue, time, ctypes, math, struct
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
import sounddevice as sd, pyperclip
import tinyasr_engine
from tinyasr_catalog import DEFAULT_LANGUAGES
MAC=sys.platform=='darwin'
if MAC:
    from mac_keyboard import MacHotkey, parse as mac_keys, paste as mac_paste, permissions as mac_permissions, LocalRecorder, request_listen, listen_granted
    from AppKit import NSWorkspace, NSScreen, NSStatusBar, NSVariableStatusItemLength, NSMenu, NSMenuItem, NSApplication
    from Foundation import NSObject, NSUserNotification, NSUserNotificationCenter
    import plistlib
else:
    import keyboard, winreg, pystray
from PIL import Image, ImageDraw

APP='Tiny Voice'; ROOT=(Path.home()/'Library'/'Application Support' if MAC else Path(os.environ['APPDATA']))/'TinyVoice'; ROOT.mkdir(parents=True,exist_ok=True)
CFG=ROOT/'settings.json'
DEFAULT=dict(hotkey='ctrl+space', language='Persian', autostart=False, overlay=True)
try: settings={**DEFAULT,**json.loads(CFG.read_text(encoding='utf-8'))}
except Exception: settings=DEFAULT.copy()
def foreground():
    if MAC:
        app=NSWorkspace.sharedWorkspace().frontmostApplication()
        return app.processIdentifier() if app else None
    return ctypes.windll.user32.GetForegroundWindow()

def paste():
    if MAC:
        mac_paste()
    else: keyboard.send('ctrl+v')

class MacTray:
    def __init__(self, events):
        self.events=events
        class Target(NSObject):
            def show_(self, sender): events.put(('show',None))
            def quit_(self, sender): events.put(('quit',None))
        self.target=Target.alloc().init()
        self.item=NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self.item.button().setTitle_('TV')
        menu=NSMenu.alloc().init()
        for title,action in [('Settings','show:'),('Quit','quit:')]:
            item=NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title,action,''); item.setTarget_(self.target); menu.addItem_(item)
        self.item.setMenu_(menu)
    def stop(self): NSStatusBar.systemStatusBar().removeStatusItem_(self.item)
    def notify(self,text,title):
        n=NSUserNotification.alloc().init(); n.setTitle_(title); n.setInformativeText_(text); NSUserNotificationCenter.defaultUserNotificationCenter().deliverNotification_(n)

def mac_autostart(enabled):
    path=Path.home()/'Library'/'LaunchAgents'/'com.tinyvoice.app.plist'
    if not enabled:
        path.unlink(missing_ok=True); return
    if getattr(sys,'frozen',False):
        bundle=next((p for p in Path(sys.executable).parents if p.suffix=='.app'),None)
        args=['/usr/bin/open','-a',str(bundle),'--args','--minimized'] if bundle else [sys.executable,'--minimized']
    else: args=[sys.executable,str(Path(__file__).resolve()),'--minimized']
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(plistlib.dumps({'Label':'com.tinyvoice.app','ProgramArguments':args,'RunAtLoad':True}))

class App:
    def __init__(self):
        self.root=tk.Tk(); self.root.title(APP+' 2.1'); self.root.geometry('660x570'); self.root.minsize(520,460)
        self.events=queue.Queue(); self.lock=threading.Lock(); self.recording=False; self.busy=False; self.stream=None; self.frames=[]; self.hook=None; self.target=0; self.pressed=False; self.level=0.0; self.started=0; self.stop_timer=None; self.overlay_mode=None
        self.last_detected=None; self.diag_mode=None; self.diag_timer=None; self.diag_candidate=None; self.diag_count=0; self.diag_matches=0; self.diag_down=False; self.diag_suppress_until=time.monotonic(); self.hook_ok=False
        self.local_recorder=LocalRecorder(self.events) if MAC else None
        self.diag_letter_count=0
        f=ttk.Frame(self.root,padding=20); f.pack(fill='both',expand=True)
        ttk.Label(f,text=APP,font=('Segoe UI',22,'bold')).pack(anchor='w')
        ttk.Label(f,text='Offline dictation with TinyASR  •  Audio stays on this device').pack(anchor='w',pady=(0,15))
        self.vars={k:tk.StringVar(value=settings[k]) for k in ('hotkey','language')}
        for label,k in [('Push-to-talk shortcut','hotkey'),('Language','language')]:
            ttk.Label(f,text=label).pack(anchor='w')
            if k=='language':
                w=ttk.Combobox(f,textvariable=self.vars[k],values=self.languages(),state='readonly')
                w.bind('<<ComboboxSelected>>',lambda e:self.language_status())
                w.bind('<FocusOut>',lambda e:self.language_status())
            elif k=='hotkey':
                w=ttk.Frame(f)
                ttk.Entry(w,textvariable=self.vars[k],state='readonly',width=23).pack(side='left',fill='x',expand=True)
                ttk.Button(w,text='Record Hotkey',command=lambda:self.begin_diag('record')).pack(side='left',padx=3)
                ttk.Button(w,text='Test Hotkey',command=lambda:self.begin_diag('test')).pack(side='left')
            w.pack(fill='x',pady=(2,8))
        row=ttk.Frame(f); row.pack(fill='x',pady=(0,8))
        self.lang_status=tk.StringVar(value='')
        ttk.Label(row,textvariable=self.lang_status).pack(side='left')
        diag=ttk.LabelFrame(f,text='Keyboard diagnostics (local only)',padding=8); diag.pack(fill='x',pady=(0,8))
        self.diag_status=tk.StringVar(value='Press Record Hotkey or Test Hotkey. No audio is recorded in these modes.')
        ttk.Label(diag,textvariable=self.diag_status,wraplength=600).pack(anchor='w',fill='x')
        self.diag_detail=tk.StringVar(value=''); ttk.Label(diag,textvariable=self.diag_detail,wraplength=600).pack(anchor='w',fill='x')
        dr=ttk.Frame(diag); dr.pack(fill='x'); ttk.Button(dr,text='Use detected key',command=self.use_detected).pack(side='left',padx=3); ttk.Button(dr,text='Stop / Cancel',command=self.cancel_diag).pack(side='left'); ttk.Button(dr,text='Reconnect keyboard',command=self.reconnect).pack(side='left',padx=5)
        if MAC: ttk.Button(diag,text='Request keyboard access',command=self.request_keyboard).pack(anchor='w',pady=3)
        self.auto=tk.BooleanVar(value=settings['autostart'])
        ttk.Checkbutton(f,text='Start at login (minimized)',variable=self.auto).pack(anchor='w')
        self.overlay_enabled=tk.BooleanVar(value=settings['overlay']); ttk.Checkbutton(f,text='Show recording overlay',variable=self.overlay_enabled).pack(anchor='w')
        self.init_overlay()
        b=ttk.Frame(f); b.pack(fill='x',pady=12)
        for label,fn in [('Save',self.save),('Test microphone',self.test),('Hide to tray',self.root.withdraw)]:
            button=ttk.Button(b,text=label,command=fn); button.pack(side='left',padx=2)
        self.status=tk.StringVar(value='Hold '+settings['hotkey']+' to dictate.'); ttk.Label(f,textvariable=self.status,wraplength=510).pack(anchor='w')
        self.root.protocol('WM_DELETE_WINDOW',self.root.withdraw); self.root.after(80,self.poll)
        img=Image.new('RGB',(64,64),'#087c71'); d=ImageDraw.Draw(img); d.rounded_rectangle((23,9,41,39),radius=9,fill='white'); d.arc((16,17,48,48),0,180,fill='white',width=4); d.line((32,48,32,56),fill='white',width=4)
        if MAC: self.tray=MacTray(self.events)
        else:
            self.tray=pystray.Icon(APP,img,APP,pystray.Menu(pystray.MenuItem('Settings',lambda *_:self.events.put(('show',None)),default=True),pystray.MenuItem('Quit',lambda *_:self.events.put(('quit',None)))))
            threading.Thread(target=self.tray.run,daemon=True).start()
        self.language_status()
        self.bind()
        if not all(tinyasr_engine.ready(ROOT,l) for l in DEFAULT_LANGUAGES):
            self.busy=True
            self.status.set('Preparing bundled speech models…')
            self.worker(lambda:tinyasr_engine.install(ROOT,settings['language']),'installed')
        if '--minimized' in sys.argv: self.root.withdraw()
    def languages(self):
        return DEFAULT_LANGUAGES
    def language_status(self):
        language=self.vars['language'].get()
        self.lang_status.set('Ready offline' if tinyasr_engine.ready(ROOT,language) else 'Local models unavailable')
    def init_overlay(self):
        self.overlay=tk.Toplevel(self.root); self.overlay.withdraw()
        self.overlay.overrideredirect(True); self.overlay.attributes('-topmost',True)
        if MAC:
            try: self.overlay.tk.call('::tk::unsupported::MacWindowStyle','style',self.overlay._w,'help','noActivates')
            except tk.TclError: pass
        self.overlay.configure(bg='#171b25' if MAC else '#ff00ff')
        if not MAC: self.overlay.attributes('-transparentcolor','#ff00ff')
        self.canvas=tk.Canvas(self.overlay,width=290,height=64,bg='#171b25' if MAC else '#ff00ff',highlightthickness=0)
        self.canvas.pack()
        self.root.after(45,self.animate_overlay)
    def show_overlay(self,mode):
        self.overlay_mode=mode
        if not settings['overlay']: return
        if MAC:
            screen=NSScreen.mainScreen(); frame=screen.visibleFrame(); full=screen.frame()
            x=int(frame.origin.x+(frame.size.width-290)/2); y=int(full.size.height-frame.origin.y-84)
            self.overlay.geometry(f'290x64{x:+d}{y:+d}'); self.overlay.deiconify(); return
        # Position above the taskbar, on the primary display.
        from ctypes import wintypes
        rect=wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030,0,ctypes.byref(rect),0):
            x=rect.left+(rect.right-rect.left-290)//2; y=rect.bottom-84
        else: x=(self.root.winfo_screenwidth()-290)//2; y=self.root.winfo_screenheight()-120
        self.overlay.geometry(f'290x64{x:+d}{y:+d}')
        self.overlay.update_idletasks()
        u=ctypes.windll.user32
        hwnd=u.GetParent(self.overlay.winfo_id()) or self.overlay.winfo_id()
        # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT
        u.SetWindowLongW(hwnd,-20,u.GetWindowLongW(hwnd,-20)|0x08000000|0x80|0x20)
        # Show without activation; Tk's deiconify can otherwise steal input focus.
        self.overlay.deiconify()
        u.ShowWindow(hwnd,4)
        u.SetWindowPos(hwnd,-1,0,0,0,0,0x0001|0x0002|0x0010)
    def hide_overlay(self):
        self.overlay_mode=None; self.overlay.withdraw()
    def animate_overlay(self):
        if self.overlay_mode and settings['overlay']:
            c=self.canvas; c.delete('all'); t=time.monotonic()
            c.create_oval(1,1,63,63,fill='#171b25',outline=''); c.create_rectangle(32,1,258,63,fill='#171b25',outline=''); c.create_oval(227,1,289,63,fill='#171b25',outline='')
            recording=self.overlay_mode=='recording'
            c.create_oval(18,27,28,37,fill='#ff5366' if recording else '#86b7ff',outline='')
            for i in range(13):
                amp=(3+min(1,self.level*5)*18*(0.35+0.65*abs(math.sin(t*12+i*.83)))) if recording else (3+11*(.5+.5*math.sin(t*8-i*.65)))
                x=43+i*7; c.create_line(x,32-amp,x,32+amp,fill='#fb7185' if recording else '#86b7ff',width=3,capstyle='round')
            c.create_text(153,23,text='Recording' if recording else 'Processing',anchor='w',fill='#ffffff',font=('Segoe UI',10,'bold'))
            sec=int(t-self.started)
            c.create_text(153,43,text=f'{sec//60:02d}:{sec%60:02d}  •  Release to transcribe' if recording else 'TinyASR is working…',anchor='w',fill='#aeb8ca',font=('Segoe UI',8))
        self.root.after(45,self.animate_overlay)
    def audio_callback(self,data,*_):
        raw=bytes(data); self.frames.append(raw)
        samples=memoryview(raw).cast('h')
        if samples:
            rms=math.sqrt(sum(v*v for v in samples[::4])/len(samples[::4]))/32768
            self.level=.65*self.level+.35*rms
    def bind(self):
        self.hook_ok=False
        if MAC:
            if self.hook: self.hook.stop()
            self.hook=None
            try:
                self.hook=MacHotkey(settings['hotkey'],self.events); self.hook.start()
            except Exception as e:
                self.status.set(str(e)); self.diag_detail.set(mac_permissions()+' | listener unavailable'); return False
            self.hook_ok=True; self.diag_detail.set(mac_permissions()+' | listener connected (not yet verified)'); return True
        if self.hook: keyboard.unhook(self.hook)
        self.hook=keyboard.hook(self.on_key,suppress=False); self.hook_ok=True; self.diag_detail.set("Windows listener connected (not yet verified)"); return True
    def on_key(self,event):
        try:
            if self.diag_mode:
                name=(event.name or '').lower(); aliases={'left ctrl':'ctrl','right ctrl':'ctrl','left shift':'shift','right shift':'shift','left alt':'alt','right alt':'alt','left windows':'windows','right windows':'windows'}
                name=aliases.get(name,name)
                mods=[m for m in ('ctrl','shift','alt','windows') if keyboard.is_pressed(m)]
                ismod=name in ('ctrl','shift','alt','windows','alt gr')
                combo='+'.join(mods+[name]) if name and not ismod else ''
                self.events.put(('key_diag',('modifier' if ismod else event.event_type,event.scan_code,combo,'+'.join(mods),bool(combo and mods))))
                return
            active=keyboard.is_pressed(settings['hotkey'])
            if active and event.event_type=='down' and not self.pressed:
                self.pressed=True; self.events.put(('start',ctypes.windll.user32.GetForegroundWindow()))
            elif not active and self.pressed:
                self.pressed=False; self.events.put(('stop',None))
        except Exception: pass
    def reconnect(self):
        if self.recording or self.busy: return
        if self.diag_mode: self.end_diag('Diagnostic cancelled.')
        if self.bind(): self.diag_status.set('Listener connected. Use Test Hotkey to verify global events.')
        else: self.diag_status.set('Listener unavailable. Grant permissions and restart the app.')
    def request_keyboard(self):
        try:
            request_listen()
            self.diag_status.set(mac_permissions()+' | If not granted, enable Input Monitoring for this app and quit/reopen.')
        except Exception as e: self.diag_status.set(str(e))
    def begin_diag(self,mode):
        if self.recording or self.busy: self.diag_status.set('Wait until recording / processing finishes.'); return
        if self.diag_mode: self.end_diag('Diagnostic ended.')
        if not (MAC and mode=='record') and not self.hook_ok and not self.bind():
            self.diag_status.set('No global listener. Grant Input Monitoring / Accessibility and restart.'); return
        self.diag_mode=mode; self.last_detected=None; self.diag_candidate=None; self.diag_count=0; self.diag_matches=0; self.diag_down=False; self.pressed=False
        self.diag_letter_count=0
        if MAC:
            if self.hook: self.hook.diagnostic=True; self.hook.held=self.hook.active=False
            if mode=='record':
                try: self.local_recorder.start()
                except Exception as e: self.end_diag(str(e)); return
                self.root.focus_set()
        self.diag_status.set('Press a key or combination. Use detected key to retry saving if needed.' if mode=='record' else 'Press and release '+self.vars['hotkey'].get()+' in this or another app. No audio will be recorded.')
        self.diag_detail.set('Local recorder: keep this window active and press your shortcut.' if MAC and mode=='record' else 'Waiting for global keyboard events…')
        self.diag_timer=self.root.after(15000 if mode=='record' else 30000,self.diag_timeout)
    def diag_timeout(self):
        self.diag_timer=None
        if not self.diag_count: msg='No global key events received. Check Input Monitoring / Accessibility, Secure Input and restart.'
        elif self.diag_mode=='test' and not self.diag_letter_count: msg='Only modifier events received. '+(mac_permissions() if MAC else '')+' | Check Input Monitoring, restart, and test outside password fields.'
        elif self.diag_mode=='test': msg=f'Test ended: {self.diag_count} events; {self.diag_matches} complete shortcut matches.'
        elif self.diag_candidate: msg='Recorded and saved '+self.vars['hotkey'].get()+'. Ready to test.'
        else: msg='Keys received, but no supported shortcut recorded.'
        self.end_diag(msg)
    def cancel_diag(self):
        if self.diag_mode: self.end_diag('Diagnostic ended. Any recorded shortcut is already saved.')
    def end_diag(self,msg):
        if self.diag_timer is not None: self.root.after_cancel(self.diag_timer); self.diag_timer=None
        if MAC: self.local_recorder.stop()
        if MAC and self.hook: self.hook.diagnostic=False; self.hook.held=self.hook.active=False
        self.diag_mode=None; self.diag_candidate=None; self.pressed=False; self.diag_suppress_until=time.monotonic()+.35; self.diag_status.set(msg)
    def use_detected(self):
        if not self.last_detected:
            self.diag_status.set('No key-down detected yet. Click Record Hotkey and press a key.'); return
        self.commit_hotkey(*self.last_detected)
    def commit_hotkey(self,code,combo):
        try:
            parsed=mac_keys(combo) if MAC else keyboard.parse_hotkey(combo)
        except Exception as e:
            self.diag_status.set('Invalid shortcut: '+str(e)); return False
        # Update the same StringVar read by Test Hotkey and Save, regardless of disk status.
        self.vars['hotkey'].set(combo)
        settings['hotkey']=combo
        if MAC and self.hook:
            self.hook.code,self.hook.mask=parsed
            self.hook.held=self.hook.active=False
        self.diag_candidate=(code,combo)
        self.hotkey_disk_saved=False
        try:
            tmp=CFG.with_suffix('.tmp')
            tmp.write_text(json.dumps(settings,indent=2),encoding='utf-8')
            tmp.replace(CFG)
        except Exception as e:
            self.diag_status.set('Active shortcut updated but disk save failed: '+str(e)); return False
        self.hotkey_disk_saved=True
        self.status.set('Shortcut saved: '+combo)
        self.diag_status.set('Saved '+combo+' — release keys, then Test Hotkey.')
        return True
    def handle_diag(self,val,local=False):
        if not self.diag_mode: return
        if MAC and self.diag_mode=='record' and not local: return
        action,code,combo,mods,valid=val; self.diag_count+=1
        if action=='down': self.diag_letter_count+=1
        self.diag_detail.set(f'{"Local" if local else "Global"} events: {self.diag_count} | {action} | keycode: {code} | {combo or mods or "unmapped / released"}')
        if action=='down' and combo:
            self.last_detected=(code,combo)
        if self.diag_mode=='record':
            if action=='down' and self.diag_candidate is None:
                if not combo:
                    self.diag_status.set('Press a non-modifier key, optionally with Ctrl / Shift / Option / Command.'); return
                self.commit_hotkey(code,combo)
            elif self.diag_candidate and action=='up' and code==self.diag_candidate[0]:
                self.end_diag(('Saved: ' if self.hotkey_disk_saved else 'Active only; disk save failed: ')+self.vars['hotkey'].get()+'. Click Test Hotkey.')
        elif self.diag_mode=='test':
            if action=='down' and combo:
                try:
                    target=self.vars['hotkey'].get()
                    match=(mac_keys(combo)==mac_keys(target)) if MAC else (keyboard.parse_hotkey(combo)==keyboard.parse_hotkey(target) or set(combo.split('+'))==set(target.split('+')))
                except Exception: match=False
                if match and not self.diag_down: self.diag_down=True; self.diag_candidate=(code,combo); self.diag_status.set('PASS: shortcut pressed — release to finish test.')
                elif not self.diag_down: self.diag_status.set('Global keys received, but shortcut does not match. Try again.')
            elif action=='up' and self.diag_down and self.diag_candidate and code==self.diag_candidate[0]:
                self.diag_down=False; self.diag_candidate=None; self.diag_matches+=1; self.diag_status.set('PASS: global shortcut pressed and released. No audio recorded.'); self.end_diag('PASS: global shortcut pressed and released. No audio recorded.')
    def save(self):
        if self.recording or self.busy: return False
        if self.diag_mode: self.end_diag('Diagnostic ended.')
        try:
            hot=self.vars['hotkey'].get().strip().lower(); mac_keys(hot) if MAC else keyboard.parse_hotkey(hot)
            if ',' in hot: raise ValueError('Use a single key combination, e.g. ctrl+space')
            if self.vars['language'].get() not in self.languages(): raise ValueError('Select a valid language from the dropdown.')
            settings.update(hotkey=hot,language=self.vars['language'].get(),autostart=self.auto.get(),overlay=self.overlay_enabled.get())
            CFG.write_text(json.dumps(settings,indent=2),encoding='utf-8')
            if MAC:
                mac_autostart(self.auto.get())
                if not self.bind(): return False
            else:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as reg:
                    if self.auto.get():
                        cmd=f'"{sys.executable}" --minimized' if getattr(sys,'frozen',False) else f'"{Path(sys.executable).with_name("pythonw.exe")}" "{Path(__file__).resolve()}" --minimized'
                        winreg.SetValueEx(reg,'TinyVoice',0,winreg.REG_SZ,cmd)
                    else:
                        try: winreg.DeleteValue(reg,'TinyVoice')
                        except FileNotFoundError: pass
            if not MAC: self.pressed=False
            self.status.set('Saved. Hold '+hot+' to dictate.'); return True
        except Exception as e: messagebox.showerror(APP,str(e)); return False
    def test(self):
        if self.recording or self.busy: return
        if not self.save(): return
        if not tinyasr_engine.ready(ROOT,settings['language']):
            self.status.set('Check local model files and restart.'); return
        if not messagebox.askokcancel(APP,'Record 4 seconds and transcribe locally? Speak after OK.'): return
        self.busy=True; self.status.set('Testing microphone — speak now (4 seconds)…'); self.started=time.monotonic(); self.level=0; self.show_overlay('recording')
        language=settings['language']
        def run():
            rate=16000; frames=[]
            def callback(data,*_):
                raw=bytes(data); frames.append(raw)
                samples=memoryview(raw).cast('h'); self.level=math.sqrt(sum(v*v for v in samples)/max(1,len(samples)))/32768
            try:
                with sd.RawInputStream(samplerate=rate,channels=1,dtype='int16',callback=callback): time.sleep(4)
            except Exception:
                frames.clear(); rate=int(sd.query_devices(kind='input')['default_samplerate'])
                with sd.RawInputStream(samplerate=rate,channels=1,dtype='int16',callback=callback): time.sleep(4)
            buf=io.BytesIO()
            with wave.open(buf,'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(b''.join(frames)+b'\0'*(rate//2))
            self.events.put(('test_processing',None))
            return tinyasr_engine.transcribe(ROOT,buf.getvalue(),language)
        self.worker(run,'test')
    def worker(self,fn,kind):
        def run():
            try: self.events.put((kind,fn()))
            except Exception as e: self.events.put(('transcript_error' if kind=='transcript' else 'test_error' if kind=='test' else 'install_error' if kind=='installed' else 'error',str(e)))
        threading.Thread(target=run,daemon=True).start()
    def start(self,target):
        if self.busy or self.recording:return
        if not tinyasr_engine.ready(ROOT,settings['language']):
            self.root.deiconify(); self.status.set('Check local model files and restart.'); return
        self.record_language=settings['language']
        self.target=target; self.frames=[]
        try:
            self.rate=16000
            try: self.stream=sd.RawInputStream(samplerate=self.rate,channels=1,dtype='int16',callback=self.audio_callback)
            except Exception:
                self.rate=int(sd.query_devices(kind='input')['default_samplerate'])
                self.stream=sd.RawInputStream(samplerate=self.rate,channels=1,dtype='int16',callback=self.audio_callback)
            self.stream.start(); self.recording=True; self.status.set('Recording… release shortcut to transcribe.')
            self.level=0; self.started=time.monotonic(); self.show_overlay('recording'); self.stop_timer=self.root.after(120000,self.stop)
        except Exception as e: self.status.set(str(e)); self.recording=False; self.hide_overlay()
    def stop(self):
        if not self.recording:return
        self.recording=False
        if self.stop_timer is not None:
            self.root.after_cancel(self.stop_timer); self.stop_timer=None
        try: self.stream.stop(); self.stream.close()
        except Exception: pass
        raw=b''.join(self.frames); self.frames=[]
        if len(raw)<self.rate//2: self.status.set('Recording too short.'); self.hide_overlay(); return
        buf=io.BytesIO()
        with wave.open(buf,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(self.rate);w.writeframes(raw+b'\0'*(self.rate//2))
        language=self.record_language
        self.busy=True; self.show_overlay('processing'); self.status.set('Transcribing locally…')
        self.worker(lambda:tinyasr_engine.transcribe(ROOT,buf.getvalue(),language),'transcript')
    def poll(self):
        try:
            while True:
                kind,val=self.events.get_nowait()
                if kind=='key_diag':self.handle_diag(val)
                elif kind=='local_key_diag':self.handle_diag(val,local=True)
                elif kind=='key_diag_error':self.diag_detail.set(val)
                elif kind=='start':
                    if not self.diag_mode and time.monotonic()>self.diag_suppress_until:self.start(val)
                elif kind=='start_mac':
                    if not self.diag_mode and time.monotonic()>self.diag_suppress_until:self.start(foreground())
                elif kind=='stop':self.stop()
                elif kind=='show':self.root.deiconify();self.root.lift()
                elif kind=='quit':
                    if MAC: self.local_recorder.stop()
                    if MAC and self.hook: self.hook.stop()
                    self.tray.stop();self.root.destroy();return
                elif kind=='transcript_error':self.busy=False;self.hide_overlay();self.status.set(val);self.tray.notify(val[:240],APP)
                elif kind=='error':self.status.set(val);self.tray.notify(val[:240],APP)
                elif kind=='install_progress':self.status.set(val)
                elif kind=='installed':self.busy=False;self.status.set('TinyASR ready for the installed language.');self.language_status()
                elif kind=='install_error':self.busy=False;self.status.set('Offline installation failed.');messagebox.showerror(APP,val)
                elif kind=='test_processing':self.show_overlay('processing');self.status.set('Testing audio transcription…')
                elif kind=='test_error':self.busy=False;self.hide_overlay();self.status.set(val);messagebox.showerror('Audio test failed',val)
                elif kind=='test':self.busy=False;self.hide_overlay();self.status.set('Audio test successful: '+val);messagebox.showinfo('Audio test successful',val)
                elif kind=='transcript':
                    self.busy=False;self.hide_overlay();pyperclip.copy(val)
                    if foreground()==self.target:
                        paste(); self.status.set('Pasted. Transcript is also on clipboard.')
                    else:self.status.set('Focus changed — transcript copied. Use your paste shortcut.');self.tray.notify('Focus changed. Use your paste shortcut to paste.',APP)
        except queue.Empty:pass
        except Exception as e:self.busy=False;self.hide_overlay();self.status.set(str(e))
        self.root.after(80,self.poll)

if __name__=='__main__':
    App().root.mainloop()
