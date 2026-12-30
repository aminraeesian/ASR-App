# Gemini Voice 3.0 Alpha 1 — Native Rust

Independent Rust rewrite of Gemini Voice 2.1. The inference engine is linked directly as a local Rust crate, without Python or C API glue. The previous Python release is not modified.

## What is included

- Native Rust application, egui/eframe desktop UI, CPAL microphone recording, system-wide press/release shortcut, shortcut diagnostics, clipboard/paste, tray, recording overlay and native credential store API key handling.
- Offline TinyASR and Online Gemini with configurable API model/route. No automatic cloud fallback when offline.
- Bundled Persian (fa), English (en-ru-uk), Persian-English mixed (en-fa), voice activity detection, and automatic Persian/English language identification. Repository builds fetch and verify the model archives before packaging them; packaged models are extracted on first use without downloading.
- Searchable additional language catalog and explicit download action; model shared packs may be reused.
- Source of the native TinyASR engine, model download scripts and SHA-256 manifest, Rust lockfile, and target-specific build scripts.
- Mixed mode uses the official en-fa pack with Persian as the decoding language. English-word accuracy in mixed utterances still needs evaluation on real recordings.

## Build and try

Windows: install Rust stable and Visual Studio Build Tools (Desktop development with C++), then run Build-Windows.bat. The script locates MSVC using vswhere if necessary. Copy the entire dist/GeminiVoice folder to another PC; preserve the assets subfolder.
macOS: install Rust stable and Xcode Command Line Tools, then open Build-Mac.command (or run bash Build-Mac.command in Terminal). The result is dist/Gemini Voice.app. The script applies ad-hoc signing for local testing, not Developer ID notarization. The built app needs microphone and accessibility permissions.
On first source build, Cargo downloads dependencies and the build scripts download the five pinned model archives (about 105 MB total) if absent; after building, end users do not need Rust/Python and bundled models do not require network.
The app starts in Offline mode; the Gemini key must be entered into the v3 credential store if using Online. Settings are kept in an independent v3 directory. The source release does not migrate v2 credentials/settings automatically.

## First real-device checks

1. Open the app. Choose Offline and Persian; use Test microphone, stop and check output.
2. Disconnect internet, repeat in English and Mixed modes. Test a Persian sentence containing English technical terms.
3. Select a different language and explicitly download it, then test with internet disconnected.
4. Register your preferred shortcut, open Notepad/TextEdit, hold, speak, release; check paste only into intended target. Test modifier combinations and release order.
5. Verify recording overlay doesn't steal focus, tray show/hide, startup, and device permission behavior.
6. Switch Online and set Gemini API key; test the selected model. This explicitly sends recorded speech to Gemini.

## Tests and limits

- Linux: native Rust core compiled, 5 unit tests passed; all three default ASR archives loaded through TinyASR and decoded silence without emitting words. No actual microphone or language accuracy test was performed.
- Windows target: Cargo type/dependency check passed for x86_64-pc-windows-msvc. A check is not a native executable build or run.
- macOS Apple Silicon target: check is blocked by missing Apple CoreAudio SDK headers in the Linux environment; build on macOS using the supplied script.
- The settings window, hotkey behavior, audio hardware, clipboard and actual Gemini responses require real OS testing.
- No claim is made that the prior macOS permissions problem is fixed.
- Model source and weights from the public TinyASR revision c2e03f26442ab2e4b9e14c3919a85eede2f86d84, Apache-2.0; see vendor/tinyasr/LICENSE and README.md. Silero VAD license is MIT.
