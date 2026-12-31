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
        self.root=tk.Tk(); self.root.title(APP+' 2.1'); self.root.resizable(False,False)
        self.events=queue.Queue(); self.lock=threading.Lock(); self.recording=False; self.busy=False; self.stream=None; self.frames=[]; self.hook=None; self.target=0; self.pressed=False; self.level=0.0; self.started=0; self.stop_timer=None; self.overlay_mode=None
        self.diag_mode=None; self.diag_timer=None; self.diag_candidate=None; self.diag_matches=0; self.diag_down=False; self.diag_suppress_until=time.monotonic(); self.hook_ok=False
        self.local_recorder=LocalRecorder(self.events) if MAC else None
        self.build_panel()
        self.init_overlay()
        self.root.protocol('WM_DELETE_WINDOW',self.hide)
        self.root.after(80,self.poll)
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
    def hide(self):
        if self.diag_mode: self.end_diag('Shortcut capture stopped.')
        self.root.withdraw()

    def build_panel(self):
        white,ink,accent,muted='#ffffff','#182d35','#08796b','#526975'
        font=('Segoe UI',10)
        self.vars={k:tk.StringVar(value=settings[k]) for k in ('hotkey','language')}
        self.status=tk.StringVar(value='Hold '+settings['hotkey']+' to dictate.')
        self.lang_status=tk.StringVar()
        self.auto=tk.BooleanVar(value=settings['autostart'])
        self.overlay_enabled=tk.BooleanVar(value=settings['overlay'])
        style=ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('TCombobox',padding=5,bordercolor='#d8e2e5',arrowcolor=accent)
        style.map('TCombobox',fieldbackground=[('readonly',white)],foreground=[('readonly',ink)])
        style.configure('TCheckbutton',font=font,background=white,foreground=ink,indicatorcolor=white)
        style.map('TCheckbutton',background=[('active',white)],indicatorcolor=[('selected','#a6e8db')])
        self.root.option_add('*TCombobox*Listbox.font',font)
        panel=tk.Frame(self.root,bg=white,padx=20,pady=15)
        panel.pack(fill='both',expand=True)

        def row(space=0):
            frame=tk.Frame(panel,bg=white)
            frame.pack(fill='x',pady=(space,0))
            return frame

        def button(parent,text,command,primary=False):
            return tk.Button(parent,text=text,command=command,font=('Segoe UI',9,'bold'),
                bg=accent if primary else '#edf4f4',fg=white if primary else '#225750',
                activebackground='#075f55' if primary else '#dbeceb',
                activeforeground=white if primary else ink,relief='flat',bd=0,
                cursor='hand2',padx=11,pady=6)

        head=row()
        logo=tk.Canvas(head,width=32,height=32,bg=white,highlightthickness=0)
        logo.pack(side='left')
        for i,h in enumerate((4,9,13,7,3)):
            x=4+i*6
            logo.create_line(x,16-h,x,16+h,width=4,capstyle='round',fill=accent)
        tk.Label(head,text=APP,font=('Segoe UI',16,'bold'),bg=white,fg=ink).pack(side='left',padx=6)
        tk.Label(head,textvariable=self.lang_status,bg='#e0f6ef',fg=accent,
                 font=('Segoe UI',9,'bold'),padx=9,pady=3).pack(side='right')
        language=row(16)
        tk.Label(language,text='Language',font=font,bg=white,fg=ink,width=11,anchor='w').pack(side='left')
        choice=ttk.Combobox(language,textvariable=self.vars['language'],values=self.languages(),
                            width=26,state='readonly',font=font)
        choice.pack(side='right',fill='x',expand=True)
        choice.bind('<<ComboboxSelected>>',lambda e:self.language_status())
        keys=row(10)
        tk.Label(keys,text='Shortcut',font=font,bg=white,fg=ink,width=11,anchor='w').pack(side='left')
        button(keys,'Test',lambda:self.begin_diag('test')).pack(side='right')
        button(keys,'Record',lambda:self.begin_diag('record')).pack(side='right',padx=5)
        tk.Label(keys,textvariable=self.vars['hotkey'],font=('Segoe UI',10,'bold'),
                 fg=accent,bg=white,anchor='w',wraplength=118).pack(side='left',fill='x',expand=True)
        options=row(14)
        ttk.Checkbutton(options,text='Start at login',variable=self.auto).pack(side='left')
        ttk.Checkbutton(options,text='Recording overlay',variable=self.overlay_enabled).pack(side='right')
        tk.Frame(panel,bg='#e1eaea',height=1).pack(fill='x',pady=(14,0))
        actions=row(13)
        button(actions,'Test microphone',self.test).pack(side='left')
        button(actions,'Save',self.save,True).pack(side='right')
        button(actions,'Hide',self.hide).pack(side='right',padx=6)
        tk.Label(panel,textvariable=self.status,bg=white,fg=muted,font=('Segoe UI',9),
                 wraplength=350,anchor='w',justify='left').pack(fill='x',pady=(9,0))
        self.root.minsize(380,1)
        self.root.bind('<Escape>',lambda e:self.end_diag('Shortcut capture stopped.') if self.diag_mode else self.hide())

    def languages(self):
        return DEFAULT_LANGUAGES
    def language_status(self):
        language=self.vars['language'].get()
        self.lang_status.set('Offline' if tinyasr_engine.ready(ROOT,language) else 'Preparing')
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
                self.status.set(str(e)); return False
            self.hook_ok=True; return True
        if self.hook: keyboard.unhook(self.hook)
        self.hook=keyboard.hook(self.on_key,suppress=False); self.hook_ok=True; return True
    def on_key(self,event):
        try:
            if self.diag_mode:
                name=(event.name or '').lower(); aliases={'left ctrl':'ctrl','right ctrl':'ctrl','left shift':'shift','right shift':'shift','left alt':'alt','right alt':'alt','left windows':'windows','right windows':'windows'}
                name=aliases.get(name,name)
                self.events.put(('win_diag',(event.event_type,event.scan_code,name)))
                return
            active=keyboard.is_pressed(settings['hotkey'])
            if active and event.event_type=='down' and not self.pressed:
                self.pressed=True; self.events.put(('start',ctypes.windll.user32.GetForegroundWindow()))
            elif not active and self.pressed:
                self.pressed=False; self.events.put(('stop',None))
        except Exception: pass
    def begin_diag(self,mode):
        if self.recording or self.busy: self.status.set('Wait until recording / processing finishes.'); return
        if self.diag_mode: self.end_diag('Shortcut capture stopped.')
        if not (MAC and mode=='record') and not self.hook_ok and not self.bind():
            self.status.set('No global listener. Grant Input Monitoring / Accessibility and restart.'); return
        self.diag_mods=set()
        self.mod_only=True
        self.diag_mode=mode; self.diag_candidate=None; self.diag_matches=0; self.diag_down=False; self.pressed=False
        if MAC:
            if self.hook: self.hook.diagnostic=True; self.hook.held=self.hook.active=False
            if mode=='record':
                try: self.local_recorder.start()
                except Exception as e: self.end_diag(str(e)); return
                self.root.focus_set()
        self.status.set('Press your shortcut. Esc cancels.' if mode=='record' else 'Press and release '+self.vars['hotkey'].get()+' to test.')
        self.diag_timer=self.root.after(15000 if mode=='record' else 30000,self.diag_timeout)
    def diag_timeout(self):
        self.diag_timer=None
        self.end_diag('Shortcut capture timed out.')
    def end_diag(self,msg):
        if self.diag_timer is not None: self.root.after_cancel(self.diag_timer); self.diag_timer=None
        if MAC: self.local_recorder.stop()
        if MAC and self.hook: self.hook.diagnostic=False; self.hook.held=self.hook.active=False
        self.diag_mode=None; self.diag_candidate=None; self.pressed=False; self.diag_suppress_until=time.monotonic()+.35; self.status.set(msg)
    def commit_hotkey(self,code,combo):
        try:
            parsed=mac_keys(combo) if MAC else keyboard.parse_hotkey(combo)
        except Exception as e:
            self.status.set('Invalid shortcut: '+str(e)); return False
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
            self.status.set('Active shortcut updated but disk save failed: '+str(e)); return False
        self.hotkey_disk_saved=True
        self.status.set('Shortcut saved: '+combo)
        self.status.set('Saved '+combo+' — release keys, then select Test.')
        return True
    def windows_diag(self,action,code,name):
        if not self.diag_mode: return
        # Replay ordered events: the physical keys may already be up when Tk polls.
        order=('ctrl','shift','alt','windows')
        mods=[key for key in order if key in self.diag_mods]
        if name in order:
            if action=='down':
                self.diag_mods.add(name)
            else:
                # Wait for release so Ctrl+Alt+A takes precedence over Ctrl+Alt.
                complete=self.mod_only and name in mods and len(mods)>=2
                self.diag_mods.discard(name)
                self.mod_only=not self.diag_mods
                if complete:
                    chord='+'.join(mods)
                    self.handle_diag(('down',code,chord,chord,True))
                    self.handle_diag(('up',code,chord,chord,True))
                    return
            held='+'.join(key for key in order if key in self.diag_mods)
            self.handle_diag(('modifier',code,'',held,False))
            return
        if action=='down' and mods: self.mod_only=False
        combo='+'.join(mods+[name]) if name and name!='alt gr' else ''
        self.handle_diag((action,code,combo,'+'.join(mods),bool(combo and mods)))
    def handle_diag(self,val,local=False):
        if not self.diag_mode: return
        if MAC and self.diag_mode=='record' and not local: return
        action,code,combo,mods,valid=val
        if action=='down' and combo=='esc':
            self.end_diag('Shortcut capture stopped.')
            return
        if self.diag_mode=='record':
            if action=='down' and self.diag_candidate is None:
                if not combo:
                    self.status.set('Press a non-modifier key, optionally with Ctrl / Shift / Option / Command.'); return
                self.commit_hotkey(code,combo)
            elif self.diag_candidate and action=='up' and code==self.diag_candidate[0]:
                self.end_diag(('Saved: ' if self.hotkey_disk_saved else 'Active only; disk save failed: ')+self.vars['hotkey'].get()+'. Use Test to verify.')
        elif self.diag_mode=='test':
            if action=='down' and combo:
                try:
                    target=self.vars['hotkey'].get()
                    match=(mac_keys(combo)==mac_keys(target)) if MAC else (keyboard.parse_hotkey(combo)==keyboard.parse_hotkey(target) or set(combo.split('+'))==set(target.split('+')))
                except Exception: match=False
                if match and not self.diag_down: self.diag_down=True; self.diag_candidate=(code,combo); self.status.set('Release to finish the test.')
                elif not self.diag_down: self.status.set('Global keys received, but shortcut does not match. Try again.')
            elif action=='up' and self.diag_down and self.diag_candidate and code==self.diag_candidate[0]:
                self.diag_down=False; self.diag_candidate=None; self.diag_matches+=1; self.status.set('Shortcut works.'); self.end_diag('Shortcut works.')
    def save(self):
        if self.recording or self.busy: return False
        if self.diag_mode: self.end_diag('Shortcut capture stopped.')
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
                if kind=='win_diag':self.windows_diag(*val)
                elif kind=='key_diag':self.handle_diag(val)
                elif kind=='local_key_diag':self.handle_diag(val,local=True)
                elif kind=='key_diag_error':self.status.set(val)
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
