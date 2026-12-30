Gemini Voice 2.1 — Windows/macOS source update (based on 1.9)

1. Launch with Install-and-Run.bat (Windows) or Install-and-Run-Mac.command (Mac).
   The original launcher installs Python requirements if needed (internet normally
   required on a fresh Python environment).
2. Choose Offline — TinyASR, select Persian, and click Setup Offline.
   Persian, English, Persian + English (Mixed) and Auto use the included models.
   The models and complete TinyASR native source are bundled: no model download
   or Git checkout is required for these modes.
   Setup needs Rust stable (https://rustup.rs/) and existing native linker tools:
   Windows: Visual Studio Build Tools with Desktop development with C++ (MSVC).
   macOS: Xcode Command Line Tools (xcode-select --install).
   Once already installed, native compilation runs with cargo --offline.
   Restart the app after installing prerequisites. On Mac, if needed, run
   chmod +x *.command in Terminal from the extracted folder.
3. Wait for Ready, click Save, then Test microphone. Dictation is local without
   internet, Google key, or cloud cleanup. The Gemini API key is preserved.
4. Select language from the searchable dropdown. For additional languages,
   choose Download / Install language (internet required). Bundled language packs
   can cover more than one language, so shared packs may already be available.
   Mixed mode uses the official en-fa pack with Persian as the primary decoding
   language. It includes English vocabulary; mixed-speech quality is experimental.
   Auto identifies one language per recording among Persian and English.
5. Keep microphone and global keyboard permissions enabled. On macOS recheck
   Accessibility and Input Monitoring after rebuilding. The 1.9 macOS keyboard
   implementation is retained; its original permission issues are not resolved.
6. To build packaged apps, use Build-EXE.bat or Build-Mac.command.
   The included native code compiles locally on first setup; there is no
   precompiled native Windows or macOS executable/library in this distribution.

Technical notes:
- No automatic cloud fallback in Offline mode.
- Downloading an extra language downloads only model data, never voice or text.
- Native full-context file API uses beam width 4.
- All default model archives and included native source were verified against
  the upstream Git blob hashes, pinned to revision
  c2e03f26442ab2e4b9e14c3919a85eede2f86d84.
- Source and ASR model license: Apache-2.0, see tinyasr_assets/native/LICENSE
  and README.md. Voice activity detection: Silero VAD, MIT (see upstream README).
- Source: https://github.com/dkaraush/tinyasr
- This is a source release; native inference and UI behavior have not been
  tested against an actual Windows or macOS microphone or OS build toolchain.
