# Tiny Voice 2.2 | Offline dictation for Windows x64

Start with [offline/tiny_voice.py](offline/tiny_voice.py). This edition uses TinyASR locally for Persian, English, mixed Persian and English, and automatic language detection. Hold **Ctrl+Space** to dictate and release to finish. Settings and unpacked models live in `%APPDATA%\TinyVoice`.

The root application and its launchers belong to the earlier dual-engine edition. Use the commands below for Tiny Voice.

## Prepare a source checkout

1. Install 64-bit Python with Tk. From the repository root run the following commands in PowerShell.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r offline\requirements.txt
   ```

2. Copy `tinyasr_assets/bin/tinyasr.dll` (x64, ABI 10) and the five archives in `tinyasr_assets/models/` from the [Windows runtime package](https://github.com/aminraeesian/ASR-App/actions/runs/52780214699/artifacts/18251869844). These files are excluded from Git. If the artifact expires, use the Windows DLL workflow on the python-v2.1 branch and restore the pinned models with `.\.venv\Scripts\python.exe fetch_models.py`. That preparation step requires internet access for missing files.

3. Run `.\.venv\Scripts\python.exe offline\tiny_voice.py` or build `dist\TinyVoice-2.2-Windows-x64.zip` with `.\offline\Build.bat`. The EXE includes the engine and models. First launch unpacks them locally. No network access or API key is needed to dictate.
