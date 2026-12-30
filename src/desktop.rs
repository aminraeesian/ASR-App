use anyhow::{Result,Context,bail};
use cpal::{traits::{DeviceTrait,HostTrait,StreamTrait},Sample,FromSample,SizedSample,SampleFormat};
use eframe::egui::{self,Color32,RichText};
use enigo::{Enigo,Keyboard,Key,Direction,Settings as InputSettings};
use gemini_voice::{self as core,Config,Mode,AUTO};
use global_hotkey::{GlobalHotKeyEvent,GlobalHotKeyManager,HotKeyState,hotkey::HotKey};
use std::{path::PathBuf,sync::{Arc,Mutex,mpsc},time::{Duration,Instant}};
use tray_icon::{TrayIcon,TrayIconBuilder,Icon,menu::{Menu,MenuItem,MenuEvent}};

enum Event {
    Hotkey(u32,HotKeyState), Show, Quit, Status(String), AudioFailed(String),
    Recognized(Result<String>,Option<usize>), Downloaded(Result<()>), Models(Result<Vec<String>>),
}
struct Capture {
    _stream:cpal::Stream, buffer:Arc<Mutex<Vec<f32>>>, rate:u32, started:Instant,
    cfg:Config, target:Option<usize>,
}
fn input_devices()->Vec<String>{
    cpal::default_host().input_devices().map(|list|list.filter_map(|d|d.name().ok()).collect()).unwrap_or_default()
}
fn capture(cfg:&Config,target:Option<usize>,tx:mpsc::Sender<Event>)->Result<Capture>{
    let host=cpal::default_host();
    let device=if cfg.microphone.is_empty(){host.default_input_device()}else{
        host.input_devices()?.find(|d|d.name().ok().as_deref()==Some(cfg.microphone.as_str()))
    }.context("Selected microphone not available")?;
    let supported=device.default_input_config()?;
    let format=supported.sample_format();
    let config:cpal::StreamConfig=supported.into();
    let rate=config.sample_rate.0;
    let buffer=Arc::new(Mutex::new(Vec::with_capacity(rate as usize*15)));
    fn stream<T: SizedSample+Sample>(device:&cpal::Device,config:&cpal::StreamConfig,buffer:Arc<Mutex<Vec<f32>>>,tx:mpsc::Sender<Event>)->Result<cpal::Stream> where f32:FromSample<T>{
        let channels=config.channels as usize;
        let max=config.sample_rate.0 as usize*120;
        Ok(device.build_input_stream(config,move |samples:&[T],_|{
            if let Ok(mut buf)=buffer.try_lock(){
                let room=max.saturating_sub(buf.len());
                for frame in samples.chunks_exact(channels).take(room){
                    let sum=frame.iter().map(|x|f32::from_sample(*x)).sum::<f32>();
                    buf.push(sum/channels as f32);
                }
            }
        },move |e|{let _=tx.send(Event::AudioFailed(e.to_string()));},None)?)
    }
    let st=match format{
        SampleFormat::F32=>stream::<f32>(&device,&config,buffer.clone(),tx)?,
        SampleFormat::F64=>stream::<f64>(&device,&config,buffer.clone(),tx)?,
        SampleFormat::I16=>stream::<i16>(&device,&config,buffer.clone(),tx)?,
        SampleFormat::U16=>stream::<u16>(&device,&config,buffer.clone(),tx)?,
        SampleFormat::I32=>stream::<i32>(&device,&config,buffer.clone(),tx)?,
        SampleFormat::U32=>stream::<u32>(&device,&config,buffer.clone(),tx)?,
        _=>bail!("Unsupported microphone sample format: {format:?}"),
    };
    st.play()?;
    Ok(Capture{_stream:st,buffer,rate,started:Instant::now(),cfg:cfg.clone(),target})
}
#[cfg(target_os="windows")]
fn foreground()->Option<usize>{
    #[link(name="user32")]
    unsafe extern "system" {fn GetForegroundWindow()->isize;}
    let n=unsafe{GetForegroundWindow()};(n!=0).then_some(n as usize)
}
#[cfg(target_os="macos")]
fn foreground()->Option<usize>{
    use objc::{class,msg_send,sel,sel_impl,runtime::Object};
    unsafe{
        let workspace:*mut Object=msg_send![class!(NSWorkspace),sharedWorkspace];
        let app:*mut Object=msg_send![workspace,frontmostApplication];
        if app.is_null(){return None}
        let pid:i32=msg_send![app,processIdentifier];(pid>0).then_some(pid as usize)
    }
}
#[cfg(target_os="macos")]
fn permissions()->String{
    #[link(name="ApplicationServices",kind="framework")]
    unsafe extern "C"{fn AXIsProcessTrusted()->bool;}
    #[link(name="CoreGraphics",kind="framework")]
    unsafe extern "C"{fn CGPreflightListenEventAccess()->bool;}
    format!("Accessibility: {}  •  Input Monitoring: {}",if unsafe{AXIsProcessTrusted()}{"granted"}else{"not granted"},if unsafe{CGPreflightListenEventAccess()}{"granted"}else{"not granted"})
}
#[cfg(target_os="windows")]
fn permissions()->String{"Windows keyboard shortcut and microphone permissions".into()}
#[cfg(target_os="macos")]
fn open_permissions(){
    let _=std::process::Command::new("open").arg("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility").spawn();
}
#[cfg(target_os="windows")]
fn open_permissions(){
    let _=std::process::Command::new("cmd").args(["/C","start","","ms-settings:privacy-microphone"]).spawn();
}
fn paste_text(text:&str,target:Option<usize>)->Result<bool>{
    arboard::Clipboard::new()?.set_text(text.to_owned())?;
    if target.is_none()||foreground()!=target{return Ok(false)}
    let mut input=Enigo::new(&InputSettings::default())?;
    #[cfg(target_os="macos")] let modifier=Key::Meta;
    #[cfg(target_os="windows")] let modifier=Key::Control;
    input.key(modifier,Direction::Press)?;
    let r=input.key(Key::Unicode('v'),Direction::Click);
    let release=input.key(modifier,Direction::Release);
    r?;release?;Ok(true)
}
fn key_entry()->Result<keyring::Entry>{Ok(keyring::Entry::new("GeminiVoice-v3","gemini-api")?)}
fn startup(enabled:bool)->Result<()>{
    let exe=std::env::current_exe()?;
    #[cfg(target_os="windows")]{
        let run=r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run";
        let mut cmd=std::process::Command::new("reg.exe");
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
        let output=if enabled{cmd.args(["add",run,"/v","GeminiVoice-v3","/t","REG_SZ","/d",&format!("\"{}\" --minimized",exe.display()),"/f"]).output()?}
        else{cmd.args(["delete",run,"/v","GeminiVoice-v3","/f"]).output()?};
        if enabled&&!output.status.success(){bail!("Could not configure startup")}
    }
    #[cfg(target_os="macos")]{
        let home=std::env::var_os("HOME").context("Home directory unavailable")?;
        let p=PathBuf::from(home).join("Library/LaunchAgents/com.geminivoice.v3.plist");
        if !enabled{if p.exists(){std::fs::remove_file(p)?;}return Ok(())}
        std::fs::create_dir_all(p.parent().unwrap())?;
        let escaped=exe.to_string_lossy().replace('&',"&amp;").replace('<',"&lt;").replace('>',"&gt;");
        std::fs::write(p,format!(r#"<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict><key>Label</key><string>com.geminivoice.v3</string><key>ProgramArguments</key><array><string>{escaped}</string><string>--minimized</string></array><key>RunAtLoad</key><true/></dict></plist>"#))?;
    }
    Ok(())
}
fn hotkey_capture(ctx:&egui::Context)->Option<String>{
    ctx.input(|i|i.events.iter().find_map(|e|{
        if let egui::Event::Key{key,modifiers,pressed:true,repeat:false,..}=e{
            if *key==egui::Key::Escape{return Some(String::new())}
            let mut parts=Vec::new();
            if modifiers.ctrl{parts.push("Ctrl".to_owned());}
            if modifiers.shift{parts.push("Shift".to_owned());}
            if modifiers.alt{parts.push("Alt".to_owned());}
            if modifiers.mac_cmd{parts.push("Super".to_owned());}
            parts.push(if *key==egui::Key::Space{"Space".into()}else{format!("{key:?}")});
            Some(parts.join("+"))
        }else{None}
    }))
}

struct App{
    cfg:Config,root:PathBuf,assets:PathBuf,
    key:String,model_options:Vec<String>,language_search:String,devices:Vec<String>,
    tx:mpsc::Sender<Event>,rx:mpsc::Receiver<Event>,wake:egui::Context,status:String,transcript:String,
    manager:Option<GlobalHotKeyManager>,hotkey:Option<HotKey>,record:Option<Capture>,
    busy:bool,record_hotkey:bool,test_hotkey:bool,registered:bool,visible:bool,quit:bool,
    tray:Option<TrayIcon>,startup_saved:bool,overlay_started:Option<Instant>,
}
impl App{
    fn new(cc:&eframe::CreationContext<'_>,root:PathBuf,assets:PathBuf)->Self{
        let ctx=&cc.egui_ctx;ctx.set_visuals(egui::Visuals::dark());
        let cfg=Config::load(&root).unwrap_or_default();
        let key=key_entry().ok().and_then(|e|e.get_password().ok()).unwrap_or_default();
        let (tx,rx)=mpsc::channel();
        let mut s=Self{startup_saved:cfg.autostart,cfg,root,assets,key,model_options:vec!["gemini-3.5-transcribe".into(),"gemini-3.5-flash-lite".into()],language_search:String::new(),devices:input_devices(),tx,rx,wake:ctx.clone(),status:"Ready".into(),transcript:String::new(),manager:None,hotkey:None,record:None,busy:false,record_hotkey:false,test_hotkey:false,registered:false,visible:true,quit:false,tray:None,overlay_started:None};
        let sender=s.tx.clone();let wake=ctx.clone();
        GlobalHotKeyEvent::set_event_handler(Some(move |e:GlobalHotKeyEvent|{let _=sender.send(Event::Hotkey(e.id,e.state));wake.request_repaint();}));
        match GlobalHotKeyManager::new(){Ok(m)=>{s.manager=Some(m);if let Err(e)=s.register(){s.status=e.to_string();}},Err(e)=>s.status=format!("Hotkey setup: {e}")}
        let _=s.make_tray(ctx).map_err(|e|{s.status=format!("Tray unavailable: {e}")});
        if std::env::args().any(|a|a=="--minimized")&&s.tray.is_some()&&s.registered{s.visible=false;ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));}
        s
    }
    fn make_tray(&mut self,ctx:&egui::Context)->Result<()>{
        let menu=Menu::new();
        let open=MenuItem::new("Open Gemini Voice",true,None);
        let quit=MenuItem::new("Quit",true,None);
        menu.append(&open)?;menu.append(&quit)?;
        let oi=open.id().clone();let qi=quit.id().clone();
        let sender=self.tx.clone();let wake=ctx.clone();
        MenuEvent::set_event_handler(Some(move |event:MenuEvent|{
            if event.id==oi{let _=sender.send(Event::Show);}
            if event.id==qi{let _=sender.send(Event::Quit);}
            wake.request_repaint();
        }));
        let mut pixels=vec![0u8;32*32*4];
        for y in 0..32{for x in 0..32{
            let i=(y*32+x)*4;let mic=(11..=20).contains(&x)&&(5..=19).contains(&y)||((8..=23).contains(&x)&&(20..=21).contains(&y))||(15..=16).contains(&x)&&(22..=27).contains(&y);
            pixels[i..i+4].copy_from_slice(if mic{&[245,250,255,255]}else{&[34,106,123,255]});
        }}
        self.tray=Some(TrayIconBuilder::new().with_menu(Box::new(menu)).with_tooltip("Gemini Voice").with_icon(Icon::from_rgba(pixels,32,32)?).build()?);Ok(())
    }
    fn register(&mut self)->Result<()> {
        let manager=self.manager.as_ref().context("Global keyboard manager unavailable")?;
        let new=self.cfg.hotkey.parse::<HotKey>()?;
        if self.hotkey.as_ref().is_some_and(|old|old.id()==new.id()){return Ok(())}
        if let Some(old)=self.hotkey.take(){let _=manager.unregister(old);}
        self.registered=false;
        manager.register(new)?;
        self.hotkey=Some(new);self.registered=true;Ok(())
    }
    fn save(&mut self)->Result<()>{
        self.register()?;
        if self.cfg.autostart!=self.startup_saved{startup(self.cfg.autostart)?;self.startup_saved=self.cfg.autostart;}
        self.cfg.save(&self.root)?;
        if self.cfg.mode==Mode::Online&&!self.key.trim().is_empty(){key_entry()?.set_password(self.key.trim())?;}
        self.status="Settings saved".into();Ok(())
    }
    fn start(&mut self,target:Option<usize>){
        if self.busy||self.record.is_some()||self.record_hotkey{return}
        if self.cfg.mode==Mode::Online&&self.key.trim().is_empty(){self.status="Enter Gemini API key".into();return}
        if self.cfg.mode==Mode::Offline&&core::model_status(&self.root,&self.assets,&self.cfg.language).ok()==Some("Download required"){
            self.status="Download the selected language first".into();return
        }
        match capture(&self.cfg,target,self.tx.clone()){
            Ok(r)=>{self.record=Some(r);self.status="Recording — release shortcut to transcribe".into();self.overlay_started=Some(Instant::now());}
            Err(e)=>self.status=format!("Microphone: {e:#}")
        }
    }
    fn stop(&mut self){
        let Some(r)=self.record.take()else{return};
        let Capture{_stream,buffer,rate,cfg,target,..}=r;
        drop(_stream);
        let pcm=std::mem::take(&mut *buffer.lock().unwrap());
        if pcm.len()<rate as usize/10{self.status="Recording too short".into();return}
        self.busy=true;self.status=if cfg.mode==Mode::Offline{"Transcribing on device…"}else{"Transcribing with Gemini…"} .into();
        let tx=self.tx.clone();let root=self.root.clone();let assets=self.assets.clone();let key=self.key.clone();let wake=self.wake.clone();
        std::thread::spawn(move ||{
            let res=if cfg.mode==Mode::Offline{core::recognize_offline(&root,&assets,&cfg.language,&pcm,rate)}else{core::recognize_online(&key,&cfg,&pcm,rate)};
            let _=tx.send(Event::Recognized(res,target));wake.request_repaint();
        });
    }
    fn download(&mut self){
        if self.busy||self.record.is_some()||self.cfg.mode!=Mode::Offline{return}
        self.busy=true;let tx=self.tx.clone();let root=self.root.clone();let assets=self.assets.clone();let lang=self.cfg.language.clone();let wake=self.wake.clone();
        let allow_network=core::model_status(&root,&assets,&lang).ok()==Some("Download required");
        std::thread::spawn(move ||{
            let res=core::install_models(&root,&assets,&lang,allow_network,|s|{let _=tx.send(Event::Status(s));});
            let _=tx.send(Event::Downloaded(res));wake.request_repaint();
        });
    }
    fn refresh(&mut self){
        if self.busy||self.record.is_some()||self.cfg.mode!=Mode::Online{return}
        self.busy=true;self.status="Fetching Gemini models…".into();
        let tx=self.tx.clone();let key=self.key.clone();let wake=self.wake.clone();std::thread::spawn(move||{let _=tx.send(Event::Models(core::online_models(&key)));wake.request_repaint();});
    }
    fn events(&mut self,ctx:&egui::Context){
        while let Ok(event)=self.rx.try_recv(){
            match event{
                Event::Hotkey(id,state) if self.hotkey.is_some_and(|h|h.id()==id)=>{
                    if self.record_hotkey{continue}
                    if self.test_hotkey{
                        self.status=match state{HotKeyState::Pressed=>"Shortcut pressed — release to finish test",HotKeyState::Released=>{self.test_hotkey=false;"Shortcut test passed"}}.into();continue
                    }
                    match state{HotKeyState::Pressed=>self.start(foreground()),HotKeyState::Released=>self.stop()}
                },
                Event::Show=>{self.visible=true;ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));ctx.send_viewport_cmd(egui::ViewportCommand::Focus);}
                Event::Quit=>{self.quit=true;ctx.send_viewport_cmd(egui::ViewportCommand::Close);}
                Event::Status(s)=>self.status=s,
                Event::AudioFailed(s)=>{if self.record.is_some(){self.record=None;self.overlay_started=None;self.status=format!("Microphone error: {s}");}}
                Event::Recognized(res,target)=>{
                    self.busy=false;self.overlay_started=None;
                    match res{
                        Ok(s)=>{
                            self.transcript=s.clone();
                            if target.is_some(){self.status=match paste_text(&s,target){Ok(true)=>"Pasted. Transcript also copied.".into(),Ok(false)=>"Focus changed — copied to clipboard.".into(),Err(e)=>format!("Transcript ready; paste failed: {e}")}}
                            else{self.status="Microphone test completed; transcript shown below.".into();}
                        }
                        Err(e)=>self.status=format!("{e:#}"),
                    }
                }
                Event::Downloaded(res)=>{self.busy=false;self.status=match res{Ok(())=>"Language ready offline".into(),Err(e)=>format!("{e:#}")}}
                Event::Models(res)=>{self.busy=false;match res{Ok(v)=>{self.status=format!("{} models loaded",v.len());self.model_options=v;},Err(e)=>self.status=e.to_string()}}
                _=>{}
            }
        }
        if self.record.as_ref().is_some_and(|r|r.started.elapsed()>=Duration::from_secs(120)){self.stop();}
    }
}
impl eframe::App for App{
    fn update(&mut self,ctx:&egui::Context,_:&mut eframe::Frame){
        self.events(ctx);
        ctx.request_repaint_after(Duration::from_millis(40));
        if ctx.input(|i|i.viewport().close_requested())&&!self.quit&&self.tray.is_some(){
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            self.visible=false;ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
        }
        if self.record_hotkey{if let Some(value)=hotkey_capture(ctx){self.record_hotkey=false;if !value.is_empty(){self.cfg.hotkey=value;self.status="Captured. Save to register.".into();}}}
        if self.cfg.overlay&&(self.record.is_some()||self.busy&&self.overlay_started.is_some()){
            let message=if self.record.is_some(){"●  Recording"}else{"Transcribing…"};
            let elapsed=self.overlay_started.map(|t|t.elapsed().as_secs()).unwrap_or(0);
            ctx.show_viewport_immediate(egui::ViewportId::from_hash_of("voice-overlay"),egui::ViewportBuilder::default().with_title("Gemini Voice status").with_inner_size([280.,76.]).with_resizable(false).with_decorations(false).with_always_on_top().with_active(false),|c,class|{
                if class!=egui::ViewportClass::Embedded{egui::CentralPanel::default().show(c,|ui|{ui.vertical_centered(|ui|{ui.heading(message);ui.label(format!("{:02}:{:02}",elapsed/60,elapsed%60));});});}
            });
        }
        egui::CentralPanel::default().show(ctx,|ui|{
            ui.heading(RichText::new("Gemini Voice").size(30.));
            ui.label("3.0 Alpha  ·  System-wide dictation");
            ui.add_space(12.);
            let idle=!self.busy&&self.record.is_none();
            egui::ScrollArea::vertical().show(ui,|ui|{
                ui.add_enabled_ui(idle,|ui|{
                    ui.horizontal(|ui|{
                        ui.selectable_value(&mut self.cfg.mode,Mode::Offline,"Offline · TinyASR");
                        ui.selectable_value(&mut self.cfg.mode,Mode::Online,"Online · Gemini");
                    });
                    ui.add_space(8.);
                    if self.cfg.mode==Mode::Online{
                        ui.label("Gemini API key");ui.add(egui::TextEdit::singleline(&mut self.key).password(true).desired_width(f32::INFINITY));
                        ui.horizontal(|ui|{
                            if ui.button("Save key").clicked(){self.status=match key_entry().and_then(|e|Ok(e.set_password(self.key.trim())?)){Ok(())=>"API key saved in system credential store".into(),Err(e)=>e.to_string()}}
                            if ui.button("Remove saved key").clicked(){self.key.clear();self.status=match key_entry().and_then(|e|Ok(e.delete_credential()?)){Ok(())=>"API key removed".into(),Err(e)=>e.to_string()}}
                        });
                        ui.label("Gemini model");ui.text_edit_singleline(&mut self.cfg.model);
                        ui.horizontal(|ui|{egui::ComboBox::from_id_salt("gemini_models").selected_text("Known / fetched models").show_ui(ui,|ui|{for m in &self.model_options{ui.selectable_value(&mut self.cfg.model,m.clone(),m);}});if ui.button("Refresh").clicked(){self.refresh();}});
                        egui::ComboBox::from_label("API route").selected_text(&self.cfg.api_mode).show_ui(ui,|ui|{for x in ["Auto","Interactions","Generate Content"]{ui.selectable_value(&mut self.cfg.api_mode,x.into(),x);}});
                        ui.checkbox(&mut self.cfg.cleanup,"AI punctuation and cleanup");
                    }else{ui.label(RichText::new("Audio stays on this device.").color(Color32::from_rgb(96,209,174)));}
                    ui.separator();ui.label("Language");
                    ui.add(egui::TextEdit::singleline(&mut self.language_search).hint_text("Search languages…"));
                    let q=self.language_search.to_lowercase();let mut langs=core::languages();langs.sort_by_key(|l|l.name.clone());
                    egui::ComboBox::from_id_salt("language_picker").selected_text(&self.cfg.language).width(340.).show_ui(ui,|ui|{
                        if AUTO.to_lowercase().contains(&q){ui.selectable_value(&mut self.cfg.language,AUTO.into(),AUTO);}
                        for l in langs{if l.name.to_lowercase().contains(&q)||l.code.to_lowercase().contains(&q){ui.selectable_value(&mut self.cfg.language,l.name.clone(),l.name);}}
                    });
                    if self.cfg.mode==Mode::Offline{ui.horizontal(|ui|{
                        let status=core::model_status(&self.root,&self.assets,&self.cfg.language).unwrap_or("Unavailable");
                        ui.label(status);if ui.button(if status=="Download required"{"Download language"}else{"Install included model"}).clicked(){self.download();}
                    });}
                    ui.separator();ui.label("Microphone");
                    egui::ComboBox::from_id_salt("input_device").selected_text(if self.cfg.microphone.is_empty(){"System default"}else{&self.cfg.microphone}).show_ui(ui,|ui|{
                        ui.selectable_value(&mut self.cfg.microphone,String::new(),"System default");
                        for d in &self.devices{ui.selectable_value(&mut self.cfg.microphone,d.clone(),d);}
                    });
                    if ui.button("Refresh devices").clicked(){self.devices=input_devices();}
                    ui.label("Push-to-talk shortcut");
                    ui.horizontal(|ui|{
                        ui.text_edit_singleline(&mut self.cfg.hotkey);
                        if ui.button(if self.record_hotkey{"Press combination…"}else{"Record"}).clicked(){self.record_hotkey=true;}
                        if ui.button("Test").clicked(){match self.register(){Ok(())=>{self.test_hotkey=true;self.status="Press registered shortcut".into()},Err(e)=>self.status=e.to_string()}}
                    });
                    ui.label(if self.registered{"Global shortcut registered"}else{"Global shortcut not yet registered"});
                    ui.horizontal(|ui|{ui.label(permissions());if ui.button("Settings").clicked(){open_permissions();}});
                    ui.checkbox(&mut self.cfg.autostart,"Start at login (hidden)");
                    ui.checkbox(&mut self.cfg.overlay,"Show recording overlay");
                    if ui.button("Save settings").clicked(){if let Err(e)=self.save(){self.status=e.to_string();}}
                });
                ui.add_space(8.);
                ui.horizontal(|ui|{
                    if self.record.is_some(){if ui.button("Stop test recording").clicked(){self.stop();}}
                    else if ui.add_enabled(!self.busy,egui::Button::new("Test microphone")).clicked(){self.start(None);}
                    if ui.add_enabled(self.tray.is_some()&&self.registered,egui::Button::new("Hide to tray")).clicked(){self.visible=false;ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));}
                });
                ui.add_space(8.);
                ui.label(RichText::new(&self.status).strong());
                if !self.transcript.is_empty(){ui.add(egui::TextEdit::multiline(&mut self.transcript).desired_rows(3).desired_width(f32::INFINITY));if ui.button("Copy transcript").clicked(){if let Ok(mut clipboard)=arboard::Clipboard::new(){let _=clipboard.set_text(self.transcript.clone());}}}
            });
        });
    }
}
pub fn run()->Result<()>{
    let root=core::data_dir()?;let assets=core::assets_dir()?;
    let options=eframe::NativeOptions{viewport:egui::ViewportBuilder::default().with_inner_size([600.,780.]).with_min_inner_size([480.,460.]),..Default::default()};
    eframe::run_native("Gemini Voice 3.0",options,Box::new(move |cc|Ok(Box::new(App::new(cc,root,assets))))).map_err(|e|anyhow::anyhow!(e.to_string()))
}
