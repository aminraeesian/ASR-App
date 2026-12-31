import os, sys, io, wave, json, threading, queue, time, ctypes, math, struct
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import microphones, pyperclip
import tinyasr_engine
from tinyasr_catalog import DEFAULT_LANGUAGES
MAC=sys.platform=='darwin'
if MAC:
    from mac_keyboard import MacHotkey, parse as mac_keys, paste as mac_paste, permissions as mac_permissions, LocalRecorder, request_listen, listen_granted
    from AppKit import NSWorkspace, NSScreen, NSStatusBar, NSVariableStatusItemLength, NSMenu, NSMenuItem, NSApplication
    from Foundation import NSObject, NSUserNotification, NSUserNotificationCenter
    import plistlib
else:
    import keyboard, winreg, pystray, live_windows, overlay_win, input_manager
    from functools import lru_cache

    # Standard Windows scan codes do not change when the input language changes.
    PHYSICAL_NAMES = {
        code: key
        for first, row in ((2, '1234567890'), (16, 'qwertyuiop'),
                           (30, 'asdfghjkl'), (44, 'zxcvbnm'))
        for code, key in enumerate(row, first)
    }
    PHYSICAL_CODES = {name:code for code,name in PHYSICAL_NAMES.items()}

    @lru_cache(maxsize=64)
    def windows_hotkey(combo):
        # keyboard accepts a chord with numeric scan codes and named modifiers.
        keys = combo.split('+')
        chord = tuple(PHYSICAL_CODES.get(key,key) for key in keys)
        keyboard.parse_hotkey(chord)  # Validate before saving.
        # is_pressed parses its argument again, so pass the flat chord.
        return chord

from branding import VERSION, PALETTE, icon

PORTABLE = bool(getattr(sys, 'tinyvoice_portable', False))
APP = 'Tiny Voice Portable' if PORTABLE else 'Tiny Voice'
if PORTABLE:
    ROOT = Path(sys.executable).parent / 'TinyVoiceData'
else:
    ROOT = (Path.home()/'Library'/'Application Support' if MAC else Path(os.environ['APPDATA']))/'TinyVoice'
try:
    ROOT.mkdir(parents=True,exist_ok=True)
    if PORTABLE:
        from tempfile import TemporaryFile
        with TemporaryFile(dir=ROOT):
            pass
except OSError:
    if not MAC:
        ctypes.windll.user32.MessageBoxW(None,'Move Tiny Voice to a writable folder and try again.',APP,16)
    raise SystemExit(1)
CFG=ROOT/'settings.json'
DEFAULT=dict(microphone='',hotkey='ctrl+space', language='Persian', autostart=False, overlay=True, notifications=True, copy_transcript=False)
try: settings={**DEFAULT,**json.loads(CFG.read_text(encoding='utf-8'))}
except Exception: settings=DEFAULT.copy()
if PORTABLE:
    settings['autostart']=False
    if not CFG.exists():
        CFG.write_text(json.dumps(settings,indent=2),encoding='utf-8')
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
        self.root=tk.Tk(); self.root.title(APP+' '+VERSION); self.root.resizable(False,False)
        self.events=queue.Queue(); self.lock=threading.Lock(); self.recording=False; self.busy=False; self.stream=None; self.typing=False; self.hook=None; self.target=0; self.pressed=False; self.level=0.0; self.started=0; self.stop_timer=None; self.overlay_mode=None
        self.diag_mode=None; self.diag_timer=None; self.diag_candidate=None; self.diag_matches=0; self.diag_down=False; self.diag_suppress_until=time.monotonic(); self.hook_ok=False
        self.local_recorder=LocalRecorder(self.events) if MAC else None
        self.inputs=None if MAC else input_manager.Manager(self.events)
        self.mic_names=[]
        self.last_transcript=None
        self.icons={state:icon(state) for state in PALETTE}
        self.icon_state=None
        self.window_icons=[]
        for size in (16,32,48,64):
            data=io.BytesIO()
            icon(size=size).save(data,format='PNG')
            self.window_icons.append(tk.PhotoImage(data=data.getvalue()))
        self.root.iconphoto(True,*self.window_icons)
        self.build_panel()
        if self.inputs: self.inputs.launch()
        self.init_overlay()
        self.root.protocol('WM_DELETE_WINDOW',self.hide)
        self.root.after(15,self.poll)
        if MAC: self.tray=MacTray(self.events)
        else:
            self.tray=pystray.Icon(APP,self.icons[None],APP+" "+VERSION,pystray.Menu(
                pystray.MenuItem('Settings',lambda *_:self.events.put(('show',None)),default=True),
                pystray.MenuItem('Copy last transcript',lambda *_:self.events.put(('copy_last',None)),
                                 enabled=lambda item:bool(self.last_transcript)),
                pystray.MenuItem('Quit',lambda *_:self.events.put(('quit',None)))))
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
        self.confirm_test.pack_forget()
        self.root.withdraw()

    def show(self):
        self.root.deiconify()
        self.root.state('normal')
        self.root.lift()
        self.root.focus_force()

    def build_panel(self):
        white,ink,accent,muted='#ffffff','#182d35','#08796b','#526975'
        font=('Segoe UI',10)
        self.vars={k:tk.StringVar(value=settings[k]) for k in ('hotkey','language')}
        self.status=tk.StringVar(value='Hold '+settings['hotkey']+' to dictate.')
        self.lang_status=tk.StringVar()
        self.auto=tk.BooleanVar(value=settings['autostart'])
        self.notifications_enabled=tk.BooleanVar(value=settings['notifications'])
        self.copy_enabled=tk.BooleanVar(value=settings['copy_transcript'])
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
        tk.Label(head,image=self.window_icons[1],bg=white,bd=0).pack(side='left')
        self.version_label=tk.Label(head,text='v'+VERSION,font=('Segoe UI',9),bg=white,fg=muted)
        tk.Label(head,text=APP,font=('Segoe UI',16,'bold'),bg=white,fg=ink).pack(side='left',padx=6)
        self.version_label.pack(side='left',pady=(5,0))
        tk.Label(head,textvariable=self.lang_status,bg='#e0f6ef',fg=accent,
                 font=('Segoe UI',9,'bold'),padx=9,pady=3).pack(side='right')
        language=row(16)
        tk.Label(language,text='Language',font=font,bg=white,fg=ink,width=11,anchor='w').pack(side='left')
        choice=ttk.Combobox(language,textvariable=self.vars['language'],values=self.languages(),
                            width=26,state='readonly',font=font)
        choice.pack(side='right',fill='x',expand=True)
        choice.bind('<<ComboboxSelected>>',lambda e:self.language_status())
        mic=row(10)
        tk.Label(mic,text='Microphone',font=font,bg=white,fg=ink,width=11,anchor='w').pack(side='left')
        button(mic,'Refresh',self.refresh_mics).pack(side='right',padx=(5,0))
        self.mic_button=ttk.Menubutton(mic,width=20)
        self.mic_button.pack(side='left',fill='x',expand=True)
        self.mic_menu=tk.Menu(self.mic_button,tearoff=False,font=font)
        self.mic_button.configure(menu=self.mic_menu)
        self.microphone=settings['microphone']
        self.refresh_mics(False)
        keys=row(10)
        tk.Label(keys,text='Shortcut',font=font,bg=white,fg=ink,width=11,anchor='w').pack(side='left')
        button(keys,'Test',lambda:self.begin_diag('test')).pack(side='right')
        button(keys,'Record',lambda:self.begin_diag('record')).pack(side='right',padx=5)
        tk.Label(keys,textvariable=self.vars['hotkey'],font=('Segoe UI',10,'bold'),
                 fg=accent,bg=white,anchor='w',wraplength=118).pack(side='left',fill='x',expand=True)
        options=row(14)
        if PORTABLE:
            tk.Label(options,text='Portable mode',font=font,bg=white,fg=accent).pack(side='left')
        else:
            ttk.Checkbutton(options,text='Start at login',variable=self.auto).pack(side='left')
        ttk.Checkbutton(options,text='Recording overlay',variable=self.overlay_enabled).pack(side='right')
        ttk.Checkbutton(row(7),text='Notifications',variable=self.notifications_enabled).pack(side='left')
        if not MAC:
            clipboard=row(7)
            ttk.Checkbutton(clipboard,text='Copy transcript to clipboard',variable=self.copy_enabled).pack(side='left')
            self.copy_button=button(clipboard,'Copy last',self.copy_last)
            self.copy_button.configure(state='disabled')
            self.copy_button.pack(side='right')
        tk.Frame(panel,bg='#e1eaea',height=1).pack(fill='x',pady=(14,0))
        actions=row(13)
        button(actions,'Test microphone',self.test).pack(side='left')
        button(actions,'Save',self.save,True).pack(side='right')
        button(actions,'Hide',self.hide).pack(side='right',padx=6)
        tk.Label(panel,textvariable=self.status,bg=white,fg=muted,font=('Segoe UI',9),
                 wraplength=350,anchor='w',justify='left').pack(fill='x',pady=(9,0))
        self.confirm_test=tk.Frame(panel,bg=white)
        tk.Label(self.confirm_test,text='Record 4 seconds locally?',font=('Segoe UI',9),bg=white,fg=ink).pack(side='left')
        button(self.confirm_test,'Start',self.start_test,True).pack(side='right')
        button(self.confirm_test,'Cancel',self.confirm_test.pack_forget).pack(side='right',padx=4)
        self.root.minsize(380,1)
        self.root.bind('<Escape>',lambda e:self.end_diag('Shortcut capture stopped.') if self.diag_mode else self.hide())

    def select_mic(self,key):
        if self.busy or self.recording:
            self.status.set('Finish recording or testing first.')
            return
        self.microphone=key
        self.show_mic()
        self.status.set('Microphone changed. Click Save to keep it.')

    def show_mic(self,active=None):
        current=active or (self.microphone if self.microphone in self.mic_names else '')
        if not current and self.microphone and self.mic_names:
            current=self.mic_names[0]
        name=current.rsplit(' [',1)[0] or ('System default' if MAC else 'Windows default')
        if name.startswith('Headset ('):
            name=name[9:].removesuffix(')')
        self.mic_button.configure(text=name if len(name)<=22 else name[:20]+'…')

    def refresh_mics(self,rescan=True):
        if self.busy or self.recording:
            self.status.set('Finish recording or testing before refreshing.')
            return
        if self.inputs:
            if rescan:
                self.inputs.refresh()
                self.status.set('Checking microphones…')
            else:
                self.show_mic()
            return
        self.update_mics(microphones.ordered(microphones.devices(rescan),''),None)

    def update_mics(self,names,active):
        old=self.mic_names
        self.mic_names=names
        self.mic_menu.delete(0,'end')
        default='System default' if MAC else 'Windows default'
        self.mic_menu.add_command(label=default,command=lambda:self.select_mic(''))
        for name in names:
            self.mic_menu.add_command(label=name,command=lambda key=name:self.select_mic(key))
        self.show_mic(active)
        if not names:
            self.mic_button.configure(text='No microphone')
            self.status.set('Waiting for a microphone…')
        elif self.microphone and (self.microphone not in names or (active and active!=self.microphone)):
            self.status.set('Using a backup microphone. Your preferred input is saved.')
        elif self.microphone and self.microphone not in old and old:
            self.status.set('Preferred microphone reconnected.')
        elif self.status.get() in ('Checking microphones…','Waiting for a microphone…'):
            self.status.set('Microphone ready.')

    def open_mic(self,callback):
        backend=self.inputs or microphones
        return backend.start(self.microphone,callback)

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
        self.overlay_size=(148,40)
        bg='#101d2e'
        self.overlay.attributes('-alpha',0.77)
        self.overlay.configure(bg=bg)
        self.canvas=tk.Canvas(self.overlay,width=148,height=40,bg=bg,highlightthickness=0)
        self.canvas.pack()
        self.root.after(45,self.animate_overlay)

    def set_tray_state(self,mode):
        if MAC or self.icon_state==mode: return
        try:
            self.tray.icon=self.icons[mode]
            self.tray.title=APP+' '+VERSION+' • '+(mode or 'ready').capitalize()
            self.icon_state=mode
        except (OSError,ValueError):
            # Explorer may be restarting. Dictation must continue independently.
            self.icon_state='unknown'

    def show_overlay(self,mode):
        self.set_tray_state(mode)
        self.overlay_mode=mode
        if not settings['overlay']: return
        width,height=self.overlay_size
        if MAC:
            screen=NSScreen.mainScreen()
            area=screen.visibleFrame()
            x=int(area.origin.x+area.size.width-width-14)
            y=int(screen.frame().size.height-area.origin.y-height-12)
            self.overlay.geometry(f'{width}x{height}{x:+d}{y:+d}')
            self.overlay.deiconify()
            return
        x,y=overlay_win.position(self.root,width,height)
        self.overlay.geometry(f'{width}x{height}{x:+d}{y:+d}')
        self.overlay.update_idletasks()
        u=overlay_win.user
        hwnd=u.GetParent(self.overlay.winfo_id()) or self.overlay.winfo_id()
        u.SetWindowLongW(hwnd,-20,u.GetWindowLongW(hwnd,-20)|overlay_win.NO_FOCUS)

        self.overlay.deiconify()
        u.SetWindowPos(hwnd,-1,x,y,width,height,0x0050)
        overlay_win.rounded(hwnd,width,height)

    def hide_overlay(self):
        self.set_tray_state(None)
        self.overlay_mode=None
        self.overlay.withdraw()

    def animate_overlay(self):
        if self.overlay_mode and settings['overlay']:
            c=self.canvas
            c.delete('all')
            t=time.monotonic()
            recording=self.overlay_mode=='recording'
            color='#72eed2' if recording else '#a3caff'
            c.create_oval(13,16,21,24,fill='#ff7482' if recording else color,outline='')
            for i in range(9):
                pulse=abs(math.sin(t*10+i*.8))
                amp=1+min(1,self.level*6)*(3+7*pulse) if recording else 2+5*pulse
                x=33+i*5
                c.create_line(x,20-amp,x,20+amp,fill=color,width=3,capstyle='round')
            c.create_line(84,12,84,28,fill='#84919c')
            sec=int(t-self.started)
            text=f'{sec//60:02d}:{sec%60:02d}' if recording else 'Finishing'
            c.create_text(114,20,text=text,fill='white',font=('Segoe UI',-13 if recording else -11,'bold'))
        self.root.after(45,self.animate_overlay)

    def audio_callback(self,data,*_):
        raw=bytes(data)
        if MAC: self.frames.append(raw)
        else: self.audio_queue.put(raw)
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
                name=PHYSICAL_NAMES.get(event.scan_code,aliases.get(name,name))
                self.events.put(('win_diag',(event.event_type,event.scan_code,name)))
                return
            if self.typing: return
            if (self.recording or self.busy) and event.event_type=='down' and event.name=='tab':
                self.live_blocked=True
            active=keyboard.is_pressed(windows_hotkey(settings['hotkey']))
            if active and event.event_type=='down' and not self.pressed:
                self.pressed=True; self.events.put(('start',live_windows.target()))
            elif not active and self.pressed and not self.recording:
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
            parsed=mac_keys(combo) if MAC else windows_hotkey(combo)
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
                    match=(mac_keys(combo)==mac_keys(target)) if MAC else (windows_hotkey(combo)==windows_hotkey(target) or set(combo.split('+'))==set(target.split('+')))
                except Exception: match=False
                if match and not self.diag_down: self.diag_down=True; self.diag_candidate=(code,combo); self.status.set('Release to finish the test.')
                elif not self.diag_down: self.status.set('Global keys received, but shortcut does not match. Try again.')
            elif action=='up' and self.diag_down and self.diag_candidate and code==self.diag_candidate[0]:
                self.diag_down=False; self.diag_candidate=None; self.diag_matches+=1; self.status.set('Shortcut works.'); self.end_diag('Shortcut works.')
    def save(self):
        if self.recording or self.busy: return False
        if self.diag_mode: self.end_diag('Shortcut capture stopped.')
        try:
            hot=self.vars['hotkey'].get().strip().lower(); mac_keys(hot) if MAC else windows_hotkey(hot)
            if ',' in hot: raise ValueError('Use a single key combination, e.g. ctrl+space')
            if self.vars['language'].get() not in self.languages(): raise ValueError('Select a valid language from the dropdown.')
            settings.update(microphone=self.microphone,hotkey=hot,language=self.vars['language'].get(),autostart=self.auto.get(),overlay=self.overlay_enabled.get(),notifications=self.notifications_enabled.get(),copy_transcript=self.copy_enabled.get())
            CFG.write_text(json.dumps(settings,indent=2),encoding='utf-8')
            if MAC:
                mac_autostart(self.auto.get())
                if not self.bind(): return False
            elif not PORTABLE:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as reg:
                    if self.auto.get():
                        cmd=f'"{sys.executable}" --minimized' if getattr(sys,'frozen',False) else f'"{Path(sys.executable).with_name("pythonw.exe")}" "{Path(__file__).resolve()}" --minimized'
                        winreg.SetValueEx(reg,'TinyVoice',0,winreg.REG_SZ,cmd)
                    else:
                        try: winreg.DeleteValue(reg,'TinyVoice')
                        except FileNotFoundError: pass
            if not MAC: self.pressed=False
            self.status.set('Saved. Hold '+hot+' to dictate.'); return True
        except Exception as e: self.status.set('Save failed: '+str(e)); return False
    def test(self):
        if not self.recording and not self.busy:
            self.confirm_test.pack(fill='x',pady=(8,0))

    def start_test(self):
        self.confirm_test.pack_forget()
        if self.recording or self.busy: return
        if not self.save(): return
        if not tinyasr_engine.ready(ROOT,settings['language']):
            self.status.set('Check local model files and restart.'); return
        self.busy=True; self.status.set('Testing microphone — speak now (4 seconds)…'); self.started=time.monotonic(); self.level=0; self.show_overlay('recording')
        language=settings['language']
        frames=[]
        def callback(data,*_):
            raw=bytes(data); frames.append(raw)
            samples=memoryview(raw).cast('h')
            self.level=math.sqrt(sum(v*v for v in samples)/max(1,len(samples)))/32768
        try:
            stream,rate=self.open_mic(callback)
        except Exception as error:
            self.events.put(('test_error',str(error)))
            return
        def run():
            try:
                time.sleep(4)
                stream.stop()
            finally:
                stream.close()
            if not frames: raise RuntimeError('No microphone data. Click Refresh and try the WASAPI input.')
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
        self.target=target
        self.live_blocked=False
        self.live_parts=[]
        if MAC: self.frames=[]
        else: self.audio_queue=queue.SimpleQueue()
        try:
            self.stream,self.rate=self.open_mic(self.audio_callback)
            self.recording=True; self.status.set('Recording… release shortcut to transcribe.')
            self.level=0; self.started=time.monotonic(); self.show_overlay('recording'); self.stop_timer=self.root.after(120000,self.stop)
            if not MAC:
                self.status.set('Live dictation in progress…')
                source, rate, language = self.audio_queue, self.rate, self.record_language
                def recognize():
                    try:
                        result=tinyasr_engine.live(ROOT,source,rate,language,
                            lambda text:self.events.put(('live_text',text)))
                        self.events.put(('live_done',result))
                    except Exception as error:
                        self.events.put(('live_error',str(error)))
                threading.Thread(target=recognize,daemon=True).start()
        except Exception as e:
            self.status.set(str(e))
            if self.recording: self.stop()
            else: self.root.deiconify()
            self.busy=False
            self.hide_overlay()

    def notify(self,message,title):
        if settings['notifications']:
            self.tray.notify(message,title)

    def copy_last(self):
        if not self.last_transcript:
            return False
        try:
            pyperclip.copy(self.last_transcript)
        except Exception:
            self.status.set('Clipboard unavailable. Try Copy last again.')
            return False
        self.status.set('Last transcript copied.')
        return True

    def remember(self,text):
        # Keep only the latest result in process memory, never in settings.
        first=self.last_transcript is None
        self.last_transcript=text
        self.copy_button.configure(state='normal')
        if first:
            self.tray.update_menu()

    def finish_live(self,text):
        if not text:
            return
        self.remember(text)
        if settings['copy_transcript']:
            if not self.copy_last():
                self.notify('Clipboard unavailable. Use Copy last to retry.',APP)
                return
            message='Full transcript copied.'
        else:
            message='Use Copy last to recover the full text.'
        if self.live_blocked:
            message='Typing interrupted. '+message
            self.notify(message,APP)
        elif not settings['copy_transcript']:
            message='Dictation complete. Clipboard unchanged.'
        self.status.set(message)

    def type_live(self,text):
        self.live_parts.append(text)
        if self.live_blocked: return
        self.typing=True
        try:
            self.live_blocked=not live_windows.insert(text,self.target)
        except Exception:
            self.live_blocked=True
        finally:
            self.typing=False
        if self.live_blocked:
            self.status.set('Typing paused. Use Copy last after release.')


    def stop(self):
        if not self.recording:return
        self.recording=False
        if self.stop_timer is not None:
            self.root.after_cancel(self.stop_timer); self.stop_timer=None
        try: self.stream.stop()
        except Exception: pass
        try: self.stream.close()
        except Exception: pass
        if not MAC:
            self.audio_queue.put(None)
            self.busy=True
            self.show_overlay('processing')
            self.status.set('Finishing dictation…')
            return
        raw=b''.join(self.frames); self.frames=[]
        if len(raw)<self.rate//2: self.status.set('Recording too short.'); self.hide_overlay(); return
        buf=io.BytesIO()
        with wave.open(buf,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(self.rate);w.writeframes(raw+b'\0'*(self.rate//2))
        language=self.record_language
        self.busy=True; self.show_overlay('processing'); self.status.set('Transcribing locally…')
        self.worker(lambda:tinyasr_engine.transcribe(ROOT,buf.getvalue(),language),'transcript')
    def poll(self):
        # A failed audio callback must never disable future tray commands.
        try:
            self.process_events()
        finally:
            if not getattr(self,'closing',False):
                self.root.after(15,self.poll)

    def process_events(self):
        try:
            while True:
                kind,val=self.events.get_nowait()
                if kind=='copy_last':
                    if self.copy_last():
                        self.notify('Last transcript copied.',APP)
                    else:
                        self.notify('Could not copy. Try again in Settings.',APP)
                elif kind=='inputs': self.update_mics(*val)
                elif kind=='mic_error': self.status.set(val)
                elif kind=='live_text':
                    self.type_live(val)
                elif kind in ('live_done','live_error'):
                    if self.recording: self.stop()
                    self.busy=False
                    self.hide_overlay()
                    partial=''.join(self.live_parts)
                    self.live_parts.clear()
                    if kind=='live_error':
                        if partial:
                            self.remember(partial)
                            val='Recognition interrupted. Use Copy last for the partial text.'
                        self.status.set(val)
                        self.notify(val[:240],APP)
                    else:
                        self.finish_live(val)
                elif kind=='win_diag':self.windows_diag(*val)
                elif kind=='key_diag':self.handle_diag(val)
                elif kind=='local_key_diag':self.handle_diag(val,local=True)
                elif kind=='key_diag_error':self.status.set(val)
                elif kind=='start':
                    if not self.diag_mode and time.monotonic()>self.diag_suppress_until:self.start(val)
                elif kind=='start_mac':
                    if not self.diag_mode and time.monotonic()>self.diag_suppress_until:self.start(foreground())
                elif kind=='stop':self.stop()
                elif kind=='show':self.show()
                elif kind=='quit':
                    if MAC: self.local_recorder.stop()
                    if MAC and self.hook: self.hook.stop()
                    if getattr(self,"inputs",None): self.inputs.close()
                    self.closing=True
                    try:
                        self.tray.stop()
                    finally:
                        self.root.destroy()
                    return
                elif kind=='transcript_error':self.busy=False;self.hide_overlay();self.status.set(val);self.notify(val[:240],APP)
                elif kind=='error':self.status.set(val);self.notify(val[:240],APP)
                elif kind=='install_progress':self.status.set(val)
                elif kind=='installed':self.busy=False;self.status.set('TinyASR ready for the installed language.');self.language_status()
                elif kind=='install_error':self.busy=False;self.status.set('Offline installation failed: '+val)
                elif kind=='test_processing':self.show_overlay('processing');self.status.set('Testing audio transcription…')
                elif kind=='test_error':self.busy=False;self.hide_overlay();self.status.set('Audio test failed: '+val)
                elif kind=='test':self.busy=False;self.hide_overlay();self.status.set('Audio test successful: '+val)
                elif kind=='transcript':
                    self.busy=False;self.hide_overlay();pyperclip.copy(val)
                    if foreground()==self.target:
                        paste(); self.status.set('Pasted. Transcript is also on clipboard.')
                    else:self.status.set('Focus changed — transcript copied. Use your paste shortcut.');self.notify('Focus changed. Use your paste shortcut to paste.',APP)
        except queue.Empty:pass
        except Exception as e:self.busy=False;self.hide_overlay();self.status.set(str(e))
        if not MAC and self.recording:
            if not self.live_blocked and (live_windows.target()!=self.target or
                                          ctypes.windll.user32.GetAsyncKeyState(1)&0x8000):
                self.live_blocked=True
            # Read the complete chord after the atomic Unicode input batch,
            # ignoring intermediate modifier-up events generated by SendInput.
            if self.pressed and not keyboard.is_pressed(windows_hotkey(settings['hotkey'])):
                self.pressed=False
                self.stop()

if __name__=='__main__':
    App().root.mainloop()
