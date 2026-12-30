#![cfg_attr(all(windows,not(debug_assertions)),windows_subsystem="windows")]
#[cfg(any(target_os="windows",target_os="macos"))]
mod desktop;
fn main(){
    #[cfg(any(target_os="windows",target_os="macos"))]
    if !std::env::args().any(|a|a=="--check-models") {if let Err(e)=desktop::run(){eprintln!("{e}");}return}
    if let Err(e)=check_models(){eprintln!("{e:#}");std::process::exit(1);}
}
fn check_models()->anyhow::Result<()> {
    let root=gemini_voice::data_dir()?;let assets=gemini_voice::assets_dir()?;
    for lang in ["Persian","English",gemini_voice::MIXED,gemini_voice::AUTO]{
        gemini_voice::install_models(&root,&assets,lang,false,|s|println!("{s}"))?;
        println!("{lang} files: {}",gemini_voice::model_status(&root,&assets,lang)?);
    }
    let m=root.join("models");for (pack,code) in [("fa.tzf","fa"),("en-ru-uk.tzf","en"),("en-fa.tzf","fa")]{
        let model=tinyasr::Models::load_file(m.join(pack),m.join("silero_vad.onnx")).map_err(anyhow::Error::msg)?;
        let mut tr=tinyasr::Transcription::new(&model,code,4).map_err(anyhow::Error::msg)?;
        tr.push(&vec![0.;16000]);tr.finish();let words:usize=tr.map(|p|p.len()).sum();
        println!("Native engine loaded {pack}: language {code}, silent input words: {words}");
    }
    Ok(())
}
